"""The card after something was taken or done (app/services/cards.py): how many of it, or what it holds, and what is not known of that. Each
card is held to its shape (tests/card_shape.py). Every name and figure is made up. Through the MCP endpoint, no network; the clock is
frozen and moved a minute a call."""
import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from app import db
from app.fitness_store import PlanGoal
from app.services import log, read_cards, set_goal
from tests.test_cards import ago, chat, food  # noqa: F401 - chat is a fixture
from tests.test_looks import pick
from tests.test_places import part, sent, words
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

FILL_IN = "The product's name or label would fill it in"


def one(name, amount, unit="mg", source="label"):
    return {"name": name, "amount": amount, "unit": unit, "from": "none" if amount is None else source}


def taken(name="Zorbium", count=1, form="pill", holds=(), n=0, **more):
    return {"kind": "taken", "date": ago(n), **more, "details": {
        "name": name, "count": count, **({"form": form} if form else {}), **({"holds": [*holds]} if holds else {})}}


def places_of(card):
    return card["name"], card["answer"]["words"], card.get("note"), card["answer"].get("note"), words(card["compared"]), words(card["next"])


def lines(card):
    return [(line["mark"], line["name"], line["figure"]["words"], line["figure"].get("note"), line.get("words")) for line in card["lines"]]


# ================================================================ by itself

def test_a_pill_with_no_known_amount_says_so_on_its_card(chat):
    card = part(chat, **taken(count=2, holds=[one("Zorbium", None)]))
    assert places_of(card) == ("Zorbium", "2 × pill", "Zorbium amount not known", None, [], [FILL_IN])
    assert [each["kind"] for each in card["next"]] == ["find"] and "picture" not in card
    assert card["id"].startswith("thing:") and card["answer"]["estimated"] == card["answer"]["without"] == 0  # how many they took is known


def test_an_estimate_is_said_under_the_amount(chat):
    card = part(chat, **taken(holds=[one("Zorbium", 150, source="estimate")]))
    assert places_of(card) == ("Zorbium", "150 mg zorbium", "1 × Zorbium pill", "Estimated", [], [])
    assert (card["answer"]["value"], card["answer"]["unit"], card["answer"]["estimated"]) == (150, "mg", 150)


def test_an_amount_off_a_label_is_for_all_they_took_and_is_no_estimate(chat):
    assert places_of(part(chat, **taken(count=2, holds=[one("Zorbium", 100)]))) == ("Zorbium", "200 mg zorbium", "2 × Zorbium pill", None, [], [])


def test_a_multivitamin_is_1_line(chat):
    card = part(chat, **taken("Zorbvit", form="tablet", holds=[one(f"Quell {n}", n + 1) for n in range(23)]))
    assert places_of(card) == ("Zorbvit", "1 × tablet", None, None, [], [])
    assert set(card) == {"id", "name", "answer", "compared", "next"}


@pytest.mark.parametrize("sent_, said", [(0.05, "0.05 mg"), (0.004, "0.004 mg"), (0.996, "1 mg"), (13.65, "13.7 mg"), (2361.2, "2,361 mg")])
def test_a_small_amount_is_said_with_its_own_digits_on_a_card(chat, sent_, said):
    assert part(chat, **taken(holds=[one("Zorbium", sent_)]))["answer"]["words"] == f"{said} zorbium"
    assert f"{said} of Zorbium" in chat.said["summary"]


def test_what_a_pill_is_named_for_leads_and_what_else_it_holds_does_not(chat):
    held = [one("Quell", 3), one("Zorbium", 100)]
    assert part(chat, **taken("Zorbium glycinate", holds=held))["answer"]["words"] == "100 mg zorbium"
    assert part(chat, **taken("Red tablet", form="tablet", holds=held))["answer"]["words"] == "1 × tablet"  # it is named for neither
    assert part(chat, **taken("Quell and Zorbium", holds=held))["answer"]["words"] == "1 × pill"  # and for both


def test_the_1_thing_it_holds_leads_whatever_it_is_called(chat):
    assert places_of(part(chat, **taken("Slow Red", form="tablet", holds=[one("Zorbium", 64)])))[:3] == ("Slow Red", "64 mg zorbium", "1 × Slow Red tablet")
    assert places_of(part(chat, **taken("Blue", holds=[one("Zorbium", None)])))[:3] == ("Blue", "1 × pill", "Zorbium amount not known")


def test_a_word_for_one_is_said_once_and_is_the_name_where_there_is_none(chat):
    known, unknown = [one("Zorbium", 5, "g")], [one("Quell", None)]
    assert part(chat, **taken("Zorbium scoop", form="scoop", holds=known))["note"] == "1 × Zorbium scoop"
    assert part(chat, **taken("Zorbium drink", form=None, holds=known))["note"] == "1 × Zorbium drink"
    assert part(chat, **taken("Quell drink", 2, form=None, holds=unknown))["answer"]["words"] == "2 × Quell drink"


@pytest.mark.parametrize("name, said", [("Zorbium", "zorbium"), ("vitamin Q3", "vitamin Q3"), ("Q12", "Q12"), ("Quell-3", "quell-3")])
def test_a_name_after_a_number_keeps_the_letters_that_are_its_own(chat, name, said):
    assert part(chat, **taken("Red", holds=[one(name, 64)]))["answer"]["words"] == f"64 mg {said}"


def test_something_done_that_holds_nothing_is_how_many(chat):
    assert places_of(part(chat, **taken("Sauna", 1.5, form="session"))) == ("Sauna", "1.5 × session", None, None, [], [])


def test_the_same_pill_twice_in_1_message_is_1_card_with_both(chat):
    one_, two = taken(holds=[one("Zorbium", 100)]), taken(count=2)
    card = part(chat, items=[one_, two])
    assert places_of(card)[1:3] == ("300 mg zorbium", "3 × Zorbium pill")


def test_a_pill_of_an_earlier_day_has_its_day(chat):
    assert part(chat, **taken(n=2))["name"].startswith("Zorbium, ")


# ================================================================ beside something else, and what is no new log

def test_beside_a_meal_a_pill_is_a_line_and_the_meal_leads(chat):
    card = sent(chat, items=[taken(holds=[one("Zorbium", 150, source="estimate")]), food(("Rice", 300, {}))])
    assert [each["id"] for each in card["parts"]] == ["food"]
    assert lines(card) == [("new", "Zorbium", "150 mg", "Estimated", "1 × pill")]


def test_2_pills_of_1_message_are_a_card_and_a_line(chat):
    card = sent(chat, items=[taken(holds=[one("Zorbium", 100)]), taken("Quell", 2, holds=[one("Quell", None)])])
    assert [each["name"] for each in card["parts"]] == ["Zorbium"]
    assert lines(card) == [("new", "Quell", "2 × pill", None, "Quell amount not known")]


def test_a_pill_sent_again_was_there_already(chat):
    chat.send(**taken(holds=[one("Zorbium", 100)]))
    card = part(chat, **taken(holds=[one("Zorbium", 100)]))
    assert places_of(card)[:3] == ("Already logged: Zorbium", "100 mg zorbium", "1 × Zorbium pill")


def test_a_correction_says_what_it_is_now_and_what_it_was(chat):
    chat.send(**taken(holds=[one("Zorbium", 100)]))
    entry = chat.said["entry"]
    card = part(chat, "edit_entry", kind="taken", entry_id=entry["id"], revision=entry["revision"], details={"count": 3})
    assert (card["name"], card["answer"]["words"]) == ("Zorbium, corrected", "300 mg zorbium")
    assert "from 1 to 3" in json.dumps(card)


def test_one_that_is_deleted_draws_nothing_and_one_put_back_is_a_card(chat):
    chat.send(**taken(holds=[one("Zorbium", 100)]))
    entry = chat.said["entry"]
    assert chat.send("delete_entry", kind="taken", entry_id=entry["id"], revision=entry["revision"]) == {"nothing": True}
    card = part(chat, "restore_entry", kind="taken", entry_id=entry["id"], revision=chat.said["revision"])
    assert places_of(card)[:3] == ("Put back: Zorbium", "100 mg zorbium", "1 × Zorbium pill")


def test_what_1_of_it_holds_with_no_time_of_it_draws_nothing(chat):
    chat.send(**taken(holds=[one("Zorbium", None)]))
    label = {"kind": "taken", "details": {"name": "Zorbium", "holds": [one("Zorbium", 100)]}}
    assert chat.send(**label) == {"nothing": True} and "Nothing more was logged" in chat.said["summary"]
    assert chat.send(kind="thing", details={"name": "Quell", "unit": "mg"}) == {"nothing": True} and "tracked" in chat.said["summary"]


def test_a_person_who_wants_no_card_after_a_log_has_none_after_a_pill(chat):
    pick(chat.uid, cards="questions")
    assert chat.send(**taken()) == {"nothing": True}


# ================================================================ a target of its own

def aim(chat, n=0, **sent_):
    """A target on Zorbium, as it was set n days ago."""
    out = set_goal(chat.uid, {"amount_of": "Zorbium", **sent_}, "claude")
    assert "error" not in out, out
    with db.session_scope() as s:
        s.scalar(select(PlanGoal).where(PlanGoal.user_id == chat.uid, PlanGoal.thing_id.is_not(None))).start_date -= timedelta(days=n)


def row_of(card, day="day"):
    rows = [row for part_ in card["parts"] for row in [*part_["compared"], *(part_.get("picture") or {}).get("rows", [])] if "target" in row]
    return [(row["name"], row[day]["words"], row["target"]["words"], row["side"], row["stands"], row.get("left", {}).get("words")) for row in rows]


def test_a_pill_moves_the_bar_of_its_own_target(chat):
    aim(chat, low="400 mg")
    card = sent(chat, **taken(holds=[one("Zorbium", 100)]))  # the first of the day
    assert row_of(card) == [("Zorbium", "100 mg", "400 mg", "reach", "left", "300 mg")]
    card = sent(chat, **taken(count=2, holds=[one("Zorbium", 100)]))
    assert row_of(card) == [("Zorbium", "300 mg", "400 mg", "reach", "left", "100 mg")]
    assert words(card["parts"][0]["next"]) == ["100 mg zorbium left today"]
    card = sent(chat, **taken(count=3, holds=[one("Zorbium", 100)]))
    assert row_of(card)[0][1:5] == ("600 mg", "400 mg", "reach", "reached")
    assert words(card["parts"][0]["next"]) == ["Zorbium target reached"]


def test_what_is_left_is_about_that_much_where_a_pill_is_not_known(chat):
    aim(chat, low="400 mg")
    chat.send(**taken("Quell", holds=[one("Zorbium", None)]))
    card = sent(chat, **taken(holds=[one("Zorbium", 100)]))
    assert row_of(card) == [("Zorbium", "100 mg", "400 mg", "reach", "left", "about 300 mg")]


def test_a_limit_that_is_passed_is_over_and_a_target_of_a_week_has_no_mark_on_a_day(chat):
    aim(chat, high="150 mg")
    card = sent(chat, **taken(count=2, holds=[one("Zorbium", 100)]))
    assert row_of(card)[0][1:5] == ("200 mg", "150 mg", "under", "over")
    assert words(card["parts"][0]["next"]) == ["50 mg zorbium over today"]
    aim(chat, high="900 mg a week")
    card = sent(chat, **taken(count=3, holds=[one("Zorbium", 100)]))
    assert row_of(card) == [] and card["parts"][0]["next"] == []


def test_a_day_that_is_read_has_the_same_bar(chat):
    aim(chat, n=9, low="400 mg")
    for n in (0, 2):
        chat.send(**taken(count=3, holds=[one("Zorbium", 100)], n=n))
    for asked, left in (({}, "100 mg"), ({"date": ago(2)}, None)):
        card = read_cards.of(chat.uid, "get_log", log.get_log_page(chat.uid, climbs=True, **asked), None, True)["card"]
        assert row_of(card) == [("Zorbium", "300 mg", "400 mg", "reach", "left", left)], asked


def test_the_days_say_on_how_many_the_target_was_met(chat):
    chat.send(kind="thing", details={"name": "Zorbium", "unit": "mg", "follow": "taken"})  # food counts for nothing
    aim(chat, n=9, low="200 mg")
    for n, count in enumerate((2, 1, 3, 2, 4, 2), 1):
        chat.send(**taken(count=count, holds=[one("Zorbium", 100)], n=n))
    card = read_cards.of(chat.uid, "get_log", log.get_log_page(chat.uid, climbs=True, days=7), None, True)["card"]
    assert "Target met on 5 of 6 days" in [one_.get("words") for one_ in card["parts"][0]["compared"]]
