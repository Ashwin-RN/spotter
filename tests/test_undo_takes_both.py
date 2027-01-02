"""A target on something new starts that thing. Taken away, it takes the thing with it, where nothing uses it, and its undo brings both
back. Every name and figure is made up. No network; in-process clients only."""
import pytest

from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_taken import holds, send, take  # noqa: F401 - fixtures
from tests.test_target_on_a_thing import goal, of, stands
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures


@pytest.mark.parametrize("name, aim, sort, says", [("Zorbium", "400 mg", "substance", "400 mg of Zorbium a day or more"),
                                                   ("Quell", "3 times a week", "own", "3 × Quell a week or more")])
def test_1_undo_takes_back_the_target_and_what_it_started_and_1_more_brings_both_back(send, name, aim, sort, says):  # noqa: F811
    made = ok(goal(send, name, low=aim))
    assert f"New: {name}. To take back both: set_goal as undo has it." in made["note"]
    first = of(send, name)
    gone = ok(send("set_goal", **made["amount"]["undo"]))
    assert gone["note"] == f"{name} is gone too: it was there only for this target, and nothing was logged of it. undo brings back both."
    assert of(send, name) is None and stands(send) == {}
    back = ok(send("set_goal", **gone["amount"]["undo"]))
    assert stands(send) == {name: says} and of(send, name).id == first.id and of(send, name).sort == sort and back["id"] == made["id"]
    ok(send("set_goal", **back["amount"]["undo"]))  # as often as they like
    assert of(send, name) is None and stands(send) == {}


@pytest.mark.parametrize("use", ["logged", "logged and deleted", "held by a saved food", "a target that changed", "there before"])
def test_what_is_used_or_was_there_before_stays(send, take, use):  # noqa: F811
    if use == "there before":
        ok(send("write_log", kind="thing", details={"name": "Zorbium", "unit": "mg"}))
    out = ok(goal(send, low="400 mg"))
    if use.startswith("logged"):
        at = ok(take("Zorb pill", 1, holds=holds(200)))
        if use.endswith("deleted"):
            from app.services import entries
            entries.delete_entry(send.uid, "taken", at["id"], by="web")
    if use == "held by a saved food":
        ok(send("save_food", name="Zorb oats", serving_label="1 bowl", kcal_per_serving=300, holds=holds(50)))
    if use == "a target that changed":
        out = ok(goal(send, low="420 mg"))
    gone = ok(send("set_goal", **{**out["amount"]["undo"], "amount_of": "Zorbium", "status": "dropped", "low": None}))
    assert stands(send) == {} and of(send) is not None and "gone too" not in gone.get("note", ""), (out, gone)


def test_what_has_a_label_said_of_it_stays(send, take):  # noqa: F811
    out = ok(goal(send, "Zorb pill", low="3 times a week"))
    ok(take("Zorb pill", form="tablet", holds=holds(200)))
    gone = ok(send("set_goal", **out["amount"]["undo"]))
    assert of(send, "Zorb pill").unit == "tablet" and stands(send) == {} and "gone too" not in gone.get("note", "")


def test_a_target_that_is_ended_and_not_taken_back_leaves_what_it_started(send):  # noqa: F811
    for ended in ({"amount_of": "Zorbium"}, {"goal_id": 1}):
        out = ok(goal(send, low="400 mg"))
        ended = {**ended, **({"goal_id": out["id"]} if "goal_id" in ended else {})}
        ok(send("set_goal", status="dropped", **ended))
        assert of(send) is not None and stands(send) == {}
