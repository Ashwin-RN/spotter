"""log_measurement: nine kinds, one live value per kind per day, the duplicate guard, replace and restore."""

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app import db, measure_store, models, rules, services, users
from app.models import MEASUREMENT_KINDS
from tests.live import Measurement as Live
from app.services.entries import _live_unique


@pytest.fixture
def user(make_user):
    return make_user()


def kept():
    """The table measurements are in: the old one for a test of the old side."""
    return Live if measure_store.active() else models.Measurement


def measure(user, kind, value, by="claude", **data):
    return services.log_measurement(user.id, {"kind": kind, "value": value, **data}, by)


def rows(user_id):
    Measurement = kept()  # noqa: N806
    with db.new_session() as s:
        return [(m.kind, m.date, m.value, m.deleted_at is not None) for m in s.scalars(
            select(Measurement).where(Measurement.user_id == user_id).order_by(Measurement.id))]


def age_all(user_id, minutes):
    Measurement = kept()  # noqa: N806
    with db.session_scope() as s:
        for m in s.scalars(select(Measurement).where(Measurement.user_id == user_id)):
            m.created_at = m.created_at - timedelta(minutes=minutes)


def test_a_replacement_that_prints_the_same_shows_one_more_decimal(user):
    measure(user, "waist", 84.25)
    r = measure(user, "waist", 84.34)                       # both read 84.3 cm at 1 dp
    d = users.today_for(user)
    assert r["summary"] == f"Waist 84.34 cm on {d:%a} {d.day} {d:%b}. Replaced 84.25 cm."
    assert r["note"].startswith(f"Replaced the {d:%a} {d.day} {d:%b} waist of 84.25 cm: one a day.")
    again = measure(user, "waist", 86)
    assert again["summary"].endswith(". Replaced 84.3 cm.") and "of 84.3 cm" in again["note"]


def test_a_measurement_returns_the_contracts_shape(user):
    r = measure(user, "Waist", 84)
    assert set(r) == {"kind", "id", "duplicate", "measurement", "replaced", "recent", "summary", "links",
                      "day"}  # what the day holds of the kind, from its events (rebirth.md, stage 3)
    assert r["day"] == {"date": r["measurement"]["date"], "value": 84, "events": 1}
    assert r["kind"] == "measurement" and r["duplicate"] is False and r["replaced"] is None
    m = r["measurement"]
    today = users.today_for(user).isoformat()
    assert m["id"] == r["id"] and m["kind"] == "waist" and m["value"] == 84 and m["unit"] == "cm" and m["date"] == today
    assert "user_id" not in m and "dedupe_key" not in m
    assert r["recent"] == [{"date": today, "value": 84}]
    d = users.today_for(user)   # the summary's date is the D12 form (D13); the link keeps ISO
    assert r["summary"] == f"Waist 84 cm on {d:%a} {d.day} {d:%b}." and r["links"]["day"].endswith(f"/day/{today}")


def test_the_table_is_the_contracts():
    assert set(rules.MEASUREMENTS) == set(MEASUREMENT_KINDS)
    assert rules.MEASUREMENTS["waist"] == ("cm", 30, 300, False) and rules.MEASUREMENTS["arm"] == ("cm", 10, 100, False)
    assert rules.MEASUREMENTS["thigh"] == ("cm", 20, 150, False)
    assert rules.MEASUREMENTS["steps"] == ("steps", 0, 200_000, True)
    assert rules.MEASUREMENTS["sleep_hours"] == ("h", 0, 24, False)
    assert rules.MEASUREMENTS["resting_hr"] == ("bpm", 20, 250, True)
    assert rules.MEASUREMENTS["water_ml"] == ("ml", 0, 20_000, True)


@pytest.mark.parametrize("kind,unit,lo,hi,whole", [(k, *v) for k, v in rules.MEASUREMENTS.items()])
def test_every_kind_keeps_its_unit_and_range(user, kind, unit, lo, hi, whole):
    for edge in (lo, hi):
        r = measure(user, kind, edge, allow_repeat=True)
        assert r["measurement"]["unit"] == unit and r["measurement"]["value"] == edge, r
    for outside in (lo - 1, hi + 1):
        assert measure(user, kind, outside)["error"] == "invalid_field"
    fraction = measure(user, kind, lo + 0.5)
    assert ("error" in fraction) is whole, fraction
    if whole:
        assert "whole number" in fraction["fix"]


def test_two_decimals_at_most(user):
    assert measure(user, "waist", 84.567)["measurement"]["value"] == 84.57
    assert measure(user, "sleep_hours", "7.25")["measurement"]["value"] == 7.25


def test_kinds_are_matched_like_exercise_names(user):
    assert measure(user, " Resting  HR ", 60)["measurement"]["kind"] == "resting_hr"
    assert measure(user, "sleep_hours", 7)["measurement"]["kind"] == "sleep_hours"
    bad = measure(user, "wrist", 20)
    assert bad["error"] == "invalid_kind" and "waist" in bad["closest"] and "water_ml" in bad["fix"]
    for odd in (None, 5, ["waist"], "x" * 10_000):
        r = measure(user, odd, 84)
        assert r["error"] == "invalid_kind" and len(str(r)) < 2_000
    assert rows(user.id) == [("resting_hr", users.today_for(user), 60, False), ("sleep_hours", users.today_for(user), 7, False)]


def test_bad_values_and_dates_come_back_together(user):
    r = measure(user, "waist", "lots", date="2999-01-01")
    assert {e["error"] for e in r["errors"]} == {"invalid_field", "date_in_future"}
    assert measure(user, "waist", None)["error"] == "missing_field"
    assert measure(user, "waist", 10 ** 400)["error"] == "invalid_field"
    old = (users.today_for(user) - timedelta(days=800)).isoformat()
    assert measure(user, "waist", 84, date=old)["error"] == "date_too_old"
    assert services.log_measurement(user.id, {"kind": "waist", "value": 84}, "robot")["error"] == "invalid_by"
    assert services.log_measurement(user.id, ["waist"], "web")["error"] == "invalid_field"
    assert services.log_measurement(987654, {"kind": "waist", "value": 84}, "web")["error"] == "no_account"
    assert rows(user.id) == []


def test_the_same_value_within_ten_minutes_is_a_duplicate(user):
    first = measure(user, "waist", 84)
    again = measure(user, "waist", 84, by="web")
    assert again["duplicate"] is True and again["id"] == first["id"] and "allow_repeat" in again["note"]
    assert again["summary"].startswith("Already logged:") and len(rows(user.id)) == 1
    assert measure(user, "hips", 84)["duplicate"] is False  # another kind is another entry


def test_a_different_value_the_same_day_replaces_and_can_be_restored(user):
    first = measure(user, "waist", 84)
    second = measure(user, "waist", 83.5)
    assert second["replaced"]["id"] == first["id"] and second["replaced"]["value"] == 84
    assert "Replaced 84 cm" in second["summary"] and "restore_entry" in second["note"]
    assert second["recent"] == [{"date": users.today_for(user).isoformat(), "value": 83.5}]
    back = services.restore_entry(user.id, "measurement", first["id"])
    assert [r["id"] for r in back["replaced"]] == [second["id"]] and back["entry"]["value"] == 84
    assert [(v, deleted) for _, _, v, deleted in rows(user.id)] == [(84, False), (83.5, True)]


def test_the_same_value_later_or_with_allow_repeat_replaces(user):
    first = measure(user, "waist", 84)
    age_all(user.id, 11)
    later = measure(user, "waist", 84)
    assert later["duplicate"] is False and later["replaced"]["id"] == first["id"]
    again = measure(user, "waist", 84, allow_repeat=True)
    assert again["replaced"]["id"] == later["id"]


def live_per_day(user_id, kind) -> list[int]:
    """How many live rows of the kind each day has, by day."""
    Measurement = kept()  # noqa: N806
    with db.new_session() as s:
        return [n for _, n in s.execute(select(Measurement.date, func.count()).where(
            Measurement.user_id == user_id, Measurement.kind == kind, Measurement.deleted_at.is_(None))
            .group_by(Measurement.date).order_by(Measurement.date)).all()]


def test_a_day_keeps_one_waist_and_every_drink_of_water(user):
    """rebirth.md, "What a switched entry has": water and steps are events of a day, so no index holds a day to one row.
    A kind kept once a day still has one."""
    yesterday = (users.today_for(user) - timedelta(days=1)).isoformat()
    for value, more in ((84, {}), (85, {}), (86, {"date": yesterday})):
        measure(user, "waist", value, **more)
    assert live_per_day(user.id, "waist") == [1, 1]
    measure(user, "water_ml", 500, mode="increment")
    added = measure(user, "water_ml", 300, mode="increment")
    assert live_per_day(user.id, "water_ml") == [2] and added["day"]["value"] == 800 and added["replaced"] is None


@pytest.mark.old_side  # the test above is the live side's: its store has no such index
def test_one_live_value_per_kind_per_day_is_the_new_index(user):
    Measurement = kept()  # noqa: N806
    assert ["kind", "date"] in _live_unique(Measurement)
    measure(user, "waist", 84)
    measure(user, "waist", 85)
    measure(user, "waist", 86, date=(users.today_for(user) - timedelta(days=1)).isoformat())
    with db.new_session() as s:
        live = s.execute(select(Measurement.date, func.count()).where(
            Measurement.user_id == user.id, Measurement.deleted_at.is_(None)).group_by(Measurement.date)).all()
    assert sorted(n for _, n in live) == [1, 1]


def test_recent_is_this_kind_newest_first_up_to_ten(user):
    today = users.today_for(user)
    for n in range(12):
        measure(user, "waist", 80 + n, date=(today - timedelta(days=n)).isoformat())
    measure(user, "hips", 95)
    r = measure(user, "waist", 70, date=(today - timedelta(days=20)).isoformat())
    assert len(r["recent"]) == 10 and r["recent"][0] == {"date": today.isoformat(), "value": 80}
    assert all(item["value"] != 95 for item in r["recent"])
    assert [item["date"] for item in r["recent"]] == sorted((item["date"] for item in r["recent"]), reverse=True)


def test_after_a_change_of_zone_the_one_logged_just_now_leads(user, monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: datetime(2026, 11, 9, 12, 0, tzinfo=timezone.utc))
    services.update_settings(user.id, {"time_zone": "Pacific/Kiritimati"}, "claude")
    assert measure(user, "waist", 84)["measurement"]["date"] == "2026-11-10"
    services.update_settings(user.id, {"time_zone": "Pacific/Pago_Pago"}, "claude")
    now = measure(user, "waist", 85)
    assert now["measurement"]["date"] == "2026-11-09" and now["replaced"] is None
    # The one dated after today counts as today's (can-and-cant-switched.md), and a day has one waist: the last logged.
    assert now["recent"] == [{"date": "2026-11-09", "value": 85}]
    assert rows(user.id) == [("waist", date(2026, 11, 10), 84, False), ("waist", date(2026, 11, 9), 85, False)]
    assert measure(user, "waist", 83, date="2026-11-10")["error"] == "date_in_future"


def test_one_table_of_kind_words_names_every_kind_without_its_unit():
    from app.services.measurements import KIND_WORDS, kind_word
    assert set(KIND_WORDS) == set(rules.MEASUREMENTS)
    assert KIND_WORDS == {"waist": "Waist", "hips": "Hips", "chest": "Chest", "arm": "Arm", "thigh": "Thigh",
                          "steps": "Steps", "sleep_hours": "Sleep", "resting_hr": "Resting heart rate",
                          "water_ml": "Water"}
    for kind, word in KIND_WORDS.items():
        unit = rules.MEASUREMENTS[kind][0]
        assert kind_word(kind) == word and (unit == kind or unit not in word.lower().split()), kind


@pytest.mark.parametrize("kind, first, value, summary, note", [
    ("water_ml", 2500, 2501, "Water 2,501 ml on {d}: the day's total was 2,500 ml and is now 2,501 ml.", None),
    ("resting_hr", 58, 59, "Resting heart rate 59 bpm on {d}. Replaced 58 bpm.",
     "Replaced the {d} resting heart rate of 58 bpm"),
    ("sleep_hours", 7.5, 8.5, "Sleep 8.5 h on {d}. Replaced 7.5 h.", "Replaced the {d} sleep of 7.5 h"),
    ("steps", 12345, 12346, "Steps 12,346 on {d}: the day's total was 12,345 and is now 12,346.", None),
])
def test_a_summary_names_the_kind_by_its_word(user, kind, first, value, summary, note):
    """The kind's word never repeats its unit: "Water 2,501 ml", not "Water ml 2,501 ml". Water and steps keep each
    event, so a total sets the day's figure and replaces no entry (rebirth.md, stage 3): the summary says both totals."""
    d = users.today_for(user)
    shown = f"{d:%a} {d.day} {d:%b}"
    assert measure(user, kind, first)["summary"].startswith(summary.split(" ")[0] + " ")
    r = measure(user, kind, value)
    assert r["summary"] == summary.format(d=shown)
    if note is None:
        assert r["replaced"] is None and "note" not in r
    else:
        assert r["note"].startswith(note.format(d=shown))


def test_the_kind_words_are_defined_once_in_rules_and_the_fix_reads_them(user):
    from app.services import measurements
    assert measurements.KIND_WORDS is rules.KIND_WORDS
    fixes = {kind: measure(user, kind, -1)["fix"] for kind in ("water_ml", "sleep_hours", "resting_hr", "steps",
                                                               "waist")}
    assert fixes == {"water_ml": "Give water in ml, 0 to 20,000, a whole number.",      # was "water ml in ml"
                     "sleep_hours": "Give sleep in h, 0 to 24.",                           # was "sleep hours in h"
                     "resting_hr": "Give resting heart rate in bpm, 20 to 250, a whole number.",   # was "resting hr"
                     "steps": "Give steps, 0 to 200,000, a whole number.",
                     "waist": "Give waist in cm, 30 to 300."}
