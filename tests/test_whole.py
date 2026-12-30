"""app/whole.py: how much of a figure is known, and the words of one that is not whole. Pure sums, worked out by hand. The
last tests put a day's food through it, as a card will."""

import pytest

from app import formatting, whole
from app.fitness_store import FoodLog
from app.services import food


def kcal(number) -> str:
    return formatting.show(number, "kcal")


def grams(number) -> str:
    return formatting.show(number, "grams")


# ---------------------------------------------------------------- the sum

@pytest.mark.parametrize("entries, held", [
    ([(490, True), (560, False), (250, False)], whole.Sum(1300, 490, 0, 3)),
    ([(18, True), (None, False), (4, True)], whole.Sum(22, 22, 1, 3)),
    ([(None, False)], whole.Sum(None, 0, 1, 1)),
    ([], whole.Sum(None, 0, 0, 0)),
    ([(0, False)], whole.Sum(0, 0, 0, 1)),
    ([(-20, False)], whole.Sum(-20, 0, 0, 1)),
])
def test_a_sum_is_of_the_known_ones_and_counts_the_rest(entries, held):
    assert whole.added(entries) == held


def test_nothing_known_is_empty_and_never_0():
    assert whole.added([(None, False), (None, False)]).value is None
    assert whole.added([(0, False), (None, False)]).value == 0


def test_numbers_are_added_as_they_are_written():
    assert whole.added([(0.1, True), (0.2, True)]) == whole.Sum(0.3, 0.3, 0, 2)
    assert isinstance(whole.added([(700, True), (300, False)]).value, int)


def test_2_sums_together_are_the_sum_of_all_their_entries():
    before, now = [(18, True), (None, False), (30.5, False)], [(37, True), (None, False)]
    assert whole.together(whole.added(before), whole.added(now)) == whole.added([*before, *now])


def test_a_side_with_nothing_known_leaves_the_other_and_is_still_counted():
    unknown, known = whole.added([(None, False)]), whole.added([(37, True)])
    assert whole.together(unknown, known) == whole.Sum(37, 37, 1, 2)
    assert whole.together(unknown, unknown) == whole.Sum(None, 0, 2, 2)


# ---------------------------------------------------------------- its words

@pytest.mark.parametrize("held, words", [
    (whole.Sum(700, 700, 0, 1), "Estimated"),
    (whole.Sum(1300, 490, 0, 3), "490 kcal of it estimated"),
    (whole.Sum(1300, 0, 1, 5), "1 of 5 not known"),
    (whole.Sum(1300, 1300, 1, 5), "Estimated, 1 of 5 not known"),
    (whole.Sum(2600, 1490, 2, 5), "1,490 kcal of it estimated, 2 of 5 not known"),
    (whole.Sum(1300, 0, 0, 3), None),
    (whole.Sum(None, 0, 2, 2), None),
    (whole.Sum(0, 0, 0, 1), None),
    (whole.Sum(-20, 20, 0, 1), "Estimated"),
])
def test_a_figure_that_is_not_whole_says_how_much_of_it_is_not(held, words):
    assert whole.note(held, kcal) == words


def test_a_figure_has_every_field_and_a_note_only_when_it_is_not_whole():
    assert whole.figure(whole.Sum(55, 55, 1, 4), "g", grams) == {
        "value": 55, "unit": "g", "words": "55 g", "estimated": 55, "without": 1, "of": 4, "note": "Estimated, 1 of 4 not known"}
    assert whole.figure(whole.Sum(80, 0, 0, 1), "g", grams) == {
        "value": 80, "unit": "g", "words": "80 g", "estimated": 0, "without": 0, "of": 1}


def test_a_figure_nobody_knows_says_so_and_has_no_number():
    assert whole.figure(whole.Sum(None, 0, 2, 2), "g", grams) == {
        "value": None, "unit": "g", "words": "not known", "estimated": 0, "without": 2, "of": 2}


def test_about_changes_the_words_alone():
    sure = whole.figure(whole.Sum(300, 0, 0, 1), "kcal", kcal)
    assert whole.about(sure) == {**sure, "words": "about 300 kcal"}
    assert sure["words"] == "300 kcal"


# ---------------------------------------------------------------- a day's food

def eaten(kcal, estimated=False, protein=None, guessed=None) -> FoodLog:
    return FoodLog(kcal=kcal, estimated=estimated, protein_g=protein, macros_estimated=guessed)


def test_a_day_s_food_says_how_much_of_each_thing_is_an_estimate():
    sums = food.day_sums([eaten(490, True, 18, True), eaten(560, False, 40.5, False), eaten(250)])
    assert sums == {"kcal": whole.Sum(1300, 490, 0, 3), "protein_g": whole.Sum(58.5, 18, 1, 3),
                    "carbs_g": whole.Sum(None, 0, 3, 3), "fat_g": whole.Sum(None, 0, 3, 3)}


def test_calories_can_be_the_person_s_own_while_the_protein_is_a_guess():
    sums = food.day_sums([eaten(700, False, 37, True)])
    assert (sums["kcal"].whole, sums["protein_g"].whole) == (True, False)


@pytest.mark.parametrize("held, words, said", [
    (whole.Sum(700, 0, 0, 1), "700 kcal", None),
    (whole.Sum(700, 700, 0, 1), "about 700 kcal", None),
    (whole.Sum(700, 700, 1, 3), "about 700 kcal", "1 of 3 not known"),
    (whole.Sum(1300, 490, 0, 3), "1,300 kcal", "490 kcal of it estimated"),
    (whole.Sum(1300, 490, 1, 5), "1,300 kcal", "490 kcal of it estimated, 1 of 5 not known"),
    (whole.Sum(1300, 0, 1, 5), "1,300 kcal", "1 of 5 not known"),
    (whole.Sum(None, 0, 2, 2), "not known", None),
    (whole.Sum(0, 0, 0, 1), "0 kcal", None),
])
def test_a_figure_in_a_list_says_what_is_not_sure_once(held, words, said):
    assert whole.listed(whole.figure(held, "kcal", kcal)) == {"words": words, **({"note": said} if said else {})}
