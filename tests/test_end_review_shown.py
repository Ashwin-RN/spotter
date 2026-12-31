"""What the end review of the figures rebuild found in what is shown and said (contracts figures-phase-1, -2 and -3): each fault as
the rule it broke."""
import html
import json
import re

import pytest

from app import agent_text, formatting, pieces, services, shapes, signed_in_web
from app.services import happened, page_reads
from tests.test_end_review_worked_out import said
from tests.test_pieces_areas import DAY, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_happened import ok as logged
from tests.test_reads_labels import lift, run
from tests.test_rebirth_memory import person, site  # noqa: F401 - fixtures
from tests.test_spells import clock  # noqa: F401 - a fixture
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def ok(answer: dict) -> dict:
    assert "error" not in answer, answer
    return answer


def named(uid, *texts) -> list[str]:
    ask, missed = page_reads.asked(uid, list(texts))
    assert not missed, missed
    return [pieces.link_name(want) for want in ask.wants]


def squats(diary, *kg) -> int:  # noqa: F811
    for n, weight in enumerate(kg):
        diary.lift(ago(3 * (len(kg) - n)), ("Back Squat", weight, 1))
    diary.save()
    return diary.uid


def test_a_goal_to_keep_is_read_on_an_earlier_day_as_it_stood(diary, clock):  # noqa: F811
    uid = squats(diary, 100, 100)
    clock(20)
    kept = ok(services.set_goal(uid, {"kind": "lift", "exercise": "Back Squat", "aim": "hold", "low": 60}, "web"))["id"]
    clock(2)
    ok(services.set_goal(uid, {"goal_id": kept, "low": 95}, "web"))
    clock(0)
    then, now = said(uid, f"goal:{kept}", on=(ago(15), ago(2 + 3))), said(uid, f"goal:{kept}")
    assert "must not go under 60 kg" in then and "set after" not in then and ": then 100 kg" in then
    assert "must not go under 95 kg" in now and ": now 100 kg" in now
    assert said(uid, f"goal:{kept}", on=(ago(40), ago(30))) == f"This goal was set after {then_day(ago(30))}."


def then_day(day) -> str:
    return f"{day.day} {day:%b}"


def test_goals_to_keep_are_open_goals_in_every_count_and_no_page_says_there_are_none(diary):  # noqa: F811
    uid = squats(diary, 100)
    ok(services.set_goal(uid, {"kind": "lift", "exercise": "Back Squat", "aim": "hold", "low": 95}, "web"))
    assert services.get_goals(uid)["summary"].startswith("1 open goal with limits: Back Squat must not go under 95 kg: now ")
    assert services.what_is_logged(uid)["summary"].endswith("1 open goal.")
    ok(services.set_goal(uid, {"kind": "bodyweight", "aim": "hold", "low": 70, "start_value": 80}, "web"))
    assert services.get_goals(uid)["summary"].startswith("2 open goals with limits: ")


def test_a_goal_to_keep_is_found_by_what_it_is_of_and_stands_with_it(diary):  # noqa: F811
    uid = squats(diary, 100)
    kept = ok(services.set_goal(uid, {"kind": "lift", "exercise": "Back Squat", "aim": "hold", "low": 95}, "web"))["id"]
    assert named(uid, "goal back squat") == named(uid, "goal Back Squat must not go under 95 kg") == [f"goal:{kept}"]
    results = page_reads.answer(uid, page_reads.asked(uid, ["back squat"])[0])["results"]
    assert "Back Squat must not go under 95 kg" in " ".join(text for result in results for text in result["says"])


@pytest.mark.parametrize("kind, sent, stored", [("lift", {"exercise": "Back Squat"}, 100.0), ("distance", {"exercise": "Outdoor Run"}, 10.0)])
def test_the_least_change_of_a_goal_is_as_high_on_a_chart_in_lb_and_miles(kind, sent, stored):
    """A steady line covers the same part of the height whatever unit it is drawn in."""
    limit = {"goal_id": 1, "label": "Steady", "kind": kind, "unit": "km" if kind == "distance" else "kg", "latest": stored, "kept": True, "widened": False,
             "start_date": ago(28).isoformat(), "ends": {"low": "the limit"},
             "line": "Steady.", "edges": {"low": stored * .99}, "path": {"first": ago(28).isoformat(), "breaks": [], "actual": [
                 {"date": ago(n).isoformat(), "value": stored * (1 if n % 2 else .995)} for n in range(28, 0, -7)]}}

    def height(units) -> float:
        drawing = str(signed_in_web.limit(limit, DAY, units, {"tag": "Kept", "stands": "Steady.", "now": None})["path"])
        dots = [down for _, down, *_ in json.loads(html.unescape(re.search(r'data-points="([^"]+)"', drawing)[1]))]
        return max(dots) - min(dots)
    metric, imperial = height(None), height(formatting.Units("lb", "mi"))
    assert 0 < metric and imperial < 1.6 * metric


@pytest.mark.parametrize("text, name", [
    ("first time steps over 10k", "steps~first-last:over-10000steps"), ("first time food over 3000", "food~first-last:over-3000kcal"),
    ("first time sleep over 8", "sleep~first-last:over-8h"), ("first time I ran 10k", "activity:run~first-last:from-10km"),
    ("first time energy over 8", "energy~first-last:over-8points"), ("first time squat over 100", "lift:back-squat~first-last:over-100kg"),
    ("first time food over 3k kcal", "food~first-last:over-3000kcal")])
def test_a_number_with_no_unit_is_in_the_unit_of_the_thing_it_is_asked_of(diary, text, name):  # noqa: F811
    diary.lift(ago(1), ("Back Squat", 100, 5))
    run(diary, 1, 10, 60)
    diary.save()
    assert named(diary.uid, text) == [name]


def test_the_first_time_of_a_score_is_answered(diary):  # noqa: F811
    for n, value in ((5, 6), (3, 9), (1, 7)):
        logged(happened.log(diary.uid, "number", {"date": ago(n).isoformat(), "about": "energy", "value": value}, "claude"))
    assert "on one day" in said(diary.uid, "first time energy over 8")


def test_what_was_worn_is_looked_for_where_it_was_said(diary):  # noqa: F811
    """A belt said of workouts alone, shoes of runs, and one word of both."""
    lift(diary, 3, ("Back Squat", 100, 5), gear=["Lifting belt", "Blue"])
    diary.save()
    assert named(diary.uid, "my gear") == ["workouts~gear"]
    assert [n.partition("-")[0] for n in named(diary.uid, "how often in my lifting belt gear")] == ["workouts~gear:lift"]
    run(diary, 2, 5, 30, gear=["Pegasus", "Blue"])
    diary.save()
    assert named(diary.uid, "my gear") == ["cardio~gear", "workouts~gear"]
    assert [n.rpartition("-")[0] for n in named(diary.uid, "km in the pegasus shoes")] == ["cardio~gear:cardio"]
    assert len(named(diary.uid, "how often in blue gear")) == 2


def test_with_nothing_said_the_question_is_of_the_last_thing_that_can_have_it(diary):  # noqa: F811
    diary.lift(ago(3), ("Back Squat", 100, 5))
    diary.save()
    assert named(diary.uid, "my shoes") == ["cardio~gear"]


def test_guide_names_every_topic_it_has():
    fix = agent_text.guide_answer({"topic": "nothing of the kind"}, None)["fix"]
    for word in (*shapes.in_use(), "climb"):
        assert re.search(rf"\b{word}\b", fix), word
    assert "of a day" not in agent_text.SHAPE_TOPICS


def test_no_page_says_there_are_no_open_goals_beside_one_to_keep(site, clock):  # noqa: F811
    client, _, uid, _ = site
    clock(0)
    ok(services.set_goal(uid, {"kind": "bodyweight", "aim": "hold", "low": 70, "start_value": 80}, "web"))
    assert "No open goals." not in client.get("/goals").text


# ================================================================ the second reader's points

def said_to_be(uid, about, word, first, last=None) -> int:
    return logged(happened.log(uid, "event", {"about": about, "word": word, "date": first.isoformat(), **(
        {"until": last.isoformat()} if last else {})}, "claude"))["id"]


def races(uid) -> list[int]:
    """Two races of their own names, one to come, and a trip."""
    return [said_to_be(uid, "race", "Oxford half", ago(200)), said_to_be(uid, "race", "Leeds 10k", ago(60)),
            said_to_be(uid, "race", "Bath half", ago(-30)), said_to_be(uid, "away", "Goa", ago(90), ago(80))]


def test_every_race_is_every_one_of_the_kind_whatever_each_was_called(diary, clock):  # noqa: F811
    for n in range(260):
        diary.weigh(ago(n), 80 + (n % 3) / 10)
    uid = diary.save().uid
    races(uid)
    clock(0)
    assert "It has happened twice" in said(uid, "weight around every race")


def test_a_race_that_was_comes_before_one_that_is_to_come(diary, clock):  # noqa: F811
    for n in range(260):
        diary.weigh(ago(n), 80 + (n % 3) / 10)
    uid = diary.save().uid
    oxford, leeds, bath, trip = races(uid)
    clock(0)
    assert named(uid, "weight around my race") == [f"weight~around:event-{leeds}"]
    assert named(uid, "weight around my next race") == [f"weight~around:event-{bath}"]
    assert named(uid, "weight around my holiday") == [f"weight~around:event-{trip}"]


def test_a_thing_that_goes_on_rising_has_not_stalled(diary, clock):  # noqa: F811
    for n in range(0, 84, 3):
        diary.lift(ago(n), ("Back Squat", 140 - n / 2, 3))
    uid = diary.save().uid
    clock(0)
    assert "has not stalled" in said(uid, "has my squat stalled")


def test_sets_near_failure_are_called_by_what_was_counted(diary):  # noqa: F811
    lift(diary, 2, *[("Back Squat", 100, 5, {"reps_left": 1})] * 3)
    diary.save()
    text = said(diary.uid, "hard sets")
    assert text.startswith("Sets with 3 or fewer left: 3 sets") and "hard" not in text.lower()


def test_a_miss_says_what_a_time_needs_beside_it(diary, clock):  # noqa: F811
    uid = diary.save().uid
    said_to_be(uid, "ill", "flu", ago(20), ago(17))
    clock(0)
    _, [missed] = page_reads.asked(uid, ["flu"])
    assert missed["why"] == "It needs what is measured beside it, such as weight around flu."
