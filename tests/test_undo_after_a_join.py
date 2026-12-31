"""An undo never leaves what the writer and a join refuse: one entry, food or thing with two amounts of what is read as one thing, or
two things that point at each other. Every name and figure is made up."""
from types import SimpleNamespace

import pytest

from app import db, thing_store
from app.fitness_store import FoodLog, Revision
from app.models import User
from app.services import amounts, common, entries, import_undo, things
from app.services.amounts import Told
from app.services.things import SUBSTANCE
from app.thing_store import Thing, amounts_of
from tests.test_amounts import TODAY, food, held, me, pill, s, saved, taken, wrote  # noqa: F401 - fixtures among them

A, B = Told("Zorbium", "label", 10, "mg"), Told("Zorb", "label", 5, "mg")


def says(user_id: int) -> dict:
    """{thing: the day's sum}, as the reader gives it to a new answer."""
    with db.session_scope() as s:
        user = s.get(User, user_id)
        return {name: total.held.value for name, total in amounts.totals(
            amounts.load(s, user, TODAY, TODAY, TODAY), amounts.foods(s, user, TODAY, TODAY, TODAY)).items()}


def take_off(s, row, told: Told = B) -> None:
    """What an edit that takes an amount off does. No call does it yet, so it is done here by hand."""
    [gone] = [one for one in amounts_of(s, [row])[row.id] if one.value == told.value]
    common.keep_version(s, row, "claude", of_amounts=True)
    thing_store.replace(s, row, [gone], [])


def logged(user_id: int) -> int:
    with db.session_scope() as s:
        row = food(s, s.get(User, user_id))
        wrote(amounts.first(s, row, [A, B]))
        return row.id


def join(s, user_id: int) -> dict | None:
    return things.join(s, *(things.named(s, user_id, told.name, SUBSTANCE) for told in (B, A)), "claude")[1]


def undo(user_id: int, at: int) -> dict:
    return entries.restore_entry(user_id, "food_entry", at, "claude", undo_edit=True)


def test_an_undo_never_gives_an_entry_1_thing_twice(make_user):
    mine = make_user().id
    at = logged(mine)
    assert says(mine) == {"Zorbium": 10, "Zorb": 5}
    with db.session_scope() as s:
        assert join(s, mine)["error"] == "cannot_join"  # while one entry holds both
        take_off(s, s.get(FoodLog, at))
    with db.session_scope() as s:
        assert join(s, mine) is None
        stood = s.get(FoodLog, at).revision, s.query(Revision).count()
    assert says(mine) == {"Zorbium": 10}
    answer = undo(mine, at)
    assert says(mine) == {"Zorbium": 10}
    assert (answer["error"], answer["message"], answer["fix"]) == (
        "held_twice", "This undo would give Stew both Zorbium and Zorb, which are joined now.",
        "Nothing was saved. Separate them first, or correct the amount with edit_entry.")
    with db.session_scope() as s:
        assert (s.get(FoodLog, at).revision, s.query(Revision).count()) == stood
        things.separate(s, things.named(s, mine, B.name, SUBSTANCE), "claude")
    assert undo(mine, at)["undone"] and says(mine) == {"Zorbium": 10, "Zorb": 5}  # as the fix says


def test_the_same_undo_with_no_join_puts_it_back(make_user):
    mine = make_user().id
    at = logged(mine)
    with db.session_scope() as s:
        take_off(s, s.get(FoodLog, at))
    assert undo(mine, at)["undone"]
    assert says(mine) == {"Zorbium": 10, "Zorb": 5}


@pytest.mark.parametrize("holder, name", [(food, "Stew"), (taken, "Morning pill"), (saved, "Oats"), (pill, "Morning pill")])
def test_it_is_asked_of_each_thing_that_holds_amounts(s, me, holder, name):  # noqa: F811 - fixtures
    row = holder(s, me)
    wrote(amounts.first(s, row, [A, B]))
    take_off(s, row)
    before = common.read_version(type(row), common.newest_version(s, row))
    assert things.no_way_back(s, row, before) is None
    assert join(s, me.id) is None
    refused = things.no_way_back(s, row, before)
    assert refused["error"] == "held_twice" and f"would give {name} both" in refused["message"]


def test_the_undo_of_what_a_pill_holds_asks_it(s, me):  # noqa: F811 - fixtures
    row = pill(s, me)
    wrote(amounts.first(s, row, [A, B]))
    take_off(s, row)
    assert join(s, me.id) is None
    assert things.undo(s, row, "claude")[1]["error"] == "held_twice" and held(s, row) == {"Zorbium": (10, "label")}


def test_an_import_s_undo_leaves_such_an_entry_as_it_is_and_says_so(s, me):  # noqa: F811 - fixtures
    row = food(s, me)
    wrote(amounts.first(s, row, [A, B]))
    take_off(s, row)
    assert join(s, me.id) is None
    item = SimpleNamespace(id=1, outcome="updated", content="")
    assert import_undo._revert(s, me, [(item, row, None)], "web") == ([], [(item, row, "refused")])
    assert held(s, row) == {"Zorbium": (10, "label")}


# ---------------------------------------------------------------- a change of a thing undone

@pytest.fixture
def two(s, me) -> tuple[Thing, Thing]:  # noqa: F811 - fixtures
    return tuple(things.make(s, me.id, told.name, SUBSTANCE, "mg")[0] for told in (A, B))


def test_undoing_a_change_of_a_thing_asks_what_the_change_asked(s, two):  # noqa: F811 - a fixture
    a, b = two
    assert things.join(s, b, a, "claude")[1] is None
    things.separate(s, b, "claude")
    assert things.join(s, a, b, "claude")[1] is None  # the other way round: right, since b is read as itself
    revision = b.revision
    assert things.undo(s, b, "claude")[1]["error"] == "cannot_join"  # the separation undone
    assert (a.same_as, b.same_as, b.revision) == (b.id, None, revision)


def test_a_join_and_a_separation_are_each_undone_once(s, two):  # noqa: F811 - a fixture
    a, b = two
    assert things.undo(s, b, "web")[1]["error"] == "nothing_to_undo"
    things.join(s, b, a, "web")
    assert things.undo(s, b, "web") == (b, None) and b.same_as is None and b.revision == 3
    assert things.undo(s, b, "web") == (b, None) and b.same_as is None and b.revision == 3  # one step, once
    things.join(s, b, a, "web")
    things.separate(s, b, "web")
    assert things.undo(s, b, "web") == (b, None) and b.same_as == a.id


def test_an_undo_never_joins_a_thing_to_one_that_was_deleted(s, two):  # noqa: F811 - a fixture
    a, b = two
    things.join(s, b, a, "web")
    things.separate(s, b, "web")
    things.delete(s, a, "web")
    assert things.undo(s, b, "web")[1]["error"] == "cannot_join" and b.same_as is None
