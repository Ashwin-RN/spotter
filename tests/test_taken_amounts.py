"""What a person takes, as the way in will write it (app/services/amounts.py and things.py). Every name and figure is made up."""
from datetime import timedelta

import pytest
from sqlalchemy import event, select

from app import db
from app.fitness_store import Revision
from app.services import amounts, common, entries, things
from app.services.amounts import Told
from app.services.things import OWN, SUBSTANCE
from app.thing_store import Amount, Tally, Thing, ThingName, amounts_of
from tests.test_amounts import TODAY, food, held, me, pill, s, saved, taken, wrote  # noqa: F401 - fixtures among them


# ---------------------------------------------------------------- a figure is for 1, unless it says otherwise

def test_2_of_100_mg_are_200_mg_with_no_per_sent(s, me):  # noqa: F811 - fixtures
    row = taken(s, me, 2)
    wrote(amounts.first(s, row, [Told("Zorbium", "label", 100, "mg"), Told("Quell", "label", 100, "mg", 4)]))
    assert held(s, row) == {"Zorbium": (200, "label"), "Quell": (50, "label")}
    wrote(amounts.change(s, row, [Told("Zorbium", "label", 30, "mg")], "web"))
    assert held(s, row)["Zorbium"] == (60, "label")


@pytest.mark.parametrize("holder", [food, saved, pill])
def test_a_figure_of_a_food_is_of_the_whole_portion_and_of_a_thing_of_1(s, me, holder):  # noqa: F811 - fixtures
    row = holder(s, me)
    wrote(amounts.first(s, row, [Told("Zorbium", "label", 100, "mg")], count=2))
    assert held(s, row) == {"Zorbium": (100, "label")}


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


# ---------------------------------------------------------------- a new name, what is followed, and the word for one

def entries_of(s) -> list[tuple]:
    return [(row.revision, row.name, row.thing_id, row.value, row.word) for row in s.scalars(select(Tally).order_by(Tally.id))]


def test_a_rename_keeps_the_old_name_and_touches_no_entry(s, me):  # noqa: F811 - fixtures
    thing = pill(s, me)
    wrote(amounts.first(s, thing, [KNOWN]))
    log(s, me, 2)
    stood = entries_of(s), s.scalars(select(Amount.id)).all()
    assert things.rename(s, thing, "  Evening   pill ", "web") == (thing, None) and (thing.name, thing.revision) == ("Evening pill", 2)
    assert things.find(s, me.id, "morning pill", OWN) is things.find(s, me.id, "Evening pill", OWN) is thing
    assert (entries_of(s), s.scalars(select(Amount.id)).all()) == stood
    assert [row["name"] for row in amounts.load(s, me, TODAY, TODAY, TODAY)] == ["Evening pill"]
    assert things.rename(s, thing, "Evening pill", "web") == (thing, None) and thing.revision == 2  # it has that name
    assert things.undo(s, thing, "web") == (thing, None) and thing.name == "Morning pill"
    assert things.rename(s, thing, "MORNING PILL", "web") == (thing, None) and thing.name == "MORNING PILL"  # one name, written anew
    assert things.rename(s, thing, "Evening pill", "web") == (thing, None) and len(s.scalars(select(ThingName)).all()) == 3


@pytest.mark.parametrize("deleted", [False, True])
def test_a_name_that_is_another_thing_s_is_refused(s, me, deleted):  # noqa: F811 - fixtures
    thing, other = pill(s, me), pill(s, me, "Red pill")
    if deleted:
        things.delete(s, other, "web")
    for name, code in (("red pill", "name_taken"), ("", "missing_field")):
        assert things.rename(s, thing, name, "web")[1]["error"] == code
    assert (thing.name, thing.revision) == ("Morning pill", 1)


@pytest.mark.parametrize("sort", [OWN, SUBSTANCE])
def test_a_thing_is_followed_from_what_is_taken_or_from_food_too_or_not(s, me, sort):  # noqa: F811 - fixtures
    thing = things.make(s, me.id, "Zorbium", sort, "mg")[0]
    for followed in ("all", "taken", "no"):
        assert things.follow(s, thing, followed, "web") == (thing, None) and thing.followed == followed
    assert things.follow(s, thing, "no", "web") == (thing, None) and thing.revision == 4  # no change is no version
    assert things.follow(s, thing, "food", "web")[1]["error"] == "invalid_field" and thing.revision == 4
    assert things.undo(s, thing, "web") == (thing, None) and thing.followed == "taken"


def test_another_word_is_the_thing_s_from_then_on(s, me):  # noqa: F811 - fixtures
    thing = pill(s, me)
    wrote(amounts.first(s, thing, [KNOWN]))
    log(s, me, 2).word = "pill"
    s.flush()
    stood = entries_of(s)
    assert things.word_for_one(s, thing, " heaped  scoop ", "web") == (thing, None) and thing.unit == "heaped scoop"
    assert entries_of(s) == stood and held(s, thing) == {"Zorbium": (100, "label")}
    assert things.word_for_one(s, thing, "heaped scoop", "web") == (thing, None) and thing.revision == 2
    assert things.word_for_one(s, thing, "", "web")[1]["error"] == "missing_field"
    assert things.undo(s, thing, "web") == (thing, None) and thing.unit == "pill"


def test_the_unit_amounts_are_kept_in_does_not_change(s, me):  # noqa: F811 - fixtures
    thing = things.make(s, me.id, "Zorbium", SUBSTANCE, "mg")[0]
    refused = things.word_for_one(s, thing, "g", "web")[1]
    assert (refused["error"], refused["message"]) == ("unit_kept", "The amounts of Zorbium are kept in mg.")
    drops = things.make(s, me.id, "Quell", SUBSTANCE, "IU")[0]
    for kept, said in ((thing, "mgs"), (drops, "iu")):  # one unit, however it is written
        assert things.word_for_one(s, kept, said, "web") == (kept, None) and kept.revision == 1
