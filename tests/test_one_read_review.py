"""What the review of the one read found (contract one-read): a figure kept quiet told through a goal, a word nobody knows, a try
that is over, the weight on the bar, a waist, a run and the knee, the words a question asks with, and the first days of a
record. The made-up record and the pinned clock of test_one_read; SQLite files of the test's own; no network; in-process
clients only."""

from datetime import timedelta

import pytest
from sqlalchemy import update

from app import db, exercises, services
from app.memory_store import MemoryNote
from app.services import bears_on, happened, log, memory, review, subjects, wants
from tests.test_one_read import NOW, QUESTION, TODAY, ago, ask, limits, note, quiet, said, signed_in, site  # noqa: F401 - fixtures
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import choose, ok, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures
from tests.test_what_leads import behind, goal

WEIGHT = ("80 kg", "78 kg", "80.", "ody weight")  # the record's body weight, and the goal's


def weigh_goal(uid) -> int:
    return ok(services.set_goal(uid, {"kind": "bodyweight", "target_value": 78, "target_date": ago(-90).isoformat()}, "web"))["id"]


def told(out: dict) -> str:
    """All of an answer but the person's own words."""
    return said({name: held for name, held in out.items() if name not in ("limits", "notes", "links")})


def lines(site, question=QUESTION, **more) -> str:
    return " ".join(ask(site, question, **more).get("then_and_now", ()))


# ---------------------------------------------------------------- 1: a figure kept quiet, told through a goal

@pytest.fixture
def no_weight(site):
    """The account that wants no word of its weight, with a goal for it, one for a squat, and the id of the first."""
    ref = weigh_goal(site[1])
    ok(services.set_goal(site[1], {"kind": "lift", "exercise": "Back Squat", "target_value": 120,
                                   "target_date": ago(-90).isoformat()}, "web"))
    note(site[1], "Not my weight", "limit", ["weight"], unsaid=["weight"])
    return site, ref


@pytest.mark.parametrize("more", [{}, {"show": ["goals"]}, {"show": ["goals"], "over": "this month"}, {"show": ["trends"], "over": "7d"},
                                  {"show": ["day"]}, {"question": "How is my squat?"}, {"question": "My knee hurts"}])
def test_a_goal_about_a_figure_kept_quiet_is_dropped_whole(no_weight, more):
    out = told(ask(no_weight[0], **more))
    assert not [x for x in WEIGHT if x in out], out
    assert "120 kg" in out or more.get("show") == ["day"]


def test_such_a_goal_asked_for_by_its_id_says_nothing_and_never_that_it_is_gone(no_weight):
    [row] = ask(no_weight[0], show=[f"goal:{no_weight[1]}"])["results"]
    assert row["says"] == ["Nothing to say about this goal."]


@pytest.mark.parametrize("more", [{}, {"over": "October"}])
def test_a_closed_goal_about_a_figure_kept_quiet_is_dropped_too(site, monkeypatch, more):
    with monkeypatch.context() as then:  # both are set and dropped before the days asked about are over
        then.setattr(db, "utcnow", lambda: NOW - timedelta(days=80))
        for kind, value in (("waist", 81), ("hips", 95)):
            ref = ok(services.set_goal(site[1], {"kind": "measurement", "measurement_kind": kind, "target_value": value,
                                                 "start_value": value + 9, "target_date": ago(-90).isoformat()}, "web"))["id"]
            ok(services.set_goal(site[1], {"goal_id": ref, "status": "dropped"}, "web"))
    assert "Waist 81 cm" in told(ask(site, show=["closed goals"], **more))
    note(site[1], "Not my waist", "limit", ["waist"], unsaid=["waist"])
    out = told(ask(site, show=["closed goals"], **more))
    assert "Hips 95 cm" in out and "Waist" not in out and "1 closed goal " in out  # nor is it counted


def test_a_goal_about_a_figure_kept_quiet_is_not_in_a_review_nor_where_they_stand(no_weight):
    (_, uid), _ = no_weight
    trends = review.get_trends(uid)
    assert "Back Squat 120 kg" in trends["summary"] and "78 kg" not in trends["summary"]
    standing = ok(log.get_log_page(uid))["standing"]
    assert [goal["label"] for goal in standing["goals"]] == ["Back Squat 120 kg"] and "78 kg" not in said(standing)


@pytest.mark.parametrize("question", ["What is my weight?", "How much do I weigh?", "Is my body weight going down?"])
def test_asked_for_by_name_such_a_goal_is_given(no_weight, question):
    out = told(ask(no_weight[0], question, show=["goals"]))
    assert "78 kg" in out and "Weight: now 80 kg on 27 Dec" in out


def test_an_aim_about_more_than_a_figure_kept_quiet_says_nothing_of_that_one(no_weight):
    note(no_weight[0][1], "Lighter on the run", "aim", ["weight", "run"], 3)
    assert '"Lighter on the run": run on 4 days in the last 28 days' in ask(no_weight[0])["summary"]


def test_a_missed_target_of_a_figure_kept_quiet_is_not_told(site, monkeypatch):
    with db.session_scope() as s:
        wants.keep(s, site[1], {"missed": "straight"})
    monkeypatch.setattr(review, "BY_DAYS", {1: lambda s, user, today, by_day, held, name: review.Miss(
        name, "over target", f"{name} high", f"{name.capitalize()} is high.") if name in ("food", "protein") else None})
    assert "Food is high." in ask(site)["results"][0]["says"][0]
    note(site[1], "No calories", "limit", ["food"], unsaid=["calories"])
    for text in (ask(site)["results"][0]["says"][0], review.get_trends(site[1])["summary"]):
        assert "Food is high." not in text and "Protein is high." in text
    with db.session_scope() as s:
        wants.keep(s, site[1], {"missed": "briefly"})
    assert "Over target: protein high." in ask(site)["results"][0]["says"][0]  # all of them in one, without that one


# ---------------------------------------------------------------- 2: a word Spotter does not know

@pytest.mark.parametrize("word", ["progress", "strength", "recovery", "elbow", "wedding"])
def test_a_word_spotter_does_not_know_takes_nothing_from_a_broad_question(site, word):
    note(site[1], "It is on 6 March", "fact", [word], 40)
    note(site[1], "Newer, of something else", "fact", ["family"], 1)
    broad, out = ask(site), ask(site, about=[word])
    assert {**out, "notes": 0} == {**broad, "notes": 0}
    assert "6 March" in out["notes"][0] and "6 March" in broad["notes"][1]  # and it finds the note about it


def test_the_next_steps_are_no_step_count_and_steps_are(site):
    ok(services.log_measurement(site[1], {"kind": "steps", "value": 9000, "date": ago(2).isoformat()}, "web"))
    assert subjects.spoken("What are my next steps?") == [] and subjects.spoken("How many steps?") == ["figure:steps"]
    assert ask(site, "What are my next steps?")["then_and_now"] == ask(site)["then_and_now"]


# ---------------------------------------------------------------- 3 and 9: what they try, over and just begun

def test_what_they_tried_before_the_days_asked_about_does_not_take_over(site):
    ref = note(site[1], "magnesium at night", "trying", ["sleep"], 60)
    assert lines(site, "Is it helping my sleep?").startswith('Before and since they began to try "magnesium at night" on 28 Oct.')
    end(site, ref, 40)
    assert lines(site, "Is it helping my sleep?").startswith("Now is 30 Nov to 27 Dec. Then is 2 to 29 Nov.")
    assert lines(site, "Is it helping my sleep?", over="the last 2 weeks").startswith("Now is 14 to 27 Dec. Then is 30 Nov to 13 Dec.")
    assert lines(site, "Did it help my sleep?", over="October").startswith('Before and since they began to try "magnesium at night"')


def end(site, ref: int, days: int) -> None:
    """Ends a note some days back."""
    with db.session_scope() as s:
        s.execute(update(MemoryNote.__table__).where(MemoryNote.__table__.c.id == ref).values(state="resolved", ended_on=ago(days)))


@pytest.mark.parametrize("days, early", [(5, True), (6, False)])
def test_a_try_in_its_first_7_days_gets_the_figures_side_by_side_and_that_it_is_too_early(site, days, early):
    note(site[1], "magnesium at night", "trying", ["sleep"], days)
    held = ask(site, "Is it helping my sleep?")["then_and_now"]
    if early:
        assert held[0] == 'They began to try "magnesium at night" on 22 Dec. It takes 7 days of it to compare with before.'
        assert held[1].startswith("Now is 30 Nov to 27 Dec.") and any(x.startswith("Sleep: 7 hours on 28 days") for x in held)
    else:
        assert held[0].startswith("Before and since they began to try") and "It takes 7 days" not in said(held)


# ---------------------------------------------------------------- 4 and 10: the words of a question

@pytest.mark.parametrize("question, names", [
    ("What weight should I squat today?", ["family:back_squat"]), ("Which weights for the bench press?", ["lift:bench_press"]),
    ("Is my body weight hurting my squat?", ["figure:weight", "family:back_squat"]),
    ("Does my weight change after a run?", ["figure:weight", "sort:run"]),
    ("Does my weight change with badminton?", ["figure:weight", "lift:badminton"]), ("Is my weight going down?", ["figure:weight"]),
    ("Am I losing fat?", ["word:body fat", "figure:weight"]), ("What is my body fat?", ["word:body fat", "figure:weight"]),
    ("How much fat did I eat?", ["figure:fat", "figure:food"]), ("How much do I weigh?", ["figure:weight"]),
    ("How heavy am I?", ["figure:weight"]), ("How many cals today?", ["figure:food"]), ("Have I slept enough?", ["figure:sleep"])])
def test_the_words_of_a_question_say_what_it_is_about(question, names):
    assert subjects.spoken(question) == names


def test_the_weight_asked_for_a_lift_brings_no_body_weight(no_weight):
    out = ask(no_weight[0], "What weight should I squat today?")
    assert not [x for x in WEIGHT if x in told(out)] and not {"usual_meals", "food_today"} & {*out}
    assert "Back Squat, best set: 5 reps at 85 kg now, 5 reps at 100 kg then." in out["then_and_now"]


def test_the_fat_a_person_loses_is_no_asking_for_a_weight_kept_quiet(no_weight):
    out = told(ask(no_weight[0], "Am I losing fat?"))
    assert not [x for x in WEIGHT if x in out], out


@pytest.mark.parametrize("question, given", [
    ("How many cals today?", True), ("How many calories today?", True), ("What should I eat tonight?", False), ("Am I losing fat?", False)])
def test_a_figure_kept_quiet_is_given_when_the_words_ask_for_it(quiet, question, given):
    assert ("1,100 kcal" in ask(quiet, question)["food_today"]) == given


# ---------------------------------------------------------------- 5: a part of the body that is measured

@pytest.mark.parametrize("kind, word", [("waist", "waist"), ("hips", "hips"), ("chest", "chest"), ("arm", "arms"), ("thigh", "thighs")])
def test_a_part_of_the_body_brings_its_tape(site, kind, word):
    for days, value in ((30, 60), (2, 62)):
        ok(services.log_measurement(site[1], {"kind": kind, "value": value, "date": ago(days).isoformat()}, "web"))
    row = f"{kind.capitalize()}: now 62 cm on 25 Dec, the last of 1, then 60 cm on 27 Nov, the last of 1."
    assert row in ask(site, f"Is my {word} going down?")["then_and_now"] and row in ask(site)["then_and_now"]
    assert [x["show"] for x in ask(site, "Is it going down?", about=[word])["results"]] == [kind]
    limit = note(site[1], f"Never my {word}", "limit", [word], unsaid=[word])
    out = ask(site)
    assert "62 cm" not in told(out) and f"id {limit}" in said(out["limits"])
    assert "62 cm" not in told(ask(site, show=[kind]))  # nor where an assistant picks it
    assert row in ask(site, f"Is my {word} going down?")["then_and_now"]
    saved = ok(site[0]("log", kind="measurement", details={"kind": kind, "value": 61}))
    assert f"id {limit}" in said(saved["limits"])


# ---------------------------------------------------------------- 6: what an activity works

def test_every_activity_says_what_it_works_and_no_lift_does():
    for row in exercises.MOVEMENTS:
        assert bool(row.works) == (row.kind == "cardio") and set(row.works) <= set(exercises.MUSCLE_NAMES), row.name


@pytest.mark.parametrize("one, other, near", [
    ("part:knee", "lift:outdoor_run", 1), ("part:knee", "sort:run", 1), ("part:shoulders", "sort:swim", 1),
    ("part:shoulders", "sort:run", 0), ("part:lower back", "lift:rowing_machine", 1), ("part:knee", "lift:battle_ropes", 0),
    ("lift:back_squat", "lift:outdoor_run", 0)])
def test_an_activity_is_near_the_parts_it_works_as_a_lift_is(one, other, near):
    assert subjects.near(one, other) == subjects.near(other, one) == near


def test_a_run_is_with_the_knee_in_a_question_and_at_a_save(limits):
    out = ask(limits, "My knee hurts")
    assert any(x.startswith("Outdoor Run: 30 min a week") for x in out["then_and_now"]) and "did Outdoor Run" in said(out["so_far"])
    saved = ok(limits[0]("log", kind="cardio", details={"exercise": "Outdoor Run", "minutes": 20}))
    assert {x.split('"')[1] for x in saved["limits"]} == {"Easy on the knee", "Never two runs in a row"}


# ---------------------------------------------------------------- 7: who asked

def test_what_an_assistant_picks_to_show_is_no_asking(quiet):
    assert "kcal" not in told(ask(quiet, "What should I eat tonight?", show=["food"]))
    assert "1,100 kcal" in ask(quiet, "How many calories today?", show=["food"])["food_today"]
    assert "1,100 kcal" in ok(quiet[0](about=["food"], show=["food"]))["food_today"]  # no question: show asks


# ---------------------------------------------------------------- 8: at their best

def test_one_more_lift_makes_nobody_stronger(site):
    """The squat stood highest on 16 November. A press begun since is heavier than any squat, and not a better day."""
    for days in (20, 13, 6):
        ok(services.log_lifts(site[1], {"date": ago(days).isoformat(), "sets": [{"exercise": "Leg Press", "weight_kg": 200, "reps": 5}]}, "web"))
    assert "Then is 20 Oct to 16 Nov. It is the 4 weeks up to when their lifts stood highest." in lines(site, then="best")


# ---------------------------------------------------------------- 11: the first days of a record

@pytest.fixture
def new(signed_in):  # noqa: F811
    """(ask, the account's id): an account on TODAY with nothing in it."""
    client, token, uid, clock = signed_in
    clock[0] = NOW
    choose(uid, True, True)
    return lambda function="get_figures", **arguments: call(client, token, function, **arguments), uid


def test_a_figure_with_no_whole_day_in_either_time_is_left_out(new):
    ok(services.log_food(new[1], {"date": TODAY.isoformat(), "entries": [{"description": "Oats", "kcal": 300}]}, "web"))
    for out in (ask(new), ask(new, "How is my food?")):
        assert "none" not in said(out.get("then_and_now", ())) and "300 kcal" in out["food_today"]


@pytest.mark.parametrize("weeks", [3, 4])
def test_a_usual_weekday_takes_4_weeks(new, weeks):
    for n in range(1, weeks + 1):
        ok(services.log_lifts(new[1], {"date": ago(7 * n).isoformat(), "sets": [{"exercise": "Back Squat", "weight_kg": 60, "reps": 5}]}, "web"))
    assert ask(new).get("usual_week") == ([f"Sunday, {weeks} of the last {weeks}: Back Squat."] if weeks == 4 else None)


# ---------------------------------------------------------------- rules that nothing held

def test_a_then_that_leaves_now_no_week_takes_the_time_before(site):
    assert lines(site, then="this week").startswith(
        "Now is 30 Nov to 27 Dec. Then is 2 to 29 Nov. It is the time before now, since what was asked for reaches into now.")


@pytest.mark.parametrize("n", [3, 4])
def test_a_weekday_is_usual_from_half_of_the_weeks(site, n):
    for week in range(n):
        ok(services.log_lifts(site[1], {"date": ago(2 + 7 * week).isoformat(), "sets": [{"exercise": "Bench Press", "weight_kg": 60, "reps": 5}]}, "web"))
    assert ("Friday, 4 of the last 8: Bench Press." in ask(site)["usual_week"]) == (n == 4)
    assert len(ask(site)["usual_week"]) == (3 if n == 4 else 2)


@pytest.mark.parametrize("more, said_", [(30, False), (300, True)])
def test_a_small_difference_makes_no_higher_days(new, more, said_):
    """2,100 kcal a day, and on two of the days 90 more, or 900."""
    for n in range(1, 15):
        ok(services.log_food(new[1], {"date": ago(n).isoformat(), "entries": [
            {"description": "Rice", "kcal": 700 + (more if n in (3, 9) else 0), "meal": meal}
            for meal in ("breakfast", "lunch", "dinner")]}, "web"))
    out = ask(new)
    assert ("higher_eating_days" in out) == said_, out


def test_a_goal_that_is_behind_is_named_alone_until_they_ask_about_it(site):
    behind(site[1], goal(site[1]), 90, 140)
    with db.session_scope() as s:
        wants.keep(s, site[1], {"missed": "when_asked"})
    assert ask(site, "How did I sleep?", show=["sleep"])["working_towards"] == ["Back Squat 140 kg by Tue 26 Jan 2027."]
    [asked] = ask(site, "How is my squat?")["working_towards"]
    assert "99.2 kg now, from 90 kg: 40.8 kg to go by Tue 26 Jan 2027." in asked and "behind" not in asked


def test_what_else_changed_leaves_out_only_the_figure_kept_quiet(site):
    assert "calorie target: 2,100 kcal from 27 Dec, protein target: 120 g from 27 Dec" in lines(site)
    note(site[1], "No calories", "limit", ["food"], unsaid=["calories"])
    assert "What else changed in these days: protein target: 120 g from 27 Dec." in lines(site)


def test_what_is_on_the_bar_is_no_body_weight_in_an_answer():
    text = "Back Squat, heaviest weight 85 kg. Body weight 80 kg now."
    assert subjects.without(text, {"weight"}) == "Back Squat, heaviest weight 85 kg."
    assert subjects.without({"weight_kg": 85, "weight": 80}, {"weight"}) == {"weight_kg": 85}


def test_then_takes_what_happened_before_a_note_about_it(site):
    note(site[1], "The flu is going round", "fact", ["flu"], 10)
    assert "4 weeks before they said" in lines(site, then="flu")
    ok(happened.log(site[1], "event", {"about": "ill", "word": "flu", "date": ago(38).isoformat()}, "web"))
    assert "Then is 22 Oct to 18 Nov. It is the 4 weeks before flu." in lines(site, then="flu")


# ================================================================ the review of the joined code

SAVES = {
    "weight": {"kind": "bodyweight", "details": {"kg": 80.2}},
    "a weight that waits": {"kind": "bodyweight", "details": {"kg": 91}},
    "waist": {"kind": "measurement", "details": {"kind": "waist", "value": 84}},
    "steps": {"kind": "measurement", "details": {"kind": "steps", "value": 5000}},
    "water": {"kind": "measurement", "details": {"kind": "water", "value": 500, "mode": "increment"}},
    "food": {"kind": "food", "details": {"entries": [{"description": "Soup", "kcal": 90, "protein_g": 4}]}},
    "cardio": {"kind": "cardio", "details": {"exercise": "Outdoor Run", "minutes": 20}},
    "climb": {"kind": "climb", "details": {"scale": "V", "grade": "V5", "completed": True}},
    "lift": {"kind": "lift", "details": {"sets": [{"exercise": "Back Squat", "weight_kg": 50, "reps": 5}]}},
}
OF = {"weight": "weight", "waist": "waist", "steps": "steps", "water": "water", "cardio": "cardio", "climb": "climbs",
      "lift": "workouts"}  # the figure that an entry is itself of
SHOWN = {"weight": ("80.2", "80.1"), "waist": ("84",), "steps": ("5,000", "5000"), "water": ("500",), "cardio": ("Outdoor Run", "kcal"),
         "climb": ("V5",), "lift": ("Back Squat", "50")}


# ---------------------------------------------------------------- a save, and a figure the person never wants brought up

def held_in(out: dict) -> str:
    return said({name: held for name, held in out.items() if name not in ("limits", "id", "links")})


@pytest.mark.parametrize("name", OF)
def test_a_save_of_a_figure_kept_quiet_says_that_it_was_saved_and_nothing_of_it_at_any_depth(site, name):
    assert all(text in held_in(ok(site[0]("log", **SAVES[name]))) for text in SHOWN[name])
    note(site[1], "None of that", "limit", ["teeth"], unsaid=[OF[name]])
    one = ok(site[0]("log", **{**SAVES[name], "date": ago(1).isoformat()}))
    [row] = ok(site[0]("log", items=[{**SAVES[name], "date": ago(2).isoformat()}]))["results"]
    for out in (one, row):
        assert out["id"] and out["kind"] and not [text for text in SHOWN[name] if text in held_in(out)], out


def test_a_figure_kept_quiet_takes_no_other_measurement_with_it(site):
    note(site[1], "Not my sleep", "limit", ["teeth"], unsaid=["sleep"])
    assert ok(site[0]("log", **SAVES["steps"]))["summary"].startswith("Steps 5,000")
    out = ok(site[0]("log", items=[SAVES["waist"], {"kind": "measurement", "details": {"kind": "sleep", "value": 7}}]))
    waist, sleep = out["results"]
    assert "84 cm" in waist["summary"] and "summary" not in sleep and sleep["id"]


def test_a_weigh_in_that_waits_is_asked_about_whole_though_weight_is_kept_quiet(site):
    note(site[1], "Not my weight", "limit", ["teeth"], unsaid=["weight"])
    alone = site[0]("log", **SAVES["a weight that waits"])
    assert alone["error"] == "ask_first" and alone["change"]["kg"] == 91 and alone["proposal"]
    out = ok(site[0]("log", items=[SAVES["a weight that waits"], {**SAVES["weight"], "date": ago(1).isoformat()}, SAVES["climb"]]))
    waits, saved, climb = out["results"]
    assert waits["waiting"] is True and "91 kg" in waits["summary"] and out["proposal"] and "ask if it is right" in out["note"]
    assert "80.2" not in said(saved) and "V5" in climb["summary"]


def test_what_stands_beside_a_save_says_nothing_of_a_figure_kept_quiet(site):
    note(site[1], "Not my weight", "limit", ["teeth"], unsaid=["weight"])
    row = {"kind": "lift_session", "id": 1, "summary": "Back Squat 1 x 5."}
    out = bears_on.at_save(site[1], {**row, "next_step": "Next: pull. Body weight 80 kg now."})
    assert out == {**row, "next_step": "Next: pull."}


# ---------------------------------------------------------------- a broad question, and what is of a figure kept quiet

DONE_TODAY = {"climbs": "V5", "cardio": "Outdoor Run", "workouts": "Back Squat"}


@pytest.mark.parametrize("quiet_", DONE_TODAY)
def test_a_broad_question_holds_nothing_of_what_a_figure_kept_quiet_is_of(site, quiet_):
    for name in ("cardio", "climb", "lift"):
        ok(site[0]("log", **SAVES[name]))
    before = said({**ask(site), "results": 0, "summary": 0})
    assert not [name for name, words in DONE_TODAY.items() if words not in before]
    note(site[1], "None of that", "limit", ["teeth"], unsaid=[quiet_])
    out = {**ask(site), "results": 0, "summary": 0, "limits": 0}
    assert DONE_TODAY[quiet_] not in said(out), out
    assert not [name for name, words in DONE_TODAY.items() if name != quiet_ and words not in said(out)]
    assert len(out["last_2_weeks"]) > 1


def test_the_days_of_a_figure_kept_quiet_are_in_no_usual_week(site):
    assert [x.split(",")[0] for x in ask(site)["usual_week"]] == ["Monday", "Wednesday"]
    note(site[1], "No runs", "limit", ["teeth"], unsaid=["cardio"])
    assert [x.split(",")[0] for x in ask(site)["usual_week"]] == ["Monday"]


def test_the_usual_week_and_the_saved_workouts_are_of_the_workouts(site):
    ok(services.save_routine(site[1], {"name": "Monday", "lifts": [{"exercise": "Back Squat", "sets": 2, "reps": 5}]}, "web"))
    both = {"usual_week", "saved_workouts"}
    assert both <= {*ask(site)}
    note(site[1], "Not my workouts", "limit", ["teeth"], unsaid=["workouts"])
    assert not both & {*ask(site)}


def test_an_activity_named_in_the_question_is_given_though_its_figure_is_kept_quiet(site):
    note(site[1], "No cardio minutes", "limit", ["teeth"], unsaid=["cardio"])
    assert "did Outdoor Run" in said(ask(site, "How are my runs going?")["so_far"])
    assert "Outdoor Run" not in said(ask(site, "My knee hurts")["so_far"])


# ---------------------------------------------------------------- named so as to be left out

@pytest.mark.parametrize("question, asks", [
    ("How am I doing without mentioning calories?", set()), ("How am I doing? No calories please", set()),
    ("Don\u2019t tell me my weight, how is my sleep?", {"sleep"}), ("Never say my weight. How many calories today?", {"food"}),
    ("Show my protein but not the calories", {"protein"}), ("Leave the calories out of it", set()),
    ("How was my week, without calories, weight or sleep?", set()), ("Skip the calories", set()),
    ("I'm not hungry, how many calories are left?", {"food"}), ("No, how many calories today?", {"food"}),
    ("How many calories, and what protein?", {"food", "protein"}), ("What is my weight?", {"weight"}),
    ("No squats today, what weight do I use next?", set()),
])
def test_a_figure_said_with_a_word_that_keeps_it_out_is_not_asked_for(question, asks):
    assert subjects.asked_for(question) == asks


def test_a_question_that_says_to_leave_a_figure_out_does_not_bring_it(quiet):
    out = ask(quiet, "How am I doing without mentioning calories?")
    assert "kcal" not in told(out) and "alories" not in told(out)
    assert "1,100 kcal" in told(ask(quiet, "How many calories today?"))


# ---------------------------------------------------------------- every review keeps to it

def test_a_review_with_no_question_says_nothing_of_a_figure_kept_quiet(quiet):
    ask_ = quiet[0]
    for show in (["trends"], "trends", ["trends", "sleep"]):
        out = told(ok(ask_("get_figures", show=show)))
        assert "kcal" not in out and "alories" not in out and "Body weight 80 kg" in out


@pytest.mark.parametrize("show", [["food"], ["calories"], ["trends", "food"], [{"area": "food", "fields": ["date", "kcal"], "limit": 5}]])
def test_a_figure_that_show_names_is_given_with_no_question(quiet, show):
    assert "kcal" in told(ok(quiet[0]("get_figures", show=show)))


# ---------------------------------------------------------------- dropped by a name that was shown

def test_two_notes_shown_by_one_name_are_both_listed_and_neither_is_dropped(site):
    ids = {note(site[1], f"About {about}", "fact", [about]) for about in ("bench", "Bench Press")}
    with db.new_session() as s:
        [shown] = {tuple(memory.shown_about(s.get(MemoryNote, ref))) for ref in ids}
    out = site[0]("delete_entry", about=list(shown))
    assert not out.get("deleted") and {row["entry_id"] for row in out["matches"]} == ids
    end(site[1], min(ids), 0)
    assert ok(site[0]("delete_entry", about=list(shown)))["id"] == max(ids)


def test_a_note_on_any_bench_is_dropped_by_the_name_it_is_shown_by(site):
    ref = note(site[1], "No bench", "limit", ["bench"])
    assert ok(site[0]("delete_entry", about="bench press"))["id"] == ref


# ---------------------------------------------------------------- the days of a meal

def test_an_aim_about_a_meal_counts_the_days_of_that_meal(new):
    for n in range(1, 16):
        ok(services.log_food(new[1], {"date": ago(n).isoformat(), "entries": [
            {"description": "Dal", "kcal": 700, "meal": "dinner"},
            *([{"description": "Oats", "kcal": 300, "meal": "breakfast"}] if n in (4, 5) else [])]}, "web"))
    for meal, about in (("breakfast", "on 2 days"), ("dinner", "on 15 days"), ("lunch", "nothing is logged for it yet")):
        ref = note(new[1], f"A proper {meal}", "aim", [meal], 1)
        text = ask(new, show=["trends"])["results"][0]["says"][0]
        assert f'"A proper {meal}": {meal} {about}' in text or f'"A proper {meal}": {about}' in text, text
        end(new, ref, 0)
