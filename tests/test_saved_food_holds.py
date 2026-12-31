"""What a serving of a saved food holds beside its own 4 numbers, over the app's own MCP endpoint: kept with it, taken by each food logged
from it, changed, and put back. Every name and figure is made up. No network; in-process clients only."""
import pytest

from app import db, mcp_schemas, thing_store
from app.fitness_store import FoodLog, FoodSaved
from app.thing_store import Thing
from tests.test_food_holds import food_of, held
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_taken import every, holds, send  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures


@pytest.fixture
def save(send):  # noqa: F811
    def one(**more) -> dict:
        out = ok(send("save_food", **{"name": "Zorb oats", "serving_label": "1 bowl", "kcal_per_serving": 300, **more}))
        published = {name: value for name, value in out.items() if name != "revision"}  # the server adds that to each
        mcp_schemas.RevisedSaveFoodResult.model_validate(published)
        return out
    return one


@pytest.fixture
def eat(send):  # noqa: F811
    def one(saved: int, servings=1, **more) -> dict:
        return ok(send(kind="food", details={"entries": [{"saved_food_id": saved, "servings": servings, **more}]}))
    return one


def of_saved(uid: int, at: int) -> dict:
    with db.new_session() as s:
        return {s.get(Thing, a.thing_id).name: (a.value, a.source) for a in thing_store.amounts_of(s, [s.get(FoodSaved, at)])[at]}


def test_2_servings_of_a_saved_food_hold_twice_its_iron(send, save, eat):
    out = save(holds=holds(4))
    assert out["summary"] == "Saved Zorb oats: 1 bowl is 300 kcal. A serving holds 4 mg of Zorbium."
    assert out["food"]["holds"] == [{"name": "Zorbium", "amount": 4, "unit": "mg", "from": "label", "as_said": "4 mg for 1"}]
    assert [one["name"] for one in out["new"]] == ["Zorbium"]
    logged = eat(out["id"], 2)
    at = logged["ids"][0]
    assert held(send, at) == [(8, "label", 4, "mg", 1)] and food_of(send, at).kcal == 600
    assert "It holds 8 mg of Zorbium (4 mg per 1)." in logged["summary"]
    found = ok(send("find_food", query="zorb"))
    mcp_schemas.RevisedFindFoodResult.model_validate(found)
    assert found["saved"][0]["holds"] == out["food"]["holds"]


def test_an_estimate_on_a_saved_food_stays_one_when_logged(send, save, eat):
    at = eat(save(holds=[*holds(4, source="estimate"), *holds(None, name="Quellium", source="none")])["id"], 0.5)["ids"][0]
    assert held(send, at) == [(2, "estimate", 4, "mg", 1), (None, "none", None, None, None)]


def test_a_food_logged_from_it_is_not_asked_for_what_it_holds(send, save, eat):
    ok(send(kind="thing", details={"name": "Zorbium", "follow": True, "unit": "mg"}))
    plain, whole = save(name="Zorb rice")["id"], save(holds=holds(4))["id"]
    assert "Zorbium is not known for Zorb rice" in eat(plain)["note"]
    assert "not known" not in eat(whole).get("note", "")


def test_an_amount_sent_with_the_food_stands_in_place_of_the_saved_one(send, save, eat):
    saved = save(holds=[*holds(4), *holds(9, name="Quellium")])["id"]
    first = eat(saved, 3, holds=holds(5), per=2)["ids"][0]
    assert sorted(held(send, first)) == [(7.5, "label", 5, "mg", 2), (27, "label", 9, "mg", 1)]
    assert of_saved(send.uid, saved)["Zorbium"] == (4, "label")
    # the same food sent again brings nothing that is not there
    again = eat(saved, 3, holds=holds(5), per=2)
    assert again["duplicate"] is True and "not saved" not in again["note"]


def test_a_save_changes_what_it_sends_and_leaves_the_rest_and_each_food_logged(send, save, eat):
    saved = save(holds=[*holds(4), *holds(9, name="Quellium")])
    at = eat(saved["id"])["ids"][0]
    assert save()["food"]["revision"] == saved["food"]["revision"]  # nothing is sent of them: nothing moves
    now = save(holds=holds(6, source="said"))
    assert of_saved(send.uid, saved["id"]) == {"Zorbium": (6, "said"), "Quellium": (9, "label")}
    assert now["created"] is False and now["food"]["revision"] == saved["food"]["revision"] + 1
    assert sorted(x[0] for x in held(send, at)) == [4, 9]
    stays = save(holds=holds(None))
    assert "Zorbium stays 6 mg, since no amount came." in stays["note"] and stays["food"]["revision"] == now["food"]["revision"]
    save(holds=holds(None, source="none"))
    assert of_saved(send.uid, saved["id"])["Zorbium"] == (None, "none")


def test_an_undo_puts_what_it_held_back(send, save):
    saved = save(holds=holds(4))
    now = save(kcal_per_serving=310, holds=holds(6))
    ok(send("restore_entry", kind="saved_food", entry_id=saved["id"], revision=now["food"]["revision"], undo_edit=True))
    assert of_saved(send.uid, saved["id"]) == {"Zorbium": (4, "label")}
    assert every(FoodSaved, send.uid)[0].kcal_per_serving == 300


def test_a_deleted_one_saved_again_holds_what_is_sent_and_nothing_else(send, save):
    saved = save(holds=[*holds(4), *holds(9, name="Quellium")])
    with db.session_scope() as s:
        s.get(FoodSaved, saved["id"]).deleted_at = db.utcnow()
    back = save(holds=holds(4))
    assert back["id"] == saved["id"] and of_saved(send.uid, saved["id"]) == {"Zorbium": (4, "label")}
    with db.session_scope() as s:
        s.get(FoodSaved, saved["id"]).deleted_at = db.utcnow()
    assert "holds" not in save()["food"] and of_saved(send.uid, saved["id"]) == {}


def test_a_meal_holds_them_as_a_whole(send, save, eat):
    foods = [{"description": "Zorb dal", "kcal": 200}, {"description": "Zorb rice", "kcal": 100}]
    out = ok(send("save_food", name="Zorb lunch", items=foods, holds=holds(4)))
    assert held(send, eat(out["id"], 2)["ids"][0]) == [(8, "label", 4, "mg", 1)]
    refused = send("save_food", name="Zorb tea", items=[{**foods[0], "holds": holds(4)}, foods[1]])
    assert "holds" in refused["message"] and len(every(FoodSaved, send.uid)) == 1


def test_its_own_numbers_go_in_their_own_fields(save):
    out = save(protein_g_per_serving=12, holds=[{"name": "Protein", "amount": 12, "unit": "g"},
                                                {"name": "Total fat", "amount": 6, "unit": "g"}, *holds(4)])
    assert "Total fat is a number of the food itself: send fat_g_per_serving." in out["note"] and "Protein" not in out["note"]
    assert [one["name"] for one in out["food"]["holds"]] == ["Zorbium"]


def test_a_wrong_amount_saves_nothing(send, save):
    refused = send("save_food", name="Zorb oats", serving_label="1 bowl", kcal_per_serving=300, holds=[*holds(4), *holds(-1, name="Quellium")])
    assert "Nothing was saved." in refused["fix"]
    assert every(FoodSaved, send.uid) == [] == every(Thing, send.uid)
    saved = save(holds=holds(4))
    assert "error" in send("save_food", name="Zorb oats", serving_label="1 cup", kcal_per_serving=200, holds=holds(5, unit="IU"))
    row = every(FoodSaved, send.uid)[0]
    assert (row.kcal_per_serving, row.revision) == (300, saved["food"]["revision"])
