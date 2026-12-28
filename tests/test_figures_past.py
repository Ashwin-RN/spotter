"""Looking back (the figures rebuild, piece 1f): a period that ended before today has the goals and the bests of its last day,
for each kind of goal and for one renamed, given another target, closed, opened again and made since. The answer of the past is
set against the answer that was given on that day itself. Made-up records in the switched stores. No network."""
import json
import re
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app import db, fitness_store, formatting, pieces, rules
from app.models import Exercise, User
from app.services import exercises_own, goals, page_reads
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, ok, person  # noqa: F401 - fixtures

START, JUNE = date(2026, 5, 1), date(2026, 6, 30)
PERIOD = (date(2026, 6, 1), JUNE)


@pytest.fixture
def clock(monkeypatch):
    """clock(day): what every service takes for today, and the time a write is stamped with."""
    def at(day):
        monkeypatch.setattr("app.users.today_for", lambda user, *a: day)
        now = datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc)
        monkeypatch.setattr(db, "utcnow", lambda: now)
    return at


def says(uid, *show, on=None, over=None) -> list[str]:
    wanted, missed = page_reads.asked(uid, list(show), over, on)
    assert not missed, missed
    return [x for r in page_reads.answer(uid, wanted)["results"] for x in r["says"]]


def fill(diary, first, last, better=0.0):
    """Every kind of goal's own figures, each second day from first to last. better: how far along."""
    day, n = first, 0
    while day <= last:
        diary.lift(day, ("Bench Press", 60 + better + n // 4, 5))
        diary.weigh(day, 82 - better / 4 - n / 20)
        diary.measure(day, "waist", 90 - better / 4 - n / 20)
        diary.cardio(day, "Outdoor Run", 30 - better / 10 - n / 20, 5)
        day, n = day + timedelta(days=2), n + 1
    diary.save()


KINDS = {"bench": {"kind": "lift", "exercise": "Bench Press", "target_value": 85},
         "weight": {"kind": "bodyweight", "target_value": 80.5},
         "waist": {"kind": "measurement", "measurement_kind": "waist", "target_value": 86},
         "run": {"kind": "cardio_best", "exercise": "Outdoor Run", "distance_km": 5, "target_value": 27}}


def since(diary, clock, change):
    """The same person half a year on: better at everything, with what change does to their goals in August."""
    clock(date(2026, 8, 10))
    change()
    fill(diary, date(2026, 7, 1), DAY, 40)
    clock(DAY)


def set_goals(diary, clock, kinds=KINDS):
    clock(START)
    fill(diary, START - timedelta(days=9), START)
    return {name: ok(goals.set_goal(diary.uid, {**sent, "target_date": "2026-09-01"}, "web"))["id"] for name, sent in kinds.items()}


CHANGES = {
    "nothing": lambda uid, ids: None,
    "another target": lambda uid, ids: [ok(goals.set_goal(uid, {"goal_id": n, "target_value": KINDS[k]["target_value"] + (
        5 if k == "bench" else -1)}, "web")) for k, n in ids.items()],
    "another date": lambda uid, ids: [ok(goals.set_goal(uid, {"goal_id": n, "target_date": "2027-02-01"}, "web")) for n in ids.values()],
    "closed": lambda uid, ids: [ok(goals.set_goal(uid, {"goal_id": n, "status": "hit"}, "web")) for n in ids.values()],
    "dropped, opened again and moved": lambda uid, ids: [ok(goals.set_goal(uid, {"goal_id": n, **sent}, "web")) for n in ids.values()
                                                         for sent in ({"status": "dropped"}, {"status": "open"},
                                                                      {"target_date": "2027-02-01"})],
    "renamed": lambda uid, ids: [ok(goals.set_goal(uid, {"goal_id": n, "text": "for my brother"}, "web")) for n in ids.values()],
    "more made": lambda uid, ids: [ok(goals.set_goal(uid, {**KINDS["weight"], "target_value": 75, "target_date": "2027-01-15"}, "web"))],
}


def in_the_past(text: str) -> str:
    """What was said on the day itself, as it is said later."""
    if text.startswith(("Going by", "Too early", "Too far", "Nothing logged since")):  # when it may be reached: said of then
        text = f"As of Tue 30 Jun: {text[0].lower()}{text[1:]}"
    return (text.replace("Reached.", "Reached by 30 Jun.").replace(" now against", " then against").replace(" now.", " on 30 Jun.")
            .replace(" now, from", " then, from").replace("At the pace so far it", "At the pace up to then it")
            .replace("plan line today", "plan line that day").replace("Best set ever", "Best set by 30 Jun")
            .replace("open goals, the", "open goals on 30 Jun, the").replace("Where it stands", "Where it stood on 30 Jun"))


def later(was: list[str]) -> list[str]:
    """All that was said on the day itself, as it is said later: without what a goal is changed by, which only today has."""
    return [in_the_past(x) for x in was if not re.fullmatch(r"To change it: goal_id [0-9]+, revision [0-9]+\.", x)]


@pytest.mark.parametrize("change", CHANGES)
def test_june_is_said_in_december_as_it_was_said_in_june(diary, clock, change):
    ids = set_goals(diary, clock)
    fill(diary, START + timedelta(days=1), JUNE, 2)
    clock(JUNE)
    shows = (["goals"], *([f"goal:{n}"] for n in ids.values()), ["bench"], ["weight"], ["waist"])
    then = [says(diary.uid, *show, on=PERIOD) for show in shows]
    since(diary, clock, lambda: CHANGES[change](diary.uid, ids))
    for show, was in zip(shows, then):
        assert says(diary.uid, *show, on=PERIOD) == later(was), show


def test_a_goal_reached_since_was_not_reached_then_and_one_reached_by_then_was(diary, clock):
    ids = set_goals(diary, clock, {"bench": KINDS["bench"], "weight": {"kind": "bodyweight", "target_value": 81.5}})
    fill(diary, START + timedelta(days=1), JUNE, 2)
    since(diary, clock, lambda: None)
    assert "Reached." in says(diary.uid, f"goal:{ids['bench']}")
    held = says(diary.uid, f"goal:{ids['bench']}", on=PERIOD)
    assert not any("Reached" in x for x in held) and any("left, from" in x and "on 30 Jun." in x for x in held)
    assert "Reached by 30 Jun." in says(diary.uid, f"goal:{ids['weight']}", on=PERIOD)


def test_a_goal_closed_by_then_is_closed_with_its_day_whatever_came_after(diary, clock):
    ids = set_goals(diary, clock, {"waist": KINDS["waist"], "weight": KINDS["weight"]})
    clock(date(2026, 6, 20))
    ok(goals.set_goal(diary.uid, {"goal_id": ids["waist"], "status": "dropped"}, "web"))
    since(diary, clock, lambda: ok(goals.set_goal(diary.uid, {"goal_id": ids["waist"], "status": "open", "target_date": "2027-02-01"}, "web")))
    assert "Waist 86 cm: dropped on Sat 20 Jun." in says(diary.uid, f"goal:{ids['waist']}", on=PERIOD)
    assert says(diary.uid, "goals", on=PERIOD)[0].startswith("1 open goal on 30 Jun")
    assert "closed" not in " ".join(says(diary.uid, f"goal:{ids['waist']}"))


def test_a_goal_made_since_is_no_part_of_it_and_says_so(diary, clock):
    set_goals(diary, clock, {})
    fill(diary, START, JUNE)
    clock(date(2026, 8, 10))
    made = ok(goals.set_goal(diary.uid, {**KINDS["weight"], "target_value": 75, "target_date": "2027-01-15"}, "web"))["id"]
    clock(DAY)
    assert says(diary.uid, f"goal:{made}", on=PERIOD) == ["This goal was set after 30 Jun."]
    assert "Body weight 75" not in " ".join(says(diary.uid, "weight", on=PERIOD) + says(diary.uid, "goals", on=PERIOD))


def test_a_goal_is_found_by_what_was_open_then(diary, clock):
    """Closed in August, so of today's goals no "goal bench" is left. In June there was one."""
    ids = set_goals(diary, clock, {"bench": KINDS["bench"]})
    fill(diary, START + timedelta(days=1), JUNE)
    since(diary, clock, lambda: ok(goals.set_goal(diary.uid, {"goal_id": ids["bench"], "status": "hit"}, "web")))
    wanted, missed = page_reads.asked(diary.uid, ["goal bench"], None, PERIOD)
    assert not missed and [pieces.link_name(w) for w in wanted.wants] == [f"goal:{ids['bench']}"]


def test_a_goal_has_the_name_its_exercise_had_then(diary, clock):
    clock(START)
    diary.mine("Zorb Press")
    diary.lift(START, ("Zorb Press", 50, 5))
    diary.save()
    goal = ok(goals.set_goal(diary.uid, {"kind": "lift", "exercise": "Zorb Press", "target_value": 100, "target_date": "2026-09-01"},
                             "web"))["id"]
    clock(date(2026, 8, 10))
    ok(exercises_own.rename(diary.uid, diary.ids["Zorb Press"], "Orb Press", "web"))
    clock(DAY)
    assert says(diary.uid, f"goal:{goal}", on=PERIOD)[0].startswith("Zorb Press 100 kg by Tue 1 Sep")
    assert says(diary.uid, f"goal:{goal}")[0].startswith("Orb Press 100 kg by Tue 1 Sep")


def test_a_best_set_is_the_best_by_then(diary, clock):
    clock(DAY)
    fill(diary, START, JUNE)
    diary.lift(ago(10), ("Bench Press", 120, 5))
    diary.save()
    [june] = [x for x in says(diary.uid, "bench", on=PERIOD) if x.startswith("Best set")]
    assert june.startswith("Best set by 30 Jun: ") and "120" not in june
    assert any(x.startswith("Best set ever: 120 kg") or "120 kg" in x for x in says(diary.uid, "bench") if x.startswith("Best set"))


def test_a_period_that_ends_today_is_todays(diary, clock):
    ids = set_goals(diary, clock)
    since(diary, clock, lambda: None)
    for n in ids.values():
        assert says(diary.uid, f"goal:{n}", on=(ago(30), DAY))[0] == says(diary.uid, f"goal:{n}")[0]
    assert any(x.startswith("Best set ever") for x in says(diary.uid, "bench", on=(ago(30), DAY)))


def test_a_goal_undone_since_is_put_back_through_both_changes(diary, clock):
    from app.services import entries
    ids = set_goals(diary, clock, {"weight": KINDS["weight"]})
    fill(diary, START + timedelta(days=1), JUNE)
    clock(JUNE)
    was = says(diary.uid, f"goal:{ids['weight']}", on=PERIOD)

    def change():
        ok(goals.set_goal(diary.uid, {"goal_id": ids["weight"], "target_value": 79}, "web"))
        ok(goals.set_goal(diary.uid, {"goal_id": ids["weight"], "target_value": 78}, "web"))
    since(diary, clock, change)
    assert says(diary.uid, f"goal:{ids['weight']}", on=PERIOD) == later(was)
