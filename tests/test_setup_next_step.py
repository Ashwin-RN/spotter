"""What is due today, the next step beside another answer, and a question sent apart from its thing (contract
first-time-set-up.md, piece 4). Made-up records in the switched stores, on Thu 17 Dec 2026. No network, no clock but the
test's."""
import re
from datetime import date, timedelta
from html import unescape

import pytest
from sqlalchemy import select

from app import db, mcp_server, pieces, services
from app.fitness_store import PlanRoutine
from app.services import due, page_reads, reads_details, wants
from tests.test_pieces_areas import Diary, ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import DAY, ok, person, site  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
ANSWERS = ("no", None, "program", "when_asked", "always")  # None: skipped
RULE = "Each next weight is by the usual rule, of 2009."
UP = "Bench Press, next weight: the usual rule, of 2009, says 62.5 kg next: "
NOTHING = "No workouts logged yet, and no program saved."


def answers(uid, value):
    with db.session_scope() as s:
        wants.keep(s, uid, {"next_step": value})


def routine(uid, name, *lifts):
    """A routine. A lift: (its name, sets, reps), or the whole item."""
    ok(services.save_routine(uid, {"name": name, "lifts": [
        x if isinstance(x, dict) else dict(zip(("exercise", "sets", "reps"), x)) for x in lifts]}, "claude"))


def program(uid, start=ago(10), weeks=4, **days):
    """days: the routine of a weekday, or of today, tomorrow and the day after."""
    named = {"today": 0, "tomorrow": 1, "in_two_days": 2}
    ok(services.save_program(uid, {"name": "Split", "start_on": start.isoformat(), "blocks": [{"weeks": weeks, "days": [
        {"weekday": WEEKDAYS[(DAY + timedelta(days=named[day])).weekday()] if day in named else day, "routine": name}
        for day, name in days.items()]}]}, "claude"))


def up(diary, lift="Bench Press", kg=60, reps=8, days=(7, 4)):
    """Two workouts after which the rule of 2009 says a heavier weight."""
    for n in days:
        diary.lift(ago(n), (lift, kg, reps), (lift, kg, reps + 1))
    return diary.save()


def gone(uid, kind, name):
    held = services.get_routines(uid)
    row = held["program"] if kind == "program" else next(x for x in held["routines"] if x["name"] == name)
    ok(services.delete_entry(uid, kind, row["id"]))


def figures(uid, *show, over=None, on=None) -> dict:
    ask, missed = page_reads.asked(uid, list(show), over, on)
    return page_reads.answer(uid, ask, missed)


def says(uid, *show, **more) -> list[str]:
    return [x for result in figures(uid, *show, **more)["results"] for x in result["says"]]


def page(client, show) -> str:
    got = client.get(f"/view?show={show}")
    assert got.status_code == 200
    return " ".join(re.sub(r"<[^>]+>", " ", unescape(got.text.split("<main")[1])).split())


# ================================================================ what is due

@pytest.mark.parametrize("text", [
    "due", "What should I lift today?", "today's workout", "today\u2019s workout", "next workout", "my next workout",
    "what is next", "What's next?", "what should I train", "what do I train tonight", "what should I do today",
    "what's my workout today", "next session", "what to train today", "do I train today", "is today a rest day"])
def test_what_people_say_for_it(person, text):
    ask, missed = page_reads.asked(person, [text])
    assert pieces.query(ask) == "show=workouts~due" and not missed
    assert page_reads.asked(person, [text], "4w")[0].wants == ask.wants


@pytest.mark.parametrize("text, link", [("workouts", "workouts"), ("what should I do in 45 minutes", "workouts~length:45"),
                                        ("next weight for bench", "lift:bench-press~next"), ("today", "day")])
def test_what_is_near_it_and_is_not_it(person, text, link):
    [want] = page_reads.asked(person, [text])[0].wants
    assert pieces.link_name(want) == link


def test_a_days_program_has_each_item_and_the_next_weight_where_the_rule_gives_one(diary):
    uid = up(diary).uid
    routine(uid, "Push", {"exercise": "Bench Press", "sets": 3, "reps": 8, "weight_kg": 40}, ("Barbell Row", 3, 10),
            {"exercise": "Plank", "sets": 3, "time_s": 60}, {"exercise": "Farmer's Carry", "sets": 2, "distance_m": 40},
            {"exercise": "Rowing Machine", "minutes": 10})
    program(uid, today="Push")
    assert says(uid, "due") == [
        "Split, week 2 of 4. Today: Push.", RULE, "Bench Press 3 \u00d7 8, next weight 62.5 kg.", "Barbell Row 3 \u00d7 10.",
        "Plank 3 \u00d7 60 s.", "Farmer's Carry 2 \u00d7 40 m.", "Rowing Machine 10 min."]


def test_the_next_weight_goes_by_the_reps_of_that_days_routine(diary):
    """A lift done for 5 one day and for 12 another: each goes by its own 2 workouts, in due, beside the lift and when asked."""
    diary.lift(ago(8), ("Bench Press", 50, 12), ("Bench Press", 50, 13))
    uid = up(diary, kg=80, reps=5, days=(9, 4)).uid
    routine(uid, "Heavy", ("Bench Press", 3, 5)), routine(uid, "Light", ("Bench Press", 3, 12))
    program(uid, today="Light", tomorrow="Heavy")
    few = "Bench Press, next weight: none is given. It takes 2 workouts for 12 reps, warm-ups left out, with no break since."
    assert says(uid, "due")[-1] == "Bench Press 3 \u00d7 12." and says(uid, "next weight for bench for 12 reps") == [few]
    diary.lift(ago(6), ("Bench Press", 50, 12), ("Bench Press", 50, 13)), diary.save()
    assert says(uid, "due")[-1] == "Bench Press 3 \u00d7 12, next weight 52.5 kg."
    answers(uid, "always")
    beside = due.beside(uid, due.LIFT, ["Bench Press"])["next_step"]
    asked = says(uid, "next weight for bench for 12 reps")[0]
    assert beside == asked and "says 52.5 kg next: you did 50 kg \u00d7 12, 50 kg \u00d7 13 twice, on 9 Dec and 11 Dec" in asked
    assert "says 82.5 kg next" in says(uid, "next weight for bench for 5 reps")[0]
    assert "Your routines have 5 reps in Heavy and 12 reps in Light." in says(uid, "next weight for bench")[0]
    program(uid, today="Heavy", tomorrow="Light")
    assert says(uid, "due")[-1] == "Bench Press 3 \u00d7 5, next weight 82.5 kg."
    routine(uid, "Heavy", ("Bench Press", 1, 5), ("Bench Press", 3, 8))  # twice in one routine: no one number to go by
    assert says(uid, "due") == ["Split, week 2 of 4. Today: Heavy.", "Bench Press 1 \u00d7 5.", "Bench Press 3 \u00d7 8."]


def test_a_large_step_is_said_with_its_weight_and_a_pair_is_said_for_each_hand(diary):
    uid = up(diary, "Dumbbell Bench Press", 10).uid
    routine(uid, "Push", ("Dumbbell Bench Press", 3, 8))
    program(uid, today="Push")
    assert says(uid, "due")[-1] == (
        "Dumbbell Bench Press 3 \u00d7 8, next weight 12.5 kg in each hand, a large step of over 10%.")


def test_a_rest_day_names_the_next_day_with_a_routine(diary):
    uid = up(diary).uid
    routine(uid, "Push", ("Bench Press", 3, 8))
    program(uid, in_two_days="Push")
    assert says(uid, "due") == ["Split, week 2 of 4. Today is a rest day. Next: Push on Sat 19 Dec."]


def test_after_the_workout_it_says_what_was_done_and_the_next_day(diary):
    uid = up(diary).uid
    routine(uid, "Push", ("Bench Press", 3, 8)), routine(uid, "Pull", ("Barbell Row", 3, 8))
    program(uid, today="Push", tomorrow="Pull")
    diary.lift(DAY, ("Bench Press", 62.5, 8), ("Bench Press", 62.5, 9)), diary.cardio(DAY, "Outdoor Run", 20, 4)
    diary.climb(DAY, "V2"), diary.climb(DAY, "V3"), diary.save()
    assert says(uid, "due")[:4] == ["Done today: Bench Press, Outdoor Run and 2 climbs.", "Split, week 2 of 4. Today: Push.", RULE,
                                    "Next in Split: Pull on Fri 18 Dec."]


@pytest.mark.parametrize("start, words", [
    (DAY + timedelta(days=4), "No program is running. Split starts on Mon 21 Dec. First: Push on Thu 24 Dec."),
    (ago(38), "No program is running. Split ended on Sun 6 Dec, after 4 weeks.")])
def test_a_program_that_has_not_begun_or_has_ended_is_said_and_then_what_was_done(diary, start, words):
    uid = up(diary, days=(28, 21, 7, 4)).uid
    routine(uid, "Push", ("Bench Press", 3, 8))
    program(uid, start, today="Push")
    whole = [words, "Training is on record for 3 of the last 4 Thursdays.", "The last workout was on 13 Dec: Bench Press.",
             "Trained longest ago, of the muscles trained on 3 days or more: chest, 4 days ago; shoulders, 4 days ago; triceps, 4 "
             "days ago."]
    for value in ANSWERS:
        answers(uid, value)
        assert says(uid, "due") == (whole if value != "program" else [whole[0], whole[2]]), value


def test_a_routine_that_is_gone_is_named_and_a_program_that_is_gone_is_none(diary):
    uid = up(diary).uid
    routine(uid, "Push", ("Bench Press", 3, 8))
    program(uid, today="Push")
    gone(uid, "routine", "Push")
    assert says(uid, "due") == ["Split, week 2 of 4. Today: Push. Push is not saved now."]
    diary.lift(DAY, ("Bench Press", 60, 8)), diary.save()
    assert says(uid, "due")[-1] == "Next in Split: Push on Thu 24 Dec. Push is not saved now."
    gone(uid, "program", "Split")
    assert says(uid, "due")[1] == "No program is running."


def test_a_lift_that_was_renamed_since_is_still_found(diary):
    uid = up(diary).uid
    routine(uid, "Push", ("Bench Press", 3, 8))
    program(uid, today="Push")
    with db.session_scope() as s:  # as a sync of the list leaves it: the row renamed, the routine's old name an alias
        row = s.scalars(select(PlanRoutine).where(PlanRoutine.user_id == uid)).one()
        row.lifts = row.lifts.replace("Bench Press", "barbell bench")
    assert says(uid, "due")[-1] == "Bench Press 3 \u00d7 8, next weight 62.5 kg."
    assert says(uid, "next weight for bench")[0].startswith(UP)


def test_no_program_a_run_since_and_the_last_lifts(diary):
    up(diary, days=(21, 14, 7)).cardio(ago(2), "Outdoor Run", 30, 5)
    assert says(diary.save().uid, "due") == [
        "No program is running.", "Training is on record for 3 of the last 3 Thursdays.",
        "The last workout was on 15 Dec: Outdoor Run.", "The last with lifts was on 10 Dec: Bench Press.",
        "Trained longest ago, of the muscles trained on 3 days or more: chest, 7 days ago; shoulders, 7 days ago; triceps, 7 days "
        "ago."]


def test_a_climber_with_no_lifts(diary):
    for n in (10, 3):
        diary.climb(ago(n), "V2")
    assert says(diary.save().uid, "due") == ["No program is running.", "The last workout was on 14 Dec: 1 climb."]


def test_an_empty_record_says_so_in_one_sentence_and_nothing_is_added_to_it(diary):
    uid = diary.uid
    assert says(uid, "due") == [NOTHING]
    for value in ANSWERS:
        answers(uid, value)
        assert due.beside(uid, due.TODAY) == {} == due.beside(uid, due.LIFT, ["Bench Press"])


def test_it_is_about_today_whatever_days_are_asked(diary):
    uid = up(diary).uid
    whole = says(uid, "due")
    assert says(uid, "due", over="1y") == whole == says(uid, "due", on=(ago(60), ago(30)))


def test_its_page_has_the_sentences_and_no_periods(site):
    client, uid = site[0], site[2]
    up(Diary(uid)), routine(uid, "Push", ("Bench Press", 3, 8)), program(uid, today="Push")
    held = client.get("/view?show=workouts~due").text
    assert "What is next" in held and 'aria-label="How far back"' not in held
    text = page(client, "workouts~due")
    assert f"Split, week 2 of 4. Today: Push. {RULE} Bench Press 3 \u00d7 8, next weight 62.5 kg" in text


# ================================================================ what is added unasked: the contract's table

DAYS_PROGRAM = f"Split, week 2 of 4. Today: Push. {RULE} Bench Press 3 \u00d7 8, next weight 62.5 kg."
LATER = "Next time, by the usual rule of 2009: "
LOGGED = {"kind": "lifts", "parts": [{"movement": "Bench Press", "weight": 62.5, "reps": 8}] * 2}


@pytest.mark.parametrize("answer", ANSWERS, ids=str)
def test_the_next_step_of_each_place_by_each_answer(site, answer):
    """The 5 places by the 4 answers and a skip: a lift by name in get_figures and get_progress and on its page; today in
    get_log and on its page; and a logged workout."""
    client, token, uid, _ = site
    up(up(Diary(uid)), "Back Squat", 100, 5)
    routine(uid, "Push", ("Bench Press", 3, 8)), routine(uid, "Other", ("Back Squat", 3, 5)), program(uid, today="Push")
    answers(uid, answer)
    asked, always = answer in ("when_asked", "always"), answer == "always"
    in_program = asked or answer == "program"

    def of(name):
        return any(", next weight: the usual rule" in x for x in says(uid, name))
    assert of("bench") == in_program and of("squat") == asked  # the squat is in a routine, and in no day of the program
    for lift, there in (("bench", in_program), ("squat", asked)):
        said = call(client, token, "get_progress", exercise=lift).get("next_step")
        assert bool(said) == there and (said is None or "next weight: the usual rule" in said)
    assert (UP in page(client, "lift:bench-press")) == in_program
    assert ("Back Squat, next weight" in page(client, "lift:back-squat")) == asked
    assert call(client, token, "get_log").get("next_step") == (DAYS_PROGRAM if in_program else None)
    assert call(client, token, "get_log", days=7).get("next_step") == (DAYS_PROGRAM if in_program else None)
    assert "next_step" not in call(client, token, "get_log", date=ago(1).isoformat())
    assert ("Today: Push." in page(client, "day")) == in_program == ("Today: Push." in " ".join(says(uid, "today")))
    assert "next_step" not in call(client, token, "get_progress")
    logged = call(client, token, "log", **LOGGED)
    assert logged.get("next_step") == (
        f"{LATER}Bench Press 62.5 kg again (the workout on 13 Dec was at another weight)." if always else None)
    assert "next_step" not in call(client, token, "get_log") and "Today: Push." not in " ".join(says(uid, "today"))


def test_with_no_program_the_answers_that_ask_for_it_get_the_first_sentences(diary):
    uid = up(diary, days=(21, 14, 7)).uid
    first = "No program is running. Training is on record for 3 of the last 3 Thursdays. The last workout was on 10 Dec: Bench Press."
    for value, said in zip(ANSWERS, (None, None, None, first, first)):
        answers(uid, value)
        assert due.beside(uid, due.TODAY).get("next_step") == said


def test_nothing_is_added_where_the_rule_gives_no_weight_or_the_reps_are_not_known(diary):
    diary.lift(ago(4), ("Back Squat", 100, 5))
    uid = up(diary).uid
    routine(uid, "Legs", ("Back Squat", 3, 5))
    answers(uid, "always")
    assert not due.beside(uid, due.LIFT, ["Bench Press"])  # in no routine: nobody said how many reps
    assert not due.beside(uid, due.LIFT, ["Back Squat"])   # one workout of it
    assert not due.beside(uid, due.LOGGED, ["Back Squat", "Bench Press"])
    routine(uid, "Light", ("Bench Press", 3, 12)), routine(uid, "Heavy", ("Bench Press", 3, 8))
    assert not due.beside(uid, due.LIFT, ["Bench Press"])  # two routines that do not agree
    program(uid, today="Heavy", tomorrow="Light")
    assert UP in due.beside(uid, due.LIFT, ["Bench Press"])["next_step"]  # and today's is one of them
    answers(uid, "program")
    assert UP in due.beside(uid, due.LIFT, ["Bench Press"])["next_step"]


def test_a_day_said_to_be_rest_or_missed_gets_no_next_step(site):
    client, token, uid, _ = site
    up(Diary(uid)), routine(uid, "Push", ("Bench Press", 3, 8)), program(uid, today="Push"), answers(uid, "always")
    ok(call(client, token, "log", kind="day", details={"about": "training", "state": "rest"}))
    assert "next_step" not in call(client, token, "get_log") and "Split" not in page(client, "day")


def test_what_was_asked_for_too_is_not_said_twice(diary):
    uid = up(diary).uid
    routine(uid, "Push", ("Bench Press", 3, 8)), program(uid, today="Push"), answers(uid, "always")
    assert sum(UP in x for x in says(uid, "bench", "bench next weight")) == 1
    assert sum(UP in x for x in says(uid, "bench", "next weight for 8 reps")) == 1
    assert sum("Today: Push." in x for x in says(uid, "today", "due")) == 1
    assert not any(UP in x for x in says(uid, "bench", on=(ago(60), ago(3))))  # as it stood then: no next step


# ---------------------------------------------------------------- beside a log

@pytest.fixture
def lifter(site):
    client, token, uid, _ = site
    up(Diary(uid)), routine(uid, "Push", ("Bench Press", 3, 8)), routine(uid, "Pull", ("Barbell Row", 3, 8))
    program(uid, today="Push", tomorrow="Pull"), answers(uid, "always")
    return client, token, uid


def test_a_log_with_no_weight_to_give_says_the_programs_next_day(lifter):
    client, token, _ = lifter
    out = call(client, token, "log", kind="lifts", parts=[{"movement": "Plank", "minutes": 1}])
    assert out["next_step"] == "Next in Split: Pull on Fri 18 Dec."


def test_a_log_of_several_has_it_once_and_an_older_day_and_other_kinds_have_none(lifter):
    client, token, _ = lifter
    out = call(client, token, "log", items=[LOGGED, {"kind": "bodyweight", "details": {"weight": 80}}])
    assert out["next_step"].startswith(f"{LATER}Bench Press") and "next_step" not in str(out["results"])
    mcp_server.several_logged().model_validate(out)
    assert "next_step" not in call(client, token, "log", **LOGGED, date=ago(2).isoformat())
    for sent in ({"kind": "bodyweight", "details": {"weight": 81}, "allow_repeat": True},
                 {"kind": "cardio", "parts": [{"movement": "Outdoor Run", "minutes": 30, "distance": 5}]}):
        assert "next_step" not in ok(call(client, token, "log", **sent))


def test_a_log_that_asks_something_has_no_next_step(lifter):
    client, token, _ = lifter
    held = call(client, token, "log", kind="lifts", parts=[{"movement": "Bench Press", "weight": 160, "reps": 8}] * 2)
    assert held.get("held") and "next_step" not in held


@pytest.mark.parametrize("field, value", [("hand_check", "x"), ("units_note", "x"), ("ask", {"x": 1}), ("first_log", "x"),
                                          ("proposal", "x"), ("held", [1]), ("duplicate", True), ("waiting", True), ("note", "x")])
def test_never_beside_a_question_a_set_that_waits_or_a_duplicate(field, value, monkeypatch):
    monkeypatch.setattr(due, "beside", lambda *_: {"next_step": "said"})
    row = {"kind": "lift_session", "id": 1, "duplicate": False}
    assert mcp_server.with_next_step(1, row) == {**row, "next_step": "said"}
    assert mcp_server.with_next_step(1, {**row, field: value}) == {**row, field: value}
    several = {"results": [row, {"kind": "food_entry", field: value}]} if field in ("duplicate", "waiting", "note") else {
        "results": [row], field: value}
    assert mcp_server.with_next_step(1, several) == several


def test_a_call_sent_again_gets_the_next_step_as_it_is_then(lifter):
    client, token, uid = lifter
    sent = {**LOGGED, "key": "one-workout"}
    first = call(client, token, "log", **sent)
    answers(uid, "no")
    again = call(client, token, "log", **sent)
    assert again == {k: v for k, v in first.items() if k != "next_step"} and "next_step" in first
    answers(uid, "always")
    routine(uid, "Push", ("Barbell Row", 3, 8))
    assert call(client, token, "log", **sent)["next_step"] == "Next in Split: Pull on Fri 18 Dec."
    assert len(call(client, token, "get_log")["days"][0]["sessions"][0]["sets"]) == 2


def test_a_next_step_that_can_not_be_read_costs_the_log_nothing(lifter, monkeypatch):
    client, token, _ = lifter

    def fails(*_args, **_more):
        raise RuntimeError("down")
    monkeypatch.setattr(reads_details, "rule_of", fails)
    out = call(client, token, "log", **LOGGED)
    assert "error" not in out and out["id"] and "next_step" not in out


# ================================================================ a question sent apart from its thing

APART = {  # a question that needs a thing: (the thing, the link of the two together)
    "next weight": ("squat", "lift:back-squat~next"), "next weight for 8 reps": ("squat", "lift:back-squat~next:8"),
    "should I add weight on": ("squat", "lift:back-squat~next"), "left against right": ("squat", "lift:back-squat~left-right"),
    "set by set": ("bench", "lift:bench-press~inside"), "usual range": ("sleep", "sleep~usual-range"),
    "per kg of body weight": ("protein", "protein~per-kilo"), "kept up": ("running", "activity:run~weeks-kept"),
    "am I getting stronger or closer to failure": ("bench", "lift:bench-press~reps-left"),
    "since the break": ("bench", "lift:bench-press~break"), "in the morning": ("bench", "lift:bench-press~start:under-12"),
}


def links(uid, *show):
    ask, missed = page_reads.asked(uid, list(show))
    return [pieces.link_name(w) for w in ask.wants], [x["name"] for x in missed]


@pytest.mark.parametrize("side", APART)
def test_a_question_sent_by_itself_is_asked_of_the_one_thing_beside_it(person, side):
    thing, link = APART[side]
    [alone], _ = links(person, thing)
    assert links(person, side) == ([], [side])
    assert links(person, thing, side) == ([alone, link], []) and links(person, side, thing) == ([link, alone], [])
    assert links(person, thing, f"{thing} by weekday", side) == ([alone, f"{alone}~weekday", link], [])


def test_with_two_things_or_none_it_is_not_read(person):
    assert links(person, "squat", "bench", "next weight") == (["lift:back-squat", "lift:bench-press"], ["next weight"])
    assert links(person, "squat, bench", "next weight") == (["lift:back-squat", "lift:bench-press"], ["next weight"])
    assert links(person, "food", "next weight") == (["food"], ["next weight"])
    assert links(person, "day", "no goals", "next weight") == (["day", "-goal"], ["next weight"])
    assert links(person, "squat", "no food", "next weight") == (["lift:back-squat", "-food", "lift:back-squat~next"], [])
    out = page_reads.asked(person, ["next weight"])
    assert not out[0].wants and out[1][0]["why"].startswith("The next weight is of one lift")


@pytest.mark.parametrize("word", ["routine"])
def test_a_word_that_another_function_has_still_goes_there(person, word):
    ask, [miss] = page_reads.asked(person, ["squat", word])
    assert [pieces.link_name(w) for w in ask.wants] == ["lift:back-squat"] and "get_" in miss["why"]


@pytest.mark.parametrize("word, by", [("plateau", "level"), ("stuck", "level"), ("consistency", "weeks-kept"), ("best", "best-list")])
def test_a_word_that_get_figures_answers_now_is_of_the_lift_beside_it(person, word, by):
    assert links(person, "squat", word) == (["lift:back-squat", f"lift:back-squat~{by}"], [])


def test_squat_and_next_weight_is_what_squat_next_weight_gives(diary):
    uid = up(diary, "Back Squat", 100, 5).uid
    routine(uid, "Legs", ("Back Squat", 3, 5))
    both, whole = figures(uid, "squat", "next weight"), figures(uid, "squat next weight")
    assert "note" not in both and both["results"][1] == whole["results"][0] and "says 102.5 kg next" in whole["results"][0]["says"][0]
