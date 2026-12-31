"""What a food holds beside its own 4 numbers, over the app's own MCP endpoint: logged with it, added to it later, corrected, and asked
for where the person tracks it. Every name and figure is made up. No network; in-process clients only."""
import pytest

from app import db, mcp_schemas, thing_store
from app.fitness_store import FoodLog
from app.thing_store import Amount, Thing
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_taken import every, holds, send  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

DAL = {"description": "zorb dal", "kcal": 240, "estimated": True, "portion": "1 bowl"}
ASKED = ("Zorbium is not known for zorb dal (id {id}). Send your estimate of it now: kind food, details {{id, holds: [{{name, amount, unit, "
         "from: estimate}}]}}. It is added to that food, logged once.")


@pytest.fixture
def eat(send):  # noqa: F811
    def one(**more) -> dict:
        return send(kind="food", details={"entries": [{**DAL, **more}]})
    return one


@pytest.fixture
def track(send):  # noqa: F811
    def one(name: str = "Zorbium", **more) -> dict:
        return ok(send(kind="thing", details={"name": name, "follow": True, "unit": "mg", **more}))
    return one


def food_of(send, at: int) -> FoodLog:  # noqa: F811
    return next(row for row in every(FoodLog, send.uid) if row.id == at)


def held(send, at: int) -> list[tuple]:  # noqa: F811
    with db.new_session() as s:
        return [(a.value, a.source, a.said_value, a.said_unit, a.said_per) for a in thing_store.amounts_of(s, [s.get(FoodLog, at)])[at]]


def add(send, at: int, **more) -> dict:  # noqa: F811
    return send(kind="food", details={"id": at, **more})


def test_a_food_with_no_iron_is_asked_for_it_once_they_follow_it(send, eat, track):
    assert "is not known" not in ok(eat()).get("note", "")
    track()
    out = ok(eat(kcal=250))
    assert out["note"].endswith(ASKED.format(id=out["ids"][0]))
    told = ok(eat(kcal=260, holds=holds(4, source="estimate")))
    assert "is not known" not in told["note"] and " It holds 4 mg of Zorbium, estimated." in told["summary"]
    assert held(send, told["ids"][0]) == [(4, "estimate", 4, "mg", None)]
    # what is tracked from what they take alone is not asked of a food
    thing = every(Thing, send.uid)[0]
    ok(send("edit_entry", kind="thing", entry_id=thing.id, revision=thing.revision, details={"follow": "taken"}))
    assert "is not known" not in ok(eat(kcal=270))["note"]


def test_several_foods_and_several_things_are_asked_for_in_one_note(send, track):
    track(), track("Quellium")
    out = ok(send(kind="food", details={"entries": [{**DAL, "holds": holds(4, name="Quellium")}, {**DAL, "description": "zorb rice"},
                                                    {**DAL, "description": "zorb tea"}]}))
    a, b, c = out["ids"]
    assert out["note"].endswith(
        f"Zorbium is not known for zorb dal (id {a}). Zorbium and Quellium are not known for zorb rice (id {b}) and zorb tea (id {c}). Send your "
        "estimate of each now: kind food, details {id, holds: [{name, amount, unit, from: estimate}]}, an item for each food. They are "
        "added to that food, logged once.")
    assert "Zorb dal holds 4 mg of Quellium." in out["summary"]


def test_iron_added_to_a_food_leaves_its_calories_and_logs_nothing_twice(send, eat, track):
    track()
    first = ok(eat())
    at, was = first["ids"][0], food_of(send, first["ids"][0])
    out = ok(add(send, at, holds=holds(4, source="estimate")))
    row = food_of(send, at)
    assert len(every(FoodLog, send.uid)) == 1 and (row.kcal, row.portion, row.estimated) == (was.kcal, was.portion, was.estimated)
    assert row.revision == was.revision + 1 and held(send, at) == [(4, "estimate", 4, "mg", None)]
    assert (out["ids"], out["changed"], out["duplicate"]) == ([at], ["holds"], False) and "note" not in out
    told = ok(add(send, at, holds=holds(2, name="Flarnium")))  # each answer is as it is published, one with a new name too
    assert [one["name"] for one in told["new"]] == ["Flarnium"] and "New: Flarnium. The person also has Zorbium." in told["note"]
    for answer in (out, told):
        answer = {name: value for name, value in answer.items() if name not in ("id", "revision")}  # what write_log adds to each
        mcp_schemas.RevisedLogFoodResult.model_validate(answer)
    ok(send("restore_entry", kind="food", entry_id=at, revision=row.revision + 1, undo_edit=True))
    row = food_of(send, at)
    assert out["summary"] == f"Nothing more was logged. Zorb dal (id {at}) holds 4 mg of Zorbium, estimated."
    # it only adds: a figure where there is one is refused, by the id and revision an edit takes
    again = add(send, at, holds=holds(9))
    assert (again["error"], again["message"]) == ("already_known", f"zorb dal (id {at}) already holds 4 mg Zorbium.")
    assert f"edit_entry, kind food, entry_id {at}, revision {row.revision}, with the new amount in holds." in again["fix"]
    assert food_of(send, at).revision == row.revision


def test_one_step_takes_back_what_was_added(send, eat):
    at = ok(eat())["ids"][0]
    ok(add(send, at, holds=holds(4)))
    ok(send("restore_entry", kind="food", entry_id=at, revision=2, undo_edit=True))
    assert held(send, at) == [] and food_of(send, at).kcal == 240


def test_an_id_goes_with_what_the_food_holds_alone(send, eat):
    at = ok(eat())["ids"][0]
    for more, message in (({"kcal": 300, "holds": holds(4)}, "kcal was sent with id, which is that of a food logged before."),
                          ({"servings": 2}, "servings was sent with id, which is that of a food logged before."),
                          ({}, "id was sent with no holds.")):
        out = add(send, at, **more)
        assert out["message"] == message and out["fix"].startswith("Nothing was saved. ")
    out = send(kind="food", details={"entries": [DAL, {"id": at, "holds": holds(4)}]})
    assert out["message"] == "id was sent among several foods." and len(every(FoodLog, send.uid)) == 1
    assert add(send, 10 ** 6, holds=holds(4))["error"] == "not_found"
    assert every(Amount, send.uid) == [] == every(Thing, send.uid) and food_of(send, at).revision == 1


def test_total_fat_on_a_food_points_at_its_own_field(send, eat):
    fat = [{"name": "Total fat", "amount": 6, "unit": "g", "from": "label"}]
    out = ok(eat(holds=[*fat, *holds(4)]))
    assert "Total fat is a number of the food itself: send fat_g." in out["note"]
    assert held(send, out["ids"][0]) == [(4, "label", 4, "mg", None)] and food_of(send, out["ids"][0]).fat_g is None
    assert "Total fat" not in ok(eat(kcal=250, fat_g=6, holds=fat)).get("note", "")  # it has that already
    assert "Total fat is a number" in ok(eat(kcal=255, fat_g=7, holds=fat))["note"]
    both = ok(eat(kcal=260, holds=[*fat, {"name": "Protein", "amount": 3, "unit": "g"}]))
    assert "Total fat and Protein are numbers of the food itself: send fat_g and protein_g." in both["note"]


def test_a_figure_is_for_the_whole_portion_and_per_takes_a_known_amount(send, eat):
    at = ok(eat(portion="2 bowls", holds=holds(4)))["ids"][0]
    assert held(send, at)[0][0] == 4
    refused = eat(kcal=300, portion="2 bowls", holds=holds(4), per=1)
    assert refused["error"] == "invalid_field" and "per was sent, and how many servings or grams of zorb dal there were is not known." in refused["message"]
    assert refused["fix"] == "Nothing was saved. Send each amount for the whole portion, with no per."
    assert len(every(FoodLog, send.uid)) == 1
    saved = ok(send("save_food", name="Zorb roti", serving_label="1 roti", kcal_per_serving=120))["id"]
    out = ok(send(kind="food", details={"saved_food_id": saved, "servings": 3, "holds": holds(4), "per": 2}))
    assert held(send, out["ids"][0]) == [(6, "label", 4, "mg", 2)] and out["entries"][0]["kcal"] == 360


def test_a_wrong_amount_logs_no_food_at_all(send):
    out = send(kind="food", details={"entries": [DAL, {**DAL, "description": "zorb rice", "holds": holds(-1)}]})
    assert out["message"].startswith("details.entries[1]: Zorbium: amount '-1' is not a number") and "Nothing was saved." in out["fix"]
    assert every(FoodLog, send.uid) == [] == every(Thing, send.uid)


def test_a_repeat_logs_nothing_and_says_what_of_it_was_not_saved(send, eat):
    at = ok(eat())["ids"][0]
    out = ok(eat(holds=holds(4)))
    assert out["duplicate"] is True and out["ids"] == [at] and held(send, at) == []
    assert out["note"].endswith(f"This was not saved: Zorbium for zorb dal (id {at}). To add it to a food that is there: kind food, details "
                                "{id, holds}.")
    ok(add(send, at, holds=holds(4)))
    assert "not saved" not in ok(eat(holds=holds(4)))["note"]


def test_what_a_food_holds_is_corrected_by_an_edit(send, eat):
    at = ok(eat(holds=[*holds(4, source="estimate"), *holds(9, name="Quellium")]))["ids"][0]
    out = ok(send("edit_entry", kind="food", entry_id=at, revision=1, details={"holds": holds(6, source="said")}))
    assert out["changed"] == ["holds"] and "Zorbium from 4 mg, estimated to 6 mg" in out["summary"]
    assert sorted(held(send, at)) == [(6, "said", 6, "mg", None), (9, "label", 9, "mg", None)] and food_of(send, at).kcal == 240
    ok(send("restore_entry", kind="food", entry_id=at, revision=2, undo_edit=True))
    assert sorted(x[0] for x in held(send, at)) == [4, 9]
    kept = ok(send("edit_entry", kind="food", entry_id=at, revision=3, kcal=250, details={"holds": holds(None)}))
    assert kept["changed"] == ["kcal"] and "Zorbium stays 4 mg, since no amount came." in kept["note"]
    assert food_of(send, at).kcal == 250 and sorted(x[0] for x in held(send, at)) == [4, 9]


def test_several_in_one_call_say_the_same(send, track):
    track()
    out = ok(send(items=[{"kind": "food", "details": {**DAL}}, {"kind": "food", "details": {**DAL, "description": "zorb rice", "holds": holds(3)}}]))
    first, second = out["results"]
    assert first["note"] == ASKED.format(id=first["ids"][0])
    assert "It holds 3 mg of Zorbium." in second["summary"] and "note" not in second
    done = ok(send(items=[{"kind": "food", "details": {"id": first["ids"][0], "holds": holds(4)}},
                          {"kind": "bodyweight", "details": {"kg": 80}}]))
    assert done["results"][0]["changed"] is True and done["undo"][0]["entry_id"] == first["ids"][0]
    assert done["results"][0]["summary"].endswith("holds 4 mg of Zorbium.") and len(every(FoodLog, send.uid)) == 2


def test_an_estimate_added_as_asked_leaves_a_food_just_logged_to_be_taken_back_at_once(send, eat, track):
    track()
    at = ok(eat())["ids"][0]
    ok(add(send, at, holds=holds(4, source="estimate")))
    assert ok(send("delete_entry", kind="food", entry_id=at, revision=2))["deleted"] is True
    other = ok(eat(kcal=300))["ids"][0]
    ok(add(send, other, holds=holds(4, source="said")))  # the person's own word is a change of theirs
    assert send("delete_entry", kind="food", entry_id=other, revision=2)["deleted"] is False and food_of(send, other).deleted_at is None


@pytest.mark.parametrize("kind", ["food", "food_entry"])
def test_an_edit_takes_what_a_food_holds_by_either_word_for_a_food(send, eat, track, kind):
    """food_entry is the word of Spotter's own answers, so an edit by it takes what one by food takes, alone and in items."""
    track()
    at = ok(eat(estimated=True, holds=holds(4, source="estimate")))["ids"][0]
    half = {"portion": "half a bowl", "kcal": 120, "estimated": True, "holds": holds(2, source="estimate")}
    out = ok(send("edit_entry", kind=kind, entry_id=at, revision=1, details=half))
    assert sorted(out["changed"]) == ["holds", "kcal", "portion"] and [x[0] for x in held(send, at)] == [2]
    ok(send("edit_entry", items=[{"kind": kind, "entry_id": at, "revision": 2, "details": {"holds": holds(3, source="said")}}]))
    assert [x[0] for x in held(send, at)] == [3]
