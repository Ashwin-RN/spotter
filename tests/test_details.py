"""What a person says of a set, a workout, a cardio entry or a climb beside its numbers (contract figures-phase-2, 2a to
2d): every row of shapes.DETAILS at its ends and past them, the words back, the text that is kept, and whose details each
set of an edited list has. Pure: no database, no network. The random edits run from a fixed seed."""

import json
import random

import pytest

from app import lifting, rules, shapes
from app.details import Set, carried, check, dump, load, words
from app.formatting import KG_KM, Units
from app.shapes import AMOUNT, CHOICE, DETAILS, FLAG, LABEL

ROWS = {row.name: row for row in DETAILS}
MILES = Units("lb", "mi")
ONE_PER_LEVEL = [(level, row) for row in DETAILS for level in row.of]


def kept(level, sent, entry=None):
    found, err = check(level, sent, entry)
    assert err is None, err
    return found


def refused(level, sent, entry=None, where=""):
    found, err = check(level, sent, entry, where)
    assert found == {} and err and err["error"] == "invalid_field", (found, err)
    return err


# ---------------------------------------------------------------- the table

def test_the_table_has_every_detail_and_label_of_the_contract():
    assert {row.name: row.of for row in DETAILS if row.kept != LABEL} == {
        "reps_left": ("set",), "warm_up": ("set",), "same_set": ("set",), "side": ("set",), "rest_s": ("set",),
        "effort": ("lift_session", "cardio_entry"), "minutes": ("lift_session",), "moving_min": ("cardio_entry",),
        "climbed_m": ("cardio_entry",)}
    assert {row.name: row.of for row in DETAILS if row.kept == LABEL} == {
        "technique": ("set",), "setup": ("set",), "gear": ("lift_session", "cardio_entry"), "route": ("cardio_entry",),
        "match": ("cardio_entry",), "result": ("cardio_entry",), "climb": ("climb",), "style": ("climb",)}


def test_no_name_of_a_level_means_two_details_and_every_row_says_its_own_words():
    for level in shapes.LEVELS:
        rows = shapes.details_of(level)
        names = [shapes.key(name) for row in rows for name in (row.name, *row.finds, *(way.name for way in row.ways))]
        assert len(set(names)) == len(names) == len(shapes.detail_names(level)), level
    for row in DETAILS:
        assert set(row.of) <= set(shapes.LEVELS) and row.kept in (AMOUNT, FLAG, CHOICE, LABEL)
        assert row.label and row.meaning and row.missing.startswith("no ") and row.says
        assert chr(0x2014) not in row.meaning + row.missing + row.says
    assert len({row.name for row in DETAILS}) == len(DETAILS)


# ---------------------------------------------------------------- each row at both ends, one past them, and nothing said

ENDS = {  # name: the lowest and the highest it takes, then what it refuses
    "reps_left": ((0, 0.5, 9.5, 10), (-0.5, 10.5, 2.3, 2.504, -1)),
    "rest_s": ((0, 1, 3600), (-1, 3601, 90.5)),
    "effort": ((0, 0.5, 10), (-0.5, 10.5, 7.2)),
    "minutes": ((1, 1.5, 600), (0, 0.9, 601, 600.04)),
    "moving_min": ((0.1, 45), (0, 0.04, -1, 45.1)),  # of an entry of 45 minutes
    "climbed_m": ((0, 0.01, 20_000), (-1, 20_001)),
}


def test_every_amount_takes_its_ends_and_nothing_past_them():
    assert set(ENDS) == {row.name for row in DETAILS if row.kept == AMOUNT}
    for name, (taken, not_taken) in ENDS.items():
        for level in ROWS[name].of:
            for value in taken:
                assert kept(level, {name: value}, {"minutes": 45}) == {name: value}
                assert kept(level, {name: str(value)}, {"minutes": 45}) == {name: value}
            for value in (*not_taken, "many", True, float("nan"), float("inf"), [3], {}):
                assert name in refused(level, {name: value}, {"minutes": 45})["message"]


def test_a_whole_number_is_kept_as_one_and_a_length_to_a_tenth():
    assert dump(kept("set", {"reps_left": 2.0, "rest_s": "180.0"})) == '{"reps_left":2,"rest_s":180}'
    assert kept("lift_session", {"minutes": 50.26}) == {"minutes": 50.3}


@pytest.mark.parametrize("level, row", ONE_PER_LEVEL, ids=lambda x: x if isinstance(x, str) else x.name)
def test_nothing_said_is_not_known_and_a_blank_clears(level, row):
    for nothing in (None, "", "  ", []):
        found = kept(level, {row.name: nothing})
        assert found == {row.name: None} and dump(found) is None and words(found) == ""
    assert kept(level, None) == kept(level, {}) == {}


def test_a_flag_is_true_or_false_and_false_is_not_nothing():
    assert words(kept("set", {"warm_up": True})) == "warm-up"
    assert dump(kept("set", {"warm_up": False})) == '{"warm_up":false}' and words({"warm_up": False}) == "not a warm-up"
    for value in ("true", 1, 0, "maybe", [True]):
        refused("set", {"warm_up": value})


def test_a_side_is_one_and_both_is_nothing_said():
    for said, side in (("left", "left"), ("L", "left"), ("Right side", "right"), ("both", None), ("Both sides", None)):
        assert kept("set", {"side": said}) == {"side": side}
    for value in ("middle", 1, True, ["left"]):
        assert "left or right" in refused("set", {"side": value})["message"]


def test_the_scale_of_ten_is_kept_as_reps_left_from_seven_up():
    for rpe, left in ((10, 0), (9, 1), (8.5, 1.5), (7, 3)):
        assert kept("set", {"rpe": rpe}) == {"reps_left": left}
    for rpe in (6.5, 6, 10.5, 8.3, 8.504):
        err = refused("set", {"rpe": rpe})
        assert "rpe" in err["message"] and "how many reps were left" in err["fix"]
    refused("lift_session", {"rpe": 8})  # effort of all of it is never made from a set's


def test_climbing_is_taken_in_feet_and_said_in_the_person_s_own():
    found = kept("cardio_entry", {"climbed_ft": 1000})
    assert found == {"climbed_m": 304.8}
    assert words(found, MILES) == "1,000 ft climbed" and words(found, KG_KM) == words(found) == "305 m climbed"
    assert kept("cardio_entry", {"climbed_ft": 65_616})["climbed_m"] <= 20_000
    assert words({"climbed_m": 20_000}, MILES) == "65,617 ft climbed"  # as it is shown it is taken back, as the end
    assert kept("cardio_entry", {"climbed_ft": 65_617}) == {"climbed_m": 20_000}
    refused("cardio_entry", {"climbed_ft": 65_618})


def test_time_moving_is_at_most_the_entry_s_minutes_as_both_are_kept():
    assert kept("cardio_entry", {"moving_min": 45.04}, {"minutes": 45.0}) == {"moving_min": 45}
    err = refused("cardio_entry", {"moving_min": 46}, {"minutes": 45.0})
    assert "46" in err["message"] and "minutes, 45" in err["message"]


def test_other_names_find_the_detail_and_one_said_twice_is_refused():
    assert kept("set", {"RIR": 2, "Rest": 90, "Warm-up": True}) == {"reps_left": 2, "warm_up": True, "rest_s": 90}
    assert kept("cardio_entry", {"moving time": 40, "elevation gain": 12}) == {"moving_min": 40, "climbed_m": 12}
    err = refused("set", {"rpe": 8, "reps_left": 2})
    assert "rpe" in err["message"] and "reps_left" in err["message"]
    for sent_ in ({"rpe": None, "reps_left": 2}, {"reps_left": 2, "rpe": None}, {"rpe": 8, "reps_left": ""}):
        assert kept("set", sent_) == {"reps_left": 2}  # a name with nothing in it is not a second one


def test_a_name_of_another_level_or_of_none_is_refused_with_what_is_taken():
    err = refused("set", {"gear": ["belt"], "mood": 3}, where="Set 3")
    assert len(err["errors"]) == 2 and "Set 3: 'gear' is not a detail of a set." in err["message"]
    assert "reps_left" in err["fix"] and "technique" in err["fix"]
    assert "takes no details" in refused("goal", {"gear": ["belt"]})["fix"]
    for sent in ([], "paused", 3):
        refused("set", sent)


# ---------------------------------------------------------------- labels

ONE = [("paused", "Paused"), ("close grip", "close-grip"), ("Close Grip", "closegrip"), ("no touch", "No-Touch"),
       ("blue band", "blue bands"), ("blue Pegasus", "Blue  Pegasus"), ("road bike", "Road Bikes"), ("crimp", "crimps"),
       ("overhang", "Overhangs"), ("river loop", "river-loop"), ("Sam", "SAM"), ("doubles", "double"),
       ("Farmer's bar", "farmers bar"), ("seat 4", "Seat 4"), ("chalk & tape", "chalk and tape")]
TWO = [("Pegasus", "blue Pegasus"), ("seat 4", "seat 5"), ("pin 1", "pin 12"), ("river loop", "river"), ("Sam", "Pam"),
       ("road bike", "gravel bike"), ("close grip", "wide grip"), ("blue band", "red band"), ("slab", "slabby"),
       ("paused", "pause"), ("new chain", "chain"), ("league", "league cup"), ("no touch", "touch"),
       ("overhang", "overhung"), ("Pegasus 40", "Pegasus 41")]


def test_two_spellings_are_one_word_and_two_words_that_are_near_stay_two():
    assert len(ONE) == len(TWO) == 15
    for a, b in ONE:
        assert kept("set", {"technique": [a, b]}) == {"technique": [" ".join(b.split())]}, (a, b)  # as said last
    for a, b in TWO:
        assert kept("set", {"technique": [a, b]}) == {"technique": [a, b]}, (a, b)


def test_a_label_holds_five_words_of_64_characters():
    for level, row in ONE_PER_LEVEL:
        if row.kept != LABEL or row.states:
            continue
        five = [f"{n}" * 64 for n in "abcde"]
        assert kept(level, {row.name: five}) == {row.name: five}
        assert kept(level, {row.name: "one word"}) == {row.name: ["one word"]}
        refused(level, {row.name: [*five, "f"]})
        refused(level, {row.name: ["a" * 65]})
        for bad in ({"a": 1}, 3, True, [3]):
            refused(level, {row.name: bad})
        for empty in (["a", None], ["a", " "], ["​"]):  # a word that is none, or that nobody can see
            assert check(level, {row.name: empty})[1]["error"] == "missing_field"


def test_a_result_is_one_of_three():
    assert kept("cardio_entry", {"result": "Win"}) == kept("cardio_entry", {"result": ["won"]}) == {"result": ["won"]}
    assert "won or lost or drew" in refused("cardio_entry", {"result": "3-1"})["message"]


# ---------------------------------------------------------------- kept and said

def test_one_content_is_one_text_whatever_order_it_came_in():
    said = {"technique": ["paused"], "side": "left", "reps_left": 2}
    assert dump(said) == dump(dict(reversed(said.items()))) == '{"reps_left":2,"side":"left","technique":["paused"]}'
    assert load(dump(said)) == said and load(None) == load("") == {} and dump(None) is dump({}) is None
    assert dump({"side": None, "reps_left": 0}) == '{"reps_left":0}'  # to failure is said


def test_the_fullest_details_of_every_level_fit_the_column():
    for level in shapes.LEVELS:
        full = {}
        for row in shapes.details_of(level):
            full[row.name] = {AMOUNT: row.high, FLAG: False, CHOICE: row.states[-1].word if row.states else None,
                              LABEL: [f'{n}{chr(34) * 63}' for n in "abcde"]}[row.kept]  # each character written as two
            if row.kept == LABEL and row.states:
                full[row.name] = [one.word for one in row.states]
        if full:
            found = kept(level, full)
            assert load(dump(found)) == found and 2 <= len(dump(found)) <= 4000, (level, len(dump(found)))


def test_what_was_said_is_read_back_in_plain_words():
    for said, text in (({"reps_left": 2}, "2 reps left"), ({"reps_left": 1}, "1 rep left"), ({"reps_left": 0}, "0 reps left"),
                       ({"reps_left": 2.5}, "2.5 reps left"), ({"rest_s": 180}, "3 min rest"), ({"rest_s": 90}, "90 s rest"),
                       ({"side": "left"}, "left"), ({"effort": 7}, "effort 7 of 10"), ({"minutes": 50}, "50 min"),
                       ({"moving_min": 45}, "45 min moving"), ({"climbed_m": 300}, "300 m climbed"),
                       ({"technique": ["paused", "close grip"], "reps_left": 2}, "2 reps left, paused, close grip"),
                       ({}, ""), (None, ""), ({"side": None}, "")):
        assert words(said) == text


def test_a_detail_whose_row_is_gone_is_kept_and_said():
    old = load('{"tempo":3,"reps_left":1}')
    assert load(dump(old)) == old and words(old) == "1 rep left, tempo 3"


def test_one_more_detail_and_one_more_label_are_a_row_each(monkeypatch):
    more = (shapes.Detail("grip_mm", ("climb",), AMOUNT, "Grip", "the size of the hold in mm", "no grip said", "{} grip",
                          low=5, high=50, step=1, shows=(("mm", 1),)),
            shapes.Detail("mat", ("climb", "set"), LABEL, "Mat", "the mat", "no mat said"))
    monkeypatch.setattr(shapes, "DETAILS", (*DETAILS, *more))
    found = kept("climb", {"mat": ["blue"], "grip mm": 20})
    assert words(found) == "20 mm grip, blue" and load(dump(found)) == found
    refused("climb", {"grip_mm": 51})
    assert carried([("a", 1, 60, 5, None, None, {"mat": ["blue"]})], [("a", None, 65, 5)]).details == [{"mat": ["blue"]}]


# ---------------------------------------------------------------- 2b: whose details a set of an edited list has

def sets(text, lift="bench"):
    """'100x5:a 90x5' as sets of a lift, numbered from 1: the letters are a detail that tells one set from another.
    '100x5#2' is sent with that number, and in a sent list the others have none."""
    out = []
    for n, one in enumerate(text.split(), 1):
        one, _, tag = one.partition(":")
        one, _, number = one.partition("#")
        kg, _, reps = one.partition("x")
        out.append(Set(lift, int(number) if number else n, float(kg), int(reps), None, None,
                       {"technique": [tag]} if tag else None))
    return out


def sent(text, lift="bench"):
    return [row if "#" in one else row._replace(number=None) for row, one in zip(sets(text, lift), text.split())]


def tags(found):
    return " ".join(row["technique"][0] if row else "-" for row in found.details), "".join(
        row.details["technique"][0] for row in found.gone)


@pytest.mark.parametrize("had, now, whose, gone", [
    ("100x5:a 90x5:b 80x5:c", "100x5 90x5 80x5", "a b c", ""),
    ("100x5:a 90x5:b 80x5:c", "100x5 90x6 80x5", "a b c", ""),           # one changed
    ("100x5:a 90x5:b 80x5:c", "100x5 80x5", "a c", "b"),                 # one taken out: no other gets its details
    ("100x5:a 90x5:b 80x5:c", "80x5 100x5 90x5", "c a b", ""),           # moved
    ("100x5:a 90x5:b 80x5:c", "110x5 100x5 90x5 80x5", "- a b c", ""),   # one put in front
    ("100x5:a 100x5:b 100x5:c", "100x5 105x5 100x5", "a b c", ""),       # the middle one of three alike
    ("100x5:a 100x5:b 100x5:c", "100x5 100x5", "a b", "c"),              # nobody can tell: the last one goes
    ("100x5:a 100x5:b 100x5:c", "100x5#2 100x5#3", "b c", "a"),          # its number tells
    ("100x5:a 90x5:b 80x5:c", "90x5#2 82.5x5", "b c", "a"),              # one that is known holds the others' order
    ("100x5:a 90x5:b 80x5:c", "100x5#3 90x5#2 80x5#1", "c b a", ""),     # the number wins over the numbers of the set
    ("100x5:a 90x5:b", "90x5#1 90x5#1", "a b", ""),                      # said of two sets, it names neither
    ("100x5:a", "100x5#7", "a", ""),                                     # nor one there is not
    ("100x5:a 90x5:b", "90x3 100x5", "- a", "b"),                        # moved first, then what is left between
    ("100x5:a 90x5:b", "", "", "ab"),
    ("", "100x5", "-", ""),
])
def test_each_set_has_the_details_of_the_set_it_was(had, now, whose, gone):
    assert tags(carried(sets(had), sent(now))) == (whose, gone)


def test_each_lift_is_by_itself():
    had = sets("100x5:a 90x5:b") + sets("100x5:c", "squat")
    found = carried(had, sent("100x5", "squat") + sent("90x5 100x5"))
    assert tags(found) == ("c b a", "")
    assert tags(carried(had, sent("100x5 90x5", "row"))) == ("- -", "abc")  # another lift is another set


def test_a_detail_the_edit_names_wins_and_null_clears_it():
    had = [Set("bench", 1, 100, 5, None, None, {"reps_left": 2, "side": "left"})]
    found = carried(had, [Set("bench", None, 100, 5, None, None, {"reps_left": 1, "technique": ["paused"]})])
    assert found.details == [{"reps_left": 1, "side": "left", "technique": ["paused"]}] and found.gone == []
    assert carried(had, [("bench", 1, 105, 5, None, None, {"side": None})]).details == [{"reps_left": 2}]
    assert had[0].details == {"reps_left": 2, "side": "left"}  # nothing handed over is changed


def test_a_weight_read_in_pounds_and_sent_back_is_the_same_weight():
    """80 kg reads 176.35 lb, which is 79.99 kg. With the first set gone, only the numbers tell which is left."""
    lb = [round(w / 0.45359237 / 0.05) * 0.05 * 0.45359237 for w in (80, 60)]
    had = sets("100x5:a 80x5:b 60x5:c")
    assert tags(carried(had, [("bench", None, w, 5) for w in lb])) == ("b c", "a")
    two = carried(had, [("bench", None, 60, 5), ("bench", None, 80.05, 5)])  # one shown as another is another
    assert tags(two) == ("c -", "ab")


def test_holds_and_carries_are_told_by_time_and_distance():
    had = [Set("plank", 1, 0, None, 60, None, {"effort": 1}), Set("plank", 2, 0, None, 45, None, {"effort": 2})]
    assert carried(had, [("plank", None, 0, None, 45, None)]).details == [{"effort": 2}]
    far = [Set("carry", 1, 32, None, None, 40.0, {"effort": 1}), Set("carry", 2, 32, None, None, 20.0, {"effort": 2})]
    assert carried(far, [("carry", None, 32, None, None, 20.0)]).details == [{"effort": 2}]


# ---------------------------------------------------------------- the two trials, from a fixed seed

def _numbers(pick, only_weight):
    return pick.choice([60, 62.5, 70, 80, 90, 100]), 5 if only_weight else pick.choice([5, 6, 8])


def _list(pick, only_weight):
    n = pick.randint(1, 8)
    shape = pick.choice(["alike", "ramp", "any"])
    if shape == "alike":
        return [_numbers(pick, only_weight)] * n
    return [(60 + 5 * i, 5) if shape == "ramp" else _numbers(pick, only_weight) for i in range(n)]


def _change(pick, now, only_weight):
    at = pick.randrange(len(now))
    was, (kg, reps) = now[at]
    by = pick.choice([-10, -5, -2.5, 2.5, 5, 10])
    now[at] = was, ((kg + by, reps) if only_weight or pick.random() < 0.5 else (kg, reps + pick.choice([-2, -1, 1, 2])))


def _remove(pick, now, only_weight):
    del now[pick.randrange(len(now))]


def _add(pick, now, only_weight):
    now.insert(pick.randint(0, len(now)), (None, _numbers(pick, only_weight)))


def _order(pick, now, only_weight):
    pick.shuffle(now)


@pytest.mark.parametrize("only_weight", [False, True], ids=["weight and reps", "weight alone"])
@pytest.mark.parametrize("edit", [_change, _remove, _add, _order])
def test_one_change_or_another_order_puts_no_detail_on_other_numbers_and_loses_none(edit, only_weight):
    """The trial of 2b. A set is told by the place it came from. Of sets alike in every number nobody can tell which is
    which, so what is held is that a detail stands on a set of its own set's numbers."""
    pick = random.Random(20261225)
    for _ in range(1500):
        was = _list(pick, only_weight)
        now = list(enumerate(was))
        edit(pick, now, only_weight)
        found = carried([Set("bench", n + 1, *x, None, None, {"rest_s": n}) for n, x in enumerate(was)],
                        [Set("bench", None, *x) for _, x in now])
        got = [row.get("rest_s") for row in found.details]
        held = [x for x in got if x is not None]
        assert len(set(held)) == len(held) and len(held) + len(found.gone) == len(was)  # none doubled, none unsaid
        assert len(found.gone) == (edit is _remove), (was, now, got)
        added = next((numbers for place, numbers in now if place is None), None)
        for (place, numbers), whose in zip(now, got):
            if whose is None:  # the one that was added, or one alike with it
                assert numbers == added, (was, now, got)
            else:
                assert was[whose] == (numbers if place is None else was[place]), (was, now, got)


def test_two_changes_at_once_say_what_went_and_the_number_settles_them():
    """What the rule cannot know: one set taken out and another changed. Few land on the neighbour, and with set_number
    none does."""
    pick = random.Random(20261225)
    wrong = {False: 0, True: 0}
    for only_weight in wrong:
        for _ in range(1500):
            was = _list(pick, only_weight)
            now = list(enumerate(was))
            _remove(pick, now, only_weight)
            if now:
                _change(pick, now, only_weight)
            had = [Set("bench", n + 1, *x, None, None, {"rest_s": n}) for n, x in enumerate(was)]
            blind = carried(had, [Set("bench", None, *x) for _, x in now])
            wrong[only_weight] += any(was[row["rest_s"]] != was[place] for row, (place, _) in zip(blind.details, now))
            assert len(blind.gone) == 1 and all(blind.details)  # one went, and it is named
            told = carried(had, [Set("bench", place + 1, *x) for place, x in now])
            assert [row["rest_s"] for row in told.details] == [place for place, _ in now]
    assert wrong[False] <= 1500 * 0.08 and wrong[True] <= 1500 * 0.25, wrong


def test_a_workout_edited_undone_and_made_again_96_times_loses_doubles_and_moves_none():
    """The trial of 2a, on a workout as its row keeps it: the sets of 3 lifts as lists with their details as text, the
    numbers dealt again from 1 at each edit. An undo puts a version's lists back; the edit made again gives the same."""
    pick = random.Random(96)
    made = 0

    def keep(rows, own):
        count, out = {}, []
        for (lift, *numbers), said in zip(rows, own):
            count[lift] = count.get(lift, 0) + 1
            text = dump(said)
            out.append([lift, count[lift], *numbers, *([text] if text else [])])
        return json.loads(json.dumps(out))

    def read(kept):
        return [Set(*row[:6], load(row[6]) if len(row) > 6 else None) for row in kept]

    def values(kept):
        return sorted(text for row in kept for text in row[6:])

    for _ in range(96):
        lifts = [(lift, *_numbers(pick, False), None, None) for lift in ("bench", "row", "curl")
                 for _ in range(pick.randint(1, 5))]
        pick.shuffle(lifts)
        stood = keep(lifts, [{"technique": [f"set {made}-{n}"]} if pick.random() < 0.5 else {} for n in range(len(lifts))])
        now = [(row[0], None, *row[2:6]) for row in stood]
        edit = pick.choice(["change", "remove", "add", "order", "none"])
        at = pick.randrange(len(now))
        if edit == "change":
            now[at] = (*now[at][:2], now[at][2] + 1.25, *now[at][3:])
        elif edit == "remove":
            del now[at]
        elif edit == "add":
            now.insert(at, ("curl", None, 7.5, 12, None, None))
        elif edit == "order":
            pick.shuffle(now)
        found = carried(read(stood), now)
        edited = keep([(row[0], *row[2:]) for row in now], found.details)
        gone = sorted(dump(row.details) for row in found.gone)
        assert sorted(values(edited) + gone) == values(stood) and (not gone or edit == "remove")
        by_text = {row[6]: (row[0], *row[2:6]) for row in stood if len(row) > 6}
        moved = [row for row in edited if len(row) > 6 and by_text[row[6]] != (row[0], *row[2:6])]
        assert len(moved) <= (edit == "change")  # only the set whose numbers were changed has others
        undone = json.loads(json.dumps(stood))  # what a version holds goes back as it is
        assert read(undone) == read(stood)
        again = carried(read(undone), now)
        assert keep([(row[0], *row[2:]) for row in now], again.details) == edited
        made += 1
    assert made == 96


def test_the_sums_read_what_check_keeps():
    """lifting.share and by_label read the names and values that check gives."""
    said = Set("Bench Press", 1, 60, 5, None, None, kept("set", {"side": "L"}))
    assert lifting.share(said) * 2 == 1 and lifting.share(said._replace(details=kept("set", {"warm up": True}))) == 0
    assert rules.name_key(kept("climb", {"climb": "The Nose"})["climb"][0]) == rules.name_key("the nose")
