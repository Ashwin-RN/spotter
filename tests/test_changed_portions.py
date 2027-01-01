"""A corrected portion or count, and what the entry holds with it, over the app's own MCP endpoint: worked out again from a saved food,
asked for where it is an estimate, left where the person said it, and by the count for something taken. Every name and figure is made
up. No network; in-process clients only."""
import pytest

from app.fitness_store import FoodLog
from app.thing_store import Tally
from tests.test_food_holds import food_of, held
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_saved_food_holds import eat, save  # noqa: F401 - fixtures
from tests.test_taken import every, holds, send, take, total  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

DINNER = {"description": "zorb dinner", "kcal": 600, "estimated": True, "portion": "1 plate"}


@pytest.fixture
def dinner(send):  # noqa: F811
    """dinner(**more): the id of a dinner that is an estimate."""
    def one(**more) -> int:
        return ok(send(kind="food", details={"entries": [{**DINNER, **more}]}))["ids"][0]
    return one


@pytest.fixture
def edit(send):  # noqa: F811
    def one(at: int, kind: str = "food", **more) -> dict:
        row = next(row for row in every(FoodLog if kind == "food" else Tally, send.uid) if row.id == at)
        return send("edit_entry", kind=kind, entry_id=at, revision=row.revision, **more)
    return one


def values(send, at: int) -> list:  # noqa: F811
    return sorted(value for value, *_ in held(send, at) if value is not None)


def test_half_a_plate_with_no_new_iron_is_refused_and_names_it(send, dinner, edit):
    at = dinner(holds=holds(4, source="estimate", name="Iron"))
    refused = edit(at, portion="half a plate", kcal=300, estimated=True)
    assert refused["message"] == "The portion was sent with no new Iron: what is stored is an estimate for the old one."
    assert refused["fix"] == ("Send portion with a new estimate of kcal and Iron for it, and estimated true. Say that it is an estimate.")
    assert "no new kcal and Iron:" in edit(at, portion="half a plate")["message"]
    row = food_of(send, at)
    assert (row.kcal, row.portion, row.revision) == (600, "1 plate", 1) and values(send, at) == [4]
    out = ok(edit(at, portion="half a plate", kcal=300, estimated=True, details={"holds": holds(2, source="estimate", name="iron")}))
    assert (food_of(send, at).kcal, values(send, at)) == (300, [2]) and "Iron from 4 mg, estimated to 2 mg, estimated" in out["summary"]


def test_word_that_it_is_not_known_is_an_answer_and_a_name_alone_is_none(send, dinner, edit):
    at = dinner(holds=holds(4, source="estimate"))
    new = {"portion": "half a plate", "kcal": 300, "estimated": True}
    assert "no new Zorbium" in edit(at, **new, details={"holds": holds(None)})["message"]
    ok(edit(at, **new, details={"holds": holds(None, source="none")}))
    assert values(send, at) == []


def test_2_servings_for_1_double_the_iron(send, save, eat, edit):  # noqa: F811
    at = eat(save(holds=[*holds(4), *holds(None, name="Quellium", source="none")])["id"])["ids"][0]
    out = ok(edit(at, servings=2))
    assert (food_of(send, at).kcal, values(send, at), len(held(send, at))) == (600, [8], 2)
    assert "Zorbium from 4 mg to 8 mg" in out["summary"] and "stayed" not in out.get("note", "")
    ok(edit(at, servings=0.5))
    assert values(send, at) == [2]


def test_what_the_person_said_stays_and_is_asked_about(send, save, eat, dinner, edit):  # noqa: F811
    of_a_saved = eat(save(holds=holds(4))["id"], holds=[*holds(9, source="said"), *holds(3, name="Quellium", source="estimate")])["ids"][0]
    out = ok(edit(of_a_saved, servings=2))
    assert values(send, of_a_saved) == [6, 9]
    assert "Zorbium stayed as the person stated: ask them once whether to change it too for the new amount." in out["note"]
    own = dinner(holds=holds(4, source="said"))
    out = ok(edit(own, portion="half a plate", kcal=300, estimated=True))
    assert values(send, own) == [4] and "Zorbium stayed as the person stated" in out["note"]
    # one sentence for all that stays
    both = dinner(kcal=500, estimated=False, holds=holds(4, source="said"))
    assert "kcal and Zorbium stayed as the person stated" in ok(edit(both, portion="half a plate"))["note"]


def test_a_new_figure_sent_with_the_new_amount_is_the_one_that_counts(send, save, eat, edit):  # noqa: F811
    at = eat(save(holds=[*holds(4), *holds(9, name="Quellium")])["id"])["ids"][0]
    out = ok(edit(at, servings=2, details={"holds": holds(4, source="said")}))  # as it was, and now of 2
    assert values(send, at) == [4, 18] and "Zorbium stayed" not in out.get("note", "")
    ok(edit(at, servings=3, details={"holds": holds(5), "per": 1}))
    assert values(send, at) == [15, 27]
    ok(edit(at, servings=1, details={"holds": holds(None, name="Quellium")}))  # a name alone leaves it to go by the amount
    assert 9 in values(send, at)


def test_a_saved_food_changed_since_goes_by_the_entry_s_own_numbers(send, save, eat, edit):  # noqa: F811
    at = eat(save(holds=holds(4))["id"])["ids"][0]
    save(kcal_per_serving=500, holds=holds(7))
    ok(edit(at, servings=2))
    assert (food_of(send, at).kcal, values(send, at)) == (600, [8])


def test_a_new_day_or_name_moves_no_amount(send, save, eat, edit):  # noqa: F811
    at = eat(save(holds=holds(4))["id"], 2)["ids"][0]
    ok(edit(at, meal="dinner")), ok(edit(at, servings=2, description="Zorb porridge"))
    assert values(send, at) == [8]


@pytest.fixture
def pills(send, take):  # noqa: F811
    """pills(count): the id of a time these were taken."""
    def one(count: float = 2, **more) -> int:
        return ok(take("Zorbium pill", count, **{"holds": holds(100), **more}))["id"]
    return one


def test_3_pills_for_2_are_300_mg(send, pills, edit):
    at = pills()
    out = ok(edit(at, "taken", details={"count": 3}))
    row = every(Tally, send.uid)[0]
    assert (row.value, row.revision) == (3, 2) and out["changed"] == ["count", "holds"]
    assert out["summary"].startswith("Something you took or did changed: count from 2 to 3. Zorbium from 200 mg to 300 mg."), out["summary"]
    assert out["after"]["count"] == 3 and out["after"]["holds"][0]["amount"] == 300
    ok(edit(at, "taken", details={"count": 1}))
    assert out["id"] == at and every(Tally, send.uid)[0].value == 1
    # sent again as it now is, it is the same one
    assert ok(send(kind="taken", details={"name": "Zorbium pill", "count": 1}))["duplicate"] is True


def test_an_amount_that_is_the_same_by_another_word_is_said_to_be_still_that(send, take, edit):  # noqa: F811
    at = ok(take("Zorbium", 1, form="tablet", holds=holds(200)))["id"]
    out = ok(edit(at, "taken", details={"count": 200, "form": "mg"}))
    assert out["summary"] == "Something you took or did changed: count from 1 to 200. form from 'tablet' to 'mg'. Zorbium still 200 mg."
    assert out["after"]["holds"][0]["amount"] == 200


def test_what_was_said_of_the_pills_goes_by_the_count_too_and_what_is_not_known_stays_so(send, pills, edit):
    at = pills(holds=[*holds(3, source="said"), *holds(None, name="Quellium", source="none")])
    out = ok(edit(at, "taken", details={"count": 4}))
    assert {one["name"]: one["amount"] for one in out["after"]["holds"]} == {"Zorbium": 12, "Quellium": None}  # 3 mg a pill
    label = ok(edit(at, "taken", details={"count": 2, "holds": holds(50), "per": 1}))
    assert label["after"]["holds"][-1]["amount"] == 100  # the new figure, for the new count


def test_a_count_that_is_none_is_refused(send, pills, edit):
    at = pills()
    for count in (-1, "some", None):
        assert "error" in edit(at, "taken", details={"count": count}), count
    assert every(Tally, send.uid)[0].revision == 1


def test_an_undo_of_a_portion_puts_every_amount_back(send, save, eat, dinner, pills, edit):  # noqa: F811
    saved = eat(save(holds=[*holds(4), *holds(9, name="Quellium", source="estimate")])["id"])["ids"][0]
    plate, taken = dinner(holds=holds(4, source="estimate")), pills()
    ok(edit(saved, servings=2)), ok(edit(taken, "taken", details={"count": 3}))
    ok(edit(plate, portion="half a plate", kcal=300, estimated=True, details={"holds": holds(2, source="estimate")}))
    for at, kind in ((saved, "food"), (plate, "food"), (taken, "taken")):
        ok(send("restore_entry", kind=kind, entry_id=at, revision=2, undo_edit=True))
    assert (food_of(send, saved).kcal, values(send, saved)) == (300, [4, 9])
    assert (food_of(send, plate).kcal, values(send, plate)) == (600, [4])
    assert every(Tally, send.uid)[0].value == 2 and [value for value, *_ in total(send.uid, taken)] == [200]


def test_several_edits_in_one_call_say_what_stays(send, dinner, edit):
    at = dinner(holds=holds(4, source="said"))
    out = ok(send("edit_entry", items=[{"kind": "food", "entry_id": at, "revision": 1, "portion": "half a plate", "kcal": 300, "estimated": True}]))
    assert "Zorbium stayed as the person stated" in out["results"][0]["note"]
