"""What stops 2 names from being joined: 2 figures on something that is not deleted, and nothing else. A name whose amount is not known
gives way to a figure and is there again when the names are separated. Each refusal is put right by the call it names. Every name and
figure is made up, over the app's own MCP endpoint. No network; in-process clients only."""
from datetime import timedelta

import pytest

from app import db
from app.fitness_store import FoodLog, FoodSaved
from app.models import User
from app.services import amounts, holding, things
from app.thing_store import Tally, Thing
from tests.test_rebirth_memory import DAY, ok, site, switched  # noqa: F401 - fixtures
from tests.test_saved_food_holds import eat, save  # noqa: F401 - fixtures
from tests.test_taken import every, holds, send, take  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

ONE, OTHER = "Zorbium", "Zorbium oxide"
AGAIN = "Nothing was saved. Separate them first, then send this again."


def none(name: str = OTHER) -> list[dict]:
    return holds(None, name=name, source="none")


def both(one, other) -> list[dict]:
    return [*(none(ONE) if one is None else holds(one)), *(none() if other is None else holds(other, name=OTHER))]


def thing(send, name: str) -> Thing:  # noqa: F811
    return next(each for each in every(Thing, send.uid) if each.name == name)


def change(send, name: str, **details) -> dict:  # noqa: F811
    at = thing(send, name)
    return send("edit_entry", kind="thing", entry_id=at.id, revision=at.revision, details=details)


def join(send) -> dict:  # noqa: F811
    return change(send, OTHER, same_as=ONE)


def separate(send) -> None:  # noqa: F811
    ok(change(send, OTHER, same_as=""))


def on(send, model, at: int = 0) -> dict:  # noqa: F811
    """{name: figure} of a row, as every answer says it."""
    with db.new_session() as s:
        return {one["name"]: one["amount"] for one in holding.of(s, s.get(model, every(model, send.uid)[at].id))}


def call(send, function: str, model, kind: str, at: int = 0, **more) -> dict:  # noqa: F811
    row = every(model, send.uid)[at]
    return send(function, kind=kind, entry_id=row.id, revision=row.revision, **more)


def stew(send, held: list[dict], name: str = "Stew") -> None:  # noqa: F811
    ok(send(kind="food", details={"entries": [{"description": name, "kcal": 300, "holds": held}]}))


def put_right(editor: str = "edit_entry", more: str = "") -> str:
    return (f"Nothing was saved. Correct it with {editor} first{more}: send the amount that counts as {ONE}, and {OTHER} with from: none. "
            f"If they are parts of 1 total, send the total as {ONE}.")


def apart(why: str) -> str:
    return f"{OTHER} and {ONE} cannot be joined: {why}."


def test_2_names_on_one_saved_food_are_put_right_by_the_function_that_is_named(send, save, eat):  # noqa: F811
    save(holds=both(4, 9))
    no, food = join(send), every(FoodSaved, send.uid)[0]
    assert (no["message"], no["fix"]) == (apart(f"{food.name} (id {food.id}) holds an amount of both"), put_right("save_food"))
    save(holds=both(13, None))  # 2 parts of 1 total, in 1 call
    ok(join(send))
    assert on(send, FoodSaved) == {ONE: 13}
    eat(food.id, 2)
    assert on(send, FoodLog) == {ONE: 26}
    separate(send)
    assert on(send, FoodSaved) == {ONE: 13, OTHER: None} and on(send, FoodLog) == {ONE: 26, OTHER: None}


def test_a_refused_join_says_how_many_hold_both(send, take):  # noqa: F811
    for name in ("Stew", "Soup", "Rice"):
        stew(send, both(4, 9), name)
    ok(take("Morning pill", 1, holds=both(4, 9)))
    first = every(FoodLog, send.uid)[0].id
    no = join(send)
    assert no["message"] == apart(f"Stew on {DAY.day} Dec (id {first}) and 4 more hold an amount of both")
    assert no["fix"] == put_right(more=", then the others")
    for at in range(3):
        ok(call(send, "edit_entry", FoodLog, "food", at, details={"holds": none()}))
    ok(call(send, "edit_entry", Tally, "taken", details={"holds": none()}))
    pill = thing(send, "Morning pill")
    assert join(send)["message"] == apart(f"Morning pill (id {pill.id}) holds an amount of both")
    ok(change(send, "Morning pill", holds=none()))
    ok(join(send))
    ok(take("Morning pill", 2))
    assert [on(send, Tally, at) for at in (0, 1)] == [{ONE: 4}, {ONE: 8}]


def test_a_figure_stands_before_one_not_known_and_both_are_back_when_separated(send, take):  # noqa: F811
    stew(send, both(None, 9)), stew(send, both(4, None), "Soup"), stew(send, both(None, None), "Rice")
    ok(join(send))
    assert [on(send, FoodLog, at) for at in range(3)] == [{ONE: 9}, {ONE: 4}, {ONE: None}]
    with db.new_session() as s:
        user = s.get(User, send.uid)
        rows = amounts.load(s, user, DAY, DAY, DAY)
        held = amounts.totals(rows, amounts.foods(s, user, DAY, DAY, DAY))[ONE].held
    assert len(rows) == 3 and (held.value, held.without) == (13, 1)
    separate(send)
    assert [on(send, FoodLog, at) for at in range(3)] == [{ONE: None, OTHER: 9}, {ONE: 4, OTHER: None}, {ONE: None, OTHER: None}]


def test_a_correction_after_the_join_leaves_the_name_that_is_not_known(send):  # noqa: F811
    stew(send, both(4, None))
    ok(join(send))
    out = ok(call(send, "edit_entry", FoodLog, "food", details={"holds": holds(5)}))
    assert "Zorbium from 4 mg to 5 mg" in out["summary"] and on(send, FoodLog) == {ONE: 5}
    separate(send)
    assert on(send, FoodLog) == {ONE: 5, OTHER: None}
    ok(join(send))
    ok(call(send, "edit_entry", FoodLog, "food", details={"holds": holds(7, name=OTHER)}))  # by the other name: still 1 figure
    assert on(send, FoodLog) == {ONE: 7}
    separate(send)
    assert on(send, FoodLog) == {OTHER: 7}


def test_an_undo_never_brings_2_figures_back_and_one_not_known_stops_none(send):  # noqa: F811
    stew(send, both(4, 9))
    ok(call(send, "edit_entry", FoodLog, "food", details={"holds": none()}))
    ok(join(send))
    no = call(send, "restore_entry", FoodLog, "food", undo_edit=True)
    assert no["message"] == f"This undo would give Stew both {ONE} and {OTHER}, which are joined now." or \
        no["message"] == f"This undo would give Stew both {OTHER} and {ONE}, which are joined now."
    separate(send)
    ok(call(send, "restore_entry", FoodLog, "food", undo_edit=True))
    assert on(send, FoodLog) == {ONE: 4, OTHER: 9}
    stew(send, both(4, None), "Soup")
    ok(call(send, "edit_entry", FoodLog, "food", 1, details={"holds": holds(6)}))
    ok(call(send, "edit_entry", FoodLog, "food", details={"holds": none()}))
    ok(join(send))
    ok(call(send, "restore_entry", FoodLog, "food", 1, undo_edit=True))
    assert on(send, FoodLog, 1) == {ONE: 4}


def cannot_come_back(no: dict, name: str) -> None:
    assert no["message"] in [f"{name} cannot come back: it holds both {a} and {b}, which are joined now." for a, b in ((ONE, OTHER), (OTHER, ONE))]
    assert no["fix"] == AGAIN


@pytest.mark.parametrize("model, kind, name", [(FoodLog, "food", "Stew"), (Tally, "taken", "Morning pill")])
def test_a_deleted_entry_stops_no_join_and_is_asked_when_it_comes_back(send, take, model, kind, name):  # noqa: F811
    if model is FoodLog:
        stew(send, both(4, 9))
    else:
        ok(take(name, 1, holds=both(4, 9)))
        ok(change(send, name, holds=none()))
    ok(call(send, "delete_entry", model, kind))
    ok(join(send))
    cannot_come_back(call(send, "restore_entry", model, kind), name)
    assert every(model, send.uid)[0].deleted_at is not None
    separate(send)
    ok(call(send, "restore_entry", model, kind))
    assert on(send, model) == {ONE: 4, OTHER: 9}


def test_a_deleted_pill_logged_again_is_asked_the_same(send, take):  # noqa: F811
    ok(take("Morning pill", 1, holds=both(4, 9)))
    ok(call(send, "delete_entry", Tally, "taken"))
    with db.session_scope() as s:
        assert things.delete(s, things.named(s, send.uid, "Morning pill", things.OWN), "web")[1] is None
    ok(join(send))
    cannot_come_back(take("Morning pill", 1), "Morning pill")
    cannot_come_back(send(kind="thing", details={"name": "Morning pill", "follow": True}), "Morning pill")
    separate(send)
    assert ok(take("Morning pill", 2)) and on(send, Tally, 1) == {ONE: 8, OTHER: 18}


@pytest.mark.parametrize("sent, held", [(holds(6), 6), (none(ONE), None), ([{"name": ONE}], None)])
def test_a_deleted_saved_food_saved_again_holds_what_is_sent_alone(send, save, sent, held):  # noqa: F811
    save(holds=both(4, 9))
    with db.session_scope() as s:
        s.get(User, send.uid).delete_in_chat = True
    shown = call(send, "delete_entry", FoodSaved, "saved_food")
    if "confirm" in shown:
        ok(call(send, "delete_entry", FoodSaved, "saved_food", confirm=shown["confirm"]))
    assert every(FoodSaved, send.uid)[0].deleted_at is not None
    ok(join(send))
    save(holds=sent)
    separate(send)
    assert on(send, FoodSaved) == {ONE: held}


def test_a_day_s_average_counts_1_amount_of_an_entry_that_holds_both_names(send, take):  # noqa: F811
    for back in (1, 2, 3):
        ok(take("Morning pill", back, holds=both(10, None) if back == 1 else None, more={"date": (DAY - timedelta(days=back)).isoformat()}))
    ok(join(send))
    with db.new_session() as s:
        user = s.get(User, send.uid)
        got = amounts.by_day(s, user, things.named(s, send.uid, ONE, things.SUBSTANCE), DAY - timedelta(days=3), DAY, food=False)
    assert [total.held.value for total in got.sums.values()] == [30, 20, 10] and got.average() == (20, 0, 3)


def test_a_label_and_a_count_go_by_the_figure_of_a_pill_that_holds_both_names(send, take):  # noqa: F811
    ok(take("Morning pill", 2, holds=both(None, None)))
    ok(join(send))
    ok(change(send, "Morning pill", holds=holds(100)))
    assert on(send, Tally) == {ONE: 200}
    ok(call(send, "edit_entry", Tally, "taken", details={"count": 3}))
    assert on(send, Tally) == {ONE: 300}
    separate(send)
    assert on(send, Tally) == {ONE: 300, OTHER: None}
