"""How somebody is doing, by what they want (contract first-time-set-up.md, piece 3): the parts of a review and their order, how
much of it is given, what is missed and how that is brought up, and what is put beside something else that was asked for.
Made-up records in the switched stores, on a clock the test holds. No network."""
import itertools
import json
import re
import time
from datetime import timedelta

import pytest

from app import db, guide, services, view_web, wants as questions
from app.models import User
from app.services import log as log_service, page_reads, progress, review, trends, wants
from tests.test_day_people import say
from tests.test_figures_targets import sets  # noqa: F401 - a fixture
from tests.test_index import plans, ten_years
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, ok, person  # noqa: F401 - fixtures

FOCUSES = {  # what each starts with, and what follows: the contract's table, written out again
    None: (["body", "food"], ["sessions", "cardio", "weeks", "maintenance", "lifts"]),
    "lift_heavier": (["lifts"], ["sessions", "weeks", "body", "food", "maintenance", "cardio"]),
    "put_on_muscle": (["muscles", "food"], ["lifts", "body", "sessions", "weeks", "maintenance", "cardio"]),
    "lose_weight": (["body", "food"], ["maintenance", "sessions", "cardio", "weeks", "lifts"]),
    "get_fitter": (["cardio", "sessions"], ["lifts", "weeks", "body", "food", "maintenance"]),
    "stay_consistent": (["weeks"], ["sessions", "cardio", "lifts", "body", "food", "maintenance"]),
}
SAYS = {  # how the sentence of each part, goal and missed thing begins, or what alone is in it
    "body": r"Body weight 80 kg now", "food": r"Calories 2,000 a day", "sessions": r"2 lift sessions in",
    "cardio": r"30 cardio minutes in", "weeks": r"Weeks with a workout", "maintenance": r"Maintenance ",
    "lifts": r"Back Squat: estimated max", "muscles": r"Sets by muscle",
    "on track": r"Goal: Bench Press 107 kg by .*?, on track\.", "limit kept": r"Goal: Bench Press must not go under 60 kg",
    "in one": r"Short of target: Back Squat 200 kg by 15 Feb 2027, and workouts last week, 2 of 3 logged; past a limit: "
              r"Body weight must not go over 75 kg; and 1 other\.",
    "behind": r"Back Squat 200 kg by Mon 15 Feb 2027, behind\.", "to get there": r"It needs \+[0-9.]+ kg a week from here\.",
    "limit broken": r"Body weight must not go over 75 kg: now", "short week": r"Workouts last week: 2 of 3 logged\.",
    "this week": r"This week: 1 so far, 2 to go by Sunday\.", "one more": r"1 other target is missed\.",
    "left out": r"There is also ",
}
MISSED = {  # what of these stands first and what last
    "when_asked": ([], []), "briefly": ([], ["in one"]),
    "straight": (["behind", "limit broken", "short week", "one more"], []),
    "push": (["behind", "to get there", "limit broken", "short week", "this week", "one more"], []),
}
OF = {"body": "body weight", "food": "food", "sessions": "workouts", "cardio": "cardio", "weeks": "weeks in a row",
      "maintenance": "maintenance calories", "lifts": "main lifts", "muscles": "sets by muscle"}


def keep(uid, **values):
    with db.session_scope() as s:
        wants.keep(s, uid, {**dict.fromkeys(questions.BY_NAME), **values})


def said_in(text: str) -> list[str]:
    """What of SAYS is in a text, in its order."""
    found = {name: re.search(words, text) for name, words in SAYS.items()}
    return sorted((name for name in found if found[name]), key=lambda name: found[name].start())


def chat(uid, *show, **when) -> dict:
    wanted, unread = page_reads.asked(uid, list(show), when.get("over"), when.get("on"))
    assert not unread
    return page_reads.answer(uid, wanted, unread)


def page(uid, *show) -> dict:
    """What the page of a link prints of it."""
    return view_web.view(uid, page_reads.asked(uid, list(show))[0])


@pytest.fixture
def full(diary, sets):  # noqa: F811
    """Every part, a goal on track and one behind, a limit kept and one broken, a week of workouts short and one of cardio
    not known, and protein short too, which makes 4 missed."""
    sets(diary.uid, 60, food=2200, protein=150, workouts=3, cardio=60)
    for n in (*range(0, 40, 4), 1, 2):
        diary.weigh(ago(n), 80)
    for n in range(1, 28):
        diary.eat(ago(n), 2000, protein=100)
    for n in (3, 5, *range(12, 60, 3)):  # DAY is a Thursday: Monday of this week, Saturday of the last, then the weeks before
        diary.lift(ago(n), *[("Bench Press", 90 if n < 20 else 80, 5)] * 4, *[("Back Squat", 100, 5)] * 5, ("Deadlift", 120, 5))
    diary.lift(ago(13), ("Barbell Row", 60, 8))
    diary.cardio(ago(2), "Outdoor Run", 30)
    diary.save()
    say(diary.uid, "trained", 8)  # with no details, so what it held of cardio is not known
    plans(diary.uid, goals=[
        {"exercise_id": diary.ids["Bench Press"], "start_value": 93.3, "start_date": ago(40), "target_value": 107, "target_date": ago(-60)},
        {"exercise_id": diary.ids["Back Squat"], "start_value": 116.7, "start_date": ago(40), "target_value": 200, "target_date": ago(-60)}])
    ok(services.set_goal(diary.uid, {"kind": "lift", "exercise": "Bench Press", "aim": "hold", "low": 60}, "web"))
    ok(services.set_goal(diary.uid, {"kind": "bodyweight", "aim": "hold", "high": 75}, "web"))
    return diary.uid


# ================================================================ the order, how much, and what is missed

@pytest.mark.parametrize("focus", FOCUSES)
def test_every_focus_detail_and_way_of_missed(full, focus):
    starts, then = FOCUSES[focus]
    for detail, way in (*itertools.product(("takeaway", "key_numbers", "full"), MISSED), (None, None)):  # None: a skip
        keep(full, focus=focus, detail=detail, missed=way)
        at, first, last = (focus, detail, way), *MISSED[way or "briefly"]
        shown = starts if detail == "takeaway" else [*starts, *then]
        wanted = list(shown)
        after = shown.index("lifts" if "lifts" in shown else starts[-1]) + 1
        wanted[after:after] = ["on track", "limit kept"]
        left = [name for name in then if name not in shown]
        wanted = [*first, *wanted, *(["left out"] if left else []), *last]
        out = ok(review.get_trends(full))
        assert said_in(out["summary"]) == wanted, at

        # The chat and the page say the same, and neither says a thing this person wants left out.
        told, drawn = chat(full, "trends"), page(full, "trends")
        assert told["results"][0]["says"][0] == out["summary"] == drawn["lead"] == " ".join(drawn["paragraphs"]), at
        aims = [out["calories"] and out["calories"]["target_kcal"], out["sessions"]["target_per_week"], out["cardio"]["target_minutes"]]
        every = json.dumps([out, told]) + repr(drawn)
        if way == "when_asked":
            assert not re.search("behind|short of|Short of|must not go over|200 kg|missed|goal:[0-9]", every.replace(told.get("wishes", ""), "")), at
            assert aims == [None if "food" in left else 2200, None, None], at
        else:
            assert aims == [None if "food" in left else 2200, 3, 60], at

        # What a takeaway leaves out is named, and is in no sentence and no field but the two that are always there.
        if left:
            *others, end = [OF[name] for name in left]
            assert f"There is also {', '.join(others)} and {end}, when asked." in out["summary"], at
            assert len(told["results"][0]["says"]) == 1, at
        fields = {"body": ("bodyweight",), "food": ("calories",), "maintenance": ("maintenance",)}
        for name, held in fields.items():
            assert [out[field] is None for field in held] == [name in left] * len(held), at
        assert out["bodyweight"] is None or bool(out["bodyweight"]["series"]) == (detail in ("full", None)), at
        assert (out["how"] == review.HOW) == (detail in ("takeaway", "key_numbers")), at


def test_a_person_who_answered_nothing_gets_what_they_had_and_what_is_new_after_it(full):
    out, was = ok(review.get_trends(full)), ok(trends.get_trends(full))
    assert "wishes" not in out
    assert {**out, "summary": ""} == {**was, "summary": ""}
    held = iter(re.split(r"(?<=[a-z0-9])\. ", out["summary"].removesuffix(".")))
    assert all(sentence in held for sentence in re.split(r"(?<=[a-z0-9])\. ", was["summary"].removesuffix(".")))


def test_every_name_in_the_tables_is_one_the_others_know():
    for wanted in questions.ORDER.values():
        assert {*wanted.starts, *wanted.then} <= review.PARTS.keys() and not {*wanted.starts} & {*wanted.then}
    assert {goes.after for goes in review.GOES.values()} <= review.PARTS.keys()
    values = lambda name: {choice.value for choice in questions.BY_NAME[name].choices}  # noqa: E731
    assert review.DETAILS.keys() == values(questions.DETAIL) and review.WAYS.keys() == values(questions.MISSED)


def record(diary, *kinds):  # noqa: F811
    for kind in kinds:
        {"food": lambda: [diary.eat(ago(n), 2000) for n in range(1, 8)], "climbs": lambda: diary.climb(ago(1), "V4"),
         "goals": lambda: diary.weigh(ago(400), 80)}[kind]()
    diary.save()
    if "goals" in kinds:
        ok(services.set_goal(diary.uid, {"kind": "bodyweight", "target_value": 75, "target_date": ago(-90).isoformat()}, "web"))
    return diary.uid


@pytest.mark.parametrize("kinds, words", [
    ((), "No weigh-ins yet. No food logged in the last 28 days."),
    (("food",), "No weigh-ins yet. Calories 2,000 a day over 6 logged days of the last 7"),
    (("climbs",), "No weigh-ins yet. No food logged in the last 28 days. "),
    (("goals",), "Goal: Body weight 75 kg by Wed 17 Mar 2027")])
def test_a_record_with_little_in_it(diary, kinds, words):  # noqa: F811
    uid = record(diary, *kinds)
    for focus in FOCUSES:
        for way in (None, *MISSED):
            for detail in ("takeaway", "full"):
                keep(uid, focus=focus, missed=way, detail=detail)
                out = ok(review.get_trends(uid))["summary"]
                assert out and "  " not in out and ".." not in out
                if focus is None:
                    assert words in out
                if kinds:  # a page of nothing at all says so in its own words
                    assert page(uid, "trends")["lead"] == out == chat(uid, "trends")["results"][0]["says"][0]
    keep(uid, focus="lift_heavier")
    assert ok(review.get_trends(uid))["summary"].startswith("No lifts logged in the last 28 days.")


# ================================================================ what is missed

def works(diary, *days):  # noqa: F811
    for n in days:
        diary.lift(ago(n), ("Bench Press", 80, 5))
    diary.save()


def eats(diary, *days, kcal=2400, burned=0):  # noqa: F811
    for n in days:
        diary.eat(ago(n), kcal)
        if burned:
            diary.cardio(ago(n), "Outdoor Run", 30).machine_kcal = burned
    diary.save()


def bench(diary, last=1, **limit):  # noqa: F811
    diary.lift(ago(last), ("Bench Press", 80, 5))
    diary.save()
    ok(services.set_goal(diary.uid, {"kind": "lift", "exercise": "Bench Press", "aim": "hold", **limit}, "web"))


LAST_WEEK, TARGET = (6, 10), 60  # Friday and Monday of the week of 7 December; a target set in October
JUDGED = {  # {what happened: (it, what is missed)}: the ones that are, beside the ones that only look it
    "2 of 4 workouts last week": (lambda d, sets: (sets(d.uid, TARGET, workouts=4), works(d, *LAST_WEEK)), ["workouts"]),
    "the target first set on the Friday": (lambda d, sets: (sets(d.uid, 6, workouts=4), works(d, *LAST_WEEK)), []),
    "raised in the week": (lambda d, sets: (sets(d.uid, TARGET, workouts=2), sets(d.uid, 6, workouts=4), works(d, *LAST_WEEK)), []),
    "raised this week": (lambda d, sets: (sets(d.uid, TARGET, workouts=2), sets(d.uid, 2, workouts=4), works(d, *LAST_WEEK)), []),
    "cleared since": (lambda d, sets: (sets(d.uid, TARGET, workouts=4), sets(d.uid, 1, workouts=None), works(d, *LAST_WEEK)), []),
    "met this week already": (lambda d, sets: (sets(d.uid, TARGET, workouts=2), works(d, 6, 3, 2)), []),
    "this week alone short": (lambda d, sets: (sets(d.uid, TARGET, workouts=2), works(d, *LAST_WEEK, 3)), []),
    "a week nobody spoke for": (lambda d, sets: (sets(d.uid, TARGET, workouts=2), works(d, 20, 3)), []),
    "a week of rest, as they said": (lambda d, sets: (sets(d.uid, TARGET, workouts=2), works(d, 20, 3), say(d.uid, "rest", *range(4, 11))), ["workouts"]),
    "food on 4 days of 7": (lambda d, sets: (sets(d.uid, TARGET, food=2000), eats(d, 1, 2, 3, 4)), ["food"]),
    "food on 3 days of 7": (lambda d, sets: (sets(d.uid, TARGET, food=2000), eats(d, 1, 2, 3)), []),
    "food over a target set 3 days ago": (lambda d, sets: (sets(d.uid, 3, food=2000), eats(d, 1, 2, 3, 4, 5)), []),
    "only today over": (lambda d, sets: (sets(d.uid, TARGET, food=2400), eats(d, 1, 2, 3, 4), eats(d, 0, kcal=9000)), []),
    "over by less than is printed": (lambda d, sets: (sets(d.uid, TARGET, food=2400), eats(d, 1, 2, 3, 4, 5), eats(d, 6, kcal=2402)), []),
    "exercise not added back": (lambda d, sets: (sets(d.uid, TARGET, food=2000), eats(d, 1, 2, 3, 4, burned=400)), ["food"]),
    "exercise added back": (lambda d, sets: (sets(d.uid, TARGET, food=2000), eats(d, 1, 2, 3, 4, burned=400),
                                             ok(services.update_settings(d.uid, {"add_back_exercise_kcal": True}, "web"))), []),
    "a limit broken": (lambda d, sets: bench(d, low=100), ["the limit"]),
    "a limit kept": (lambda d, sets: bench(d, low=60), []),
    "a limit not known": (lambda d, sets: bench(d, 400, low=100), []),
}


@pytest.mark.parametrize("what", JUDGED)
def test_what_is_missed_and_what_only_looks_it(diary, sets, what):  # noqa: F811
    happens, wanted = JUDGED[what]
    happens(diary, sets)
    with db.new_session() as s:
        user = s.get(User, diary.uid)
        limits = review.goals.open_limits(s, user, DAY)
        held = [miss.about for miss in review.missed(s, user, DAY, trends.read(user.id, session=s).by_day, [], limits)]
        assert ["the limit" if limits and about == limits[0]["goal_id"] else about for about in held] == wanted
    keep(diary.uid, missed="straight")
    out = ok(review.get_trends(diary.uid))["summary"]
    assert bool(re.match(r"Workouts last week|Food in the last|Bench Press must not go under 100 kg: now", out)) == bool(wanted)


def test_what_exercise_allows_is_in_the_figure_it_is_judged_against(diary, sets):  # noqa: F811
    sets(diary.uid, TARGET, food=2000)
    eats(diary, 1, 2, 3, 4, kcal=2600, burned=400)
    ok(services.update_settings(diary.uid, {"add_back_exercise_kcal": True}, "web"))
    keep(diary.uid, missed="straight")
    assert ok(review.get_trends(diary.uid))["summary"].startswith(
        "Food in the last 7 days: 2,600 kcal a day over 4 logged days, against 2,400 kcal with exercise added back.")


# ================================================================ an addition

@pytest.mark.parametrize("way", MISSED)
def test_a_goal_or_a_target_put_beside_something_else(full, way):
    keep(full, missed=way)
    hides, pushes = way == "when_asked", way == "push"
    pace = "It needs +9.72 kg a week from here."
    held = ok(log_service.get_log_page(full))["standing"]
    lines = {goal["label"]: goal["plan_line"] for goal in held["goals"]}
    assert ("Back Squat 200 kg" in lines) != hides and "Bench Press 107 kg" in lines
    assert "Goal" not in held["trend"] and "Back Squat 200" not in held["trend"]  # they have a field of their own
    assert held["sessions"]["target_per_week"] == (None if hides else 3)
    if not hides:
        assert lines["Back Squat 200 kg"].endswith(pace) == pushes

    held = review.told(full, progress.review(full))
    assert [goal["label"] for goal in held["goals"]] == ["Bench Press 107 kg"] + ["Back Squat 200 kg"] * (not hides)
    status = {row["exercise"]: row["goal_status"] for row in held["lifts"]}
    assert (status["Back Squat"], status["Bench Press"]) == (None if hides else "behind", "on track")
    lift = review.told(full, progress.review(full, "Back Squat"))["lift"]
    assert (lift["goals"], lift["goal"]) == ([], None) if hides else lift["goal"]["plan_line"].endswith(pace) == pushes

    said = json.dumps(chat(full, "squat")["results"]) + repr(page(full, "squat"))
    assert ("200 kg" in said) != hides and (pace in said) == pushes
    said = " ".join(chat(full, "workouts")["results"][0]["says"])
    assert ("target" in said) != hides

    # What was asked for is whole for everybody: a goal by its name, every goal, whether they are on track.
    whole = review.told(full, services.get_goals(full))["goals"]
    assert [goal["status"] for goal in whole] == ["on track", "behind"]
    for show in ("goals", f"goal:{whole[1]['goal_id']}"):
        assert "behind" in json.dumps(chat(full, show)["results"])


def test_the_goal_a_day_names_is_the_nearest_of_those_to_be_told(diary):  # noqa: F811
    works(diary, *range(0, 60, 3))
    plans(diary.uid, goals=[{"exercise_id": diary.ids["Bench Press"], "start_value": 90, "start_date": ago(40),
                             "target_value": 120, "target_date": ago(-5)}])
    for way in MISSED:
        keep(diary.uid, missed=way)
        assert ("120 kg" in json.dumps(chat(diary.uid, "day")["results"])) == (way != "when_asked"), way


# ================================================================ the rest of an answer

def test_a_long_answer_keeps_what_is_missed_and_the_warnings(full):
    keep(full, missed="straight")
    with db.new_session() as s:
        whole = review.build(s, s.get(User, full), DAY, wants.of(s, full))
    kept = whole.within(lambda text: len(text) < 800)
    assert len(kept) < 800 and said_in(kept) == ["behind", "limit broken", "short week", "one more", "body", "food", "sessions", "cardio", "weeks"]
    least = whole.within(lambda text: False)
    assert [line.text for line in whole.lines if line.sort in review.KEPT and line.text not in least] == []
    assert said_in(least) == ["behind", "limit broken", "short week", "one more", "weeks"]  # its warning is about it


def test_wishes_come_with_all_five_answers_and_only_where_they_answered(full):
    answers = lambda: [review.get_trends(full), log_service.get_log_page(full), chat(full, "squat"),  # noqa: E731
                       review.told(full, progress.review(full)), review.told(full, services.get_goals(full))]
    assert not any("wishes" in answer for answer in answers())
    keep(full)  # every question skipped
    assert not any("wishes" in answer for answer in answers())
    keep(full, focus="lose_weight", missed="push")
    for answer in answers():
        assert answer["wishes"] == ("What matters most to them now: lose weight. In how they are doing, their body weight comes "
                                    "first. They want a missed target said first, with what is left to do. Not about food or body "
                                    "weight.")


def test_what_was_left_out_of_how_is_in_the_guide(full):
    whole = [ok(trends.get_trends(full))["how"], *(progress.review(full, name)["how"] for name in ("Back Squat", "Outdoor Run", "climbing")),
             services.get_goals(full, include_closed=True)["how"]]
    keep(full, detail="takeaway")
    assert {review.told(full, {"how": how})["how"] for how in whole} == {review.HOW}
    from app import mcp_server
    told = guide.memory_answer("workings", mcp_server._guide_file)["how"]
    for how in whole:  # get_goals' own holds the kinds of goal there are alone
        assert all(sentence in told for sentence in how.split(". "))


def test_an_error_is_left_as_it_is():
    assert review.told(1, {"error": "no_account"}) == {"error": "no_account"}


def test_the_sentences_of_one_lift_are_get_progress_own(full):
    lines = progress.review(full)["summary"]
    said = re.findall(r"(?:Back Squat|Bench Press|Deadlift): .*? sessions, best on [A-Z][a-z]{2} \d+ [A-Z][a-z]{2}\.",
                      ok(review.get_trends(full))["summary"])
    assert len(said) == review.MAIN and all(line in lines for line in said)


def test_sets_that_are_alike_are_read_as_one_and_change_no_figure(full):
    from app.services import lifts
    names = ["Back Squat", "Bench Press", "Deadlift", "Barbell Row"]
    with db.new_session() as s:
        whole, short = lifts.history(s, full, DAY, names=names), progress.bests_history(s, full, DAY, names)
    for key in ("points", "logged", "last", "best_set", "reps_only", "bests", "rep_points", "time_points"):
        assert whole[key] == short[key], key
    assert sum(len(t.sets) for t in short["sessions"]) < sum(len(t.sets) for t in whole["sessions"])


def test_ten_years_of_entries_answer_in_time(diary):  # noqa: F811
    ten_years(diary.uid, diary.ids)
    plans(diary.uid, goals=[{"exercise_id": diary.ids["Bench Press"]}, {"exercise_id": diary.ids["Back Squat"]}])
    review.get_trends(diary.uid)
    took = []
    for _ in range(5):
        began = time.process_time()
        ok(review.get_trends(diary.uid))
        took.append(time.process_time() - began)
    assert min(took) < 1.5, took  # about 0.3 s on the PC it was built on: this is for a read that grew, on any machine
