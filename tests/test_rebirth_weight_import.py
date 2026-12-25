"""Imported weigh-ins: what is stored of one, what a preview says of an unusual or an old one, and a yes given twice or
after something changed."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app import db, services
from app import weight_store as store
from app.formatting import LB
from app.models import IMPORTED
from app.services import consent
from tests.test_rebirth_import_batch import imported, preview, write
from tests.test_rebirth_import_batch import weigh as row
from tests.test_rebirth_memory import ok, person, switched  # noqa: F401 - fixtures

OLD, YESTERDAY, DAY = "2016-12-17", "2026-12-16", "2026-12-17"  # DAY is the frozen today


@pytest.fixture(autouse=True)
def in_kolkata(person):
    ok(services.update_settings(person, {"time_zone": "Asia/Kolkata"}, "web"))


def readings(uid):
    with db.new_session() as s:
        return list(s.scalars(select(store.Weight).where(store.Weight.user_id == uid).order_by(store.Weight.id)))


def weights(uid):
    return [r.kg for r in readings(uid)]


# ---------------------------------------------------------------- what is stored

def test_a_weigh_in_is_stored_unrounded_with_its_number_as_written(person):
    r = imported(person, row("2026-12-15", "180.5"), weight_unit="lb")
    assert r["counts"]["bodyweight"]["written"] == 1 and "weight_review" not in r
    kept, = readings(person)
    assert kept.id > 500 and kept.kg == 180.5 * LB
    assert (kept.original_value, kept.original_unit, kept.logged_by) == ("180.5", "lb", IMPORTED)
    assert (kept.zone, kept.revision, kept.occurred_at) == ("Asia/Kolkata", 1, None)
    assert r["ranges"]["bodyweight_kg"] == {"lowest": 81.87, "highest": 81.87}
    assert imported(person, row("2026-12-15", 81.87))["row_outcomes"]["already_there"] == 1  # the same weigh-in, in kg


def test_two_readings_of_one_day_both_go_in_timed_ones_first_and_match_again(person):
    rows = [row("2026-12-16T19:00:00+05:30", 80.6), row(YESTERDAY, 80.3), row("2026-12-16T07:00:00+05:30", 80)]
    assert imported(person, *rows)["row_outcomes"]["written"] == 3
    kept = readings(person)
    assert [r.kg for r in kept] == [80, 80.6, 80.3]
    assert [r.occurred_at for r in kept] == [datetime(2026, 12, 16, 1, 30, tzinfo=timezone.utc),
                                             datetime(2026, 12, 16, 13, 30, tzinfo=timezone.utc), None]
    assert ok(preview(person, *rows))["row_outcomes"]["already_there"] == 3
    other = ok(preview(person, row(YESTERDAY, 81)))
    assert other["row_outcomes"]["day_taken"] == 1 and other["day_taken"][0]["entry_id"] == kept[0].id


def test_a_reading_from_another_zone_keeps_its_day_offset_and_instant(person):
    imported(person, row("2026-12-15T23:30:00-08:00", 80), row("2026-12-16T09:00:00+01:00", 80.5))
    abroad, near = readings(person)
    assert abroad.date.isoformat() == "2026-12-15"
    assert abroad.original_time == "2026-12-15T23:30:00-08:00"
    assert abroad.occurred_at == datetime(2026, 12, 16, 7, 30, tzinfo=timezone.utc)
    assert (near.date.isoformat(), near.occurred_at) == (YESTERDAY, datetime(2026, 12, 16, 8, tzinfo=timezone.utc))


def test_a_value_the_database_cannot_hold_as_sent_is_kept_short_or_fails_its_own_row(person):
    broken = {"kind": "lift_session", "date": DAY, "sets": [{"exercise": "Bench \ud800", "weight": 60, "reps": 5}]}
    done = imported(person, row(DAY, "90." + "0" * 60), row("2026-12-15", float("nan")), broken)
    assert done["row_outcomes"] == {"written": 1, "already_there": 0, "day_taken": 0, "failed": 2, "changed": 0}
    kept, = readings(person)
    assert float(kept.original_value) == 90 and len(kept.original_value) <= 48


# ---------------------------------------------------------------- what a preview says

@pytest.mark.parametrize("value, unusual", [(82.4, False), (82.41, True)])
def test_three_percent_itself_is_usual_and_above_it_is_said(person, value, unusual):
    assert ("weight_review" in ok(preview(person, row(YESTERDAY, 80), row(DAY, value)))) is unusual


def test_no_history_is_usual_and_later_readings_do_not_judge_an_earlier_one(person):
    assert "weight_review" not in imported(person, row(DAY, 100))
    assert "weight_review" not in ok(preview(person, row("2026-12-10", 80)))


def test_rows_are_judged_in_the_order_they_happened_not_the_order_sent(person):
    shown = ok(preview(person, row("2026-12-16", 83.5), row("2026-12-14", 80), row("2026-12-15", 82)))
    assert shown["weight_review"] == {
        "unusual": [{"row": 1, "date": "2026-12-16", "kg": 83.5, "average_kg": 81.0}], "older": None}


def test_a_preview_names_each_outlier_and_the_old_rows_and_saves_nothing(person):
    shown = ok(preview(person, row(OLD, 78), row(YESTERDAY, 80), row(DAY, 90)))
    assert shown["counts"]["bodyweight"]["written"] == 3
    assert shown["weight_review"] == {"unusual": [{"row": 3, "date": DAY, "kg": 90.0, "average_kg": 80.0}],
                                      "older": {"rows": 1, "from": OLD, "to": OLD}}
    assert "90 kg" in shown["note"] and "80 kg" in shown["note"] and "2 years" in shown["note"]
    assert readings(person) == []


# ---------------------------------------------------------------- the yes

def test_two_yeses_at_once_write_one_batch(person):
    rows = (row(YESTERDAY, 80), row(DAY, 90))
    token = ok(preview(person, *rows))["token"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        answers = list(pool.map(lambda _: write(person, token, *rows), range(2)))
    assert sorted("error" in a for a in answers) == [False, True]
    assert weights(person) == [80, 90]


def test_a_yes_after_consent_was_taken_back_and_given_again_saves_nothing(person):
    rows = (row(DAY, 90),)
    token = ok(preview(person, *rows))["token"]
    consent.take_back(person, "assistant")
    assert write(person, token, *rows)["error"] == "consent_required"
    consent.agree(person, consent.BOXES)
    assert write(person, token, *rows)["error"] == "proposal_expired"
    assert readings(person) == []
