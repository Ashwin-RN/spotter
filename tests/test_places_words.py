"""The words and the sets on a card by its places (docs/contracts/card-says.md): a drop set as 1 set, how a lift, a weight and food have
gone, what a correction changed, and what a try that did not go in says. Everything is logged through the MCP functions, no network, and
the clock is frozen at Thursday 17 December 2026."""
import json
from datetime import date

import pytest

from app import db
from app.fitness_store import PlanGoal
from app.services import cards, entries, places, question_card
from tests.test_cards import ago, call, chat, food, run, weigh  # noqa: F401 - chat is a fixture
from tests.test_places import asked, goal, only, part, sent, words
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

BENCH = "Bench Press"


def done(kg, reps, on=False, lift=BENCH):
    return {"movement": lift, "weight_kg": kg, "reps": reps, **({"same_set": True} if on else {})}


def sets(*parts):
    return {"kind": "lifts", "parts": list(parts)}


DROPS = [done(80, 8), done(80, 8), done(80, 8), done(60, 6, True), done(40, 8, True)]


def blocks(part):
    """The blocks of the one lift of a part."""
    [row] = part["picture"]["rows"]
    return row["blocks"]


def fix(chat, entry, revision=1, kind="food", **details):  # noqa: F811
    """The part of a correction by itself."""
    return part(chat, "edit_entry", kind=kind, entry_id=entry, revision=revision, details=details)


def since(part):
    return [row["words"] for row in part["compared"] if row["kind"] == "since"]


def sessions(part):
    return [row for row in part["compared"] if row["kind"] == "session"]


# ================================================================ a drop set is 1 set

def test_3_sets_with_drops_after_the_last_are_3_blocks_and_the_drops_are_no_other_weight(chat):  # noqa: F811
    lift = part(chat, **sets(*DROPS))
    first, second, third = blocks(lift)
    assert "steps" not in first and "steps" not in second and third["steps"] == [["8", 80], ["6", 60], ["8", 40]]
    assert third["says"] == "Set 3: 80 kg × 8, then 60 × 6, then 40 × 8"
    assert lift["answer"]["words"] == "80 kg" and lift["picture"]["rows"][0]["text"] == "80 kg × 8, 8, 8, then 60 × 6, then 40 × 8"
    assert [block["under"] for block in (first, second, third)] == ["", "", "80 kg, 60 kg, 40 kg"]


def test_a_rest_pause_is_1_block_with_steps_of_1_weight(chat):  # noqa: F811
    [block] = blocks(part(chat, **sets(done(80, 8), done(80, 3, True), done(80, 2, True))))
    assert block["steps"] == [["8", 80], ["3", 80], ["2", 80]] and block["under"] == ""


def test_the_set_after_a_drop_set_is_counted_as_the_next_one(chat):  # noqa: F811
    held = blocks(part(chat, **sets(*DROPS, done(70, 5), done(50, 5, True))))
    assert len(held) == 4 and [block["says"][:5] for block in held[2:]] == ["Set 3", "Set 4"]


def test_a_drop_set_alone_is_1_block_with_the_weight_it_began_at(chat):  # noqa: F811
    lift = part(chat, **sets(done(80, 8), done(60, 6, True), done(40, 8, True)))
    [block] = blocks(lift)
    assert (lift["answer"]["value"], lift["answer"]["words"]) == (80, "80 kg") and block["steps"] == [["8", 80], ["6", 60], ["8", 40]]


def test_a_drop_set_with_another_lift_in_between_keeps_its_steps_and_counts_once(chat):  # noqa: F811
    both = part(chat, **sets(done(80, 8), done(60, 10, lift="Back Squat"), done(60, 6, True)))
    bench, squat = both["picture"]["rows"]
    assert [block["steps"] for block in bench["blocks"]] == [[["8", 80], ["6", 60]]]
    assert [block["words"] for block in squat["blocks"]] == ["10"] and "steps" not in squat["blocks"][0]
    assert both["answer"] == {"words": "2 sets"}


@pytest.mark.parametrize("kg", [None, 0])
def test_a_drop_with_no_weight_on_it_is_still_a_step(chat, kg):  # noqa: F811
    one = {"movement": "Pull-Up", "reps": 8, **({} if kg is None else {"weight_kg": kg})}
    [block] = blocks(part(chat, **sets(one, {**one, "reps": 4, "same_set": True})))
    assert block["steps"] == [["8", 0], ["4", 0]]


def test_a_drop_set_has_its_steps_on_a_lift_with_a_long_record_too(chat):  # noqa: F811
    for n in (28, 21, 14, 7, 3):
        chat.send(**chat.lifts(BENCH, 75, n=n))
    lift = part(chat, **sets(*DROPS))
    assert lift["picture"]["kind"] == "sets" and [len(block.get("steps", [1])) for block in blocks(lift)] == [1, 1, 3]
    assert words(lift["compared"]) == ["75 kg on 14 Dec"]


def test_a_drop_added_in_a_later_message_is_shown_with_its_whole_set(chat):  # noqa: F811
    chat.send(**sets(done(80, 8), done(80, 8)))
    [block] = blocks(part(chat, **sets(done(60, 6, True))))
    assert block["steps"] == [["8", 80], ["6", 60]] and block["says"].startswith("Set 2: ")


def test_a_drop_set_has_no_semicolon_as_a_part_as_a_line_and_in_an_answer(chat):  # noqa: F811
    lifted = sets(*[done(70, 5)] * 3, done(60, 6, True))
    part(chat, **lifted, date=ago(3))
    beside = sent(chat, items=[food(("Rice", 200, {})), lifted])
    assert beside["lines"][0]["name"] == BENCH and "then 60 × 6" in beside["lines"][0]["words"]
    assert "; " not in json.dumps([beside, asked(chat, "bench press")], ensure_ascii=False)


# ================================================================ a lift that was logged

@pytest.mark.parametrize("parts, figure, under", [
    ([done(72.5, 5), done(72.5, 5), done(72.5, 4), done(60, 8, True)], "72.5 kg", ["", "", "72.5 kg, 60 kg"]),
    ([done(60, 10), done(70, 8), done(75, 5)], "up to 75 kg", ["60 kg", "70 kg", "75 kg"]),
    ([done(75, 5), done(75, 5)], "75 kg", ["", ""]),
    ([{"movement": "Pull-Up", "reps": n} for n in (10, 8, 6)], "up to 10 reps", ["", "", ""]),
    ([{"movement": "Plank", "time_s": 60}] * 2, "60 s", ["", ""]),
], ids=["a drop", "3 weights", "1 weight", "reps", "time"])
def test_a_lift_says_what_was_lifted_and_each_weight_that_differs_stands_under_its_block(chat, parts, figure, under):  # noqa: F811
    lift = part(chat, **sets(*parts))
    assert (lift["answer"]["words"], [block["under"] for block in blocks(lift)]) == (figure, under)


def test_a_new_best_says_what_it_was_and_on_which_day_and_a_lighter_day_says_nothing_of_it(chat):  # noqa: F811
    chat.send(**chat.lifts(BENCH, 70, n=6))
    assert part(chat, **chat.lifts(BENCH, 72.5))["note"] == "New best: estimated max 84.6 kg. It was 81.7 kg on 11 Dec"
    assert "best" not in json.dumps(part(chat, **chat.lifts(BENCH, 60)))


# ================================================================ a line has 5 points

@pytest.mark.parametrize("entry", [lambda n: weigh(80 + n / 10, n=n), lambda n: run(5, 30 + n, n=n)], ids=["a weigh-in", "a run"])
def test_a_log_has_a_line_from_the_5th_point_on(chat, entry):  # noqa: F811
    drawn = [part(chat, **entry(n)).get("picture", {}).get("kind") for n in range(6, 0, -1)]
    assert places.POINTS == 5 and drawn == [None] * 4 + ["line"] * 2


@pytest.mark.parametrize("show, entry", [("weight", lambda chat, n: weigh(80 + n / 10, n=n)), ("bench press", lambda chat, n: chat.lifts(BENCH, 90 - n, n=n))])
def test_a_question_has_a_line_from_the_5th_point_on_and_its_words_before(chat, show, entry):  # noqa: F811
    for n in range(6, 2, -1):
        chat.send(**entry(chat, n))
    few = only(chat, show)
    assert "picture" not in few and few["answer"]["value"] and "14 Dec" in few["note"]
    chat.send(**entry(chat, 1))
    [line] = (enough := only(chat, show))["picture"]["lines"]
    assert len(line["points"]) == 5
    assert [said.partition(" since ")[2] for said in since(few) + since(enough)] == ["11 Dec"] * 2


def test_a_week_with_nothing_in_it_is_no_point(chat):  # noqa: F811
    """Runs in 4 weeks of 12, then in a 5th: the weeks between are no entries."""
    for n in (80, 60, 40, 20):
        chat.send(**run(5, 30, n=n))
    assert "picture" not in only(chat, "running")
    chat.send(**run(5, 30, n=1))
    [line] = only(chat, "running")["picture"]["lines"]
    assert len(line["points"]) > 5 and [number for _, number, *_ in line["points"] if number is not None] == [30] * 5


def test_a_day_said_to_be_without_food_is_a_point(chat):  # noqa: F811
    for n in range(5, 0, -1):
        chat.send(**food(("Water fast", 0, {}) if n == 3 else ("Rice", 1800, {}), n=n))
    [line] = only(chat, "calories", over="4w")["picture"]["lines"]
    assert [number for _, number, *_ in line["points"]] == [1800, 1800, 0, 1800, 1800] and "gaps" not in line


# ================================================================ how a lift has gone

def test_a_lift_asked_for_has_its_answer_and_its_last_3_sessions_the_latest_first(chat):  # noqa: F811
    for n, kg in ((20, 60), (16, 62.5), (13, 65), (6, 70)):
        chat.send(**chat.lifts(BENCH, kg, n=n))
    chat.send(**sets(done(72.5, 5), done(72.5, 4), done(60, 8, True)))
    lift = only(chat, "bench press")
    assert (lift["answer"]["words"], since(lift), lift["note"]) == ("84.6 kg", ["Up 14.6 kg since 27 Nov"], "Estimated max, a new best")
    assert [(one["when"], one["figure"]) for one in sessions(lift)] == [("17 Dec", "72.5 kg"), ("11 Dec", "70 kg"), ("4 Dec", "65 kg")]
    second = sessions(lift)[0]["blocks"][1]
    assert second["steps"] == [["4", 72.5], ["8", 60]] and second["under"] == "72.5 kg, 60 kg"


def test_the_sessions_of_a_lift_stand_once_whichever_way_it_is_asked(chat):  # noqa: F811
    for n in (24, 18, 12, 6, 0):
        chat.send(**chat.lifts(BENCH, 70 - n, n=n))
    both, alone = only(chat, "bench press", "bench press set by set"), only(chat, "bench press set by set")
    assert len(both["picture"]["lines"][0]["points"]) == 5 and len(sessions(both)) == 3
    assert "picture" not in alone and alone["compared"] == sessions(both)


def test_a_lift_past_its_best_says_what_the_best_was_and_its_day(chat):  # noqa: F811
    for n, kg in ((20, 60), (16, 60), (12, 60), (6, 72.5), (0, 70)):
        chat.send(**chat.lifts(BENCH, kg, n=n))
    lift = only(chat, "bench press")
    assert (lift["answer"]["words"], lift["note"]) == ("81.7 kg", "Estimated max")
    assert words(lift["compared"])[:2] == ["Up 11.7 kg since 27 Nov", "Best: 84.6 kg on 11 Dec"]


def test_a_lift_done_once_has_its_figure_and_its_sets_and_no_graph(chat):  # noqa: F811
    chat.send(**chat.lifts(BENCH, 70, n=2))
    lift = only(chat, "bench press")
    assert lift["answer"]["words"] == "81.7 kg" and "picture" not in lift and [row["kind"] for row in lift["compared"]] == ["session"]


def test_several_lifts_say_how_each_went_and_none_has_its_sets(chat):  # noqa: F811
    for n, kg in ((6, 70), (0, 72.5)):
        chat.send(items=[chat.lifts(BENCH, kg, n=n), chat.lifts("Back Squat", kg + 20, n=n)])
    held = asked(chat, "progress")["parts"]
    assert sorted(one["name"] for one in held) == ["Back Squat", BENCH]
    assert all(one["compared"] == [{"kind": "since", "words": "Up 2.9 kg since 11 Dec"}] and "a new best" in one["note"] for one in held)


@pytest.mark.parametrize("over", ["12w", "1y"])
@pytest.mark.parametrize("days, first", [((6, 0), "11 Dec"), ((9, 5, 1), "8 Dec"), ((40, 20, 1), "7 Nov")])
def test_a_lift_is_never_said_over_more_time_than_its_record(chat, days, first, over):  # noqa: F811
    for n in days:
        chat.send(**chat.lifts(BENCH, 72.5 if n == days[-1] else 70, n=n))
    lift = only(chat, "bench press", over=over)
    assert since(lift) == [f"Up 2.9 kg since {first}"] and "week" not in json.dumps(lift)


def test_a_lift_s_other_lines_have_a_card_and_no_change_of_the_lift_s_own(chat):  # noqa: F811
    for n in (20, 16, 12, 9, 6, 3):
        chat.send(**chat.lifts(BENCH, 80, n=n, reps_left=1))
    lift = only(chat, "lift:bench-press~reps-left")
    assert [len(line["points"]) for line in lift["picture"]["lines"]] == [6, 6] and lift["compared"] == []


# ================================================================ the change is the one the graph shows

def test_the_change_is_from_the_first_point_of_the_graph(chat):  # noqa: F811
    """There is a higher figure from before the graph begins, and the change is not from that one."""
    for n, kg in ((90, 60), (80, 50), (60, 60), (50, 65), (40, 70), (2, 80)):
        chat.send(**chat.lifts(BENCH, kg, n=n, reps=1))
    lift = only(chat, "bench press", over="12w")
    assert lift["picture"]["lines"][0]["points"][0][2:] == ["50 kg", "28 Sep"] and since(lift) == ["Up 30 kg since 28 Sep"]


def test_the_answer_in_the_chat_begins_with_the_change_on_the_card(chat):  # noqa: F811
    """One screen, one change: the same figure since the same day in the words of the chat and on the card."""
    for n in range(0, 64, 7):
        chat.send(items=[chat.lifts(BENCH, 90 - n / 4, n=n), weigh(80 + n / 10, n=n), run(5, 30 + n, n=n)])
    for n in range(0, 80, 10):
        chat.send(items=[food(("Rice", 2000 + 10 * day, {}), n=day) for day in range(n, n + 10)])
    for show, over in (("bench press", "12w"), ("bench press", "4w"), ("weight", "12w"), ("weight", "1y"), ("food", "1y"), ("run", "12w"), ("run", "1y")):
        [note] = since(only(chat, show, over=over))
        change, _, day = note.partition(" since ")
        for said in (chat.said["summary"], chat.said["results"][0]["says"][0]):
            head = said.partition(". ")[0] if note[:1].lower() + note[1:] in said else said.partition(" from ")[0]
            assert f"{change[:1].lower()}{change[1:]} since " in head and day in head, (show, over, note, said)


def test_food_is_set_beside_an_average_and_never_a_day_beside_a_day(chat):  # noqa: F811
    for n in range(0, 80, 10):
        chat.send(items=[food(("Rice", 1000 + 10 * day, {}), n=day) for day in range(n, n + 10)])
    # Weeks against weeks: 28 days of 1,655 kcal on average, and the last 27 whole days of 1,140.
    assert words(only(chat, "food", over="12w")["compared"]) == ["Down 515 kcal a day since the average of 29 Sep to 26 Oct"]
    days = only(chat, "food", over="4w")
    assert days["picture"]["lines"][0]["each"] == "day" and words(days["compared"]) == ["1,140 kcal a day on average, the 27 logged days before"]


def test_a_week_before_the_first_run_is_no_start(chat):  # noqa: F811
    for n in range(0, 40, 2):
        chat.send(**run(5, 60 - n / 2, n=n))
    ran = only(chat, "run", over="1y")
    [note] = since(ran)
    assert note.startswith("Up ") and float(note.split()[1]) < 200 and ran["picture"]["lines"][0]["points"][0][1] > 0


def test_no_place_of_a_card_says_how_a_figure_is_made(chat):  # noqa: F811
    """How long a sentence may be is held by the shape, which asked checks."""
    for n in (9, 5, 0):
        chat.send(items=[chat.lifts(BENCH, 70 - n, n=n), food(("Rice", 500, {}), n=n), weigh(80 + n / 10, n=n)])
    chat.send(**chat.lifts("Back Squat", 90, n=1))
    for show in (["trends"], ["progress"], ["muscles", "food", "weight"], ["bench press", "back squat"]):
        said = json.dumps(asked(chat, *show)["parts"], ensure_ascii=False)
        assert not any(text in said for text in ("None for", "two figures", "nothing logged")), said


# ================================================================ goals

def test_a_little_to_go_is_said_as_it_is_and_never_as_0(chat):  # noqa: F811
    chat.send(**weigh(76, n=3))
    chat.send("set_goal", kind="bodyweight", target_value=75, weight_unit="kg")
    weight = part(chat, **weigh(75.04))
    assert weight["answer"]["words"] == "75.04 kg" and words(weight["next"]) == ["0.04 kg to go"]
    alone = only(chat, "goals")
    assert (alone["answer"]["words"], words(alone["compared"]), words(alone["next"])) == ("75.04 kg", ["Body weight 75 kg"], ["0.04 kg to go"])


def begun(chat, n):  # noqa: F811
    """The one goal of the person, as if it was set n days ago."""
    with db.session_scope() as s:
        s.query(PlanGoal).filter(PlanGoal.user_id == chat.uid).one().start_date = date.fromisoformat(ago(n))


def raw(chat, show):  # noqa: F811
    """The one part of an answer, not held to the shape."""
    [one] = question_card.of(chat.uid, call(chat.client, chat.token, "get_figures", show=[show]))["card"]["parts"]
    return one


def test_goals_have_no_periods_as_a_period_changes_nothing_in_them(chat):  # noqa: F811
    for n in (80, 70, 60, 50, 40, 25, 20, 15, 10, 5, 0):
        chat.send(**weigh(80 + n / 100, n=n))
    ok(goal(chat, kind="bodyweight", target_value=77))
    begun(chat, 80)
    assert raw(chat, "goals")["picture"]["kind"] == "line" and "periods" not in raw(chat, "goals")["picture"]
    card = question_card.of(chat.uid, call(chat.client, chat.token, "get_figures", show=["goals"]))["card"]
    weight = asked(chat, "weight")
    assert card["ask"]["over"] is None and weight["ask"]["over"] == "12w" and weight["parts"][0]["picture"]["periods"]["chosen"] == "12w"


def test_a_line_ends_on_the_later_weigh_in_of_a_day(chat):  # noqa: F811
    for n in (6, 5, 4, 3):
        chat.send(**weigh(74.2, n=n))
    ok(call(chat.client, chat.token, "set_goal", kind="bodyweight", target_value=77.2, weight_unit="kg"))
    begun(chat, 6)  # set on the day of the first
    chat.send(**weigh(74.9))
    logged = part(chat, **weigh(75.6))
    for one in (logged, raw(chat, "goals"), raw(chat, "weight")):
        [line] = one["picture"]["lines"]
        assert one["answer"]["words"] == line["points"][-1][2] == "75.6 kg" and len(line["points"]) == 5


# ================================================================ a try that did not go in

@pytest.mark.parametrize("wrong", [{"kind": "food", "details": {"kcal": 500}}, {"kind": "cardio", "details": {"activity": "walk"}}])
def test_a_refusal_the_assistant_can_mend_says_nothing_that_a_later_card_makes_untrue(chat, wrong):  # noqa: F811
    held = part(chat, **wrong)
    assert chat.said["error"] and held == {"id": "refused", "name": "One try did not go in", "answer": {"words": "Nothing from that try was saved"},
                                           "compared": [], "next": []}


@pytest.mark.parametrize("gap, name", [({"kind": "bodyweight", "details": {}}, "Weigh-in"), ({"kind": "cardio", "details": {"activity": "walk"}}, "Walk")])
def test_what_waits_for_something_left_out_is_named_with_no_field_s_name(chat, gap, name):  # noqa: F811
    """The rest of the message is saved, and is the part."""
    card = sent(chat, items=[food(("Rice", 200, {})), gap])
    assert [one["name"] for one in card["parts"]] == ["Dinner"]
    assert card["lines"] == [{"mark": "none", "name": f"Not logged yet: {name}", "words": "The chat asks about it first"}]


def test_a_weight_far_from_the_others_says_why_it_waits_and_asks(chat):  # noqa: F811
    for n in range(5, 0, -1):
        chat.send(**weigh(80, n=n))
    held = part(chat, **weigh(95))
    assert (held["name"], held["answer"]["words"], held["next"]) == ("Not logged yet: Body weight", "95 kg", [{"kind": "ask", "words": "Is it right?"}])
    assert held["note"].startswith("The weight differs from ")


# ================================================================ a correction

def test_a_changed_food_says_what_it_is_what_it_was_and_what_is_left_apart(chat):  # noqa: F811
    chat.settings(protein_target_g=120)
    chat.send(**food(("Chicken curry with rice", 560, {"protein_g": 30, "carbs_g": 64, "fat_g": 18, "portion": "200 g rice"})))
    curry = fix(chat, chat.said["ids"][0], kcal=495, protein_g=29, carbs_g=50, fat_g=17, portion="150 g rice", estimated=True)
    assert (curry["name"], curry["answer"]["words"], curry["answer"]["note"]) == ("Chicken curry with rice, corrected", "495 kcal", "Estimated")
    assert words(curry["compared"]) == ["It was 560 kcal", "150 g rice, was 200 g rice"]
    assert words(curry["next"]) == ["About 91 g protein left today"]


def test_a_change_of_one_thing_says_that_one(chat):  # noqa: F811
    chat.send(**food(("Peanuts", 136, {"protein_g": 6})))
    nuts = chat.said["ids"][0]
    assert words(fix(chat, nuts, 1, protein_g=10)["compared"]) == ["Protein 10 g, was 6 g"]
    assert words(fix(chat, nuts, 2, portion="2 handfuls")["compared"]) == ["2 handfuls"]
    began = db.utcnow()
    out = entries.edit_entry(chat.uid, "food_entry", nuts, {"protein_g": None}, "web")
    [gone] = words(cards.of(chat.uid, "edit_entry", out, began)["card"]["parts"][0]["compared"])
    assert gone.startswith("Protein") and gone.endswith("was 10 g")
    chat.send(**weigh(80))
    assert words(fix(chat, chat.said["id"], kind="bodyweight", kg=79)["compared"]) == ["It was 80 kg"]


def test_corrections_in_one_call_each_say_all_that_they_were(chat):  # noqa: F811
    chat.send(**food(("Pizza", 1200, {"portion": "4 slices"}), ("Beer", 300, {"portion": "2"})))
    pizza, beer = chat.said["ids"]
    card = sent(chat, "edit_entry", items=[
        {"kind": "food", "entry_id": pizza, "revision": 1, "details": {"kcal": 900, "portion": "3 slices"}},
        {"kind": "food", "entry_id": beer, "revision": 1, "details": {"kcal": 150, "portion": "1"}}])
    assert [(line["name"], line["figure"]["words"], line["was"]["words"], line["words"]) for line in card["lines"]] == [
        ("Pizza", "900 kcal", "1,200 kcal", "3 slices, was 4 slices"), ("Beer", "150 kcal", "300 kcal", "1, was 2")]


def test_a_changed_workout_says_the_lift_that_changed(chat):  # noqa: F811
    chat.send(**chat.lifts(BENCH, 80))
    lift = part(chat, "edit_entry", kind="lifts", entry_id=chat.said["id"], revision=1, parts=[done(85, 5)] * 3)
    assert (lift["name"], lift["answer"]["words"]) == ("Bench Press, corrected", "3 × 5 at 85 kg")
    assert words(lift["compared"]) == ["It was 3 × 5 at 80 kg"]


def test_a_change_of_any_other_kind_has_the_answer_s_whole_sentences(chat):  # noqa: F811
    chat.send(kind="climb", details={"scale": "V", "grade": "V3", "attempts": 2, "completed": True})
    climb = part(chat, "edit_entry", kind="climb", entry_id=chat.said["id"], revision=1, date=ago(1), details={"grade": "V6"})
    assert climb["answer"]["words"] == "V6" and climb["note"].endswith("Grade from V3 to V6")
    chat.send(kind="number", details={"about": "grip", "value": 40, "unit": "kg"})
    grip = part(chat, "edit_entry", kind="number", entry_id=chat.said["id"], revision=1, details={"value": 45})
    assert grip["answer"]["words"] == "Value from 40 kg to 45 kg"


def test_what_is_left_after_a_correction_is_said_with_about_where_a_food_is_not_known(chat):  # noqa: F811
    """The day's protein without one of its foods is too low, so what is left of the target is too high to be said as it stands."""
    chat.settings(protein_target_g=100)
    chat.send(**food(("Pie", 600, {})))
    chat.send(**food(("Eggs", 200, {"protein_g": 18, "macros_estimated": False})))
    assert words(fix(chat, chat.said["id"], protein_g=20)["next"]) == ["About 80 g protein left today"]


# ================================================================ a note

def test_a_long_note_by_itself_gives_whole_sentences_and_always_the_first(chat):  # noqa: F811
    short = "Left knee is sore after every long run"
    held = part(chat, kind="context", details={"about": "knee", "lasts": "until changed", "text": f"{short}. " * 8})
    assert held["answer"] == {"words": short} and set(held["note"].split(". ")) == {short}


# ================================================================ what the old card did right, and the places did not yet

def test_a_lift_put_in_place_of_another_names_the_one_that_went(chat):  # noqa: F811
    chat.send(**chat.lifts("Back Squat", 80))
    squat = chat.said["id"]
    lift = part(chat, "edit_entry", kind="lifts", entry_id=squat, revision=1, parts=[done(100, 5, lift="Deadlift")] * 2)
    said = [lift["answer"].get("words", ""), *words(lift["compared"])]
    assert any("Back Squat 3 × 5 at 80 kg" in text for text in said) and not any(text.startswith(",") for text in said), lift


def test_2_goals_are_a_row_each_that_says_what_it_is_and_how_far(chat):  # noqa: F811
    chat.send(**weigh(79))
    for sent_ in ({"kind": "bodyweight", "target_value": 75}, {"kind": "lift", "exercise": BENCH, "target_value": 100},
                  {"kind": "bodyweight", "target_value": 80}):
        ok(call(chat.client, chat.token, "set_goal", weight_unit="kg", **sent_))
    rows = only(chat, "goals")["compared"]
    assert {row["left"]["words"] for row in rows} == {
        "Body weight 75 kg. 4 kg to go", f"{BENCH} 100 kg. Nothing logged yet", "Body weight 80 kg. 1 kg to go"}
    assert len({row["id"] for row in rows}) == 3


def test_a_long_note_beside_something_else_gives_whole_sentences_too(chat):  # noqa: F811
    short = "Left knee is sore after every long run"
    note = {"kind": "context", "details": {"about": "knee", "lasts": "until changed", "text": f"{short}. " * 8}}
    [line] = sent(chat, items=[weigh(80), note])["lines"]
    assert {text.strip(". ") for text in line["words"].split(". ")} == {short}, line
