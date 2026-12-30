"""update_settings: the time zone, set by Claude in the first conversation, and the switch it can never touch."""

import json
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import event

from app import db, formatting, services, users
from app.models import User
from tests.live import Bodyweight
from app.metrics import bodyweight_now, epley
from app.services import account, body
from app.services.progress import bodyweight_chart
from tests import text_rules as tr
from tests.conftest import lock_sql

KEYS = {"time_zone", "today", "changed", "summary", "links"}


@pytest.fixture
def user(make_user):
    return make_user(time_zone=None)  # a new person, whose zone these tests set


def stored(user_id) -> User:
    with db.new_session() as s:
        return s.get(User, user_id)


def zone(user, value, by="claude"):
    return services.update_settings(user.id, {"time_zone": value}, by)


def test_setting_the_time_zone_returns_the_fixed_shape(user):
    before = stored(user.id).updated_at
    r = zone(user, "Asia/Kolkata")
    assert set(r) == KEYS and r["time_zone"] == "Asia/Kolkata" and r["changed"] == ["time_zone"]
    d = date.fromisoformat(r["today"])   # the summary's date is the D12 form (D13); the field keeps ISO
    assert r["summary"] == f"Time zone set to Asia/Kolkata. Today is {d:%a} {d.day} {d:%b}."
    assert r["links"]["settings"].endswith("/settings")
    json.dumps(r).encode("utf-8")
    row = stored(user.id)
    assert row.time_zone == "Asia/Kolkata" and row.updated_at >= before
    assert "time_zone_note" not in services.whoami(user.id)


def test_the_same_value_again_changes_nothing_and_says_so(user):
    zone(user, "Europe/London")
    stamp = stored(user.id).updated_at
    again = zone(user, "europe/london", by="web")
    assert set(again) == KEYS and again["changed"] == [] and "Nothing changed" in again["summary"]
    assert stored(user.id).updated_at == stamp


def test_nothing_given_is_nothing_to_change(user):
    for data in ({}, None):
        r = services.update_settings(user.id, data, "claude")
        assert r["error"] == "nothing_to_change" and "time_zone" in r["fix"]


@pytest.mark.parametrize("given,kept", [
    (" asia/kolkata ", "Asia/Kolkata"), ("ASIA/KOLKATA", "Asia/Kolkata"), ("America/New York", "America/New_York"),
    ("america/new  york", "America/New_York"), ("UTC", "UTC"), ("utc", "UTC"),
    ("America/Argentina/Buenos_Aires", "America/Argentina/Buenos_Aires"),
])
def test_the_form_is_forgiven(user, given, kept):
    assert zone(user, given)["time_zone"] == kept and stored(user.id).time_zone == kept


@pytest.mark.parametrize("given,closest", [
    ("CET", []), ("EST", []), ("PST", []), ("BST", []), ("GMT", []), ("+05:30", []), ("UTC+5:30", []), ("GMT+5", []),
    ("Etc/GMT+5", []), ("Bangalore", []), ("France", []), ("Japan", []), ("Asia/Bangalore", []), ("", []), ("   ", []),
    ("Kolkata", ["Asia/Kolkata"]), ("london", ["Europe/London"]), ("New York", ["America/New_York"]),
])
def test_abbreviations_offsets_and_bare_places_are_refused(user, given, closest):
    r = zone(user, given)
    assert r["error"] == "unknown_time_zone" and r["closest"] == closest, r
    assert "IANA name such as Asia/Kolkata" in r["fix"] and "when the clocks change" in r["fix"]
    if closest:
        assert f"Closest zone: {closest[0]}." in r["fix"]
    assert stored(user.id).time_zone is None


def test_values_that_are_not_clean_text_are_refused(user):
    for bad, words in ((5, "as text"), (["Asia/Kolkata"], "as text"), ("Asia/\x00Kolkata", "control characters"),
                       ("A" * 65, "Shorten time_zone")):
        r = zone(user, bad)
        assert r["error"] == "invalid_field" and words in r["fix"], r
    assert zone(user, None)["error"] == "unknown_time_zone"
    long = zone(user, "Z" * 100_000)
    assert len(json.dumps(long)) < 1_000
    assert stored(user.id).time_zone is None


def test_an_unknown_field_names_what_can_be_set(user):
    r = services.update_settings(user.id, {"colour": "blue"}, "claude")
    assert r["error"] == "invalid_field" and "'colour'" in r["message"] and "time_zone" in r["fix"]


@pytest.mark.parametrize("by", ["claude", "web"])
def test_what_claude_may_do_can_never_be_set_here(user, by):
    for data in ({"claude_can": "log_delete"}, {"claude_can": "read"},
                 {"claude_can": "log_delete", "time_zone": "Asia/Kolkata"}):
        r = services.update_settings(user.id, data, by)
        assert r["error"] == "not_allowed", r
        assert "Only the person" in r["fix"] and "Settings page" in r["fix"]
    row = stored(user.id)
    assert row.claude_can == "log_delete" and row.time_zone is None  # nothing stored, the zone included (switch 2)


def test_bad_arguments(user):
    assert services.update_settings(user.id, {"time_zone": "UTC"}, "robot")["error"] == "invalid_by"
    assert services.update_settings(user.id, ["time_zone"], "claude")["error"] == "invalid_field"
    assert services.update_settings(987654, {"time_zone": "UTC"}, "claude")["error"] == "no_account"
    errors = services.update_settings(user.id, {"time_zone": "CET", "colour": "x"}, "claude")["errors"]
    assert [e["error"] for e in errors] == ["unknown_time_zone", "invalid_field"]


def test_today_follows_the_zone(user, monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: datetime(2026, 11, 9, 23, 30, tzinfo=timezone.utc))
    assert services.whoami(user.id)["today"] == "2026-11-09"                 # UTC until set
    assert zone(user, "Pacific/Kiritimati")["today"] == "2026-11-10"         # UTC+14
    assert services.whoami(user.id)["today"] == "2026-11-10"
    west = zone(user, "America/Los_Angeles")
    assert west["today"] == "2026-11-09" and "Today is Mon 9 Nov." in west["summary"]


def test_a_change_of_zone_changes_no_entry(user):
    zone(user, "UTC")
    logged = services.log_bodyweight(user.id, {"kg": 80}, "claude")
    zone(user, "Pacific/Kiritimati")
    with db.new_session() as s:
        row = s.get(Bodyweight, logged["id"])
        assert row.date.isoformat() == logged["weigh_in"]["date"] and row.deleted_at is None


@pytest.mark.parametrize("data", [{"time_zone": "Asia/Kolkata"}, {"time_zone": "UTC"}])
def test_the_lock_is_the_first_statement_whether_or_not_anything_changes(make_user, data):
    person = make_user(time_zone="UTC")  # the second case changes nothing, the first changes the zone
    statements = []

    def record(_conn, _cursor, statement, *_):
        statements.append(" ".join(statement.split()))

    engine = db.get_engine()
    event.listen(engine, "before_cursor_execute", record)
    try:
        r = services.update_settings(person.id, data, "claude")
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert "error" not in r, r
    assert statements and statements[0] == lock_sql(person.id), statements[:2]


def test_one_persons_call_never_changes_anothers(make_user):
    a, b = make_user(), make_user(time_zone="Europe/Paris")
    zone(a, "Asia/Tokyo")
    assert stored(b.id).time_zone == "Europe/Paris" and stored(a.id).time_zone == "Asia/Tokyo"


# ---------------------------------------------------------------- one stored name per zone

def test_an_old_name_is_stored_as_its_current_name_and_whoami_shows_it(user):
    r = zone(user, "Asia/Calcutta")
    assert r["time_zone"] == "Asia/Kolkata" and r["changed"] == ["time_zone"]
    assert stored(user.id).time_zone == "Asia/Kolkata"
    assert services.whoami(user.id)["time_zone"] == "Asia/Kolkata"
    assert zone(user, "asia/kolkata")["changed"] == []  # the same zone, so nothing changed


def test_the_web_and_claude_store_the_same_name(make_user):
    a, b = make_user(), make_user()
    services.update_settings(a.id, {"time_zone": "Asia/Calcutta"}, "web")  # the browser's report, as the page sends it
    zone(b, "Asia/Calcutta")  # the same report, through Claude
    assert stored(a.id).time_zone == stored(b.id).time_zone == "Asia/Kolkata"


def test_without_the_alias_data_claude_stores_an_old_name_as_given(user, monkeypatch):
    real = users._tz_file
    monkeypatch.setattr(users, "_tz_file", lambda name: None if name == "tzdata.zi" else real(name))
    users._zone_tables.cache_clear()
    try:
        assert zone(user, "Asia/Calcutta")["time_zone"] == "Asia/Calcutta"
    finally:
        users._zone_tables.cache_clear()


# ---------------------------------------------------------------- after a change of zone: the one order

NOON_9 = datetime(2026, 11, 9, 12, 0, tzinfo=timezone.utc)


def clock(monkeypatch, when):
    monkeypatch.setattr(db, "utcnow", lambda: when)


def squat(user, kg, on=None, **extra):
    data = {"sets": [{"exercise": "Back Squat", "weight_kg": kg, "reps": 5}], **extra}
    if on:
        data["date"] = on
    return services.log_lifts(user.id, data, "claude")


def far_side_then_back(user, monkeypatch):
    """The reviewer's steps: log on the far side of the date line, then move the zone back a day."""
    clock(monkeypatch, NOON_9)
    assert zone(user, "Pacific/Kiritimati")["today"] == "2026-11-10"
    for on, kg in (("2026-10-20", 90), ("2026-10-27", 95), ("2026-11-03", 100)):
        assert "error" not in squat(user, kg, on)
    heavy = squat(user, 120)                                           # dated 11-10
    services.log_bodyweight(user.id, {"kg": 82, "date": "2026-11-05"}, "web")
    services.log_bodyweight(user.id, {"kg": 80}, "web")                # dated 11-10
    assert heavy["session"]["date"] == "2026-11-10"
    assert zone(user, "Pacific/Pago_Pago")["today"] == "2026-11-09"
    return heavy


def test_a_session_after_a_later_dated_one_is_compared_with_it(user, monkeypatch):
    heavy = far_side_then_back(user, monkeypatch)
    light = squat(user, 110)                                           # dated 11-09, logged after the 120
    assert light["session"]["date"] == "2026-11-09"
    assert light["new_bests"] == [] and "New best" not in light["summary"]
    one = services.get_progress(user.id, "Back Squat")["lift"]
    assert one["current_estimated_max_kg"] == epley(120, 5) and one["best_set"]["weight_kg"] == 120
    assert all(b["previous"] < epley(120, 5) or b["kind"] == "weight" for b in one["bests"])
    assert [b["value"] for b in one["bests"]][-2:] == [epley(120, 5), 120]  # the 120 was the last new best
    assert one["last_trained"] == "2026-11-09"                         # the latest in the one order
    nxt = squat(user, 125, new_session=True)                           # the next best is measured from the 120
    assert {(b["kind"], b["previous"]) for b in nxt["new_bests"]} == {("estimated_max", epley(120, 5)),
                                                                       ("weight", 120)}
    assert heavy["id"] < light["id"] < nxt["id"]


def test_a_back_dated_session_leaves_later_dated_ones_out(user, monkeypatch):
    far_side_then_back(user, monkeypatch)
    back = squat(user, 105, "2026-11-05")
    assert {(b["kind"], b["previous"]) for b in back["new_bests"]} == {("estimated_max", 116.7),   # 116.67, 1 dp
                                                                        ("weight", 100)}


def test_the_weigh_in_logged_just_now_is_the_latest(user, monkeypatch):
    far_side_then_back(user, monkeypatch)
    now = services.log_bodyweight(user.id, {"kg": 81}, "web")          # dated 11-09, logged after the 80
    assert now["recent"][0] == {"date": "2026-11-09", "kg": 81}
    assert now["recent"][1] == {"date": "2026-11-10", "kg": 80}
    trend = now["trend"]
    assert trend["latest"] == {"date": "2026-11-09", "kg": 81} and trend["method"] == "simple change"
    assert trend["change_kg"] == -1.0                                  # 82 first, 81 latest
    goal = services.set_goal(user.id, {"kind": "bodyweight", "target_value": 75, "target_date": "2026-12-31"}, "web")
    # A goal starts from the latest weigh-in and reads it, never an average (the owner's word, 28 December 2026).
    assert goal["progress"]["latest"] == 81 == goal["goal"]["start_value"]


def test_the_chart_shows_the_later_dated_weigh_in_and_body_weight_now_is_it(user, monkeypatch):
    far_side_then_back(user, monkeypatch)
    services.log_bodyweight(user.id, {"kg": 81}, "web")
    today = users.today_for(stored(user.id))
    with db.new_session() as s:
        weighed = body.weigh_ins(s, user.id, today)
        chart = bodyweight_chart(weighed, [], today)
    # One point a day, the last of its weigh-ins, and the later dated one is today's.
    assert [(p["date"], p["kg"]) for p in chart["points"]] == [("2026-11-05", 82), ("2026-11-09", 81)]
    assert chart["latest"] == {"date": "2026-11-09", "kg": 81}  # the last one logged, as it was logged
    assert body.current([(b.date, b.kg) for b in weighed], today) == 81.25  # (82 + 80.5) / 2


def test_the_start_is_named_as_the_latest_weigh_in_on_today_when_that_one_is_later_dated(user, monkeypatch):
    clock(monkeypatch, NOON_9)
    zone(user, "Pacific/Kiritimati")
    services.log_bodyweight(user.id, {"kg": 90, "date": "2026-10-20"}, "web")
    services.log_bodyweight(user.id, {"kg": 80}, "web")                # dated 11-10
    zone(user, "Pacific/Pago_Pago")                                    # today 11-09
    r = services.set_goal(user.id, {"kind": "bodyweight", "target_value": 75, "start_value": 99,
                                    "target_date": "2026-12-31"}, "web")
    assert r["goal"]["start_value"] == 80.0
    assert r["warnings"][0] == ("start_value was ignored: the goal starts from the logged 80 kg (the latest weigh-in, on "
                                "2026-11-09).")


def test_order_free_numbers_do_not_move_as_the_days_pass(user, monkeypatch):
    far_side_then_back(user, monkeypatch)
    squat(user, 110)
    services.log_bodyweight(user.id, {"kg": 81}, "web")

    def numbers():
        one = services.get_progress(user.id, "Back Squat")["lift"]
        with db.new_session() as s:
            today = users.today_for(s.get(User, user.id))
            weighed = [(b.date, b.kg) for b in body.weigh_ins(s, user.id, today)]
        return today.isoformat(), one["current_estimated_max_kg"], one["best_set"], bodyweight_now(weighed, today)

    first = numbers()
    clock(monkeypatch, datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc))   # Pago Pago is UTC-11: 11-10
    second = numbers()
    clock(monkeypatch, datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc))   # 11-11: every entry at its real date
    third = numbers()
    assert [n[0] for n in (first, second, third)] == ["2026-11-09", "2026-11-10", "2026-11-11"]
    assert first[1:] == second[1:] == third[1:]
    assert first[1] == epley(120, 5) and first[2]["weight_kg"] == 120 and first[3] == 81.0



# ---------------------------------------------------------------- set_claude_can: the Settings page's switch

@pytest.mark.parametrize("value", ["log", "log_delete"])
def test_the_switch_takes_each_of_its_two_values(user, value):  # switch decisions 1, 2 and 6: was three, from log
    r = services.set_claude_can(user.id, value)
    assert r == {"claude_can": value, "changed": value != "log_delete"}
    assert stored(user.id).claude_can == value
    assert services.set_claude_can(user.id, value) == {"claude_can": value, "changed": False}


def test_the_switch_refuses_anything_else_and_changes_nothing(user):
    for bad in ("read", "delete", "LOG", "", None, ["log"], True, "x" * 10_000):  # switch decision 6: read too
        r = services.set_claude_can(user.id, bad)
        assert r["error"] == "invalid_field" and r["fix"] == "Use one of: log_delete, log." and len(str(r)) < 1_000
    assert stored(user.id).claude_can == "log_delete"
    assert services.set_claude_can(987654, "log")["error"] == "no_account"


def test_update_settings_still_never_sets_the_switch(user):
    services.set_claude_can(user.id, "log")  # switch decision 1: was read
    for by in ("claude", "web"):
        r = services.update_settings(user.id, {"claude_can": "log_delete"}, by)
        assert r["error"] == "not_allowed"
    assert stored(user.id).claude_can == "log"
    assert "claude_can" not in account.SETTABLE


def test_the_switch_locks_the_user_row_first(user):
    statements = []

    def record(_conn, _cursor, statement, *_):
        statements.append(" ".join(statement.split()))

    engine = db.get_engine()
    event.listen(engine, "before_cursor_execute", record)
    try:
        services.set_claude_can(user.id, "log_delete")
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert statements[0] == lock_sql(user.id)



# ---------------------------------------------------------------- the targets and add-back (stage 4)

@pytest.mark.parametrize("field,good,low,high", [
    ("calorie_target_kcal", 2200, 799, 10_001),
    ("protein_target_g", 150, 0, 2_501),  # macros-and-asking.md, decision 3: 1 to 2,500 g, 1 to 1,111 g of fat
    ("carbs_target_g", 250, 0, 2_501),
    ("fat_target_g", 70, 0, 1_112),
    ("target_sessions_per_week", 4, -1, 15),
    ("target_cardio_minutes_per_week", 150, -1, 3_001),
])
def test_each_target_in_its_range_whole_and_clearable(user, field, good, low, high):
    r = services.update_settings(user.id, {field: good}, "claude")
    assert r["changed"] == [field] and getattr(stored(user.id), field) == good and f"{good:,}" in r["summary"]
    for bad in (low, high, good + 0.5, "lots", True):
        assert services.update_settings(user.id, {field: bad}, "web")["error"] == "invalid_field", bad
    assert getattr(stored(user.id), field) == good
    cleared = services.update_settings(user.id, {field: None}, "web")
    assert cleared["changed"] == [field] and getattr(stored(user.id), field) is None and "cleared" in cleared["summary"]
    assert services.update_settings(user.id, {field: str(good)}, "web")["changed"] == [field]   # a form's text


def test_add_back_takes_a_bool_or_the_webs_form_values(user):
    assert services.update_settings(user.id, {"add_back_exercise_kcal": True}, "claude")["changed"] == \
        ["add_back_exercise_kcal"]
    assert stored(user.id).add_back_exercise_kcal is True
    assert services.update_settings(user.id, {"add_back_exercise_kcal": "on"}, "web")["changed"] == []
    off = services.update_settings(user.id, {"add_back_exercise_kcal": "0"}, "web")
    assert off["changed"] == ["add_back_exercise_kcal"] and "no longer added back" in off["summary"]
    for bad in ("maybe", 2, None, ["on"]):
        assert services.update_settings(user.id, {"add_back_exercise_kcal": bad}, "web")["error"] == "invalid_field"


def test_the_summary_names_every_change_and_the_switch_is_still_refused(user):
    r = services.update_settings(user.id, {"time_zone": "Asia/Tokyo", "calorie_target_kcal": 2000,
                                           "target_sessions_per_week": 3}, "claude")
    assert r["changed"] == ["time_zone", "calorie_target_kcal", "target_sessions_per_week"]
    assert r["summary"].startswith("Time zone set to Asia/Tokyo. Calorie target set to 2,000 kcal a day. "
                                   "Weekly sessions target set to 3.")
    assert set(r) == KEYS
    both = services.update_settings(user.id, {"calorie_target_kcal": 2100, "claude_can": "log_delete"}, "claude")
    assert both["error"] == "not_allowed" and stored(user.id).calorie_target_kcal == 2000
    assert services.whoami(user.id)["targets"] == {"calorie_target_kcal": 2000, "protein_target_g": None,
                                                   "carbs_target_g": None, "fat_target_g": None,
                                                   "target_sessions_per_week": 3,
                                                   "target_cardio_minutes_per_week": None}


# ---------------------------------------------------------------- the daily goals in grams (macros-and-asking.md, P3)

GOALS = ("protein_target_g", "carbs_target_g", "fat_target_g")


@pytest.mark.parametrize("field,lowest,highest", [("protein_target_g", 1, 2_500), ("carbs_target_g", 1, 2_500),
                                                  ("fat_target_g", 1, 1_111)])
def test_each_daily_goal_takes_its_ends_and_refuses_past_them_in_grams(user, field, lowest, highest):
    for good in (lowest, highest):
        assert services.update_settings(user.id, {field: good}, "claude")["changed"] == [field]
        assert getattr(stored(user.id), field) == good
    for bad in (lowest - 1, highest + 1, -5):
        r = services.update_settings(user.id, {field: bad}, "claude")
        assert r["error"] == "invalid_field" and r["message"] == f"{field} {bad} is outside 1 to {highest:,}."
        assert r["fix"] == f"Give {field} as a whole number from 1 to {highest:,}."
    whole = services.update_settings(user.id, {field: 150.5}, "claude")
    assert whole["message"] == f"{field} must be a whole number, not 150.5."
    assert getattr(stored(user.id), field) == highest


def test_the_summary_names_each_goal_set_and_cleared_and_whoami_and_get_data_carry_them(user):
    r = services.update_settings(user.id, {"protein_target_g": 150, "carbs_target_g": 2_500, "fat_target_g": 70},
                                 "claude")
    assert r["changed"] == list(GOALS) and set(r) == KEYS
    assert r["summary"].startswith("Protein target set to 150 g a day. Carbs target set to 2,500 g a day. "
                                   "Fat target set to 70 g a day. Today is ")
    targets = {"calorie_target_kcal": None, "protein_target_g": 150, "carbs_target_g": 2_500, "fat_target_g": 70,
               "target_sessions_per_week": None, "target_cardio_minutes_per_week": None}
    assert services.whoami(user.id)["targets"] == targets
    assert services.what_is_logged(user.id)["targets"] == targets
    assert services.get_data(user.id, {"area": "food"})["targets"] == targets
    cleared = services.update_settings(user.id, {"protein_target_g": None, "fat_target_g": ""}, "web")
    assert cleared["changed"] == ["protein_target_g", "fat_target_g"]
    assert cleared["summary"].startswith("Protein target cleared. Fat target cleared. Today is ")
    row = stored(user.id)
    assert (row.protein_target_g, row.carbs_target_g, row.fat_target_g) == (None, 2_500, None)
    again = services.update_settings(user.id, {"carbs_target_g": "2500"}, "web")  # a form's text, already set
    assert again["changed"] == [] and "Nothing changed" in again["summary"]
    for summary in (r["summary"], cleared["summary"]):
        assert tr.check(summary, tr.SUMMARY) == [], summary


def test_an_unknown_field_and_nothing_given_name_the_three_goals(user):
    names = ("calorie_target_kcal, protein_target_g, carbs_target_g, fat_target_g, target_sessions_per_week")
    assert names in services.update_settings(user.id, {"protein_g": 150}, "claude")["fix"]
    assert names in services.update_settings(user.id, {}, "claude")["fix"]


@pytest.mark.parametrize("kind, value, column, says", [
    ("protein", 150, "protein_target_g", "150 g of protein a day or more"),
    ("carbs", 150, "carbs_target_g", "150 g of carbs a day or more"),
    ("fat", 150, "fat_target_g", "150 g of fat a day or more"),
    ("calories", 2200, "calorie_target_kcal", "2,200 kcal a day or less")])
def test_set_goal_keeps_a_daily_macro_sent_as_a_kind_as_the_amount_update_settings_sets(user, kind, value, column, says):
    today = users.today_for(stored(user.id))
    r = services.set_goal(user.id, {"kind": kind, "target_value": value, "target_date": (today + timedelta(days=30)).isoformat()},
                          "claude")
    assert (r["shape"], r["amount"]["value"], r["amount"]["was"], r["amount"]["says"]) == ("amount", value, None, says)
    assert r["saved"] == f"Saved: {says}, from {formatting.day(today, today)}." and "goal" not in r and "progress" not in r
    assert r["warnings"] == ["target_date was ignored: an amount is kept to every day or week, so it has no date."]
    assert getattr(stored(user.id), column) == value
    assert tr.check(r["saved"], tr.CLAUDE) == [] and tr.check(r["warnings"][0], tr.CLAUDE) == []
    out = services.set_goal(user.id, {"kind": kind, "target_value": 150_000}, "claude")  # out of its range: refused, and nothing moves
    assert (out["error"], out["field"]) == ("invalid_field", "target_value") and getattr(stored(user.id), column) == value


def test_update_settings_words_name_the_daily_grams_and_keep_the_text_rules(http):
    from tests.test_mcp import registered_tools
    tool = registered_tools(http)["update_settings"]
    assert "The targets: daily calories, daily grams of protein, carbs and fat, sessions a week" in tool["description"]
    props = tool["inputSchema"]["properties"]
    assert [props[f]["description"] for f in GOALS] == [
        "The daily protein target in grams, 1 to 2,500. null clears it.",
        "The daily carbs target in grams, 1 to 2,500. null clears it.",
        "The daily fat target in grams, 1 to 1,111. null clears it."]
    for text in (tool["description"], *(props[f]["description"] for f in GOALS)):
        assert tr.check(text, tr.CLAUDE) == [], text


def test_through_the_function_a_goal_sent_null_is_cleared_and_one_left_out_is_kept(http):
    from tests.conftest import sign, whoami as who
    from tests.test_mcp import ok
    token = sign()
    who(http, token)
    set_ = ok(http, token, "update_settings", {"protein_target_g": 150, "carbs_target_g": 200, "fat_target_g": 60})
    assert set_["changed"] == list(GOALS)
    cleared = ok(http, token, "update_settings", {"protein_target_g": None})
    assert cleared["changed"] == ["protein_target_g"] and cleared["summary"].startswith("Protein target cleared.")
    assert who(http, token)["targets"] == {"calorie_target_kcal": None, "protein_target_g": None,
                                               "carbs_target_g": 200, "fat_target_g": 60,
                                               "target_sessions_per_week": None,
                                               "target_cardio_minutes_per_week": None}
