"""Every sum by muscle counts a person's own lift by what it works (rules.works), and says when that is an estimate. Synthetic data
only; no network; the clock is frozen."""
from datetime import timedelta

import pytest

from app import db, details, services
from app.models import User
from app.services import areas, exercises_own as own_ex
from tests.test_pieces_areas import Diary, ago
from tests.test_pieces_reads import said
from tests.test_pieces_review import figures  # noqa: F401 - a fixture
from tests.test_rebirth_memory import DAY, ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

FLY, ROW = "Zorbo Fly", "Yorb Row"
ONE = "Which muscles Zorbo Fly works is estimated by your AI."
SETS, VOLUME = {"sets": ["sum"]}, {"volume_kg": ["sum"]}


def by(uid, *groups, totals=SETS, **more) -> dict:
    return ok(services.get_data(uid, {"area": "lift_sets", "from_date": ago(20).isoformat(), "to_date": DAY.isoformat(),
                                      "group_by": list(groups), "totals": totals, **more}))


def table(out) -> dict:
    """{a group: its other cells by their columns}."""
    names = [c["name"] if isinstance(c, dict) else c for c in out["columns"]]
    return {row[0]: dict(zip(names[1:], row[1:])) for row in out["rows"]}


def whole(out) -> dict:
    return dict(zip([c["name"] if isinstance(c, dict) else c for c in out["totals"]["columns"]], out["totals"]["values"]))


def give(uid, name, main, also=None, given="estimate"):
    ok(own_ex.set_muscles(uid, name, main, also, given, over=True))


@pytest.fixture
def week(figures):  # noqa: F811
    """3 sets of a lift of their own, which their assistant worked out, and 4 of bench press."""
    diary = Diary(figures.uid)
    diary.mine(FLY)
    diary.lift(ago(3), *[(FLY, 10, 10)] * 3, *[("Bench Press", 60, 5)] * 4)
    diary.save()
    give(figures.uid, FLY, ["chest"], ["shoulders"])
    figures.diary = diary
    return figures


def test_sets_of_their_own_lift_count_for_its_muscles_and_the_estimate_is_said(week):
    held = table(by(week.uid, "muscle"))
    assert held == {"chest": {"sets_sum": 7, "sets_sum_estimated": 3}, "shoulders": {"sets_sum": 3.5, "sets_sum_estimated": 1.5},
                    "triceps": {"sets_sum": 2, "sets_sum_estimated": 0}}
    assert table(by(week.uid, "muscle", totals=VOLUME))["shoulders"] == {"volume_kg_sum": 750, "volume_kg_sum_estimated": 150}
    assert table(by(week.uid, "region")) == {"upper": {"sets_sum": 7, "sets_sum_estimated": 3}}
    of_each = ok(services.get_data(week.uid, {"area": "lift_sets", "from_date": ago(20).isoformat(), "to_date": DAY.isoformat(),
                                              "fields": ["exercise", "muscle", "region"]}))
    assert {tuple(row) for row in of_each["rows"]} == {(FLY, "chest", "upper"), ("Bench Press", "chest", "upper")}
    for narrowed in ({"muscle": "chest"}, {"region": "upper"}):
        assert whole(by(week.uid, filters=narrowed)) == {"sets_sum": 7, "sets_sum_estimated": 3}, narrowed


def test_a_total_of_all_sets_holds_no_estimate(week):
    """The sets are what the person did: only the muscle they stand under is worked out."""
    assert whole(by(week.uid)) == {"sets_sum": 7}
    assert whole(by(week.uid, "muscle")) == {"sets_sum": 7, "sets_sum_estimated": 0}
    assert table(by(week.uid, "exercise")) == {FLY: {"sets_sum": 3}, "Bench Press": {"sets_sum": 4}}


def test_what_the_person_said_or_the_listed_lift_works_is_no_estimate_and_moves_past_sets(week):
    give(week.uid, FLY, ["triceps"], given="said")
    assert table(by(week.uid, "muscle")) == {"triceps": {"sets_sum": 5}, "chest": {"sets_sum": 4}, "shoulders": {"sets_sum": 2}}
    assert "estimated" not in said(week("muscles"))
    give(week.uid, FLY, ["triceps"])
    ok(own_ex.link(week.uid, FLY, "Back Squat"))
    held = table(by(week.uid, "muscle"))
    assert held["quadriceps"] == {"sets_sum": 3} and held["triceps"] == {"sets_sum": 2}
    assert "estimated" not in said(week("muscles"))


def test_every_answer_by_muscle_says_the_same_figure(week):
    with db.new_session() as s:
        muscles = areas.areas(s, s.get(User, week.uid), ago(20), DAY, today=DAY)["muscles"]
    held = {name: cells["sets_sum"] for name, cells in table(by(week.uid, "muscle")).items()}
    assert {name: n for name, n in muscles.items() if n} == held == {"chest": 7, "shoulders": 3.5, "triceps": 2}
    for show in ("muscles", "body", "chest area", "trends"):
        assert "chest 7, shoulders 3.5, triceps 2." in said(week(show)), show
    assert "Chest: 7 sets, 56%. Shoulders: 3.5 sets, 28%. Triceps: 2 sets, 16%." in said(week("sets by muscle"))


@pytest.mark.parametrize("show, link", [("muscles", "muscles"), ("sets by muscle", "sets~muscle"), ("volume by muscle", "volume~muscle"),
                                        ("body", "body"), ("chest area", "area:chest"), ("trends", "trends")])
def test_each_sum_by_muscle_says_once_which_lift_is_an_estimate(week, show, link):
    assert said(week(show)).count(ONE) == 1
    assert week.page(f"show={link}").count(ONE) == 1


def test_two_lifts_share_1_sentence_and_one_that_was_not_done_is_in_none(week):
    diary = week.diary
    diary.mine(ROW)
    diary.mine("Plim Press")
    diary.lift(ago(2), (ROW, 40, 8))
    diary.save()
    give(week.uid, ROW, ["lats"])
    give(week.uid, "Plim Press", ["triceps"])
    assert "Which muscles Zorbo Fly and Yorb Row work is estimated by your AI." in said(week("muscles"))
    assert "Plim Press" not in said(week("muscles"))


def test_the_days_since_a_muscle_count_their_own_lift(week):
    diary = week.diary
    diary.lift(ago(5), (FLY, 10, 10))
    diary.lift(ago(1), (FLY, 10, 10))
    diary.save()
    assert "Chest: 1 day, last on 16 Dec." in said(week("muscles~days-since"))


def test_the_sets_near_failure_say_it_too_and_only_of_a_lift_they_count(week):
    diary = week.diary
    diary.mine(ROW)
    done = diary.lift(ago(2), (FLY, 10, 10), ("Bench Press", 60, 5), (ROW, 40, 8))
    for row, told in zip(done.sets, ({"reps_left": 1}, {"reps_left": 1}, {"warm_up": True})):
        row.details = details.dump(told)
    diary.save()
    give(week.uid, ROW, ["lats"])
    for show in ("sets~near-failure", "sets~near-failure:chest"):
        assert said(week(show)).count(ONE) == 1, show
        assert week.page(f"show={show}").count(ONE) == 1, show
    assert "estimated by your AI" not in said(week("sets~near-failure:legs"))


def test_a_goal_of_their_own_lift_rides_with_the_muscles_it_works(week):
    goal = ok(services.set_goal(week.uid, {"kind": "lift", "exercise": FLY, "target_value": 20,
                                           "target_date": (DAY + timedelta(days=60)).isoformat()}, "web"))["id"]
    rode = {str(narrowed): [g["goal_id"] for g in by(week.uid, filters=narrowed)["goals"]] for narrowed in (
        {"muscle": "chest"}, {"muscle": "lats"}, {"region": "upper"}, {"region": "lower"})}
    assert list(rode.values()) == [[goal], [], [goal], []], rode
