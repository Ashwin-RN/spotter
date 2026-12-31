"""A food is asked about a thing only from the day the record shows that a food can hold it (things.food_from): always for one kept in a
weight, and for any other from the first food or pill that says how much of it it holds. Every name and figure is made up. No network;
in-process clients only."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from app import db
from app.models import User
from app.services import amounts, edit_entry, set_goal, things
from app.thing_store import Tally
from tests.signed_in import text
from tests.test_a_pill_on_a_card import one, taken
from tests.test_cards import ago, chat, food  # noqa: F401 - chat is a fixture
from tests.test_rebirth_activity_surfaces import page_of
from tests.test_rebirth_memory import DAY, ok, site, switched  # noqa: F401 - fixtures
from tests.test_signed_in_look import main_of
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures
from tests.test_what_is_tracked import figures, rows

FROM_FOOD, UNTIL_THEN = "Counts food and what you take.", "Counts what you log of it. Food counts once a food or a pill says how much it holds."


def aim(chat, name, **sent) -> str:
    return ok(set_goal(chat.uid, {"amount_of": name, **sent}, "claude"))["saved"]


def eat(chat, name="Roti", *, n=0, **holds) -> None:
    chat.send(**food((name, 100, {"holds": [one(thing, amount, unit) for thing, (amount, unit) in holds.items()]} if holds else {}), n=n))
    assert "error" not in chat.said, chat.said


def whole(chat, name) -> dict[str, bool]:
    """{each of the 6 days before today with something of it: whether all of it is known, so that the day can be judged}."""
    with db.new_session() as s:
        held = amounts.of_days(s, s.get(User, chat.uid), things.find(s, chat.uid, name, things.SUBSTANCE), DAY - timedelta(days=6), DAY, DAY)
        return {day.isoformat(): day not in held.counted.left for day in held.sums if day != DAY}


@pytest.mark.parametrize("unit", ["mcg", "mg", "g"])
def test_what_is_kept_in_a_weight_is_asked_of_food_from_the_start(chat, unit):
    assert aim(chat, "Zorbium", low=f"400 {unit}").endswith(FROM_FOOD)
    eat(chat)
    assert "Zorbium is not known for Roti" in str(chat.said) and "Send your estimate of it now" in str(chat.said)
    assert rows(chat.uid)["Zorbium"].counts == "Food and pills" and figures(rows(chat.uid)["Zorbium"])[-1] == "?"


@pytest.mark.parametrize("unit, low", [("min", "10 min a day"), ("sessions", "3 sessions a week")])
def test_what_a_person_does_is_judged_with_no_word_of_food(chat, unit, low):
    assert aim(chat, "Zorbing", low=low).endswith(UNTIL_THEN)
    chat.send(**taken("Zorbing", 6, unit))
    eat(chat)
    assert "Zorbing" not in str(chat.said) and "estimate of it" not in str(chat.said)
    row = rows(chat.uid)["Zorbing"]
    assert (row.now["words"], row.days[-1].torn, row.counts) == (f"6 {unit}", False, "")
    said = text(main_of(page_of(chat.client, "/tracked")))
    assert "Food and pills" not in said and "Pills only" not in said


def test_a_thing_no_food_can_hold_says_so_where_it_is_kept(chat):
    chat.send(kind="thing", details={"name": "Zorbing", "follow": True, "unit": "min"})
    assert chat.said["summary"] == "Kept. Zorbing: kept in min, tracked by what they log of it."


def test_the_first_food_that_says_how_much_it_holds_starts_it_and_the_days_before_stay(chat):
    aim(chat, "Quell", high="14 units a week")
    for n in (3, 1, 0):
        eat(chat, n=n)
        chat.send(**taken("Quell", 2, "units", n=n))
    assert [day.torn for day in rows(chat.uid)["Quell"].days] == [False] * 7
    assert whole(chat, "Quell") == {ago(3): True, ago(1): True}
    eat(chat, "Beer", n=1, Quell=(2, "units"))
    row = rows(chat.uid)["Quell"]
    assert (figures(row), row.counts) == ([None, None, None, 2, None, 4, 2], "Food and pills")
    assert [day.torn for day in row.days] == [False, False, False, False, False, True, True]
    assert whole(chat, "Quell") == {ago(3): True, ago(1): False}


def test_a_beer_that_says_it_today_counts_today(chat):
    aim(chat, "Quell", high="14 units a week")
    eat(chat, "Beer", Quell=(2, "units"))
    assert rows(chat.uid)["Quell"].now["words"] == "2 units"
    assert aim(chat, "Quell", high="12 units a week").endswith(FROM_FOOD)


def test_what_is_kept_in_iu_waits_for_the_first_pill_that_says_it(chat):
    assert aim(chat, "Yorbine", low="400 IU").endswith(UNTIL_THEN)
    eat(chat)
    assert "Yorbine" not in str(chat.said)
    chat.send(**taken("Yorb pill", 1, holds=[one("Yorbine", 200, "IU")]))
    eat(chat, "Soup")
    assert "Yorbine is not known for Soup" in str(chat.said) and rows(chat.uid)["Yorbine"].counts == "Food and pills"


def test_an_amount_nobody_knows_is_no_sign_that_a_food_can_hold_it(chat):
    aim(chat, "Yorbine", low="400 IU")
    chat.send(**taken("Yorb pill", 1, holds=[one("Yorbine", None, None)]))
    assert "error" not in chat.said, chat.said
    eat(chat)
    assert "Yorbine" not in str(chat.said) and rows(chat.uid)["Yorbine"].counts == ""


def test_a_sign_dated_after_today_counts_from_today(chat):
    """A person who flies west can have an entry of tomorrow. It shows today that a food can hold the thing."""
    aim(chat, "Yorbine", low="400 IU")
    chat.send(**taken("Yorb pill", 1, holds=[one("Yorbine", 200, "IU")]))
    with db.session_scope() as s:
        s.scalars(select(Tally).where(Tally.user_id == chat.uid)).one().date = DAY + timedelta(days=1)
    eat(chat)
    assert "Yorbine is not known for Roti" in str(chat.said) and rows(chat.uid)["Yorbine"].days[-1].torn


def test_pills_only_still_wins(chat):
    aim(chat, "Yorbine", low="400 IU")
    chat.send(**taken("Yorb pill", 1, holds=[one("Yorbine", 200, "IU")]))
    with db.new_session() as s:
        thing = things.find(s, chat.uid, "Yorbine", things.SUBSTANCE)
    ok(edit_entry(chat.uid, "thing", thing.id, {"follow": "taken"}, "claude"))
    eat(chat)
    assert "Yorbine" not in str(chat.said)
    row = rows(chat.uid)["Yorbine"]
    assert (row.now["words"], row.days[-1].torn, row.counts) == ("200 IU", False, "Pills only")


def test_a_name_joined_to_it_is_a_sign_too(chat):
    aim(chat, "Yorbine", low="400 IU")
    chat.send(**taken("Yorb pill", 1, holds=[one("Yorb two", 200, "IU")]))
    eat(chat)
    assert "Yorbine" not in str(chat.said)
    with db.session_scope() as s:
        two, main = (things.find(s, chat.uid, name, things.SUBSTANCE) for name in ("Yorb two", "Yorbine"))
        assert things.join(s, two, main, "claude")[1] is None
    eat(chat, "Soup")
    assert "Yorbine is not known for Soup" in str(chat.said)


def test_the_rows_an_ai_reads_ask_no_food_before_that_day(chat):
    aim(chat, "Quell", high="14 units a week")

    def read():
        chat.send("get_data", area="amounts", filters={"name": "Quell"}, totals={"value": ["per_day"]}, from_date=ago(6), to_date=ago(1))
        assert "error" not in chat.said, chat.said
        return dict(zip(chat.said["totals"]["columns"], chat.said["totals"]["values"]))["value_per_day"], str(chat.said)
    for n in (5, 4):
        eat(chat, n=n)
        chat.send(**taken("Quell", 2, "units", n=n))
    per_day, said = read()
    assert per_day == 2 and "no line" not in said
    eat(chat, "Beer", n=2, Quell=(5, "units"))
    per_day, said = read()
    assert per_day == 3 and "no line" not in said
    eat(chat, n=2)
    assert "1 of 2 foods have no line for Quell" in read()[1]
