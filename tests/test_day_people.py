"""Kinds of day, the targets a day had and the maintenance estimate over whole days of food, for people whose records differ
(contract figures-phase-1, E and 1h). Every store switched, synthetic data, no network."""
from datetime import datetime, timedelta, timezone

import pytest

from app import day_rules, metrics, services, shapes
from app.services import day_facts, page_reads
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, ok, person  # noqa: F401 - fixtures

WINDOW = range(metrics.MAINTENANCE_DAYS)


def say(uid, state, *days, about=None):
    for n in days:
        ok(day_facts.log_day(uid, {"state": state, "date": ago(n).isoformat(), **({"about": about} if about else {})}, "claude"))


def eat(diary, days, kcal=2500, less=(), little=900):
    for n in days:
        diary.eat(ago(n), little if n in less else kcal)


def steady(diary, kg=80.0):
    """Weigh-ins that hold one weight, so the estimate is the average eaten."""
    for n in (0, 7, 14, 21, 27):
        diary.weigh(ago(n), kg)
    diary.save()


def trends(uid):
    return ok(services.get_trends(uid))


def weekend(n, *, day=(5, 6)):
    return ago(n).weekday() in day


# ---------------------------------------------------------------- 1h: whole days of food

@pytest.mark.parametrize("part_on", [(6,), (5, 6)], ids=["one a week", "two a week"])
def test_maintenance_is_within_60_kcal_with_part_days_marked(diary, part_on):
    part = [n for n in range(28) if weekend(n, day=part_on)]
    eat(diary, range(28), less=part)
    steady(diary)
    before = trends(diary.uid)["maintenance"]["kcal"]
    assert before < 2500 - 60 * 3  # what a half-logged day does to it when nothing is said
    say(diary.uid, "part", *part)
    out = trends(diary.uid)
    assert abs(out["maintenance"]["kcal"] - 2500) <= 60
    assert out["maintenance"]["days_logged"] == 20 - len([n for n in part if n in WINDOW])  # and today is not over
    left, today = out["maintenance"]["left_out"]
    assert today == {"why": "not over yet", "days": [DAY.isoformat()]}
    assert left["why"] == "only part logged" and left["days"] == sorted(ago(n).isoformat() for n in part if n in WINDOW)
    assert "only part logged; today, not over yet." in out["summary"] and "never one said to be only part" in out["how"]


def test_a_person_who_says_nothing_has_the_estimate_and_the_words_they_had(diary):
    eat(diary, range(20))
    steady(diary)
    out = trends(diary.uid)
    assert out["maintenance"]["days_logged"] == 19 and [x["why"] for x in out["maintenance"]["left_out"]] == ["not over yet"]
    assert "from 19 logged days of the last 21." in out["summary"] and "never one said" not in out["how"]


def test_under_14_there_is_no_figure_and_the_days_left_out_and_how_many_more_are_named(diary):
    eat(diary, range(16))
    steady(diary)
    say(diary.uid, "part", 1, 4, 9)
    out = trends(diary.uid)
    assert out["maintenance"] is None
    assert out["maintenance_note"] == (
        "Needs 14 days of food that count in the last 21, and 12 do: 2 more. Left out: Tue 8 Dec, Sun 13 Dec and Wed 16 Dec, "
        "only part logged; today, not over yet.")
    assert "Maintenance: needs 14 days of food that count" in out["summary"]


def test_in_a_week_said_whole_the_unsaid_days_are_left_out_and_said(diary):
    eat(diary, range(16))
    steady(diary)
    say(diary.uid, "all", 4, 5, 6, 7, about="food")  # Thu 10 to Sun 13 Dec: 4 whole days of their week
    note = trends(diary.uid)["maintenance_note"]
    assert note.endswith("and 12 do: 2 more. Left out: Mon 7 Dec, Tue 8 Dec and Wed 9 Dec, not said to be whole; today, not "
                         "over yet.")


def test_all_with_no_food_is_left_out_as_not_known_and_nothing_eaten_counts_as_0(diary):
    eat(diary, [n for n in range(17) if n not in (3, 5)])
    steady(diary)
    assert trends(diary.uid)["maintenance"]["days_logged"] == 14
    say(diary.uid, "nothing", 3)
    say(diary.uid, "all", 5, about="food")
    out = trends(diary.uid)["maintenance"]
    assert out["days_logged"] == 15 and out["intake_avg_kcal"] == round(14 * 2500 / 15)
    assert out["left_out"] == [{"why": "nothing logged", "days": [ago(5).isoformat()]},
                               {"why": "not over yet", "days": [DAY.isoformat()]}]


def test_the_days_counted_are_the_shared_rules(diary):
    logged = [n for n in range(28) if n % 9]
    eat(diary, logged)
    steady(diary)
    states = {n: ("all", "part", "nothing")[n % 3] for n in range(0, 28, 2)}
    for n, state in states.items():
        say(diary.uid, state, n, about="food")
    want = day_rules.food_days({ago(n) for n in logged}, {ago(n): state for n, state in states.items()})
    out = trends(diary.uid)
    counted = len([d for d in want if d >= ago(20)])
    assert (out["maintenance"] or {}).get("days_logged", counted) == counted
    assert out["maintenance"] is not None or f"and {counted} do" in out["maintenance_note"]


# ---------------------------------------------------------------- the twelve

def everything(d):
    eat(d, range(60)), [d.lift(ago(n), ("Back Squat", 100, 5)) for n in range(0, 60, 2)]
    say(d.uid, "rest", *range(1, 21, 2)), say(d.uid, "all", *range(20), about="food")


def forgets_workouts(d):
    [d.lift(ago(n), ("Back Squat", 100, 5)) for n in range(0, 60, 2) if n % 3]
    say(d.uid, "missed", 6), say(d.uid, "trained", 12)


def never_says(d):
    eat(d, range(40))


def half_weekends(d):
    eat(d, range(40), less=[n for n in range(40) if weekend(n)])
    say(d.uid, "part", *[n for n in range(28) if weekend(n)])


def two_weeks_off(d):
    eat(d, [*range(5), *range(19, 60)]), say(d.uid, "rest", 1, 20)


def five_months_off(d):
    eat(d, [*range(4), *range(154, 200)]), say(d.uid, "all", 1, 160, about="food")


def one_entry(d):
    d.eat(ago(0), 500)


def ten_years(d):
    eat(d, range(0, 3650, 5)), say(d.uid, "rest", *range(0, 700, 70))


def in_pounds(d):
    ok(services.update_settings(d.uid, {"weight_unit": "lb"}, "web"))
    eat(d, range(20)), say(d.uid, "part", 2)


def crosses_zones(d):
    eat(d, range(20)), say(d.uid, "rest", 0, 3)
    ok(services.update_settings(d.uid, {"time_zone": "Pacific/Honolulu"}, "web"))


def imported(d):
    for n in range(40):
        d.eat(ago(n), 2000).logged_by = "import"
    say(d.uid, "all", 3, about="food")


def nothing(d):
    pass


PEOPLE = (everything, forgets_workouts, never_says, half_weekends, two_weeks_off, five_months_off, one_entry, ten_years,
          in_pounds, crosses_zones, imported, nothing)


@pytest.mark.parametrize("who", PEOPLE, ids=lambda who: who.__name__)
def test_every_read_of_every_person_says_the_same_days(diary, switched, who):
    who(diary)
    steady(diary) if who is not nothing else None
    if who is crosses_zones:  # the hour their day is not DAY yet: the entries of DAY are of a day to come
        switched[1][0] = datetime(DAY.year, DAY.month, DAY.day, 5, tzinfo=timezone.utc)
    uid = diary.uid
    logged = [f for day in ok(services.get_log(uid, days=14, climbs=True))["days"] for f in day.get("kind_of_day", ())]
    data = ok(services.get_data(uid, {"area": "days_said", "limit": 300, "from_date": ago(700).isoformat()}))
    kept = {(row[data["columns"].index("date")], row[data["columns"].index("about")]) for row in data["rows"]}
    assert {(f["date"], f["about"]) for f in logged} <= kept
    said, missed = page_reads.asked(uid, ["kind of day"], "all", None)
    assert missed == []
    words = str(page_reads.answer(uid, said))
    if who in (never_says, one_entry, nothing):
        assert not kept and "No days said yet" in words
        assert all("kind_of_day" not in day for day in ok(services.get_log(uid, days=14))["days"])
    else:
        assert kept and "Nothing said of the other" in words
    out = trends(uid)
    if out["maintenance"] is None:
        assert out["maintenance_note"] and "None" not in out["maintenance_note"]


def test_a_day_of_nothing_said_is_never_read_as_a_missed_workout(diary):
    forgets_workouts(diary)
    diary.save()
    said, _ = page_reads.asked(diary.uid, ["missed workouts"], "4w", None)
    words = str(page_reads.answer(diary.uid, said))
    assert "missed workout on 1 day" in words and "Nothing said of the other 26 days" in words


@pytest.mark.parametrize("word", ("kind of day", *shapes.finds()))
def test_every_word_for_a_kind_of_day_finds_the_days_said(diary, word):
    say(diary.uid, "rest", 2)
    said, missed = page_reads.asked(diary.uid, [word], None, None)
    assert missed == [] and [w.name for w in said.wants] == ["days-said"]


def test_one_day_of_the_page_says_what_was_said_or_that_nothing_was(diary):
    say(diary.uid, "rest", 2)
    diary.lift(ago(2), ("Back Squat", 100, 5))
    diary.save()

    def day(n):
        ask, missed = page_reads.asked(diary.uid, [f"days-said:{ago(n)}"], None, None)
        assert missed == []
        return str(page_reads.answer(diary.uid, ask))
    assert "Rest day. Training is logged that day, so it counts as a training day, not as rest." in day(2)
    assert "Nothing said of Mon 14 Dec." in day(3)
