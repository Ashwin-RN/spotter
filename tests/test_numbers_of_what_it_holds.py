"""An amount that a food or something taken holds, and how many it is for, is a number Spotter can keep, whatever comes of the rest of
the call: a repeat, a food with nothing it holds, an amount nobody knows. Over the app's own MCP endpoint. Every name and
figure is made up. No network; in-process clients only."""
import pytest
from sqlalchemy import func, select

from app import db
from app.fitness_store import FoodLog
from app.thing_store import Amount, Tally, Thing
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_taken import holds, send  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

STEW = {"description": "Garage stew", "kcal": 320}
PILL = {"name": "Quell", "count": 1}
NOT_KNOWN = [{"name": "Zorbium"}]
MOST = "1,000,000,000,000,000"


def held(**more) -> list[dict]:
    return [{**holds(5)[0], **more}]


def rows() -> list[int]:
    with db.new_session() as s:
        return [s.scalar(select(func.count()).select_from(table)) for table in (FoodLog, Tally, Thing, Amount)]


def of_food(more: dict) -> dict:
    return {"kind": "food", "details": {"entries": [{**STEW, **more}]}}


def of_pill(more: dict) -> dict:
    return {"kind": "taken", "details": {**PILL, **more}}


@pytest.mark.parametrize("again", [False, True], ids=["new", "a repeat"])
@pytest.mark.parametrize("call", [of_food, of_pill], ids=["food", "taken"])
@pytest.mark.parametrize("more, says", [
    ({"per": -0.01}, "per '-0.01' is not a number above 0."),
    ({"per": 0}, "per '0' is not a number above 0."),
    ({"per": 2 * 10 ** 15}, f"per '2000000000000000' is not a number up to {MOST}."),
    ({"holds": NOT_KNOWN, "per": -2}, "Zorbium: per '-2' is not a number above 0."),
    ({"holds": held(), "per": -2}, "Zorbium: per '-2' is not a number above 0."),
    ({"holds": held(amount=-5)}, f"Zorbium: amount '-5' is not a number from 0 to {MOST}."),
], ids=["per", "per 0", "per too large", "per, not known", "per, known", "amount"])
def test_a_number_out_of_range_is_refused_whatever_else_the_call_holds(send, call, more, says, again):  # noqa: F811
    if again:
        ok(send(**call({"holds": held()})))
    before = rows()
    out = send(**call(more))
    assert out.get("error") == "out_of_range" and out["message"].endswith(says), out
    assert out["fix"].startswith("Nothing was saved. Send ") and rows() == before


def test_each_number_that_is_wrong_is_named_once(send):  # noqa: F811
    out = send(**of_food({"holds": [*held(amount=-5), {"name": "Vexium", "amount": -6, "unit": "mg"}], "per": 0}))
    assert [out["message"].count(field) for field in ("amount '-5'", "amount '-6'", "per '0'")] == [1, 1, 1], out
