"""What a person takes, as the way in will write it (app/services/amounts.py and things.py). Every name and figure is made up."""
from datetime import timedelta

import pytest
from sqlalchemy import event, select

from app import db
from app.fitness_store import Revision
from app.services import amounts, common, entries, things
from app.services.amounts import Told
from app.services.things import SUBSTANCE
from app.thing_store import Amount, Thing, amounts_of
from tests.test_amounts import TODAY, food, held, me, pill, s, taken, wrote  # noqa: F401 - fixtures among them


# ---------------------------------------------------------------- a food's own four numbers

LABEL = ("Energy", "Total Energy", "Calories", "kcal", "Total Calories", "Fat", "Total Fat", "Total fats", "Carbs", "Total Carbs",
         "Total Carbohydrate", "Total carbohydrates", "Protein", "Total Protein")


@pytest.mark.parametrize("holder", [food, pill])
def test_a_food_s_own_numbers_never_become_a_thing(s, me, holder):  # noqa: F811 - fixtures
    row = holder(s, me)
    before = s.scalars(select(Thing.name)).all()
    out = wrote(amounts.first(s, row, [Told(name, "label", 5, "g") for name in LABEL]))
    assert out == ([], [], list(LABEL)) and held(s, row) == {}
    assert s.scalars(select(Thing.name)).all() == before and s.get(type(row), row.id) is row


@pytest.mark.parametrize("name", ["Saturated Fat", "Trans fat", "Total Sugars", "Dietary Fiber", "Energy blend", "Total Omega-3"])
def test_what_only_has_such_a_word_in_its_name_is_a_thing_of_its_own(s, me, name):  # noqa: F811 - fixtures
    row = food(s, me)
    out = wrote(amounts.first(s, row, [Told(name, "label", 5, "g")]))
    assert out.elsewhere == [] and held(s, row) == {name: (5, "label")}


# ---------------------------------------------------------------- what a pill holds goes onto each time it is taken

def log(s, user, count: float = 1, told=(), **more):
    """A thing taken, as the way in writes it: the entry, then its amounts."""
    row = taken(s, user, count, **more)
    wrote(amounts.first(s, row, told, count=count))
    return row


def test_what_a_pill_holds_is_copied_times_the_count(s, me):  # noqa: F811 - fixtures
    wrote(amounts.first(s, pill(s, me), [Told("Zorbium", "label", 200, "mg", 2), Told("Quell", "estimate", 0.1, "mcg", 1),
                                         Told("Plim", "none", unit="IU")]))
    row = log(s, me, 3)
    # 200 mg per 2 is 100 for 1, so 300 for 3. 0.1 for 1 is 0.3 for 3, to the last digit. An estimate stays one.
    assert held(s, row) == {"Zorbium": (300, "label"), "Quell": (0.3, "estimate"), "Plim": (None, "none")}
    first = amounts_of(s, [row])[row.id][0]
    assert (first.said_value, first.said_unit, first.said_per) == (200, "mg", 2)
    assert row.revision == 1 and s.scalars(select(Revision)).all() == []
    assert held(s, pill(s, me))["Zorbium"] == (100, "label")


def test_an_amount_sent_with_the_entry_stands_in_place_of_the_copy_for_that_entry_alone(s, me):  # noqa: F811 - fixtures
    wrote(amounts.first(s, pill(s, me), [Told("Zorbium", "label", 100, "mg", 1), Told("Quell", "label", 5, "mg", 1)]))
    row = log(s, me, 2, [Told("zorbium", "said", 70, "mg", 1), Told("Flarn", "said", 1, "mg", 1), Told("Quell", "said")])
    # An amount with no figure replaces none here either.
    assert held(s, row) == {"Zorbium": (140, "said"), "Quell": (10, "label"), "Flarn": (2, "said")}
    assert held(s, log(s, me, 2)) == {"Zorbium": (200, "label"), "Quell": (10, "label")}
    assert held(s, log(s, me, 2, [Told("Quell", "none")])) == {"Zorbium": (200, "label"), "Quell": (None, "none")}


def test_a_copy_and_an_amount_of_a_joined_name_are_one(s, me):  # noqa: F811 - fixtures
    wrote(amounts.first(s, pill(s, me), [Told("Zorb", "label", 100, "mg", 1)]))
    whole = things.make(s, me.id, "Zorbium", SUBSTANCE, "mg")[0]
    assert things.join(s, things.named(s, me.id, "Zorb", SUBSTANCE), whole, "web")[1] is None
    assert held(s, log(s, me, 1, [Told("Zorbium", "said", 70, "mg", 1)])) == {"Zorbium": (70, "said")}


def test_a_thing_read_as_another_holds_what_that_one_holds(s, me):  # noqa: F811 - fixtures
    wrote(amounts.first(s, pill(s, me), [Told("Zorbium", "label", 100, "mg", 1)]))
    assert things.join(s, pill(s, me, "Red pill"), pill(s, me), "web")[1] is None
    assert held(s, log(s, me, 2, name="Red pill")) == {"Zorbium": (200, "label")}


def test_a_count_too_large_to_keep_is_refused_and_leaves_no_amount(s, me):  # noqa: F811 - fixtures
    wrote(amounts.first(s, pill(s, me), [Told("Quell", "label", 5, "mg", 1), Told("Zorbium", "label", 1e14, "mg", 1)]))
    row = taken(s, me, 1e6)
    assert amounts.first(s, row, [])[1]["error"] == "out_of_range" and held(s, row) == {}


# ---------------------------------------------------------------- a figure that comes later

KNOWN = Told("Zorbium", "label", 100, "mg", 1)


def test_a_figure_that_comes_later_fills_only_what_had_none(s, me):  # noqa: F811 - fixtures
    bare = log(s, me, 3)  # before anybody said what is in it
    wrote(amounts.first(s, pill(s, me), [Told("Zorbium", "none", unit="mg")]))
    empty, own = log(s, me, 2, on=TODAY - timedelta(days=1)), log(s, me, 2, [Told("Zorbium", "said", 5, "mg", 2)])
    gone, other = log(s, me, 2), log(s, me, 2, name="Red pill")
    entries.remove(s, gone, "web")
    at = {row.id: row.revision for row in (bare, empty, own, gone, other)}
    out, filled = wrote(amounts.holds(s, pill(s, me), [KNOWN, Told("Plim", "none", unit="mg")], "web"))
    assert [thing.name for thing in out.written] == ["Zorbium", "Plim"] and filled == 2
    assert held(s, bare) == {"Zorbium": (300, "label")} and held(s, empty) == {"Zorbium": (200, "label")}
    assert held(s, own) == {"Zorbium": (5, "said")} and held(s, gone) == {"Zorbium": (None, "none")} and held(s, other) == {}
    assert {row.id: row.revision - at[row.id] for row in (bare, empty, own, gone, other)} == {
        bare.id: 1, empty.id: 1, own.id: 0, gone.id: 0, other.id: 0}
    assert held(s, log(s, me, 4)) == {"Zorbium": (400, "label"), "Plim": (None, "none")}


@pytest.mark.parametrize("over", [False, True])
def test_a_new_figure_in_place_of_a_known_one_counts_from_then_on(s, me, over):  # noqa: F811 - fixtures
    wrote(amounts.first(s, pill(s, me), [KNOWN]))
    before, unsaid = log(s, me, 2), log(s, me, 2, [Told("Zorbium", "none")])
    out, filled = wrote(amounts.holds(s, pill(s, me), [KNOWN._replace(value=250)], "web", over=over))
    assert filled == 0 and bool(out.kept) != over
    assert held(s, before) == {"Zorbium": (200, "label")} and held(s, unsaid) == {"Zorbium": (None, "none")}
    assert held(s, log(s, me)) == {"Zorbium": (250 if over else 100, "label")}


def test_a_change_that_brings_the_first_figure_fills_as_an_addition_does(s, me):  # noqa: F811 - fixtures
    row = log(s, me, 2)
    assert wrote(amounts.holds(s, pill(s, me), [KNOWN], "web", over=True))[1] == 1 and held(s, row) == {"Zorbium": (200, "label")}


def test_what_was_filled_is_undone_entry_by_entry(s, me):  # noqa: F811 - fixtures
    row = log(s, me, 2)
    wrote(amounts.holds(s, pill(s, me), [KNOWN], "web"))
    values = common.read_version(type(row), common.newest_version(s, row))
    common.put_back(s, row, values)
    assert held(s, row) == {} and held(s, pill(s, me)) == {"Zorbium": (100, "label")}


def test_an_error_fills_nothing_and_writes_nothing(s, me):  # noqa: F811 - fixtures
    log(s, me, 2), log(s, me, 1e6)
    for told in ([KNOWN, KNOWN], [KNOWN._replace(value=1e14)]):
        assert amounts.holds(s, pill(s, me), told, "web")[1]["error"] in ("sent_twice", "out_of_range")
    assert s.scalars(select(Amount)).all() == [] == s.scalars(select(Revision)).all()


def test_many_entries_are_filled_in_as_many_statements_as_two(s, me):  # noqa: F811 - fixtures
    def asked(name: str, entries_: int) -> int:
        for _ in range(entries_):
            log(s, me, 2, name=name)
        seen = []
        event.listen(db.get_engine(), "before_cursor_execute", listener := lambda *a: seen.append(a[2]))
        try:
            assert wrote(amounts.holds(s, pill(s, me, name), [KNOWN], "web"))[1] == entries_
        finally:
            event.remove(db.get_engine(), "before_cursor_execute", listener)
        return len(seen)
    asked("Green pill", 1)  # the thing it holds is made here
    assert asked("Red pill", 2) == asked("Blue pill", 40)
