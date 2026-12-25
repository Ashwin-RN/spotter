"""The order of climbing grades: each scale from end to end, the ways a grade is written, and what is in no order."""

import ast
import inspect
import random

import pytest

from app import grades
from app.grades import in_order, place

# Each scale from its easiest grade to its hardest, written out by hand and not made by the code's own rule.
LADDERS = {
    "V": "VB V0- V0 V0+ V1 V2 V3 V4 V5 V6 V7 V8 V9 V10 V11 V12 V13 V14 V15 V16 V17",
    "Font": "3 4 4+ 5 5+ 6A 6A+ 6B 6B+ 6C 6C+ 7A 7A+ 7B 7B+ 7C 7C+ 8A 8A+ 8B 8B+ 8C 8C+ 9A",
    "YDS": "5.0 5.1 5.2 5.3 5.4 5.5 5.6 5.7 5.8 5.9 5.10a 5.10b 5.10c 5.10d 5.11a 5.11b 5.11c 5.11d 5.12a 5.12b 5.12c "
           "5.12d 5.13a 5.13b 5.13c 5.13d 5.14a 5.14b 5.14c 5.14d 5.15a 5.15b 5.15c 5.15d",
    "French": "1 2 3 4a 4b 4c 5a 5b 5c 6a 6a+ 6b 6b+ 6c 6c+ 7a 7a+ 7b 7b+ 7c 7c+ 8a 8a+ 8b 8b+ 8c 8c+ 9a 9a+ 9b 9b+ 9c",
    "UIAA": "I II III III+ IV- IV IV+ V- V V+ VI- VI VI+ VII- VII VII+ VIII- VIII VIII+ IX- IX IX+ X- X X+ XI- XI XI+ "
            "XII- XII",
    "Ewbank": " ".join(str(n) for n in range(1, 40)),
}


def hardest_first(scale, grades) -> list:
    return in_order(grades, lambda grade: place(scale, grade).step, str)


@pytest.mark.parametrize("scale", LADDERS)
def test_each_scale_is_in_order_from_end_to_end(scale):
    ladder = LADDERS[scale].split()
    places = [place(scale, grade) for grade in ladder]
    assert all(p.scale == scale and p.unread is None for p in places)
    assert all(easier < harder for easier, harder in zip(places, places[1:]))
    mixed = random.Random(7).sample(ladder, len(ladder))
    assert hardest_first(scale, mixed) == ladder[::-1]
    assert max(mixed, key=lambda grade: place(scale, grade)) == ladder[-1]


def test_the_ladders_hold_every_scale_that_can_be_read():
    assert set(LADDERS) == set(grades.SCALES)


SPELLINGS = [  # the scale, a spelling, and the plain way to write the same grade
    ("V", "v5", "V5"), ("V", "5", "V5"), ("V", " V 5 ", "V5"), ("V", "v5+", "V5+"), ("V", "V5 +", "V5+"),
    ("V", "V5\uff0b", "V5+"), ("V", "V5\u2212", "V5-"), ("V", "vb", "VB"), ("V", "V5-V6", "V5-6"),
    ("V", "V5/6", "V5-6"), ("V", "V5\u20136", "V5-6"), ("V", "V5 to V6", "V5-6"), ("V", "V6-5", "V5-6"),
    ("V", "V5+/-", "V5"), ("V", "Hueco 5", "V5"),
    ("Font", "6c+", "6C+"), ("Font", "6 C +", "6C+"), ("Font", "Font 6C+", "6C+"), ("Font", "fb6c+", "6C+"),
    ("Font", "f6C+", "6C+"), ("Font", "6A/A+", "6A/6A+"), ("Font", "6A/+", "6A/6A+"),
    ("YDS", "5.10A", "5.10a"), ("YDS", "10a", "5.10a"), ("YDS", "5.10 a", "5.10a"), ("YDS", "YDS 5.10a", "5.10a"),
    ("YDS", "5.10a/b", "5.10-"), ("YDS", "5.10c/d", "5.10+"), ("YDS", "5.11d/12a", "5.11d/5.12a"),
    ("YDS", "5.8-9", "5.8/5.9"),
    ("French", "6C+", "6c+"), ("French", "F6c+", "6c+"), ("French", "fr 6c+", "6c+"), ("French", "6a+/b", "6a+/6b"),
    ("UIAA", "vi+", "VI+"), ("UIAA", "6+", "VI+"), ("UIAA", "6-", "VI-"), ("UIAA", "\u2165+", "VI+"),
    ("UIAA", "UIAA VI+", "VI+"), ("UIAA", "VI+/VII-", "6+/7-"), ("UIAA", "VIII", "8"),
    ("Ewbank", " 24", "24"), ("Ewbank", "Ewbank 24", "24"), ("Ewbank", "24-25", "24/25"),
]


def test_there_are_at_least_40_spellings():
    assert len({(scale, said) for scale, said, _ in SPELLINGS}) == len(SPELLINGS) >= 40


@pytest.mark.parametrize("scale, said, plain", SPELLINGS)
def test_two_spellings_of_a_grade_have_one_place(scale, said, plain):
    assert place(scale, said).unread is None
    assert place(scale, said) == place(scale, plain)


@pytest.mark.parametrize("said, name", [
    ("V", "V"), ("v", "V"), ("V scale", "V"), ("V-Scale", "V"), ("v grades", "V"), ("Hueco", "V"),
    ("Font", "Font"), ("Fontainebleau", "Font"), ("FB", "Font"), ("font scale", "Font"),
    ("yds", "YDS"), ("Y.D.S.", "YDS"), ("Yosemite Decimal System", "YDS"), ("Yosemite", "YDS"),
    ("french", "French"), ("French grade", "French"), ("uiaa", "UIAA"), ("UIAA scale", "UIAA"),
    ("Ewbank", "Ewbank"), ("ewbank system", "Ewbank"), ("Australian", "Ewbank")])
def test_the_name_of_a_scale_may_be_written_many_ways(said, name):
    assert place(said, "5.10a" if name == "YDS" else "6").scale == name


@pytest.mark.parametrize("scale, easiest_first", [
    ("V", "V4+ V5- V5 V5+ V5-6 V6- V6"),
    ("V", "VB VB-V0 V0- V0"),
    ("YDS", "5.8+ 5.9- 5.9 5.9+ 5.10a 5.10- 5.10b 5.10 5.10c 5.10+ 5.10d 5.10d/5.11a 5.11a"),
    ("YDS", "5.10b 5.10b+ 5.10c- 5.10c"),
    ("Font", "5+ 6A 6A/6A+ 6A+ 6A+/6B 6B 6C 6C+ 7A"),
    ("French", "6a 6a/6a+ 6a+ 6a+/6b 6b 6b/c 6c"),
    ("UIAA", "5+ 5+/6- 6- 6 6+ 6+/7- 7-"),
    ("Ewbank", "23 23/24 24")])
def test_a_plus_a_minus_and_two_grades_said_as_one_stand_between(scale, easiest_first):
    ladder = easiest_first.split()
    places = [place(scale, grade) for grade in ladder]
    assert all(easier < harder for easier, harder in zip(places, places[1:])), places


@pytest.mark.parametrize("scale, plain, parts", [
    ("YDS", "5.10", "5.10a 5.10b 5.10c 5.10d"), ("Font", "6", "6A 6B 6C"), ("French", "6", "6a 6b 6c")])
def test_a_plain_grade_stands_in_the_middle_of_its_parts(scale, plain, parts):
    parts = [place(scale, part).step for part in parts.split()]
    assert place(scale, plain).step == sum(parts) / len(parts)


GYM = ["Red", "blue", "Black", "green", "yellow tag"]


def test_a_gyms_own_colours_are_kept_and_in_no_order():
    for scale in ("House", "V", "My gym"):
        places = [place(scale, colour) for colour in GYM]
        assert all(p.step is None and p.said == (scale, colour) for p, colour in zip(places, GYM))
        assert len(set(places)) == len(GYM)  # two that can not be read are not the same grade
        with pytest.raises(TypeError):
            sorted(places)
        assert hardest_first(scale, GYM) == ["Black", "blue", "green", "Red", "yellow tag"]


def test_what_can_not_be_read_stands_last_by_name_as_it_was_written():
    assert hardest_first("V", ["red", "V2", "", "Blue", "v10", "V5+", "V5"]) == [
        "v10", "V5+", "V5", "V2", "", "Blue", "red"]
    assert hardest_first("V", []) == []


@pytest.mark.parametrize("scale", ["House", "", "  ", "scale", "WI", "M", "V5", "French or Font", "circuit"])
def test_a_scale_nobody_knows_is_said(scale):
    found = place(scale, "V5")
    assert (found.scale, found.step, found.unread, found.said) == (None, None, "scale", (scale, "V5"))


@pytest.mark.parametrize("scale, grade", [
    ("V", ""), ("V", "   "), ("V", "V"), ("V", "+"), ("V", "V5a"), ("V", "V55"), ("V", "V5--"), ("V", "V5/"),
    ("V", "V5 V6"), ("V", "V5-6-7"), ("V", "V5-60"), ("V", "V5.5"), ("V", "-1"), ("V", "6A"), ("V", "5.10a"),
    ("Font", "V5"), ("Font", "6D"), ("Font", "10A"), ("Font", "0"), ("YDS", "6c+"), ("YDS", "5.10e"), ("YDS", "5.99"),
    ("YDS", "5"), ("YDS", "9"), ("YDS", "5.100"), ("French", "6d"), ("French", "V5"), ("UIAA", "IIII"),
    ("UIAA", "6a"), ("UIAA", "14"), ("Ewbank", "0"), ("Ewbank", "240"), ("Ewbank", "5.10a"), ("Ewbank", "hard")])
def test_a_grade_that_is_not_of_the_scale_is_said_and_not_guessed(scale, grade):
    found = place(scale, grade)
    assert (found.scale, found.step, found.unread, found.said) == (scale, None, "grade", (scale, grade))


def test_places_of_two_scales_never_compare():
    font, french = place("Font", "6C+"), place("French", "6c+")
    assert font != french
    for first, second in ((font, french), (french, font), (font, place("House", "red")), (font, place("Font", "red"))):
        for compare in ("__lt__", "__le__", "__gt__", "__ge__"):
            assert getattr(first, compare)(second) is NotImplemented
        with pytest.raises(TypeError):
            sorted([first, second])


def test_places_of_one_scale_compare_every_way():
    five, again, six = place("V scale", "V5"), place("v", "5"), place("V", "V6")
    assert five < six and six > five and five <= again and five >= again and six >= five and not six <= five


def test_the_file_is_pure():
    tree = ast.parse(inspect.getsource(grades))
    brought = {name.name for node in ast.walk(tree) if isinstance(node, ast.Import) for name in node.names}
    brought |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert brought == {"re", "unicodedata", "collections.abc", "dataclasses", "fractions", "functools"}
