"""A food that is some of an earlier one takes every figure of it, by how much of it there is now, over the app's own MCP endpoint. Every
name and figure is made up. No network; in-process clients only."""
import pytest

from app import db, services, thing_store
from app.fitness_store import FoodLog
from app.services import usda
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_taken import holds, send  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

TUESDAY = "2026-12-15"
PORRIDGE = {"description": "Garage porridge", "kcal": 320, "estimated": True, "portion": "1 bowl", "meal": "breakfast", "protein_g": 11}
BAR = {"name": "Zorb bar", "serving_label": "1 bar", "kcal_per_serving": 200, "protein_g_per_serving": 20}


@pytest.fixture
def eat(send):  # noqa: F811
    def one(*entries, **more) -> dict:
        return send(kind="food", details={"entries": list(entries)}, **more)
    return one


@pytest.fixture
def porridge(eat) -> int:
    return ok(eat({**PORRIDGE, "holds": holds(3, source="estimate")}, date=TUESDAY))["ids"][0]


@pytest.fixture
def bars(send, eat) -> int:  # noqa: F811
    saved = ok(send("save_food", **BAR, holds=holds(5)))
    return ok(eat({"saved_food_id": saved["id"], "servings": 2}, date=TUESDAY))["ids"][0]


def held(at: int) -> list[tuple]:
    with db.new_session() as s:
        return [(a.value, a.source, a.said_value, a.said_unit, a.said_per) for a in thing_store.amounts_of(s, [s.get(FoodLog, at)])[at]]


def refused(out: dict, message: str, fix: str) -> None:
    assert (out["message"], out["fix"].split(" Nothing was written")[0]) == (f"details.entries[0]: {message}", f"Nothing was saved. {fix}")


def test_the_same_food_has_every_figure_of_the_earlier_one_and_the_answer_says_whose(eat, porridge):
    out = ok(eat({"like": porridge, "meal": "snack"}))
    now = out["entries"][0]
    assert {field: now[field] for field in PORRIDGE} == {**PORRIDGE, "meal": "snack"} and now["source"] == "claude_estimate"
    assert held(now["id"]) == [(3, "estimate", 3, "mg", None)]
    assert f"Garage porridge has the figures of Tue 15 Dec (id {porridge})." in out["note"]


def test_half_of_an_earlier_food_is_half_of_every_figure(eat, porridge):
    now = ok(eat({"like": porridge, "times": 0.5}))["entries"][0]
    assert (now["kcal"], now["protein_g"], now["portion"]) == (160, 5.5, "0.5 × 1 bowl")
    assert held(now["id"]) == [(1.5, "estimate", 1.5, "mg", None)]
    assert ok(eat({"like": porridge, "times": 0.25, "portion": "a small cup"}))["entries"][0]["portion"] == "a small cup"


def test_a_mark_stays_however_often_it_is_copied(eat):
    guess, stated = ok(eat(PORRIDGE, {"description": "zorb tea", "kcal": 40, "protein_g": 1, "macros_estimated": False}, date=TUESDAY))["ids"]
    for _ in range(2):
        rows = ok(eat({"like": guess, "times": 0.5}, {"like": stated, "times": 2}))["entries"]
        guess, stated = (row["id"] for row in rows)
        assert [(row["source"], row["estimated"], row["macros_estimated"]) for row in rows] == [
            ("claude_estimate", True, True), ("you_said", False, False)]
    assert [row["kcal"] for row in rows] == [80, 160]


def test_a_copy_goes_by_that_day_and_not_by_the_saved_food_of_now(send, eat, bars):  # noqa: F811
    ok(send("save_food", **{**BAR, "kcal_per_serving": 300}, holds=holds(9)))
    now = ok(eat({"like": bars, "servings": 3}))["entries"][0]
    assert (now["kcal"], now["protein_g"], now["servings"], now["source"]) == (600, 60, 3, "saved_food")
    assert held(now["id"]) == [(15, "label", 5, "mg", 1)]  # what the label says of 1 is true of 3
    half = ok(eat({"like": bars, "times": 0.5}))["entries"][0]
    assert (half["kcal"], half["servings"]) == (200, 1) and held(half["id"]) == [(5, "label", 5, "mg", 1)]


def test_a_figure_said_of_the_whole_is_said_of_what_there_was(send, eat):  # noqa: F811
    saved = ok(send("save_food", **BAR))
    was = ok(eat({"saved_food_id": saved["id"], "servings": 2, "holds": holds(8)}, date=TUESDAY))["ids"][0]
    assert held(ok(eat({"like": was, "times": 0.5}))["ids"][0]) == [(4, "label", 8, "mg", 2)]


def test_a_copy_is_of_the_same_meal_unless_one_is_sent(eat):
    for n, meal in enumerate(("breakfast", "lunch", "dinner", "snack")):  # whatever the hour is now
        was = ok(eat({**PORRIDGE, "kcal": 300 + n, "meal": meal}, date=TUESDAY))["ids"][0]
        assert ok(eat({"like": was}))["entries"][0]["meal"] == meal


def test_what_one_holds_that_differs_is_said_beside_it(eat, porridge):
    now = ok(eat({"like": porridge, "holds": holds(9)}))["entries"][0]
    assert now["kcal"] == 320 and held(now["id"]) == [(9, "label", 9, "mg", None)]


def test_a_whole_breakfast_is_several_copies_in_one_call_and_sent_twice_is_logged_once(eat, porridge, bars):
    sent = [{"like": porridge}, {"like": bars}]
    out = ok(eat(*sent))
    assert [row["kcal"] for row in out["entries"]] == [320, 400]
    assert f"(id {porridge})." in out["note"] and f"Zorb bar has the figures of Tue 15 Dec (id {bars})." in out["note"]
    again = ok(eat(*sent))
    assert again["duplicate"] is True and again["ids"] == out["ids"] and "has the figures" not in again["note"]


def test_the_note_is_there_among_several_items(send, porridge):  # noqa: F811
    out = ok(send(items=[{"kind": "food", "details": {"entries": [{"like": porridge}]}}, {"kind": "bodyweight", "details": {"kg": 80}}]))
    assert "Garage porridge has the figures of Tue 15 Dec" in str(out)


def test_a_copy_asks_no_food_table(eat, porridge, monkeypatch):
    monkeypatch.setattr(usda, "food", lambda fdc_id: pytest.fail("the food table was asked"))
    ok(eat({"like": porridge}))


@pytest.mark.parametrize("sent, message, fix", [
    ({"kcal": 100}, "kcal was sent with like.",
     "like takes every number from the food logged before. If this one differs in more than how much, leave like out."),
    ({"servings": 2}, "Garage porridge (id {id}) was not logged in servings.", "Send times, such as 0.5 for half of it."),
    ({"grams": 50}, "Garage porridge (id {id}) was not logged in grams.", "Send times, such as 0.5 for half of it."),
    ({"times": 0}, "times '0' is not a number above 0 and up to 100.", "Send how much of it there was, such as 0.5."),
    ({"times": 101}, "times '101' is not a number above 0 and up to 100.", "Send how much of it there was, such as 0.5."),
    ({"times": 2, "servings": 2}, "times and servings were both sent.", "Send one of them."),
])
def test_what_cannot_go_with_it_is_refused(eat, porridge, sent, message, fix):
    refused(eat({"like": porridge, **sent}), message.format(id=porridge), fix)


def test_how_much_with_no_food_is_refused(eat):
    refused(eat({"times": 2}), "times was sent with no like.", "Send like, the id of the food it is some of.")


def test_more_than_an_entry_can_hold_is_refused(eat, porridge):
    out = eat({"like": porridge, "times": 100})
    assert "100 × Garage porridge works out at 32,000 kcal, outside 0 to 5,000 for one entry." in out["message"]
    assert out["fix"].startswith("Give less of it.") and "supplies" not in out["fix"]


def test_a_deleted_food_or_one_of_another_person_cannot_be_copied(eat, porridge, make_user):
    theirs = ok(services.log_food(make_user(time_zone="UTC").id, {"entries": [{**PORRIDGE, "description": "their porridge"}]}, "claude"))["ids"][0]
    with db.session_scope() as s:
        s.get(FoodLog, porridge).deleted_at = db.utcnow()
    for at in (porridge, theirs, 999_999):
        out = eat({"like": at})
        assert out["error"] == "not_found" and out["message"] == "details.entries[0]: No food entry with that id."


# ---------------------------------------------------------------- the earlier one is found

def rows(send, area: str, **filters) -> list:  # noqa: F811
    return ok(send("get_data", area=area, filters=filters, from_date=TUESDAY))["rows"]


def test_a_food_is_found_by_some_of_its_words(send, porridge, bars):  # noqa: F811
    assert len(rows(send, "food", food="porridge")) == len(rows(send, "food", food="PORRIDGE garage")) == 1
    assert len(rows(send, "food", food=["porridge", "bar"])) == 2
    assert rows(send, "food", food="porridge tea") == rows(send, "food", food="nothing") == []


def test_a_saved_food_is_found_by_some_of_its_words(send, bars):  # noqa: F811
    assert len(rows(send, "saved_foods", name="zorb")) == 1 and rows(send, "saved_foods", name="porridge") == []


def test_an_earlier_food_comes_with_the_id_of_the_newest(send, eat, porridge):  # noqa: F811
    newest = ok(eat({"like": porridge}))["ids"][0]
    found = ok(send("find_food", query="porridge"))["recent"]
    assert [(one["id"], one["times"]) for one in found] == [(newest, 2)]
