"""The words on both cards: true whatever comes after them, short, whole sentences, and never of more time than the record holds.
Synthetic data through the MCP endpoint; no network; the clock is frozen."""
import json
from datetime import date

import pytest

from app import db, formatting
from app.fitness_store import PlanGoal
from app.services import cards, entries, question_card, subjects
from tests.test_cards import ago, chat, food, run, weigh  # noqa: F401 - fixtures
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

BENCH = "Bench Press"


def on(n: int) -> str:
    day = date.fromisoformat(ago(n))
    return formatting.days(day, day, date.fromisoformat(ago(0)))


def edit(chat, entry, revision=1, kind="food", **details):
    return chat.line("edit_entry", kind=kind, entry_id=entry, revision=revision, details=details)


# ================================================================ a refusal

@pytest.mark.parametrize("sent", [
    {"kind": "food", "details": {"kcal": 500}}, {"kind": "cardio", "details": {"activity": "walk"}}])
def test_a_refusal_the_assistant_can_mend_says_nothing_that_a_later_card_makes_untrue(chat, sent):
    line = chat.line(**sent)
    assert chat.said["error"] and line == {"mark": "none", "name": "One try did not go in", "words": "Nothing from that try was saved"}


@pytest.mark.parametrize("gap, name", [({"kind": "bodyweight", "details": {}}, "Weigh-in"), ({"kind": "cardio", "details": {"activity": "walk"}}, None)])
def test_what_waits_for_something_left_out_is_named_with_no_field_s_name(chat, gap, name):
    """The rest of the message is saved, and has its card (the one-call rule of items)."""
    card = chat.send(items=[food(("Rice", 200, {})), gap])
    [line] = card["lines"]
    assert len(card["tiles"]) == 1 and line["mark"] == "none" and line["name"].startswith("Not logged yet: ")
    assert name is None or line["name"] == f"Not logged yet: {name}"
    assert line["words"] == "The chat asks about it first" and "missing" not in json.dumps(card) and "details" not in json.dumps(card)


def test_a_refusal_that_waits_for_the_person_says_what_it_waits_for(chat):
    assert chat.line(**weigh(80, n=-3))["words"].endswith("is still to come")
    for n in range(5, 0, -1):
        chat.send(**weigh(80, n=n))
    line = chat.line(**weigh(95))
    assert line["name"] == "Not logged yet: Body weight" and line["words"].endswith("Is it right?")


# ================================================================ a change

def test_a_changed_food_says_what_it_is_and_what_it_was(chat):
    chat.settings(protein_target_g=120)
    chat.send(**food(("Chicken curry with rice", 560, {"protein_g": 30, "carbs_g": 64, "fat_g": 18, "portion": "200 g rice"})))
    line = edit(chat, chat.said["ids"][0], kcal=495, protein_g=29, carbs_g=50, fat_g=17, portion="150 g rice", estimated=True)
    assert line["figure"] == "495 kcal"
    assert line["words"] == "It was 560 kcal. 150 g rice. It was 200 g rice. Protein: 91 g left today"


def test_a_change_of_one_thing_says_that_one(chat):
    chat.send(**food(("Peanuts", 136, {"protein_g": 6})))
    nuts = chat.said["ids"][0]
    assert edit(chat, nuts, 1, protein_g=10)["words"] == "Protein 10 g. It was 6 g"
    assert edit(chat, nuts, 2, portion="2 handfuls")["words"] == "2 handfuls"
    began = db.utcnow()
    out = entries.edit_entry(chat.uid, "food_entry", nuts, {"protein_g": None}, "web")
    assert cards.of(chat.uid, "edit_entry", out, began)["lines"][0]["words"] == "Protein was 10 g"
    chat.send(**weigh(80))
    assert edit(chat, chat.said["id"], kind="bodyweight", kg=79)["words"] == "It was 80 kg"


def test_corrections_in_one_call_each_say_what_they_were(chat):
    chat.send(**food(("Pizza", 1200, {"portion": "4 slices"}), ("Beer", 300, {"portion": "2"})))
    pizza, beer = chat.said["ids"]
    card = chat.send("edit_entry", items=[
        {"kind": "food", "entry_id": pizza, "revision": 1, "details": {"kcal": 900, "portion": "3 slices"}},
        {"kind": "food", "entry_id": beer, "revision": 1, "details": {"kcal": 150, "portion": "1"}}])
    assert [line["words"] for line in card["lines"]] == ["It was 1,200 kcal. 3 slices. It was 4 slices", "It was 300 kcal. 1. It was 2"]


def test_a_changed_workout_says_the_lift_that_changed(chat):
    chat.send(**chat.lifts(BENCH, 80))
    session = chat.said["id"]
    line = chat.line("edit_entry", kind="lifts", entry_id=session, revision=1,
                     parts=[{"movement": BENCH, "weight_kg": 85, "reps": 5}] * 3)
    assert line["words"] == "3 × 5 at 85 kg. It was 3 × 5 at 80 kg"


def test_a_lift_put_in_place_of_another_names_the_one_that_went(chat):
    chat.send(**chat.lifts("Back Squat", 80))
    line = chat.line("edit_entry", kind="lifts", entry_id=chat.said["id"], revision=1,
                     parts=[{"movement": "Deadlift", "weight_kg": 100, "reps": 5}] * 2)
    assert line["name"] == "Changed: Deadlift" and line["words"] == "2 × 5 at 100 kg. It was Back Squat 3 × 5 at 80 kg"


def test_a_change_of_any_other_kind_has_the_answer_s_whole_sentences(chat):
    chat.send(kind="climb", details={"scale": "V", "grade": "V3", "attempts": 2, "completed": True})
    line = chat.line("edit_entry", kind="climb", entry_id=chat.said["id"], revision=1, date=ago(1), details={"grade": "V6"})
    assert line["figure"] == "V6" and "Grade from V3 to V6" in line["words"]
    chat.send(kind="number", details={"about": "grip", "value": 40, "unit": "kg"})
    line = chat.line("edit_entry", kind="number", entry_id=chat.said["id"], revision=1, details={"value": 45})
    assert "from 40" in line["words"] and "to 45" in line["words"]


# ================================================================ sentences

def test_a_long_note_gives_whole_sentences_and_always_the_first(chat):
    short = "Left knee is sore after every long run."
    note = {"kind": "context", "details": {"about": "knee", "lasts": "until changed"}}
    for text in (f"{short} " * 8, "a very long word about it " * 12):
        words = chat.line(**{**note, "details": {**note["details"], "text": text.strip()}})["words"]
        assert text.startswith(words) and subjects.sentences(text.strip())[0] in words
        assert len(words) <= cards.LONG or len(subjects.sentences(words)) == 1


def test_no_card_has_a_semicolon_in_its_words():
    held = {"tiles": [{"note": "2 × 5 at 70 kg; 70 kg × 5, then 60 × 6.", "sets": {"parts": [["5; then", 70]]}}], "view": "/view?a=1;b=2"}
    assert cards.stops(held) == {
        "tiles": [{"note": "2 × 5 at 70 kg. 70 kg × 5, then 60 × 6.", "sets": {"parts": [["5. Then", 70]]}}], "view": "/view?a=1;b=2"}


def test_a_drop_set_has_none_on_either_card(chat):
    row = {"movement": BENCH, "weight_kg": 70, "reps": 5}
    parts = [row, row, row, {**row, "weight_kg": 60, "reps": 6, "same_set": True}]
    for n in (3, 0):
        logged = chat.send(kind="lifts", date=ago(n), parts=parts)
    answer = call(chat.client, chat.token, "get_figures", show=["bench press"])
    asked = question_card.of(chat.uid, answer)
    assert logged["tiles"] and asked["parts"]
    assert "; " not in json.dumps([logged, asked], ensure_ascii=False)


# ================================================================ a young record

@pytest.mark.parametrize("over", ["12w", "1y"])
@pytest.mark.parametrize("days", [(6, 0), (9, 5, 1), (40, 20, 1)])
def test_a_lift_is_never_said_over_more_time_than_its_record(chat, days, over):
    for n in days:
        chat.send(**chat.lifts(BENCH, 72.5 if n == days[-1] else 70, n=n, reps=5))
    answer = call(chat.client, chat.token, "get_figures", show=["bench press"], over=over)
    [part] = question_card.of(chat.uid, answer)["parts"]
    assert part["lines"][0]["note"] == f"Up 2.9 kg since {on(days[0])}"
    told = " ".join(answer["results"][0]["says"])
    assert f"from 81.7 kg to 84.6 kg, {len(days)} sessions so far." in told
    assert "weeks" not in told and "two figures" not in told


def test_since_names_the_day_the_earlier_best_was_done(chat):
    for n, kg in ((95, 70), (90, 80), (86, 75), (30, 85), (2, 90)):
        chat.send(**chat.lifts(BENCH, kg, n=n, reps=1))
    said = call(chat.client, chat.token, "get_figures", show=["bench press"], over="12w")["results"][0]["says"][0]
    assert said == f"{BENCH}: up 5 kg since {on(30)}. {BENCH}: its best is up 10 kg since {on(90)}. {BENCH}: estimated max from 80 kg to 90 kg, 2 sessions in these 12 weeks."


# ================================================================ one weight a day

def test_a_goal_s_line_ends_on_the_later_weigh_in_of_a_day(chat):
    for n in (6, 5, 4, 3):
        chat.send(**weigh(74.2, n=n))
    ok(call(chat.client, chat.token, "set_goal", kind="bodyweight", target_value=77.2, weight_unit="kg"))
    with db.new_session() as s:  # set on the day of the first
        s.query(PlanGoal).filter(PlanGoal.user_id == chat.uid).one().start_date = date.fromisoformat(ago(6))
        s.commit()
    chat.send(**weigh(74.9))
    chat.send(**weigh(75.6))
    for show in ("goals", "weight"):
        card = question_card.of(chat.uid, call(chat.client, chat.token, "get_figures", show=[show]))
        ends = [line["points"][-1][2] for part in card["parts"] for line in part.get("lines", ()) if line["points"]]
        assert ends == ["75.6 kg"], show


# ================================================================ a food nobody knows the protein of

def test_what_is_left_is_a_most_on_a_correction_too(chat):
    """The day's protein without one of its foods is too low, so what is left of the goal is too high to be said as it stands."""
    chat.settings(protein_target_g=100)
    chat.send(**food(("Pie", 600, {})))
    eggs = chat.send(**food(("Eggs", 200, {"protein_g": 18}))) and chat.said["id"]
    assert "Left at most today: 80 g protein" in json.dumps(edit(chat, eggs, protein_g=20))
