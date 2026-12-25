"""Imported weigh-ins in the switched weight store: what is judged, held, approved, repeated and counted."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, insert, select

from app import db, services
from app import weight_store as store
from app.formatting import LB
from app.mcp_schemas import ImportEntriesResult
from app.models import IMPORTED, Bodyweight, FoodEntry, Measurement
from app.services import account, common, consent, context_import as upload, imports, weight
from tests.test_rebirth_weight import DAY, NOW, YESTERDAY, person, switched, weigh  # noqa: F401 - two are fixtures

OLD = "2016-12-17"  # ten years before DAY
CSV = f"date,kind,weight\n{OLD},bodyweight,78\n{YESTERDAY},bodyweight,80\n{DAY},bodyweight,90\n".encode()


@pytest.fixture(autouse=True)
def no_drafts():
    with upload._CACHE_LOCK:
        upload._DRAFTS.clear()
    yield
    with upload._CACHE_LOCK:
        upload._DRAFTS.clear()


def row(on, value):
    return {"kind": "bodyweight", "date": on, "weight": value}


def waist(on, value):
    return {"kind": "measurement", "date": on, "measurement_kind": "waist", "value": value}


def asked(*rows, dry=False, **units):
    return {"rows": list(rows), "dry_run": dry, "weight_unit": "kg", "length_unit": "cm", **units}


def imp(uid, *rows, by="claude", **extra):
    return services.import_entries(uid, asked(*rows, **extra), by)


def readings(uid):
    with db.new_session() as s:
        return list(s.scalars(select(store.Weight).where(store.Weight.user_id == uid).order_by(store.Weight.id)))


def weights(uid):
    return [r.kg for r in readings(uid)]


def count(model, uid):
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(model).where(model.user_id == uid))


def waiting(uid):
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(store.pending).where(store.pending.c.user_id == uid))


def approve(uid, held, by="claude"):
    return weight.resolve(uid, held["proposal"], "confirm", by)


# ---------------------------------------------------------------- what is stored

def test_a_weigh_in_goes_to_the_new_store_unrounded_with_its_number_as_written(person):
    r = imp(person, row("2026-12-15", "180.5"), weight_unit="lb")
    assert r["counts"]["bodyweight"]["written"] == 1 and "weight_review" not in r
    ImportEntriesResult.model_validate(r)
    kept, = readings(person)
    assert kept.id > 500 and kept.kg == 180.5 * LB
    assert (kept.original_value, kept.original_unit, kept.logged_by) == ("180.5", "lb", IMPORTED)
    assert (kept.zone, kept.revision, kept.occurred_at) == ("Asia/Kolkata", 1, None)
    assert r["ranges"]["bodyweight_kg"] == {"lowest": 81.87, "highest": 81.87}
    assert count(Bodyweight, person) == 0
    assert imp(person, row("2026-12-15", 81.87))["row_outcomes"]["already_there"] == 1  # the same weigh-in, in kg


def test_two_readings_of_one_day_both_go_in_timed_ones_first_and_match_again(person):
    rows = [row("2026-12-16T19:00:00+05:30", 80.6), row(YESTERDAY, 80.3), row("2026-12-16T07:00:00+05:30", 80)]
    assert imp(person, *rows)["row_outcomes"]["written"] == 3
    kept = readings(person)
    assert [r.kg for r in kept] == [80, 80.6, 80.3]
    assert [r.occurred_at for r in kept] == [datetime(2026, 12, 16, 1, 30, tzinfo=timezone.utc),
                                             datetime(2026, 12, 16, 13, 30, tzinfo=timezone.utc), None]
    assert imp(person, *rows)["row_outcomes"]["already_there"] == 3
    other = imp(person, row(YESTERDAY, 81))
    assert other["row_outcomes"]["day_taken"] == 1 and other["day_taken"][0]["entry_id"] == kept[0].id
    assert len(readings(person)) == 3


def test_a_reading_from_another_zone_keeps_its_day_offset_and_instant(person):
    imp(person, row("2026-12-15T23:30:00-08:00", 80), row("2026-12-16T09:00:00+01:00", 80.5))
    abroad, near = readings(person)
    assert abroad.date.isoformat() == "2026-12-15"
    assert abroad.original_time == "2026-12-15T23:30:00-08:00"
    assert abroad.occurred_at == datetime(2026, 12, 16, 7, 30, tzinfo=timezone.utc)
    assert (near.date.isoformat(), near.occurred_at) == (YESTERDAY, datetime(2026, 12, 16, 8, tzinfo=timezone.utc))


def test_the_same_reading_twice_in_one_call_is_written_once(person):
    r = imp(person, row(YESTERDAY, 80), row(YESTERDAY, 80))
    assert r["row_outcomes"]["written"] == 1 and r["row_outcomes"]["already_there"] == 1
    assert weights(person) == [80]


def test_cardio_in_the_same_call_is_estimated_from_the_new_store(person):
    r = imp(person, row(DAY, 80), {"kind": "cardio_entry", "date": DAY, "exercise": "Outdoor Run", "minutes": 30})
    assert r["row_outcomes"]["written"] == 2 and imports.CARDIO_ESTIMATE_NOTE in r["note"]


# ---------------------------------------------------------------- what is judged

@pytest.mark.parametrize("value, held", [(82.4, False), (82.41, True)])
def test_three_percent_itself_is_accepted_and_above_it_is_held(person, value, held):
    r = imp(person, row(YESTERDAY, 80), row(DAY, value))
    assert ("error" in r) is held
    assert weights(person) == ([] if held else [80, value])


def test_no_history_is_accepted_and_later_readings_do_not_judge_an_earlier_one(person):
    assert imp(person, row(DAY, 100))["row_outcomes"]["written"] == 1
    assert imp(person, row("2026-12-10", 80))["row_outcomes"]["written"] == 1


def test_rows_are_judged_in_the_order_they_happened_not_the_order_sent(person):
    preview = imp(person, row("2026-12-16", 83.5), row("2026-12-14", 80), row("2026-12-15", 82), dry=True)
    assert preview["weight_review"] == {
        "unusual": [{"row": 1, "date": "2026-12-16", "kg": 83.5, "average_kg": 81.0}], "older": None}


def test_a_preview_names_each_outlier_and_the_old_rows_and_saves_nothing(person):
    preview = imp(person, row(OLD, 78), row(YESTERDAY, 80), row(DAY, 90), dry=True)
    assert preview["counts"]["bodyweight"]["written"] == 3
    assert preview["weight_review"] == {"unusual": [{"row": 3, "date": DAY, "kg": 90.0, "average_kg": 80.0}],
                                        "older": {"rows": 1, "from": OLD, "to": OLD}}
    assert "90 kg" in preview["note"] and "80 kg" in preview["note"] and "2 years" in preview["note"]
    assert readings(person) == [] and waiting(person) == 0


# ---------------------------------------------------------------- held and approved

def test_one_outlier_holds_the_whole_call_and_approval_writes_exactly_that_call_once(person, make_user):
    other = make_user(time_zone="UTC").id
    weigh(person, 80, YESTERDAY)
    held = imp(person, row(DAY, 90), waist(YESTERDAY, 84))
    assert held["error"] == "ask_first" and "90 kg" in held["message"]
    assert held["change"]["operation"] == "import" and held["change"]["row_outcomes"]["written"] == 2
    assert held["change"]["weight_review"]["unusual"][0]["row"] == 1
    assert weights(person) == [80] and count(Measurement, person) == 0
    assert approve(other, held)["error"] == approve(person, held, "web")["error"] == "proposal_expired"
    done = approve(person, held)
    assert done["dry_run"] is False and done["row_outcomes"]["written"] == 2
    ImportEntriesResult.model_validate(done)
    assert weights(person) == [80, 90] and count(Measurement, person) == 1
    assert approve(person, held)["error"] == "proposal_expired"
    assert weights(person) == [80, 90]


def _cancel(uid, held, clock):
    assert weight.resolve(uid, held["proposal"], "cancel", "claude")["cancelled"]


def _expire(uid, held, clock):
    clock[0] += timedelta(seconds=301)


def _weigh_again(uid, held, clock):
    weigh(uid, 80.5, YESTERDAY)


def _correct(uid, held, clock):
    entry = readings(uid)[0].id
    assert services.edit_entry(uid, "bodyweight", entry, {"kg": 80.5, "revision": 1}, "web")["changed"] == ["kg"]


def _take_the_day(uid, held, clock):
    assert "id" in services.log_measurement(uid, {"kind": "waist", "value": 86, "date": YESTERDAY}, "web")


def _withdraw(uid, held, clock):
    consent.take_back(uid, "assistant")
    assert imp(uid, row(DAY, 80))["error"] == "consent_required"
    consent.agree(uid, consent.BOXES)


@pytest.mark.parametrize("change", [_cancel, _expire, _weigh_again, _correct, _take_the_day, _withdraw])
def test_an_approval_after_anything_changed_saves_nothing(switched, person, change):
    weigh(person, 80, YESTERDAY)
    held = imp(person, row(DAY, 90), waist(YESTERDAY, 84))
    change(person, held, switched[1])
    before = weights(person)
    assert approve(person, held)["error"] == "proposal_expired"
    assert weights(person) == before and 90 not in before


def test_two_approvals_at_once_write_one_batch(person):
    weigh(person, 80, YESTERDAY)
    held = imp(person, row(DAY, 90))
    with ThreadPoolExecutor(max_workers=2) as pool:
        answers = list(pool.map(lambda _: approve(person, held), range(2)))
    assert sorted("error" in a for a in answers) == [False, True]
    assert weights(person) == [80, 90]


def test_values_the_database_cannot_hold_as_sent_do_not_break_a_hold(person):
    weigh(person, 80, YESTERDAY)
    broken = {"kind": "lift_session", "date": DAY, "sets": [{"exercise": "Bench \ud800", "weight": 60, "reps": 5}]}
    held = imp(person, row(DAY, "90." + "0" * 60), row("2026-12-15", float("nan")), broken)
    done = approve(person, held)
    assert done["row_outcomes"] == {"written": 1, "already_there": 0, "day_taken": 0, "failed": 2}
    assert float(readings(person)[-1].original_value) == 90 and len(readings(person)[-1].original_value) <= 48


# ---------------------------------------------------------------- a retry and a repeat

def test_a_keyed_retry_gets_the_first_answer_and_writes_nothing_more(person):
    def send(key, *rows):
        sent = asked(*rows)
        return weight.atomic(person, "import_entries", key, sent,
                             lambda: services.import_entries(person, sent, "claude"))

    def confirm(held):
        return weight.atomic(person, "log", "approve-01", {"proposal": held["proposal"]}, lambda: approve(person, held))

    first = send("import-01", row(YESTERDAY, 80))
    assert first["row_outcomes"]["written"] == 1 and send("import-01", row(YESTERDAY, 80)) == first
    assert send("import-01", row(YESTERDAY, 81))["error"] == "key_reused"
    held = send("import-02", row(DAY, 90))
    assert held["error"] == "ask_first" and send("import-02", row(DAY, 90)) == held and waiting(person) == 1
    done = confirm(held)
    assert done["row_outcomes"]["written"] == 1 and confirm(held) == done
    assert send("import-02", row(DAY, 90))["error"] == "proposal_expired"
    assert weights(person) == [80, 90]


def test_an_approved_import_sent_again_is_already_there_however_the_person_changed_it(person):
    rows = [row(OLD, 78), row(YESTERDAY, 80), row(DAY, 90)]
    approve(person, imp(person, *rows))
    _, middle, last = readings(person)
    assert services.edit_entry(person, "bodyweight", middle.id, {"kg": 80.5, "revision": 1}, "web")["changed"]
    assert services.delete_entry(person, "bodyweight", last.id, "web", revision=1)["deleted"]
    again = imp(person, *rows)
    assert again["row_outcomes"]["already_there"] == 3 and "weight_review" not in again
    assert len(readings(person)) == 3 and readings(person)[-1].deleted_at is not None


# ---------------------------------------------------------------- how far back

def test_only_a_reviewed_weigh_in_may_be_older_than_two_years(person):
    edge = (date.fromisoformat(DAY) - timedelta(days=731)).isoformat()
    assert imp(person, row(edge, 80))["row_outcomes"]["written"] == 1
    held = imp(person, row(OLD, 78), waist(OLD, 84))
    assert held["error"] == "ask_first" and weights(person) == [80]
    assert held["change"]["weight_review"] == {"unusual": [], "older": {"rows": 1, "from": OLD, "to": OLD}}
    done = approve(person, held)
    assert done["failed"][0]["error"] == "date_too_old" and done["failed"][0]["kind"] == "measurement"
    assert readings(person)[-1].date.isoformat() == OLD and count(Measurement, person) == 0
    assert weigh(person, 78, "2016-12-18")["error"] == "date_too_old"


@pytest.mark.parametrize("on, code", [("2026-12-18", "date_in_future"), ("1899-12-31", "date_too_old"),
                                      ("0001-01-01", "date_too_old"), ("0001-01-01T00:00:00Z", "date_too_old")])
def test_a_future_date_or_one_no_living_person_has_is_refused(person, on, code):
    r = imp(person, row(on, 80))
    assert r["failed"][0]["error"] == code and readings(person) == []


# ---------------------------------------------------------------- the day's quota

def imported_food(uid, n):
    """n food entries imported an hour ago and deleted since: they still count."""
    at = NOW - timedelta(hours=1)
    with db.session_scope() as s:
        s.execute(insert(FoodEntry), [
            {"user_id": uid, "date": date(2026, 11, 1), "meal": "snack", "description": "x", "kcal": 1,
             "source": "you_said", "estimated": False, "logged_by": IMPORTED, "dedupe_key": "k", "created_at": at,
             "updated_at": at, "deleted_at": at} for _ in range(n)])


def test_a_call_over_the_quota_is_refused_before_it_is_held_and_a_repeat_costs_nothing(person):
    imported_food(person, 9_999)
    assert imp(person, row(YESTERDAY, 80), row(DAY, 90))["error"] == "too_many_imported"
    assert waiting(person) == 0 and readings(person) == []
    assert imp(person, row(YESTERDAY, 80))["row_outcomes"]["written"] == 1
    assert imp(person, row(YESTERDAY, 80))["row_outcomes"]["already_there"] == 1
    assert imp(person, row("2026-12-15", 80))["error"] == "too_many_imported"


def test_the_quota_is_counted_again_at_approval(person):
    weigh(person, 80, YESTERDAY)
    imported_food(person, 9_999)
    held = imp(person, row(DAY, 90))
    assert held["error"] == "ask_first"
    imported_food(person, 1)
    assert approve(person, held)["error"] == "too_many_imported" and weights(person) == [80]


def test_weigh_ins_imported_just_before_the_switch_still_count(person):
    with db.get_engine().begin() as c:
        c.exec_driver_sql("DROP TRIGGER retired_weight_INSERT")  # the row stands for one written before the switch
        c.execute(insert(Bodyweight).values(user_id=person, date=date(2026, 12, 1), kg=80, logged_by=IMPORTED,
                                            dedupe_key="k", created_at=NOW, updated_at=NOW))
    assert imp(person, row(YESTERDAY, 80), dry=True)["imported_last_24h"] == 1


def test_an_erase_does_not_give_the_quota_back(person):
    held = common.ADMISSION.set(common.Admission(10, 1.0))
    try:
        assert imp(person, row(YESTERDAY, 80))["row_outcomes"]["written"] == 1
        assert account.purge(person)["purged"] and readings(person) == []
        assert imp(person, row(YESTERDAY, 80), dry=True)["imported_last_24h"] == 1
    finally:
        common.ADMISSION.reset(held)


# ---------------------------------------------------------------- a file, reviewed once

def test_a_file_is_reviewed_once_and_its_approval_is_safe_to_repeat(person, make_user):
    other = make_user(time_zone="UTC").id
    draft = upload.preview(person, CSV, weight_unit="kg")
    review = draft["report"]["weight_review"]
    assert [u["date"] for u in review["unusual"]] == [DAY] and review["older"]["rows"] == 1
    assert "proposal" not in draft and "proposal" not in draft["report"]
    assert readings(person) == [] and waiting(person) == 1
    assert upload.confirm(other, draft["token"])["error"] == "invalid_preview"
    done = upload.confirm(person, draft["token"])
    assert done["counts"]["bodyweight"]["written"] == 3 and upload.confirm(person, draft["token"]) == done
    assert weights(person) == [78, 80, 90] and waiting(person) == 0
    again = upload.preview(person, CSV, weight_unit="kg")
    assert upload.confirm(person, again["token"])["counts"]["bodyweight"]["already_there"] == 3
    assert len(readings(person)) == 3


@pytest.mark.parametrize("late", [False, True])
def test_a_file_approved_after_a_change_or_after_its_time_must_be_previewed_again(switched, person, late):
    draft = upload.preview(person, CSV, weight_unit="kg")
    if late:
        switched[1][0] += timedelta(seconds=upload.TTL_SECONDS)
    else:
        weigh(person, 80.5, "2026-12-15")
    before = weights(person)
    assert upload.confirm(person, draft["token"])["error"] == "invalid_preview"
    assert weights(person) == before and not upload.cancel(person, draft["token"])


def test_a_file_stays_approvable_past_the_five_minutes_of_a_chat_proposal(switched, person):
    draft = upload.preview(person, CSV, weight_unit="kg")
    switched[1][0] += timedelta(seconds=upload.TTL_SECONDS - 1)
    assert upload.confirm(person, draft["token"])["counts"]["bodyweight"]["written"] == 3


def test_a_cancelled_replaced_or_pushed_out_preview_leaves_no_rows_waiting(person, make_user, monkeypatch):
    draft = upload.preview(person, CSV, weight_unit="kg")
    assert upload.cancel(person, draft["token"]) and waiting(person) == 0
    first = upload.preview(person, CSV, weight_unit="kg")
    upload.preview(person, CSV, weight_unit="kg")
    assert waiting(person) == 1 and upload.confirm(person, first["token"])["error"] == "invalid_preview"
    monkeypatch.setattr(upload, "MAX_PREVIEWS", 1)
    other = make_user(time_zone="UTC").id
    upload.preview(other, CSV, weight_unit="kg")
    assert waiting(person) == 0 and waiting(other) == 1 and readings(person) == []


def test_a_file_refused_by_the_write_limit_can_be_approved_later(person, monkeypatch):
    draft = upload.preview(person, CSV, weight_unit="kg")
    with monkeypatch.context() as busy:
        busy.setattr(common, "check_write_limit", lambda s, uid: common.too_many_writes(121, 1))
        assert upload.confirm(person, draft["token"])["error"] == "too_many_writes"
    assert upload.confirm(person, draft["token"])["counts"]["bodyweight"]["written"] == 3


def test_a_file_is_not_saved_once_health_consent_is_taken_back(person):
    draft = upload.preview(person, CSV, weight_unit="kg")
    consent.take_back(person, "health")
    assert upload.confirm(person, draft["token"])["error"] == "consent_required"
    assert readings(person) == [] and waiting(person) == 0


def test_a_file_without_weigh_ins_keeps_the_old_path(person):
    food = f"date,kind,description,kcal,meal\n{YESTERDAY},food_entry,Oats,350,breakfast\n".encode()
    draft = upload.preview(person, food)
    assert waiting(person) == 0
    assert upload.confirm(person, draft["token"])["counts"]["food_entry"]["written"] == 1


# ---------------------------------------------------------------- before the switch

@pytest.mark.old_side
def test_before_the_switch_an_import_keeps_its_own_rules(make_user, monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: NOW)
    uid = make_user(time_zone="Asia/Kolkata").id
    r = imp(uid, row(YESTERDAY, "80.126"), row(DAY, 95), row(DAY, 96), row(OLD, 80))
    assert r["row_outcomes"] == {"written": 2, "already_there": 0, "day_taken": 1, "failed": 1}
    assert r["failed"][0]["error"] == "date_too_old" and "weight_review" not in r
    assert "weight_review" not in imp(uid, row("2026-12-15", 60), dry=True)
    with db.new_session() as s:
        assert [b.kg for b in s.scalars(select(Bodyweight).order_by(Bodyweight.id))] == [80.13, 95]
    assert count(store.Weight, uid) == 0 and waiting(uid) == 0
