"""A label in a unit Spotter cannot turn into the one a thing is kept in: it asks what 1 of that unit is, works the amount out, and keeps
what was printed. Every name and figure is made up, over the app's own MCP endpoint. No network; in-process clients only."""
import pytest

from app.thing_store import Amount
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_taken import every, holds, send, take, total  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures


def label(amount=10, unit: str = "mcg", **more) -> list[dict]:
    return [holds(amount, unit)[0] | more]


@pytest.fixture
def kept(send, take):  # noqa: F811
    """Zorbium is kept in IU, by an estimate."""
    return ok(take("Quell pill", 1, holds=holds(250, "IU", source="estimate")))


def test_the_refusal_asks_what_1_of_the_unit_is_and_saves_nothing(send, take, kept):  # noqa: F811
    out = take("Zorb pill", 2, holds=label())
    assert (out["error"], out["message"]) == ("wrong_unit", "Zorbium is kept in IU. Spotter cannot turn mcg into IU.")
    assert out["fix"] == ("Nothing was saved. Send the amount as it was given again, with one_is: how many IU 1 mcg of Zorbium is. Spotter "
                          "works it out. If you do not know it, ask for the amount in IU.")
    assert len(every(Amount, send.uid)) == 2


def test_the_amount_is_worked_out_and_stays_the_label_s_as_printed(send, take, kept):  # noqa: F811
    out = ok(take("Zorb pill", 2, holds=label(one_is=40)))
    assert total(send.uid, out["id"]) == [(800, "label", 10, "mcg", None)]
    assert out["summary"].endswith(": 800 IU of Zorbium (10 mcg for 1).") and "estimated" not in out["summary"]


def test_the_next_one_with_no_figure_holds_the_same(send, take, kept):  # noqa: F811
    ok(take("Zorb pill", 2, holds=label(one_is=40)))
    assert total(send.uid, ok(take("Zorb pill", 3))["id"])[0][0] == 1200


def test_a_label_for_several_is_by_how_many_they_took(send, take, kept):  # noqa: F811
    out = ok(take("Zorb pill", 3, per=2, holds=label(20, one_is=40)))
    assert total(send.uid, out["id"]) == [(1200, "label", 20, "mcg", 2)]


@pytest.mark.parametrize("bad", [0, -1, "forty"])
def test_what_is_no_number_above_0_is_refused(send, take, kept, bad):  # noqa: F811
    out = take("Zorb pill", 2, holds=label(one_is=bad))
    assert (out["error"], out["message"]) == ("out_of_range", f"Zorbium: one_is '{bad}' is not a number above 0.")
    assert out["fix"] == "Nothing was saved. Send one_is, how many of the unit it is kept in 1 of this unit is, such as 28.35."
    assert len(every(Amount, send.uid)) == 2


@pytest.mark.parametrize("one_is", [7, 0, "forty"])
def test_it_is_left_aside_where_spotter_can_turn_the_unit_itself(send, take, one_is):  # noqa: F811
    ok(take("Quell pill", 1, holds=holds(5)))
    out = ok(take("Zorb pill", 1, holds=label(2000, one_is=one_is)))
    assert total(send.uid, out["id"]) == [(2, "label", 2000, "mcg", None)]


def test_any_2_units_go_by_it_a_food_and_an_edit_too(send, take):  # noqa: F811
    first = ok(take("Quell pill", 1, holds=holds(5, "g")))
    out = ok(send(kind="food", details={"entries": [{"description": "Rice", "kcal": 200, "holds": label(2, "scoops", one_is=3.5)}]}))
    assert "7 g" in str(out)
    changed = ok(send("edit_entry", kind="taken", entry_id=first["id"], revision=1, details={"holds": label(4, "scoops", one_is=3.5)}))
    assert changed["after"]["holds"][0]["amount"] == 14
