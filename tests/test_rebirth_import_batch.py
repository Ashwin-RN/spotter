"""Stage 9, package P1: the bound import on the folded surface (every store switched), its record of batches and
items, batch undo, erasure and the sweep, and migration 0029. With the rebuild off, or with some stores switched, an
import answers and stores as it did before. Synthetic data only; no network; in-process clients only; the clock is
frozen at the neighbours' NOW."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import jsonschema
import pytest
from alembic import command
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError

from app import calllog, db, fitness_store, import_store, measure_store, rules, services
from app import weight_store as store
from app.services import account, import_undo, imports, log as log_service, weight as weight_service
from tests.conftest import alembic_config, rpc
from tests.test_rebirth_activity_readers import rows_of
from tests.test_rebirth_activity_surfaces import call, listed
from tests.test_rebirth_agent_surface import MIXED, mixed  # noqa: F401 - a fixture
from tests.test_rebirth_memory import DAY, NOW, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_rebirth_plans import _migrated
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

OLD = "2016-12-01"  # ten years before the frozen today


def weigh(on, kg, source=None):
    return {"kind": "bodyweight", "date": on, "weight": kg, **({"source": source} if source else {})}


def waist(on, cm):
    return {"kind": "measurement", "date": on, "measurement_kind": "waist", "value": cm}


def food(on, kcal=500):
    return {"kind": "food_entry", "date": on, "entries": [{"description": "Rice", "kcal": kcal, "meal": "lunch"}]}


def run(on, minutes=30):
    return {"kind": "cardio_entry", "date": on, "exercise": "Outdoor Run", "minutes": minutes, "distance": 5}


def lifts(on):
    return {"kind": "lift_session", "date": on, "sets": [{"exercise": "Back Squat", "weight": 100, "reps": 5}]}


def asked(*rows, dry=True, **extra):
    return {"rows": list(rows), "dry_run": dry, "weight_unit": "kg", "length_unit": "cm", "distance_unit": "km",
            **extra}


def preview(uid, *rows, **extra):
    return services.import_entries(uid, asked(*rows, **extra), "claude")


def write(uid, token, *rows, **extra):
    return services.import_entries(uid, asked(*rows, dry=False, token=token, **extra), "claude")


def imported(uid, *rows, **extra):
    """A preview, then the write with its token: the write's answer."""
    shown = ok(preview(uid, *rows, **extra))
    return ok(write(uid, shown["token"], *rows, **extra))


def mcp(client, auth, arguments):
    """import_entries through the app's endpoint with these arguments, one of them token: its structured answer, an
    answer that is not a refusal checked against the published result schema, as call does."""
    r = rpc(client, "tools/call", {"name": "import_entries", "arguments": arguments}, token=auth)
    assert r.status_code == 200, r.text[-400:]
    structured = r.json()["result"]["structuredContent"]
    if "error" not in structured:
        jsonschema.validate(structured, listed(client, auth)["import_entries"]["outputSchema"])
    return structured


def count(model, uid):
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(model).where(model.user_id == uid))


def live(model, uid):
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(model).where(model.user_id == uid,
                                                                       model.deleted_at.is_(None)))


def batches(uid):
    with db.new_session() as s:
        return [(b.id, b.status) for b in s.scalars(select(import_store.Batch).where(import_store.Batch.user_id == uid)
                                                   .order_by(import_store.Batch.id))]


def items(uid):
    with db.new_session() as s:
        return [(i.kind, i.entry_id, i.outcome, i.revision, i.occurrence, i.source_id)
                for i in s.scalars(select(import_store.Item).where(import_store.Item.user_id == uid)
                                   .order_by(import_store.Item.id))]


def proposals(uid):
    """The person's held proposals (weight_proposal): an import's token is one."""
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(store.pending).where(store.pending.c.user_id == uid))


def staged_row(uid, batch_id, position=1):
    """A file's staged row for a batch, as the later file flow will hold it."""
    with db.session_scope() as s:
        s.add(import_store.Stage(user_id=uid, batch_id=batch_id, position=position, payload="{}",
                                 expires_at=NOW + timedelta(hours=1)))


def undo(uid, batch):
    """A batch's undo previewed, then confirmed with that preview's code: the confirm's answer."""
    return import_undo.confirm(uid, batch, ok(import_undo.preview(uid, batch))["code"])


# ---------------------------------------------------------------- the binding

def test_a_preview_writes_nothing_and_gives_a_token_and_a_staged_batch(person):
    shown = ok(preview(person, weigh("2026-12-15", 80), weigh("2026-12-16", 80.4)))
    assert shown["token"] and shown["expires_at"] == (NOW + timedelta(minutes=5)).isoformat()
    assert shown["batch"]["status"] == "staged"
    assert shown["batch"]["counts"] == {"ready": 2, "duplicate": 0, "changed": 0, "ambiguous": 0, "excluded": 0,
                                        "invalid": 0}
    assert shown["row_outcomes"]["changed"] == 0 and shown["changed"] == []
    assert count(store.Weight, person) == 0 and items(person) == []


def test_the_token_writes_exactly_the_rows_it_showed_with_one_batch_and_one_item_a_row(person):
    rows = (weigh("2026-12-15", 80), waist("2026-12-15", 82), food("2026-12-14"), run("2026-12-13"),
            lifts("2026-12-12"))
    shown = ok(preview(person, *rows))
    out = ok(write(person, shown["token"], *rows))
    assert out["dry_run"] is False and out["batch"]["status"] == "published"
    assert out["row_outcomes"]["written"] == 5 and out["batch"]["counts"]["ready"] == 5
    assert out["batch"]["id"] == shown["batch"]["id"] and batches(person) == [(shown["batch"]["id"], "published")]
    ledger = items(person)
    assert sorted(k for k, *_ in ledger) == sorted(import_store.destinations())
    assert all(outcome == "written" and revision == 1 and occurrence == 1 for _, _, outcome, revision, occurrence, _
               in ledger)
    assert (count(store.Weight, person), count(measure_store.Event, person), count(fitness_store.FoodLog, person),
            count(fitness_store.ActivityCardio, person), count(fitness_store.ActivitySession, person)) == (1, 1, 1, 1, 1)


def test_a_write_with_no_token_writes_nothing_and_answers_a_fresh_preview_with_its_token(person):
    out = services.import_entries(person, asked(weigh("2026-12-15", 80), dry=False), "claude")
    assert out["error"] == "missing_field" and out["field"] == "token"
    assert out["token"] and out["batch"]["status"] == "staged" and out["counts"]["bodyweight"]["written"] == 1
    assert count(store.Weight, person) == 0
    ok(write(person, out["token"], weigh("2026-12-15", 80)))  # that preview's token writes it
    assert count(store.Weight, person) == 1


def test_a_change_between_the_preview_and_the_write_answers_expired_and_writes_nothing(person):
    shown = ok(preview(person, weigh("2026-12-15", 80), weigh("2026-12-16", 81)))
    ok(services.log_bodyweight(person, {"kg": 81, "date": "2026-12-16"}, "claude"))  # the day is held now
    out = write(person, shown["token"], weigh("2026-12-15", 80), weigh("2026-12-16", 81))
    assert out["error"] == "proposal_expired", out
    assert count(store.Weight, person) == 1 and items(person) == []
    assert batches(person) == [(shown["batch"]["id"], "expired")]


def test_a_token_past_its_five_minutes_answers_expired(person, switched):
    _, clock = switched
    shown = ok(preview(person, weigh("2026-12-15", 80)))
    clock[0] = NOW + timedelta(minutes=5, seconds=1)
    assert write(person, shown["token"], weigh("2026-12-15", 80))["error"] == "proposal_expired"
    assert count(store.Weight, person) == 0


def test_other_rows_with_a_token_write_nothing_and_leave_the_token_to_its_own_rows(person):
    shown = ok(preview(person, weigh("2026-12-15", 80)))
    out = write(person, shown["token"], weigh("2026-12-15", 90))
    assert out["error"] == "proposal_expired" and count(store.Weight, person) == 0
    ok(write(person, shown["token"], weigh("2026-12-15", 80)))
    assert count(store.Weight, person) == 1


def test_a_token_sent_again_answers_its_batch_and_writes_nothing_again(person):
    shown = ok(preview(person, weigh("2026-12-15", 80)))
    first = ok(write(person, shown["token"], weigh("2026-12-15", 80)))
    again = write(person, shown["token"], weigh("2026-12-15", 80))
    assert again["error"] == "already_done" and again["batch"] == first["batch"]
    assert count(store.Weight, person) == 1 and len(items(person)) == 1
    assert write(person, "made-up", weigh("2026-12-15", 80))["error"] == "proposal_expired"


@pytest.mark.parametrize("row", [weigh("2026-12-15", 80), waist("2026-12-15", 82), food("2026-12-14"),
                                 run("2026-12-13"), lifts("2026-12-12")],
                         ids=["bodyweight", "measurement", "food_entry", "cardio_entry", "lift_session"])
def test_a_stale_preview_of_any_kind_answers_expired_and_writes_nothing(person, row):
    stale = ok(preview(person, row))
    imported(person, row)  # a later preview's token writes the row first: the stale one would now find it there
    out = write(person, stale["token"], row)
    assert out["error"] == "proposal_expired", out
    assert len(items(person)) == 1 and batches(person)[0] == (stale["batch"]["id"], "expired")


def test_another_account_cannot_use_a_token(person, make_user):
    shown = ok(preview(person, weigh("2026-12-15", 80)))
    other = make_user(time_zone="UTC").id
    assert write(other, shown["token"], weigh("2026-12-15", 80))["error"] == "proposal_expired"
    assert count(store.Weight, other) == 0 and batches(other) == [] and count(store.Weight, person) == 0
    assert batches(person) == [(shown["batch"]["id"], "staged")]
    ok(write(person, shown["token"], weigh("2026-12-15", 80)))  # still the owner's own
    assert count(store.Weight, person) == 1


def test_a_weigh_in_logged_after_a_cardio_preview_expires_its_token(person):
    shown = ok(preview(person, run("2026-12-15")))  # no weigh-in yet: no calorie estimate promised
    ok(services.log_bodyweight(person, {"kg": 75, "date": "2026-12-16"}, "claude"))
    out = write(person, shown["token"], run("2026-12-15"))
    assert out["error"] == "proposal_expired", out
    assert count(fitness_store.ActivityCardio, person) == 0 and items(person) == []


def test_a_preview_made_before_midnight_expires_when_the_day_turns_and_a_review_would_be_asked(person, switched):
    _, clock = switched
    edge = (DAY - timedelta(days=rules.OLDEST_DAYS)).isoformat()  # two years back on the preview's day: no review
    clock[0] = datetime(2026, 12, 17, 23, 58, tzinfo=timezone.utc)
    shown = ok(preview(person, weigh(edge, 80)))
    assert "weight_review" not in shown
    clock[0] = datetime(2026, 12, 18, 0, 1, tzinfo=timezone.utc)  # within the token's five minutes, a day later
    assert write(person, shown["token"], weigh(edge, 80))["error"] == "proposal_expired"
    assert count(store.Weight, person) == 0
    assert ok(preview(person, weigh(edge, 80)))["weight_review"]["older"]["rows"] == 1  # what a new preview asks


def test_a_batch_the_sweep_took_meanwhile_answers_expired_never_an_error(person, monkeypatch):
    shown = ok(preview(person, weigh("2026-12-15", 80)))

    def swept(s, user, token, by):  # the sweep's delete, landing between the read of the batch and its update
        s.execute(import_store.batches.delete().where(import_store.batches.c.user_id == user.id))
        return None

    monkeypatch.setattr(weight_service, "take", swept)
    out = write(person, shown["token"], weigh("2026-12-15", 80))
    assert out["error"] == "proposal_expired", out
    assert batches(person) == [] and count(store.Weight, person) == 0


def test_an_import_token_sent_to_logs_confirm_or_cancel_changes_nothing(person):
    rows = (weigh("2026-12-15", 80), run("2026-12-15"))
    shown = ok(preview(person, *rows))
    for action in ("confirm", "cancel"):
        assert weight_service.resolve(person, shown["token"], action, "claude")["error"] == "proposal_expired"
    assert batches(person) == [(shown["batch"]["id"], "staged")] and proposals(person) == 1
    assert count(store.Weight, person) == 0 and items(person) == []
    ok(write(person, shown["token"], *rows))  # import_entries still takes it
    assert count(store.Weight, person) == 1 and len(items(person)) == 2


def test_an_import_token_through_the_log_function_answers_expired(site):
    client, token, uid, _ = site
    shown = call(client, token, "import_entries", rows=[weigh("2026-12-15", 80)], weight_unit="kg")
    for action in ("confirm", "cancel"):
        out = call(client, token, "log", kind="bodyweight", details={"action": action, "proposal": shown["token"]},
                   key=f"import-by-log-{action}")
        assert out["error"] == "proposal_expired", out
    assert batches(uid) == [(shown["batch"]["id"], "staged")] and count(store.Weight, uid) == 0


def test_cancel_spends_the_token_and_marks_the_batch_cancelled_and_the_sweep_takes_it(person, switched,
                                                                                         monkeypatch):
    _, clock = switched
    shown = ok(preview(person, weigh("2026-12-15", 80)))
    out = ok(imports.cancel(person, shown["token"], "claude"))
    assert out["cancelled"] is True and out["batch"]["status"] == "cancelled"
    assert batches(person) == [(shown["batch"]["id"], "cancelled")] and proposals(person) == 0
    assert write(person, shown["token"], weigh("2026-12-15", 80))["error"] == "proposal_expired"
    assert imports.cancel(person, shown["token"], "claude")["error"] == "proposal_expired"
    assert count(store.Weight, person) == 0
    clock[0] = NOW + timedelta(hours=1)
    monkeypatch.setattr(calllog, "_swept_keys", None)
    calllog.sweep()
    assert batches(person) == []


def test_weigh_ins_to_review_are_covered_by_the_yes_to_the_preview(person):
    rows = (weigh("2026-12-10", 80), weigh("2026-12-11", 80.2), weigh("2026-12-12", 95))
    shown = ok(preview(person, *rows))
    assert shown["weight_review"]  # 95 is far from its days
    ok(write(person, shown["token"], *rows))
    assert count(store.Weight, person) == 3


# ---------------------------------------------------------------- source, changed and occurrence

def test_a_source_id_imported_again_is_already_there_or_with_other_content_changed_and_withheld(person):
    imported(person, weigh("2026-12-15", 80, {"id": "a1"}), source="hevy")
    assert items(person)[0][5] == "a1"
    same = ok(preview(person, weigh("2026-12-15", 80, {"id": "a1"}), source="hevy"))
    assert same["row_outcomes"]["already_there"] == 1 and same["batch"]["counts"]["duplicate"] == 1
    rows = (weigh("2026-12-15", 85, {"id": "a1", "namespace": "hevy"}), weigh("2026-12-16", 81, {"id": "a2"}))
    changed = ok(preview(person, *rows, source="hevy"))
    assert changed["row_outcomes"]["changed"] == 1 and changed["batch"]["counts"]["changed"] == 1
    assert changed["changed"] == [{"row": 1, "kind": "bodyweight", "date": "2026-12-15",
                                   "source": {"namespace": "hevy", "id": "a1"}, "entry_id": items(person)[0][1]}]
    ok(write(person, changed["token"], *rows, source="hevy"))
    with db.new_session() as s:
        assert sorted(float(w.kg) for w in s.scalars(select(store.Weight).where(store.Weight.user_id == person))) == [
            80.0, 81.0]  # the changed row was never written over the first


def test_a_source_is_checked_and_an_id_twice_in_one_call_fails_its_row(person):
    bad = preview(person, weigh("2026-12-15", 80, {"id": "a1"}))  # no namespace anywhere
    assert bad["failed"][0]["error"] == "invalid_field"
    twice = ok(preview(person, weigh("2026-12-15", 80, {"id": "a1"}), weigh("2026-12-16", 81, {"id": "a1"}),
                       source="hevy"))
    assert [f["row"] for f in twice["failed"]] == [2] and twice["batch"]["counts"]["invalid"] == 1
    assert preview(person, weigh("2026-12-15", 80), source="Not a name!")["error"] == "invalid_field"


@pytest.mark.parametrize("before, after", [
    (weigh("2026-12-15T07:00:00+00:00", 80), weigh("2026-12-15T08:00:00+00:00", 80)),
    (weigh("2026-12-15", 80), weigh("2026-12-15", 80.003)),
    ({**run("2026-12-15"), "notes": "easy"}, {**run("2026-12-15"), "notes": "hard"}),
], ids=["a time", "an unrounded weight", "cardio notes"])
def test_a_sourced_row_changed_where_the_duplicate_key_looks_away_is_changed(person, before, after):
    imported(person, {**before, "source": {"id": "x1"}}, source="hevy")
    again = ok(preview(person, {**after, "source": {"id": "x1"}}, source="hevy"))
    assert again["row_outcomes"]["changed"] == 1 and again["row_outcomes"]["already_there"] == 0, again
    assert ok(preview(person, {**before, "source": {"id": "x1"}}, source="hevy"))["row_outcomes"]["already_there"] == 1


def test_a_row_decided_by_its_source_holds_only_its_own_entry_so_a_deleted_one_never_returns(person):
    imported(person, weigh("2026-12-15", 80, {"id": "a"}), weigh("2026-12-15", 80, {"id": "b"}), source="hevy")
    first, _ = [entry for _, entry, *_ in items(person)]
    ok(services.edit_entry(person, "bodyweight", first, {"date": "2026-12-10", "revision": 1}, "claude"))
    ok(services.delete_entry(person, "bodyweight", first, "web"))
    rows = (weigh("2026-12-15", 80, {"id": "b"}), weigh("2026-12-10", 80))  # b again, and a reading like deleted a
    again = ok(preview(person, *rows, source="hevy"))
    assert again["row_outcomes"]["already_there"] == 2 and again["row_outcomes"]["written"] == 0, again
    ok(write(person, again["token"], *rows, source="hevy"))
    assert live(store.Weight, person) == 1 and count(store.Weight, person) == 2


def test_two_same_readings_on_a_day_are_two_rows_by_occurrence_and_both_already_there_again(person):
    rows = (weigh("2026-12-15", 80), weigh("2026-12-15", 80))
    imported(person, *rows)
    assert count(store.Weight, person) == 2 and [i[4] for i in items(person)] == [1, 2]
    again = ok(preview(person, *rows))
    assert again["row_outcomes"]["already_there"] == 2 and again["row_outcomes"]["written"] == 0


# ---------------------------------------------------------------- lifetime dates

def test_a_bound_import_of_every_kind_goes_back_ten_years_and_reads_back(person):
    rows = (weigh(OLD, 80), waist(OLD, 82), food(OLD), run(OLD), lifts(OLD))
    shown = ok(preview(person, *rows))
    assert shown["failed"] == [] and shown["row_outcomes"]["written"] == 5
    ok(write(person, shown["token"], *rows))
    day = ok(services.get_log(person, OLD))
    assert day["days"][0]["date"] == OLD and day["days"][0]["sessions"], day
    sessions = rows_of(services.get_data(person, {"area": "lift_sessions", "from_date": OLD, "to_date": OLD}))
    assert [r["date"] for r in sessions] == [OLD]


def test_the_oldest_day_is_the_oldest_live_entry_of_any_store(person):
    from app.models import User
    imported(person, run(OLD))
    with db.new_session() as s:
        assert log_service.oldest_day(s.get(User, person), s) == date(2016, 12, 1)


def test_an_old_day_with_no_weigh_in_reads_back_through_the_oldest_entry_of_another_kind(person):
    imported(person, run(OLD), food(OLD))  # no weigh-in at all: the weight store's floor cannot reach it
    day = ok(services.get_log(person, OLD))
    assert day["days"][0]["date"] == OLD and day["days"][0]["cardio"] and day["days"][0]["food"], day
    assert services.get_log(person, "2016-11-30")["error"] == "date_too_old"  # the oldest entry is the floor


def test_a_date_after_today_stays_refused_on_a_bound_import(person):
    shown = ok(preview(person, weigh("2026-12-18", 80)))
    assert shown["failed"][0]["error"] == "date_in_future"


def test_an_ordinary_write_and_an_unbound_import_keep_the_two_year_limit(person):
    assert services.log_bodyweight(person, {"kg": 80, "date": OLD}, "claude")["error"] == "date_too_old"
    web = services.import_entries(person, asked(run(OLD), dry=False), "web")
    assert web["failed"][0]["error"] == "date_too_old" and count(fitness_store.ActivityCardio, person) == 0


# ---------------------------------------------------------------- the quota

def test_the_quota_is_charged_when_the_batch_publishes_not_when_it_is_previewed(person, monkeypatch):
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 3)
    for _ in range(3):
        ok(preview(person, weigh("2026-12-10", 80), weigh("2026-12-11", 80), weigh("2026-12-12", 80)))
    out = imported(person, weigh("2026-12-10", 80), weigh("2026-12-11", 80), weigh("2026-12-12", 80))
    assert out["imported_last_24h"] == 0 and out["within_import_limit"] is True  # three previews charged nothing
    assert count(store.Weight, person) == 3  # exactly at the edge
    shown = ok(preview(person, weigh("2026-12-13", 80)))
    assert shown["imported_last_24h"] == 3 and shown["within_import_limit"] is False
    assert write(person, shown["token"], weigh("2026-12-13", 80))["accepted"] is True
    assert count(store.Weight, person) == 3


def test_the_quota_still_counts_imported_rows_deleted_or_undone_since(person, monkeypatch):
    monkeypatch.setattr(imports, "FOLDED_IMPORT_LIMIT", 2)
    out = imported(person, weigh("2026-12-10", 80), weigh("2026-12-11", 80))
    first, _ = [entry for _, entry, *_ in items(person)]
    ok(services.delete_entry(person, "bodyweight", first, "web"))
    for _ in range(2):  # after the delete, then after the undo of the rest
        shown = ok(preview(person, weigh("2026-12-12", 80)))
        assert shown["imported_last_24h"] == 2 and shown["within_import_limit"] is False
        assert write(person, shown["token"], weigh("2026-12-12", 80))["accepted"] is True
        if live(store.Weight, person):
            assert len(ok(undo(person, out["batch"]["id"]))["reverted"]) == 1
    assert live(store.Weight, person) == 0 and count(store.Weight, person) == 2


# ---------------------------------------------------------------- undo

def test_undo_reverts_the_unchanged_members_keeps_a_later_edit_and_reports_each(person):
    out = imported(person, weigh("2026-12-14", 80), weigh("2026-12-15", 80.2), run("2026-12-15"))
    batch = out["batch"]["id"]
    (_, edited, *_), *_ = items(person)
    ok(services.edit_entry(person, "bodyweight", edited, {"kg": 79.5, "revision": 1}, "claude"))
    shown = ok(import_undo.preview(person, batch))
    assert [m["id"] for m in shown["kept"]] == [edited] and len(shown["revert"]) == 2
    assert shown["kept"][0]["why"] == "changed"
    assert shown["expired"] == [] and shown["gone"] == []
    done = ok(import_undo.confirm(person, batch, shown["code"]))
    assert done["batch"]["status"] == "undone" and len(done["reverted"]) == 2
    assert [m["id"] for m in done["reverted"]] == [m["id"] for m in shown["revert"]]
    assert [m["id"] for m in done["kept"]] == [edited] and batches(person) == [(batch, "undone")]
    assert live(store.Weight, person) == 1 and live(fitness_store.ActivityCardio, person) == 0
    assert count(store.Weight, person) == 2  # deleted through the delete's own path: restore_entry brings one back
    assert import_undo.confirm(person, batch, shown["code"])["error"] == "nothing_to_undo"


def test_after_an_undo_the_rows_preview_afresh_and_never_return_silently(person):
    out = imported(person, weigh("2026-12-14", 80))
    ok(undo(person, out["batch"]["id"]))
    again = ok(preview(person, weigh("2026-12-14", 80)))
    assert again["row_outcomes"]["already_there"] == 0 and again["row_outcomes"]["written"] == 1
    assert live(store.Weight, person) == 0


def test_a_batch_past_ninety_days_is_reported_expired_and_left(person, switched):
    _, clock = switched
    shown_import = ok(preview(person, weigh("2026-12-14", 80)))
    out = ok(write(person, shown_import["token"], weigh("2026-12-14", 80)))
    clock[0] = NOW + timedelta(days=91)
    shown = ok(import_undo.preview(person, out["batch"]["id"]))
    assert len(shown["expired"]) == 1 and shown["revert"] == []
    done = ok(import_undo.confirm(person, out["batch"]["id"], shown["code"]))
    assert done["reverted"] == [] and len(done["expired"]) == 1  # nothing reverted: the batch is not undone
    assert done["batch"]["status"] == "published" and batches(person) == [(out["batch"]["id"], "published")]
    assert live(store.Weight, person) == 1
    again = write(person, shown_import["token"], weigh("2026-12-14", 80))  # its token sent again says so too
    assert again["error"] == "already_done" and again["batch"]["status"] == "published"
    assert again["message"] == imports._words().IMPORT_DONE[1]


def test_undo_preview_and_confirm_agree_on_a_total_whose_removal_would_break_its_day(person):
    out = imported(person, {"kind": "measurement", "date": "2026-12-15", "measurement_kind": "water_ml",
                            "value": 500})
    batch = out["batch"]["id"]
    ok(services.log_measurement(person, {"kind": "water_ml", "value": 19000, "date": "2026-12-15",
                                         "mode": "increment", "occurred_at": "2026-12-15T10:00:00+00:00"}, "claude"))
    ok(services.log_measurement(person, {"kind": "water_ml", "value": 2000, "date": "2026-12-15",
                                         "mode": "increment"}, "claude"))
    shown = ok(import_undo.preview(person, batch))
    assert shown["revert"] == [] and [m["why"] for m in shown["kept"]] == ["out_of_range"], shown
    done = ok(import_undo.confirm(person, batch, shown["code"]))
    assert done["reverted"] == [] and [m["why"] for m in done["kept"]] == ["out_of_range"]
    assert done["batch"]["status"] == "published" and live(measure_store.Event, person) == 3


def test_undo_is_the_owners_own(person, make_user):
    out = imported(person, weigh("2026-12-14", 80))
    code = ok(import_undo.preview(person, out["batch"]["id"]))["code"]
    other = make_user(time_zone="UTC").id
    assert import_undo.preview(other, out["batch"]["id"])["error"] == "not_found"
    assert import_undo.confirm(other, out["batch"]["id"], code)["error"] == "not_found"
    assert import_undo.preview(person, "x")["error"] == "not_found"
    assert import_undo.confirm(person, out["batch"]["id"], "made-up")["error"] == "not_found"
    assert live(store.Weight, person) == 1 and batches(person) == [(out["batch"]["id"], "published")]


def test_an_undo_code_never_acts_on_a_later_batch_that_took_the_same_number(person):
    old = imported(person, weigh("2026-12-14", 80))["batch"]["id"]
    code = ok(import_undo.preview(person, old))["code"]
    ok(account.purge(person))
    new = imported(person, weigh("2026-12-15", 81))["batch"]["id"]
    assert new != old  # a batch's number is never given again
    assert import_undo.confirm(person, old, code)["error"] == "not_found"
    assert import_undo.confirm(person, new, code)["error"] == "not_found"  # another batch's code
    assert live(store.Weight, person) == 1 and batches(person) == [(new, "published")]


def updated_batch(uid, kind, entry_id, revision, prior, source="u1"):
    """A published batch with one updated item, as the later file flow's choose-source will write it (no import path
    writes one yet): its id."""
    with db.session_scope() as s:
        batch = import_store.Batch(user_id=uid, source_digest="d", status="published", created_at=NOW,
                                   published_at=NOW, expires_at=NOW, **dict.fromkeys(import_store.COUNTS, 0))
        s.add(batch)
        s.flush()
        s.add(import_store.Item(user_id=uid, batch_id=batch.id, namespace="hevy", source_id=source, part=0,
                                occurrence=1, content="c", outcome="updated", kind=kind, entry_id=entry_id,
                                revision=revision, prior_revision=prior))
        return batch.id


def test_undo_puts_an_updated_entry_back_to_the_version_its_own_edit_kept(person):
    weighed = ok(services.log_bodyweight(person, {"kg": 80, "date": "2026-12-15"}, "claude"))["id"]
    ok(services.edit_entry(person, "bodyweight", weighed, {"kg": 81, "revision": 1}, "claude"))
    ran = ok(services.log_cardio(person, {"exercise": "Outdoor Run", "minutes": 30, "date": "2026-12-15"},
                                 "claude"))["id"]
    ok(services.edit_entry(person, "cardio_entry", ran, {"minutes": 40, "revision": 1}, "claude"))
    for kind, entry in (("bodyweight", weighed), ("cardio_entry", ran)):
        batch = updated_batch(person, kind, entry, 2, 1, source=kind)
        shown = ok(import_undo.preview(person, batch))
        assert [m["id"] for m in shown["revert"]] == [entry] and shown["expired"] == []
        done = ok(import_undo.confirm(person, batch, shown["code"]))
        assert [m["id"] for m in done["reverted"]] == [entry] and done["batch"]["status"] == "undone"
    with db.new_session() as s:
        assert float(s.get(store.Weight, weighed).kg) == 80
        assert s.get(fitness_store.ActivityCardio, ran).minutes == 30


def test_undo_never_reports_an_updated_entry_reverted_when_its_newest_version_is_not_its_own_edit(person):
    weighed = ok(services.log_bodyweight(person, {"kg": 80, "date": "2026-12-15"}, "claude"))["id"]
    ok(services.edit_entry(person, "bodyweight", weighed, {"kg": 81, "revision": 1}, "claude"))
    ok(services.restore_entry(person, "bodyweight", weighed, "web", undo_edit=True, revision=2))  # an undo: rev 3
    ran = ok(services.log_cardio(person, {"exercise": "Outdoor Run", "minutes": 30, "date": "2026-12-15"},
                                 "claude"))["id"]
    ok(services.edit_entry(person, "cardio_entry", ran, {"minutes": 40, "revision": 1}, "claude"))
    ok(services.restore_entry(person, "cardio_entry", ran, "web", undo_edit=True, revision=2))
    gone = ok(services.log_bodyweight(person, {"kg": 79, "date": "2026-12-14"}, "claude"))["id"]
    ok(services.delete_entry(person, "bodyweight", gone, "web"))
    ok(services.restore_entry(person, "bodyweight", gone, "web"))  # a restore: rev 3, its newest version a restore
    for kind, entry in (("bodyweight", weighed), ("cardio_entry", ran), ("bodyweight", gone)):
        batch = updated_batch(person, kind, entry, 3, 2, source=f"{kind}-{entry}")
        shown = ok(import_undo.preview(person, batch))
        assert shown["revert"] == [] and [m["id"] for m in shown["expired"]] == [entry], (kind, shown)
        done = ok(import_undo.confirm(person, batch, shown["code"]))
        assert done["reverted"] == [] and [m["id"] for m in done["expired"]] == [entry]
        assert done["batch"]["status"] == "published"
    with db.new_session() as s:
        assert float(s.get(store.Weight, weighed).kg) == 80 and s.get(store.Weight, weighed).revision == 3
        assert s.get(fitness_store.ActivityCardio, ran).minutes == 30


# ---------------------------------------------------------------- erasure and the sweep

def test_erasure_takes_staged_and_published_batches_and_wins_over_undo(person, make_user):
    other = make_user(time_zone="UTC").id
    theirs = imported(other, weigh("2026-12-14", 80))["batch"]["id"]
    staged_row(other, ok(preview(other, weigh("2026-12-15", 80)))["batch"]["id"])
    published = imported(person, weigh("2026-12-14", 80))["batch"]["id"]
    code = ok(import_undo.preview(person, published))["code"]
    staged = ok(preview(person, weigh("2026-12-15", 80)))
    staged_row(person, staged["batch"]["id"])
    assert proposals(person) == 1
    rows = ok(account.purge(person))["rows"]
    assert rows["import_batch"] == 2 and rows["import_item"] == 1 and rows["import_stage"] == 1
    assert (count(import_store.Batch, person), count(import_store.Item, person),
            count(import_store.Stage, person), proposals(person)) == (0, 0, 0, 0)
    assert import_undo.preview(person, published)["error"] == "not_found"
    assert import_undo.confirm(person, published, code)["error"] == "not_found"
    assert write(person, staged["token"], weigh("2026-12-15", 80))["error"] == "proposal_expired"
    assert [status for _, status in batches(other)] == ["published", "staged"] and len(items(other)) == 1
    assert count(import_store.Stage, other) == 1 and proposals(other) == 1 and live(store.Weight, other) == 1
    assert batches(other)[0][0] == theirs


def test_deleting_the_account_takes_its_batches_and_leaves_another_accounts(person, make_user):
    other = make_user(time_zone="UTC").id
    imported(other, weigh("2026-12-14", 80))
    imported(person, weigh("2026-12-14", 80))
    staged_row(person, ok(preview(person, weigh("2026-12-15", 80)))["batch"]["id"])
    ok(account.delete_account(person))
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(import_store.Batch)) == 1
        assert s.scalar(select(func.count()).select_from(import_store.Item)) == 1
        assert s.scalar(select(func.count()).select_from(import_store.Stage)) == 0
    assert proposals(person) == 0 and batches(other)[0][1] == "published" and len(items(other)) == 1


def test_the_sweep_removes_ended_staged_rows_and_batches_and_keeps_published_ones(person, switched, monkeypatch):
    _, clock = switched
    published = imported(person, weigh("2026-12-14", 80))["batch"]["id"]
    staged = ok(preview(person, weigh("2026-12-15", 80)))["batch"]["id"]
    with db.session_scope() as s:
        s.add(import_store.Stage(user_id=person, batch_id=published, position=1, payload="{}",
                                 expires_at=NOW + timedelta(minutes=1)))
    clock[0] = NOW + timedelta(hours=1)
    monkeypatch.setattr(calllog, "_swept_keys", None)
    calllog.sweep()
    assert batches(person) == [(published, "published")] and staged != published
    assert count(import_store.Stage, person) == 0 and len(items(person)) == 1


# ---------------------------------------------------------------- the MCP function on the folded surface

def test_the_folded_function_takes_a_token_and_a_source_and_answers_in_its_schema(site):
    client, token, uid, _ = site
    schema = listed(client, token)["import_entries"]["inputSchema"]
    assert {"token", "source"} <= set(schema["properties"])
    sent = {"rows": [weigh("2026-12-15", 80, {"id": 7})], "weight_unit": "kg", "source": "hevy"}
    shown = call(client, token, "import_entries", **sent)
    assert shown["token"] and shown["batch"]["status"] == "staged"
    out = mcp(client, token, {**sent, "dry_run": False, "token": shown["token"], "key": "import-one"})
    assert out["batch"]["status"] == "published" and items(uid)[0][5] == "7"
    assert call(client, token, "import_entries", **sent, dry_run=False)["error"] == "missing_field"


# ---------------------------------------------------------------- before the folded surface: as it was

def _as_before(uid, by="claude"):
    """A preview and a write of the same rows, as an assistant sends them on a surface that is not folded."""
    rows = [weigh("2026-12-15", 80), run("2026-12-14")]
    shown = services.import_entries(uid, {"rows": rows, "weight_unit": "kg", "distance_unit": "km"}, by)
    done = services.import_entries(uid, {"rows": rows, "weight_unit": "kg", "distance_unit": "km",
                                         "dry_run": False}, by)
    return shown, done


NEW_KEYS = {"token", "expires_at", "batch", "changed", "more_changed"}


@pytest.mark.old_side
def test_with_the_rebuild_off_an_import_answers_and_stores_as_before(make_user):
    uid = make_user(time_zone="UTC").id
    shown, done = _as_before(uid)
    assert not NEW_KEYS & (set(shown) | set(done)) and "changed" not in shown["row_outcomes"]
    assert done["dry_run"] is False and done["row_outcomes"]["written"] == 2
    assert count(import_store.Batch, uid) == 0 and count(import_store.Item, uid) == 0
    refused = services.import_entries(uid, {"rows": [weigh("2026-12-16", 80)], "token": "x"}, "claude")
    assert refused["error"] == "invalid_field", refused  # the old function's own refusal of a field it lacks
    assert services.import_entries(uid, {"rows": [weigh(OLD, 80)], "weight_unit": "kg"}, "claude")["failed"][0]["error"] == "date_too_old"


IMPORT_TABLES = {"import_batch", "import_item", "import_stage"}


def recorded(uid):
    """A staged batch with a staged row, put straight in the store: what purge must erase on any surface."""
    with db.session_scope() as s:
        batch = import_store.Batch(user_id=uid, source_digest="d", status="staged", created_at=NOW,
                                   expires_at=NOW + timedelta(minutes=5), **dict.fromkeys(import_store.COUNTS, 0))
        s.add(batch)
        s.flush()
        s.add(import_store.Stage(user_id=uid, batch_id=batch.id, position=1, payload="{}", expires_at=NOW))


@pytest.mark.old_side
def test_with_the_rebuild_off_purge_names_no_table_of_0029_and_still_erases_them(make_user):
    uid = make_user(time_zone="UTC").id
    recorded(uid)
    rows = ok(account.purge(uid))["rows"]
    assert not IMPORT_TABLES & set(rows), rows
    assert count(import_store.Batch, uid) == 0 and count(import_store.Stage, uid) == 0


@pytest.mark.parametrize("mixed", ["five, no notes"], indirect=True)
def test_with_some_stores_switched_an_import_answers_and_stores_as_before(mixed):
    client, token, uid = mixed
    assert not import_store.folded()
    ok(services.update_settings(uid, {"time_zone": "UTC"}, "web"))
    schema = listed(client, token)["import_entries"]
    assert not {"token", "source"} & set(schema["inputSchema"]["properties"])
    assert not {"token", "batch", "changed"} & set(schema["outputSchema"]["properties"])
    shown = call(client, token, "import_entries", rows=[weigh("2026-12-15", 80)], weight_unit="kg")
    assert not NEW_KEYS & set(shown) and "changed" not in shown["row_outcomes"]
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(import_store.Batch)) == 0
    refused = mcp(client, token, {"rows": [weigh("2026-12-15", 80)], "weight_unit": "kg", "token": "x"})
    assert refused["error"] == "invalid_field", refused
    done = call(client, token, "import_entries", rows=[weigh("2026-12-15", 80), run("2026-12-14")], weight_unit="kg",
                distance_unit="km", dry_run=False, key="mixed-import-1")
    assert done["dry_run"] is False and done["row_outcomes"]["written"] == 2 and not NEW_KEYS & set(done)
    assert "changed" not in done["row_outcomes"] and count(store.Weight, uid) == 1
    assert count(import_store.Batch, uid) == 0 and count(import_store.Item, uid) == 0
    recorded(uid)
    rows = ok(account.purge(uid))["rows"]
    assert not IMPORT_TABLES & set(rows), rows
    assert count(import_store.Batch, uid) == 0 and count(import_store.Stage, uid) == 0


# ---------------------------------------------------------------- migration 0029

def test_0029_adds_the_three_tables_and_comes_down_alone_while_no_batch_is_kept(tmp_path):
    url = "sqlite:///" + (tmp_path / "imports.db").as_posix()
    cfg = alembic_config(url)
    command.upgrade(cfg, "0028")
    engine = db.make_engine(url)
    try:
        assert not {"import_batch", "import_item", "import_stage"} & set(inspect(engine).get_table_names())
        command.upgrade(cfg, "0029")
        names = set(inspect(engine).get_table_names())
        assert {"import_batch", "import_item", "import_stage"} <= names
        indexes = {i["name"] for t in ("import_batch", "import_item", "import_stage")
                   for i in inspect(engine).get_indexes(t)}
        assert {"ix_import_batch_expiry", "ix_import_item_batch", "ix_import_item_source",
                "ix_import_stage_expiry"} <= indexes
        command.downgrade(cfg, "0028")
        assert not {"import_batch", "import_item", "import_stage"} & set(inspect(engine).get_table_names())
        command.upgrade(cfg, "0029")
        with engine.begin() as c:
            c.exec_driver_sql("INSERT INTO user (id, provider, subject, created_at, updated_at, last_seen_at) "
                              "VALUES (1, 'p', 's', '2026-12-17 12:00:00', '2026-12-17 12:00:00', "
                              "'2026-12-17 12:00:00')")
            c.exec_driver_sql("INSERT INTO import_batch (user_id, source_digest, status, ready, duplicate, changed, "
                              "ambiguous, excluded, invalid, created_at, expires_at) VALUES (1, 'd', 'staged', 0, 0, "
                              "0, 0, 0, 0, '2026-12-17 12:00:00', '2026-12-17 12:05:00')")
        with pytest.raises(RuntimeError):
            command.downgrade(cfg, "0028")
        assert "import_batch" in set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


T = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
BATCH = dict(source_digest="d", status="published", created_at=T, published_at=T, expires_at=T,
             **dict.fromkeys(import_store.COUNTS, 0))
ITEM = dict(namespace="hevy", source_id="a1", part=0, occurrence=1, content="c", outcome="written",
            kind="bodyweight", entry_id=1, revision=1, prior_revision=None)
REFUSED = {
    "batch status": ("batch", {"status": "lost"}),
    "batch counts": ("batch", {"ready": -1}),
    "batch published, no time": ("batch", {"status": "published", "published_at": None}),
    "batch undone, no time": ("batch", {"status": "undone", "published_at": None}),
    "item outcome": ("item", {"outcome": "deleted"}),
    "item kind": ("item", {"kind": "note"}),
    "item numbers": ("item", {"occurrence": 0}),
    "item entry id": ("item", {"entry_id": 0}),
    "item written with a prior revision": ("item", {"prior_revision": 1, "revision": 2}),
    "item updated with none": ("item", {"outcome": "updated"}),
    "item updated, prior not before": ("item", {"outcome": "updated", "prior_revision": 2, "revision": 2}),
    "item source with no namespace": ("item", {"namespace": None}),
    "item twice for one source, part and batch": ("item", {}),
    "item of another account's batch": ("item", {"batch_id": 2}),
    "stage position": ("stage", {"position": 0}),
    "stage of another account's batch": ("stage", {"batch_id": 2}),
}


@pytest.mark.parametrize("case", list(REFUSED))
def test_0029_refuses_each_row_its_checks_keys_and_index_forbid(tmp_path, case):
    engine = db.make_engine(_migrated(tmp_path, "checks.db"))
    tables = {"batch": import_store.batches, "item": import_store.items, "stage": import_store.stages}
    try:
        with engine.begin() as c:
            for uid in (1, 2):
                c.exec_driver_sql(f"INSERT INTO user (id, provider, subject, created_at, updated_at, last_seen_at) "
                                  f"VALUES ({uid}, 'p', 's{uid}', '2026-12-17 12:00:00', '2026-12-17 12:00:00', "
                                  f"'2026-12-17 12:00:00')")
            c.execute(tables["batch"].insert().values(id=1, user_id=1, **BATCH))
            c.execute(tables["batch"].insert().values(id=2, user_id=2, **{**BATCH, "status": "staged",
                                                                          "published_at": None}))
            c.execute(tables["batch"].insert().values(id=3, user_id=1, **BATCH))
            c.execute(tables["item"].insert().values(user_id=1, batch_id=1, **ITEM))
            # A later batch records the same source again, as the file flow's choose-source will: accepted.
            c.execute(tables["item"].insert().values(user_id=1, batch_id=3, **{
                **ITEM, "outcome": "updated", "revision": 2, "prior_revision": 1}))
            c.execute(tables["stage"].insert().values(user_id=1, batch_id=1, position=1, payload="{}", expires_at=T))
        table, changes = REFUSED[case]
        base = {"batch": {"user_id": 1, **BATCH},
                "item": {"user_id": 1, "batch_id": 1, **ITEM, **({"source_id": "a2"} if changes else {})},
                "stage": {"user_id": 1, "batch_id": 1, "position": 2, "payload": "{}", "expires_at": T}}[table]
        with pytest.raises(IntegrityError):
            with engine.begin() as c:
                c.execute(tables[table].insert().values(**{**base, **changes}))
        with engine.begin() as c:  # the same row without the fault goes in
            c.execute(tables[table].insert().values(**{**base, **({"source_id": "a3"} if table == "item" else {}),
                                                       **({"position": 3} if table == "stage" else {})}))
    finally:
        engine.dispose()


def test_0029_indexes_serve_the_sweep_and_the_look_up_by_source(tmp_path):
    engine = db.make_engine(_migrated(tmp_path, "plans.db"))
    try:
        found = {i["name"]: i for t in IMPORT_TABLES for i in inspect(engine).get_indexes(t)}
        assert found["ix_import_batch_expiry"]["column_names"] == ["expires_at"]
        assert found["ix_import_stage_expiry"]["column_names"] == ["expires_at"]
        assert found["ix_import_item_source"]["column_names"][:3] == ["user_id", "namespace", "source_id"]
        with engine.connect() as c:
            def plan(sql):
                return " ".join(str(row[-1]) for row in c.exec_driver_sql("EXPLAIN QUERY PLAN " + sql))
            assert "ix_import_batch_expiry" in plan("DELETE FROM import_batch WHERE expires_at <= '2026-12-17' AND "
                                                    "status IN ('staged', 'expired', 'cancelled')")
            assert "ix_import_stage_expiry" in plan("DELETE FROM import_stage WHERE expires_at <= '2026-12-17'")
            assert "ix_import_item_source" in plan("SELECT * FROM import_item WHERE user_id = 1 AND namespace IN "
                                                   "('hevy') AND source_id IN ('a1', 'a2') AND source_id IS NOT NULL")
    finally:
        engine.dispose()


def test_0029_comes_down_not_as_offline_sql(tmp_path, capsys):
    with pytest.raises(RuntimeError, match="offline SQL"):
        command.downgrade(alembic_config("sqlite:///" + (tmp_path / "offline.db").as_posix()), "0029:0028", sql=True)
    capsys.readouterr()


def test_a_switched_process_runs_at_the_migration_head_and_the_head_is_the_newest_revision_file(tmp_path):
    """The head follows the migrations: the newest revision file in migrations/versions is alembic's one head, a
    database migrated to head is at it, and a switched process may run there (weight_store.REVISIONS, the last)."""
    from alembic.script import ScriptDirectory

    versions = Path(__file__).resolve().parent.parent / "migrations" / "versions"
    newest = max(p.name.split("_")[0] for p in versions.glob("[0-9][0-9][0-9][0-9]_*.py"))
    script = ScriptDirectory.from_config(alembic_config("sqlite://"))
    assert script.get_heads() == [newest]
    assert store.REVISIONS[-1] == newest and newest in store.REVISIONS
    url = _migrated(tmp_path, "head.db")
    engine = db.make_engine(url)
    try:
        with engine.connect() as c:
            assert c.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() == newest
    finally:
        engine.dispose()


def test_a_file_sent_again_from_another_time_zone_adds_up_the_days_its_entries_are_on(person):
    """Two rows held on two days are one day's in the new zone: together past a day's most, they are still there."""
    ok(services.update_settings(person, {"time_zone": "Asia/Kolkata"}, "web"))
    rows = [{"kind": "measurement", "date": f"2026-06-15T{h}:00:00Z", "measurement_kind": "water_ml", "value": 15000}
            for h in ("10", "20")]
    assert imported(person, *rows)["counts"]["measurement"]["written"] == 2
    ok(services.update_settings(person, {"time_zone": "America/New_York"}, "web"))
    again = imported(person, *rows)["counts"]["measurement"]
    assert (again["already_there"], again["failed"], again["written"]) == (2, 0, 0)
