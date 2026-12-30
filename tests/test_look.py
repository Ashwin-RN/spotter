"""The choices of a person's own look (app/look.py): how each is read, what is refused, and the colours that 1 colour makes."""
import colorsys
import re

import pytest

from app import cards, look

SHEET = (cards.HERE / "log.css").read_text(encoding="utf-8")
TODAY = dict(re.findall(r"(--[\w-]+): (#[0-9a-f]{6});", SHEET))
GROUND, INK = TODAY["--ground"], TODAY["--ink"]
SAID = ["#ff0000", "#00a400", "#004d00", "#000000", "#ffffff", "#800080", "#0000ff", "#7f7f7f", "#ffc738", "#120000", "#00ffff"]


def test_no_choice_is_the_standard_look_and_sends_nothing():
    assert look.of({}) == look.STANDARD and look.STANDARD.standard and look.STANDARD.sent() == {}


@pytest.mark.parametrize("field, value, kept", [
    ("colour", "#2EC27E", "#2ec27e"), ("colour", "2ec27e", "#2ec27e"), ("colour", "standard", None),
    ("hide", ["protein"], "protein"), ("hide", ["fat", "protein", "fat"], "protein fat"), ("hide", "carbs", "carbs"),
    ("lead", "Protein", "protein"), ("lead", "calories", None), ("chart", "dial", "dial"), ("chart", "bar", None),
    ("size", "short", "short"), ("size", "full", None), ("cards", "never", "never"), ("cards", "questions", "questions"), ("cards", "always", None)])
def test_a_choice_is_kept_by_its_own_word_and_the_standard_one_as_nothing(field, value, kept):
    other = {"colour": "#ff0000", "hide": "calories", "lead": "fat", "chart": "dial", "size": "short", "cards": "never"}[field]
    held = look.STANDARD if kept else look.of({field: other})  # so that it is a change
    assert held.asked({field: value}) == ({field: kept}, [])
    assert held.asked({}) == ({}, []) and look.of({field: kept}).asked({field: value}) == ({}, [])


@pytest.mark.parametrize("sent", [{"colour": "green"}, {"colour": "#12"}, {"colour": 7}, {"hide": ["sugar"]}, {"hide": [["fat"]]}, {"hide": {"fat": 1}},
                                  {"lead": "sugar"}, {"chart": "pie"}, {"size": None}, {"cards": True}, {"font": "Comic Sans"},
                                  {"hide": ["calories", "protein", "carbs", "fat"]}])
def test_what_is_no_choice_is_refused_with_what_would_do(sent):
    values, [refused] = look.STANDARD.asked(sent)
    assert values == {} and refused["error"] == "invalid_field" and refused["fix"] and next(iter(sent)) in refused["message"]


def test_a_refusal_names_the_word_that_is_wrong():
    [refused] = look.STANDARD.asked({"hide": ["protein", "sugar"]})[1]
    assert refused["message"] == "hide 'sugar' is not something a meal counts."


def test_every_kept_word_fits_its_column():
    from app.want_store import wants
    longest = " ".join(look.COUNTED)
    assert max(len(look.KEPT_AS + field) for field in look.FIELDS) <= wants.c.name.type.length and len(longest) <= wants.c.answer.type.length


def test_what_no_longer_reads_is_the_standard_choice():
    held = look.of({"colour": "teal", "hide": "sugar protein", "lead": "sugar", "chart": "pie", "size": "tiny", "cards": "sometimes"})
    assert held == look.of({"hide": "protein"})


# ================================================================ what is counted

def test_what_leads_is_never_one_that_is_left_out():
    assert look.of({}).leads == "calories"
    assert look.of({"hide": "calories"}).leads == "protein"
    assert look.of({"lead": "fat"}).order == ("fat", "calories", "protein", "carbs")
    assert look.of({"hide": "calories fat", "lead": "carbs"}).order == ("carbs", "protein")


def test_the_last_word_wins_between_leaving_out_and_leading():
    now = look.of({"hide": "protein"})
    assert now.asked({"lead": "protein"}) == ({"lead": "protein", "hide": None}, [])
    assert look.of({"lead": "protein"}).asked({"hide": ["protein"]}) == ({"hide": "protein", "lead": None}, [])
    assert now.asked({"chart": "dial"}) == ({"chart": "dial"}, [])


def test_leaving_out_adds_up_from_one_chat_to_the_next_and_show_brings_back():
    now = look.of({"hide": "protein"})
    assert now.asked({"hide": ["carbs"]}) == ({"hide": "protein carbs"}, [])
    assert now.asked({"show": ["protein"]}) == ({"hide": None}, [])
    assert now.asked({"hide": ["fat"], "show": "protein"}) == ({"hide": "fat"}, [])
    values, [refused] = now.asked({"hide": ["calories", "carbs", "fat"]})
    assert values == {} and "one" in refused["fix"]


def test_what_is_left_out_is_named_as_a_limit_names_it():
    from app.services import subjects
    assert look.of({"hide": "calories carbs"}).unsaid == {"food", "carbs"}
    assert all(set(subjects.figures_in(word)) == {name} for word, name in look.COUNTED.items())


# ================================================================ when a card is drawn

@pytest.mark.parametrize("cards_, log, question", [(None, True, True), ("questions", False, True), ("never", False, False)])
def test_how_often_a_card_is_drawn(cards_, log, question):
    held = look.of({"cards": cards_})
    assert (held.draws("log"), held.draws("question")) == (log, question)


# ================================================================ the colours

@pytest.mark.parametrize("said", SAID)
def test_any_colour_can_be_seen_and_new_stands_apart_from_before(said):
    names = look.names(said)
    assert set(names) == {"--mine", "--field", "--field-2", "--field-3"} <= set(TODAY)
    assert look.contrast(names["--mine"], GROUND) >= 5.95
    assert look.contrast(names["--mine"], names["--field"]) >= 2.8  # gold on blue is 2.93
    assert look.contrast(TODAY["--on-mine"], names["--mine"]) >= 4.5  # the reps cut into a set
    for shade in ("--field", "--field-2", "--field-3"):  # words stand on the water
        assert look.contrast(INK, names[shade]) >= min(4.1, look.contrast(INK, TODAY[shade])), shade
    order = [look.contrast(names[shade], GROUND) for shade in ("--mine", "--field", "--field-2", "--field-3")]
    assert order == sorted(order, reverse=True) and order[-1] > 1.1


@pytest.mark.parametrize("said", ["#ff0000", "#00a400", "#004d00", "#800080", "#0000ff", "#120000"])
def test_a_colour_keeps_its_hue(said):
    hue = lambda h: colorsys.rgb_to_hsv(*(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)))[0]  # noqa: E731
    for shade in look.names(said).values():
        away = abs(hue(shade) - hue(said))
        assert min(away, 1 - away) < .07, shade


def test_a_colour_that_can_be_seen_is_the_one_that_was_said():
    assert look.names("#2ec27e")["--mine"] == "#2ec27e" and not look.lifted("#2ec27e")
    assert look.names("#004d00")["--mine"] != "#004d00" and look.lifted("#004d00")


def test_the_ground_the_colours_are_measured_on_is_the_card_s():
    assert look.GROUND == GROUND
