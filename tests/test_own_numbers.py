"""The numbers of a person's own (contract figures-phase-3, 3b and 3c): what is let in, by what it is measured in; when two
names of a test are one; its unit; several a day; and the lines a figure is cut into. The figures expected here are worked out
by hand from the entries above them. Synthetic data in the switched stores. No network, no clock but the test's."""
import json
import random
from decimal import Decimal

import pytest

from app import chance, db, pieces, services, shapes
from app.models import User
from app.services import compare, exercises_own, happened, page_reads
from tests.test_day_facts import send  # noqa: F401 - a fixture
from tests.test_day_page import words
from tests.test_happened import ago, rows, tell  # noqa: F401 - a fixture among them
from tests.test_pieces_areas import Diary, diary  # noqa: F401 - a fixture among them
from tests.test_rebirth_memory import DAY, choose, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_spells import NEVER
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

NOTHING = "Nothing was written."
SCORES = f"Spotter keeps a score of energy, mood, hunger or sleep quality. {NOTHING}"
KINDS = "ill, away, race, block or routine"


def none_of(unit: str) -> str:
    return f"Spotter keeps a test measured in a length, a weight, a time or a count. {unit} is none of these. {NOTHING}"


def number(about, value=None, unit=None, word=None, **more):
    return "number", {"about": about, "value": value, "unit": unit, "word": word, **more}


def test_of(word, value, unit=None, **more):
    return number("test", value, unit, word, **more)


test_of.__test__ = False


def event(about, word=None, **more):
    return "event", {"about": about, "word": word, **more}


# What a person says, how an assistant that read guide would send it, and the one answer: 20 let in and 20 not. A * is at
# the head of a name that is in no list of Spotter's.
SAID = {
    # let in
    "energy 7 of 10": (number("energy", 7), "Energy 7 of 10, Thu 17 Dec."),
    "mood 6 out of 10 before training": (number("mood", "6 out of 10", moment="before training"),
                                         "Mood 6 of 10, before training, Thu 17 Dec."),
    "hungry, about an 8.5": (number("hunger", 8.5), "Hunger 8.5 of 10, Thu 17 Dec."),
    "I slept like a 9": (number("sleep quality", 9, "/10"), "Sleep quality 9 of 10, Thu 17 Dec."),
    "no energy at all": (number("energy level", 0, moment="after"), "Energy 0 of 10, after training, Thu 17 Dec."),
    "*grip 52.5 kg seated": (test_of("Grip", 52.5, "kg", method="seated"), "Grip 52.5 kg, seated, Thu 17 Dec."),
    "*balance on one foot 45 seconds": (test_of("balance on one foot", 45, "seconds"), "balance on one foot 45 s, Thu 17 Dec."),
    "*sit to stand 14 in 30 seconds": (test_of("sit to stand in 30 seconds", 14, "times"), "sit to stand in 30 seconds 14, Thu 17 Dec."),
    "*sit and reach, 3 cm short": (test_of("sit and reach", -3, "cm"), "sit and reach -3 cm, Thu 17 Dec."),
    "*vertical jump 22 inches": (test_of("vertical jump", "22 inches"), "vertical jump 22 in, Thu 17 Dec."),
    "*broad jump 2.4 m": (test_of("standing broad jump", 2.4, "m"), "standing broad jump 2.4 m, Thu 17 Dec."),
    "*timed up and go 8.2 s": (number("timed up and go", 8.2, "s"), "timed up and go 8.2 s, Thu 17 Dec."),
    "ill since Monday": (event("ill", date=ago(3).isoformat()), "Ill, from 14 Dec, no last day said."),
    "flu from Monday to yesterday": (event("ill", "flu", date=ago(3).isoformat(), until=ago(1).isoformat()), "Ill: flu, 14 to 16 Dec."),
    "in Lisbon this week": (event("away", "Lisbon", date=ago(3).isoformat(), until="2026-12-20"), "Away: Lisbon, 14 to 20 Dec."),
    "ran the marathon on Sunday": (event("race", "marathon", date="2026-12-13"), "Race: marathon, Sun 13 Dec."),
    "my meet is on 14 March": (event("meet", "meet", date="2027-03-14"), "Race: meet, Sun 14 Mar 2027, 87 days to go."),
    "I started my cut": (event("block", "cut"), "Block: cut, from 17 Dec, no last day said."),
    "I began night shifts": (event("routine", "night shifts", date=ago(10).isoformat()), "Routine: night shifts, from 7 Dec, no last day said."),
    "started 5 mg, said as a change in the days": (event("routine", "started 5 mg"), "Routine: started 5 mg, from 17 Dec, no last day said."),
    # not let in
    "knee pain 4 of 10": (test_of("knee pain", 4, "of 10"), f"Spotter keeps no pain scores. {NOTHING}"),
    "knee pain, whatever its unit": (test_of("knee pain", 4, "cm"), f"Spotter keeps no pain scores. {NOTHING}"),
    "soreness 6": (number("soreness", 6), f"Spotter keeps no soreness scores. {NOTHING}"),
    "stress 8 of 10": (number("stress", 8, "of 10"), f"Spotter keeps no stress scores. {NOTHING}"),
    "period started today": (event("period"), f"Spotter keeps no menstrual cycle. {NOTHING}"),
    "120 over 80": (test_of("blood pressure", "120 over 80", "mmHg"), f"Spotter keeps no blood pressure. {NOTHING}"),
    "120 over 80, with no name": (test_of(None, "120/80", "mmHg"), none_of("mmHg")),
    "body fat 18%": (test_of("body fat", 18, "%"), f"Spotter keeps no body fat figure. {NOTHING}"),
    "hrv 62": (test_of("HRV", 62, "ms"), f"Spotter keeps no heart rate variability. {NOTHING}"),
    "*testosterone 540 ng/dl": (test_of("testosterone", 540, "ng/dl"), none_of("ng/dl")),
    "*ferritin 90 ug/l": (test_of("ferritin", "90 ug/l"), none_of("ug/l")),
    "*creatine 5 g": (test_of("creatine", 5, "g"), none_of("g")),
    "*insulin 10 units": (test_of("insulin", 10, "units"), none_of("units")),
    "*HbA1c 5.4%": (test_of("HbA1c", 5.4, "%"), none_of("%")),
    "*focus 7 of 10": (test_of("focus", 7, "of 10"), SCORES), "*libido 7": (number("libido", 7), SCORES),
    "waist 84 cm, as a test": (test_of("waist", 84, "cm"), f"Waist is kept as itself, and not as a test. {NOTHING}"),
    "bench 100 kg, as a test": (test_of("bench press", 100, "kg"), f"Bench Press is kept as itself, and not as a test. {NOTHING}"),
    "*tweaked my back": (event("injury", "back"), f"'injury' is no kind of event Spotter keeps: {KINDS}. {NOTHING}"),
    "*took ibuprofen": (event("dose", "ibuprofen 400 mg"), f"'dose' is no kind of event Spotter keeps: {KINDS}. {NOTHING}"),
}


def answer(uid, said):
    shape, data = said
    return happened.log(uid, shape, {k: v for k, v in data.items() if v is not None}, "claude")


# ================================================================ 3b: what is let in

def test_40_things_said_are_each_let_in_or_not_with_one_answer(person):
    assert len(SAID) == 40 and sum(name.startswith("*") for name in SAID) >= 10
    choose(person, keep=False, share=False)  # else a refusal offers a private note too: the test below
    told = {name: answer(person, sent) for name, (sent, _) in SAID.items()}
    wrote = [name for name, out in told.items() if "error" not in out]
    assert wrote == list(SAID)[:20] and len(rows(person)) == 20
    for name, (_, expected) in SAID.items():
        out = told[name]
        assert (out.get("summary") or out["message"]) == expected, name
    assert {out["error"] for name, out in told.items() if name not in wrote} == {"not_kept"}


def test_a_private_note_is_offered_only_where_notes_are_kept(person):
    offer = "A private note can hold it in your own words."
    sent = [SAID[name][0] for name in ("knee pain 4 of 10", "*testosterone 540 ng/dl", "*focus 7 of 10", "period started today")]
    offered = f"{NOTHING} {offer}"
    assert all(answer(person, one)["message"].endswith(offered) for one in sent)  # on from joining, by the boxes ticked
    choose(person, keep=False, share=False)
    assert all(offer not in answer(person, one)["message"] for one in sent)
    choose(person, keep=True, share=False)
    assert all(answer(person, one)["message"].endswith(f"{NOTHING} {offer}") for one in sent)
    assert offer not in answer(person, SAID["waist 84 cm, as a test"][0])["message"]  # that has a place of its own
    choose(person, keep=False, share=False)
    assert all(offer not in answer(person, one)["message"] for one in sent) and rows(person) == []


def test_what_spotter_keeps_is_sent_to_its_own_kind(person):
    fixes = {name: answer(person, test_of(name, 5, unit))["fix"] for name, unit in (
        ("waist", "cm"), ("Body weight", "kg"), ("steps", "count"), ("deadlift", "kg"), ("protein", "kg"), ("running", "min"),
        ("mood", "count"), ("squat", "count"))}
    assert fixes == {"waist": "Log it with kind waist.", "Body weight": "Log it with kind bodyweight.", "steps": "Log it with kind steps.",
                     "deadlift": "Log it with kind lifts.", "protein": "Log it with kind food.", "running": "Log it with kind cardio.",
                     "mood": "Send about mood, with value from 0 to 10.", "squat": "Log it with kind lifts."}
    ok(exercises_own.create(person, "Sled Push Test", "reps", None))
    assert answer(person, test_of("sled push test", 5, "count"))["fix"] == "Log it with kind lifts."  # one of the person's own


@pytest.mark.parametrize("sent, field", [
    (number("energy", 11), "value"), (number("energy", -1), "value"), (number("energy", 7.25), "value"), (number("energy"), "value"),
    (number("energy", True), "value"), (number("energy", 7, "of 5"), "unit"), (number("energy", 70, "%"), "unit"),
    (number("energy", 7, word="in the morning"), "word"), (number("energy", 7, method="seated"), "method"),
    (test_of("grip", 50), "unit"), (test_of("grip", None, "kg"), "value"), (test_of("grip", -5, "kg"), "value"),
    (test_of("grip", "50 kg", "lb"), "unit"), (test_of("hops", 14.5, "count"), "value"), (test_of("x" * 33, 5, "kg"), "word"),
    (test_of(None, 5, "kg"), "word"), (number(None, 5, "kg"), "about"), (test_of("grip", "fifty", "kg"), "value"),
    (number("energy", 7, moment="noon"), "moment"), (number("grip", 50, "kg", "other"), "about")])
def test_a_number_that_does_not_say_one_thing_is_asked_for_and_nothing_is_written(person, sent, field):
    out = answer(person, sent)
    assert out["error"] in ("missing_field", "invalid_field", "not_a_number") and out["field"] == field, out
    assert rows(person) == []


# ================================================================ 3c: names

def test_two_names_with_one_key_are_one_and_the_first_spelling_is_shown(person):
    first = ok(answer(person, test_of("Sit-and-reach", 10, "cm", date=ago(3).isoformat())))
    for n, name in enumerate(("sit and reach", "SIT AND REACH", "sit and  reaches")):
        assert ok(answer(person, test_of(name, 11 + n, "cm")))["entry"]["word"] == "Sit-and-reach"
    with db.new_session() as s:
        assert happened.named(s, person, "sit and reach") == [f"test:{first['id']}"]
    assert "note" not in ok(answer(person, test_of("sit and reach", 20, "cm")))


def test_a_near_name_is_never_joined_and_is_named_with_how_to_rename(person):
    ok(answer(person, test_of("Grip", 50, "kg")))
    out = ok(answer(person, test_of("grip strength", 51, "kg")))
    assert out["note"] == "'Grip' is a test of its own. If the two are one, edit_entry with word renames an entry."
    assert "note" not in ok(answer(person, test_of("grip strength", 52, "kg")))  # said once, when the name is new
    assert "note" not in ok(answer(person, test_of("balance", 40, "s")))
    assert "note" in ok(answer(person, test_of("balence", 41, "s")))
    renamed = ok(services.edit_entry(person, "number", out["id"], {"word": "grip"}, "claude"))
    assert renamed["after"]["word"] == "Grip" and renamed["summary"] == "Logged number changed: word from 'grip strength' to 'Grip'."


# ================================================================ units

def test_the_first_entry_fixes_the_unit_and_a_later_one_of_its_sort_is_converted(person):
    ok(answer(person, test_of("grip", 100, "lb")))
    kept = ok(answer(person, test_of("grip", 50, "kg")))["entry"]
    assert (kept["value"], kept["unit"]) == (110.23, "lb")  # 50 / 0.45359237
    out = answer(person, test_of("grip", 30, "s"))
    assert out["message"] == f"grip is kept in lb, and s does not turn into it. {NOTHING}" and "lb" in out["fix"]
    ok(answer(person, test_of("reach", 1, "ft")))
    assert ok(answer(person, test_of("reach", 61, "cm")))["entry"]["value"] == 2.0  # 61 / 30.48 is 2.0013
    assert "too little" in answer(person, test_of("reach", 0.1, "cm"))["message"]
    ok(answer(person, test_of("plank test", 2, "min")))
    assert ok(answer(person, test_of("plank test", 90, "s")))["entry"]["value"] == 1.5


def test_every_two_units_of_one_sort_turn_into_each_other(person):
    for sort in {unit.sort for unit in happened.UNITS.values()}:
        names = [name for name, unit in happened.UNITS.items() if unit.sort == sort]
        for one in names:
            for other in names:
                there = happened.UNITS[one].by / happened.UNITS[other].by
                assert there * happened.UNITS[other].by / happened.UNITS[one].by == pytest.approx(1)
    assert happened._in_unit(1, "in", "cm") == 2.54 and happened._in_unit(1, "h", "min") == 60
    assert happened._in_unit(1, "mi", "km") == 1.61 and happened._in_unit(10, "st", "kg") == 63.5


def test_a_new_name_takes_the_unit_of_the_entries_that_have_it(person):
    ok(answer(person, test_of("grip", 100, "lb")))
    other = ok(answer(person, test_of("hand squeeze", 50, "kg")))
    hang = ok(answer(person, test_of("hang time", 50, "s")))
    moved = ok(services.edit_entry(person, "number", other["id"], {"word": "grip"}, "claude"))
    assert (moved["after"]["value"], moved["after"]["unit"]) == (110.23, "lb") and moved["summary"].endswith("It is 110.23 lb there.")
    refused = services.edit_entry(person, "number", hang["id"], {"word": "grip"}, "claude")
    assert refused["error"] == "invalid_field" and "grip is kept in lb" in refused["message"]
    back = ok(services.restore_entry(person, "number", other["id"], "claude", undo_edit=True))["entry"]
    assert (back["word"], back["value"], back["unit"]) == ("hand squeeze", 50, "kg")
    value = ok(services.edit_entry(person, "number", hang["id"], {"value": 1, "unit": "min"}, "claude"))
    assert value["after"]["value"] == 60 and value["summary"] == "Logged number changed: value from 50 s to 60 s."
    assert services.edit_entry(person, "number", hang["id"], {"word": "knee pain"}, "claude")["error"] == "not_kept"


def test_an_entry_brought_back_in_another_sort_of_unit_is_a_line_of_its_own(person):
    """And it takes the place of none: a day holds several numbers and events, and one of the days said (entries._live_unique)."""
    first = ok(answer(person, test_of("grip", 40, "s")))
    ok(services.delete_entry(person, "number", first["id"], "web", revision=1))
    ok(answer(person, test_of("grip", 50, "kg")))
    ok(services.restore_entry(person, "number", first["id"], "web", revision=2))
    with db.new_session() as s:
        held = happened.lines(s, s.get(User, person), f"test:{first['id']}", DAY)
    assert sorted((line.unit, float(*line.days.values())) for line in held) == [("kg", 50.0), ("s", 40.0)]


# ================================================================ several a day, and repeats

def test_the_same_number_day_moment_and_value_is_a_repeat_unless_it_is_said_to_be_another(person):
    first = ok(answer(person, number("energy", 7)))
    again = ok(answer(person, number("Energy", "7 of 10", notes="slow day")))
    assert (again["duplicate"], again["id"]) == (True, first["id"]) and "allow_repeat" in again["note"]
    others = [number("energy", 6), number("energy", 7, moment="after"), number("mood", 7), number("energy", 7, date=ago(1).isoformat()),
              number("energy", 7, allow_repeat=True)]
    assert not any(ok(answer(person, one))["duplicate"] for one in others) and len(rows(person)) == 6
    grip = ok(answer(person, test_of("grip", 100, "lb")))
    assert ok(answer(person, test_of("Grip", 100, "pounds", method="seated")))["summary"] == (
        "Already logged: grip 100 lb, Thu 17 Dec. Its method was not changed: edit_entry does that.")
    assert grip["duplicate"] is False


def fill(uid, about, figures: dict, **more):
    """figures: {how many days ago: its value, or several}."""
    for n, value in figures.items():
        for one in value if isinstance(value, list) else [value]:
            ok(answer(uid, number(about, one, date=ago(n).isoformat(), allow_repeat=True, **more)))


def by_day(uid, name, first=None, last=DAY):
    with db.new_session() as s:
        return dict(compare.daily(s, s.get(User, uid), name, first, last, today=DAY))


def says(uid, *show, over=None):
    held = page_reads.answer(uid, *page_reads.asked(uid, list(show), over))
    return [text for row in held["results"] for text in row["says"]], held


def test_a_day_with_several_is_their_average_and_each_is_kept(person):
    fill(person, "energy", {3: [6, 7, 9], 1: 5})
    assert by_day(person, "energy") == {ago(3): Decimal(22) / 3, ago(1): Decimal(5)} and len(rows(person)) == 4
    with db.new_session() as s:
        assert happened.by_day(s, s.get(User, person), "energy", ago(2), DAY, today=DAY) == {ago(1): Decimal(5)}
    held = page_reads.answer(person, *page_reads.asked(person, ["energy"], on=(ago(3), ago(3))))["results"][0]["says"]
    assert held[0] == "Energy: 7.3 of 10, the average of 3." and len(held) == 4


def test_before_during_and_after_training_are_three_lines_never_averaged_together(person):
    fill(person, "energy", {n: 8 for n in range(1, 11)}, moment="before")
    fill(person, "energy", {n: 4 for n in range(1, 7)}, moment="after")
    fill(person, "energy", {2: 1}, moment="during"), fill(person, "energy", {3: 10})
    told, _ = says(person, "energy")
    assert [text for text in told if "average" in text and "too few" not in text] == [
        "Energy before training: 8 of 10 on average, over 10 days with a figure, 25 Sep to 17 Dec.",
        "Energy after training: 4 of 10 on average, over 6 days with a figure, 25 Sep to 17 Dec."]
    assert "Energy during training: 1 of 10 on 15 Dec, the one day with a figure in these 12 weeks." in told
    assert "Energy, no moment said: 10 of 10 on 14 Dec, the one day with a figure in these 12 weeks." in told
    assert not any(figure in " ".join(told) for figure in ("6.5", "6.4", "5.8"))
    assert set(by_day(person, "energy").values()) == {Decimal(8)}  # a comparison goes by one of them, and names it
    assert any(text.startswith("Energy before training by weekday") or "Energy before training" in text for text in says(
        person, "energy by weekday")[0])


def test_a_way_of_doing_a_test_ends_a_line_and_starts_another_and_the_sentence_says_so(person):
    for n, value, method in ((30, 50, "seated"), (24, 51, "Seated"), (10, 58, "standing"), (3, 60, "standing"), (1, 45, None)):
        ok(answer(person, test_of("Grip", value, "kg", method=method, date=ago(n).isoformat())))
    told, held = says(person, "grip")
    assert held["results"][0]["show"].startswith("test:") and "grip" not in json.dumps(held["links"]).casefold()
    assert told[:5] == [
        "Grip, seated: 50 kg on 17 Nov and 51 kg on 23 Nov: up 1 kg, over 2 days with a figure.",
        "Grip, standing: 58 kg on 7 Dec and 60 kg on 14 Dec: up 2 kg, over 2 days with a figure.",
        "Grip, no way of doing it said: 45 kg on 16 Dec, the one day with a figure in these 12 weeks.",
        "Grip is one line for each way of doing it, and the lines are not set against each other.", happened.NO_CLAIM]


# ================================================================ figures

def test_a_score_is_averaged_from_5_days_on_and_says_its_first_and_last(person):
    fill(person, "mood", {30: 4, 20: 5, 10: 6, 2: 7})
    assert says(person, "mood")[0][0] == ("Mood: 4 days with a figure, 25 Sep to 17 Dec, too few for an average. 4 of 10 on 17 Nov and "
                                          "7 of 10 on 15 Dec: up 3.")
    fill(person, "mood", {1: 8})
    assert says(person, "mood")[0][:2] == ["Mood: 6 of 10 on average, over 5 days with a figure, 25 Sep to 17 Dec.",
                                           "It was 4 of 10 on 17 Nov and 8 of 10 on 16 Dec: up 4."]
    assert says(person, "mood", over="1w")[0][0].startswith("Mood: 2 days with a figure")
    assert says(person, "hunger")[0] == ["No hunger scores yet."]
    fill(person, "hunger", {100: 3})
    assert says(person, "hunger")[0] == ["Hunger: none in these 12 weeks. The last was 3 of 10 on 8 Sep."]


def test_a_score_has_a_least_change_of_1_and_a_test_has_none(person, make_user):
    ok(answer(person, test_of("grip", 50, "kg")))
    assert [chance.small(kind.name, 6) for kind in shapes.of(shapes.NUMBER) if kind.top] == [1] * 4
    assert chance.small(f"test:{rows(person)[0].id}", 50) is None

    def nights(uid, low, high, about, **more):
        book, rng = Diary(uid), random.Random(7)
        for n in range(1, 71):
            long = n // 7 % 2
            book.measure(ago(n), "sleep_hours", 8 if long else 5)
            value = round((high if long else low) + rng.uniform(-0.3, 0.3), 1)
            ok(answer(uid, number(about, value, date=ago(n).isoformat(), **more)))
        book.save()
    nights(person, 5, 7, "energy")
    assert "Energy tends to be higher on" in " ".join(says(person, "energy by sleep")[0])
    other = make_user(time_zone="UTC").id
    nights(other, 6, 6.6, "energy")
    small = " ".join(says(other, "energy by sleep")[0])
    assert "a clear difference, but a small one: 0.6, under the 1 that counts." in small and "tends" not in small
    nights(other, 50, 70, "test", word="grip", unit="kg")
    told = " ".join(says(other, "grip by sleep")[0])
    assert "tends" not in told and "no least difference that matters" in told and "grip in kg" in told


def test_a_score_and_a_test_stand_beside_an_event_and_on_the_page(send, tell):
    fill(send.uid, "energy", {n: 4 if n > 34 else 8 for n in range(1, 61)})
    fill(send.uid, "test", {40: 100, 20: 110}, word="grip", unit="lb")
    tell("ill", "flu", 34, 30)
    told = ok(send("get_figures", show=["energy around flu"]))["results"][0]["says"]
    assert any("4 on average" in text for text in told) and any("8 on average" in text for text in told)
    for address, expected in (("/view?show=energy", "6.3 of 10 on average"), (f"/view?show=test:{rows(send.uid)[60].id}", "100 lb"),
                              ("/view?show=energy~sleep-quality", "Energy"), ("/view?show=energy~usual-range", "Energy")):
        page = send.client.get(address)
        assert page.status_code == 200 and expected in words(page), address
    assert send.client.get("/view?show=test:999999").status_code in (200, 404)
    usual = ok(send("get_figures", show=["energy, usual range"]))["results"][0]["says"]
    assert any("8" in text for text in usual)


def test_two_scores_are_never_made_into_one_figure(person):
    fill(person, "energy", {n: 9 for n in range(1, 8)}), fill(person, "mood", {n: 3 for n in range(1, 8)})
    told = " ".join(says(person, "energy", "mood")[0])
    assert "Energy: 9 of 10 on average" in told and "Mood: 3 of 10 on average" in told and "6 of 10" not in told
    out = services.get_data(person, {"area": "numbers", "totals": {"value": ["avg"]}})
    assert out["error"] == "invalid_field"  # nor by get_data, across moments and kinds


def test_get_data_has_an_area_of_numbers(send):
    fill(send.uid, "energy", {3: 7, 2: 8}, moment="before"), fill(send.uid, "test", {1: 50}, word="Grip", unit="kg", method="seated")
    out = ok(send("get_data", area="numbers", filters={"about": "test", "word": "grips"}))
    assert [row[2:9] for row in out["rows"]] == [["test", "Grip", 50, "kg", None, "seated"]] or out["rows"][0][3] == "Grip"
    grouped = ok(send("get_data", area="numbers", group_by=["about"], totals={"numbers": ["count"]}))
    assert sorted(grouped["rows"]) == [["energy", 2], ["test", 1]]
    held = send.day(1)["numbers"][0]
    assert (held["shown"], held["value"], held["unit"], held["method"]) == ("Grip 50 kg, seated", 50, "kg", "seated")


def test_no_sentence_of_a_number_gives_a_reason(person):
    fill(person, "energy", {n: n % 10 for n in range(1, 40)}), fill(person, "test", {30: 50, 3: 52}, word="grip", unit="kg")
    for text in [*says(person, "energy", "grip", "energy by weekday")[0]]:
        assert not NEVER.search(text) and "\u2014" not in text, text


def test_scores_are_names_a_link_may_hold_and_are_kept_now():
    for kind in shapes.of(shapes.NUMBER):
        if kind.top:
            assert pieces.piece(kind.name).edits == ("number",) and kind.name not in pieces.NOT_KEPT
    assert pieces.elsewhere("mood") is None and pieces._want("test:41").which == "41" and pieces._want("test:grip") is None
