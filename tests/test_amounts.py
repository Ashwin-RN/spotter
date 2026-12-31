"""How much of a thing a food or a thing that is taken holds (app/services/amounts.py): the one writer, and the one reader that adds
it up. Every person, thing and figure is made up, and every sum is worked out by hand beside it."""
import csv
import io
import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app import db, thing_store
from app.fitness_store import FoodLog, FoodSaved, PlanGoal, Revision
from app.models import Exercise, User
from app.services import account, amounts, common, entries, export, things
from app.services.amounts import Told
from app.services.things import OWN, SUBSTANCE
from app.thing_store import NAME, Amount, Tally, Thing, ThingName, amounts_of
from app.whole import Sum
from tests.test_end_review_import import needs_node, page, person, seam, site, switched, web_client, zipped  # noqa: F401 - fixtures among them

TODAY = date(2026, 12, 20)


@pytest.fixture
def s():
    with db.session_scope() as session:
        yield session


@pytest.fixture
def me(s, make_user) -> User:
    return s.get(User, make_user().id)


def _entry(s, model, user: User, on: date, **more):
    now = db.utcnow()
    row = model(user_id=user.id, date=on, dedupe_key="x", notes="", logged_by="web", revision=1, zone="UTC", created_at=now,
                updated_at=now, **more)
    s.add(row)
    s.flush()
    return row


def food(s, user: User, words: str = "Stew", on: date = TODAY) -> FoodLog:
    return _entry(s, FoodLog, user, on, id=1 + len(s.scalars(select(FoodLog)).all()), meal="lunch", description=words, kcal=300,
                  source="stated", estimated=False)


def pill(s, user: User, name: str = "Morning pill") -> Thing:
    return things.named(s, user.id, name, OWN) or things.make(s, user.id, name, OWN, "pill")[0]


def taken(s, user: User, count: float = 1, on: date = TODAY, name: str = "Morning pill") -> Tally:
    return _entry(s, Tally, user, on, name=NAME, value=count, thing_id=pill(s, user, name).id)


def saved(s, user: User) -> FoodSaved:
    now = db.utcnow()
    row = FoodSaved(id=1, user_id=user.id, name="Oats", name_key="oat", serving_label="1 bowl", kcal_per_serving=300, revision=1,
                    created_at=now, updated_at=now)
    s.add(row)
    s.flush()
    return row


def wrote(answer: tuple) -> amounts.Wrote:
    assert answer[1] is None, answer[1]
    return answer[0]


def held(s, row) -> dict[str, tuple]:
    """{thing: (value, source)} of what a row holds."""
    names = dict(s.execute(select(Thing.id, Thing.name)).all())
    return {names[a.thing_id]: (a.value, a.source) for a in amounts_of(s, [row])[row.id]}


def read(s, user: User, first: date | None = TODAY, last: date | None = TODAY) -> tuple:
    s.info.pop("data_reads", None)  # each answer opens a session of its own
    return amounts.load(s, user, first, last, TODAY)


def come_to(s, user: User) -> dict:
    return amounts.totals(read(s, user), amounts.foods(s, user, TODAY, TODAY, TODAY))


ZORB = Told("Zorbium", "label", 10, "mg")


# ---------------------------------------------------------------- writing

def test_a_label_is_worked_out_for_what_was_taken_and_kept_as_it_was_said(s, me):
    row = taken(s, me, 3)
    out = wrote(amounts.first(s, row, [Told("Zorbium", "label", 200, "mg", 2), Told("Quell", "label", 0.1, "g", 3),
                                       Told("Flarn", "web", 5, "IU"), Told("Plim", "none", unit="mg")], count=3))
    assert [t.name for t in out.written] == ["Zorbium", "Quell", "Flarn", "Plim"] and out.kept == out.elsewhere == []
    # 200 per 2, taken 3: 300. 0.1 g per 3, taken 3: 0.1. 5 with no per is for 1: 15.
    assert held(s, row) == {"Zorbium": (300, "label"), "Quell": (0.1, "label"), "Flarn": (15, "web"), "Plim": (None, "none")}
    first = amounts_of(s, [row])[row.id][0]
    assert (first.said_value, first.said_unit, first.said_per) == (200, "mg", 2)
    assert row.revision == 1 and s.scalars(select(Revision)).all() == []  # a new entry has nothing before it


def test_a_figure_goes_into_the_unit_the_thing_is_kept_in(s, me):
    things.make(s, me.id, "Zorbium", SUBSTANCE, "mg")
    row = food(s, me)
    wrote(amounts.first(s, row, [Told("zorbium", "web", 250, "mcg", 100)], count=300))
    assert held(s, row) == {"Zorbium": (0.75, "web")}


def test_a_label_in_another_spelling_adds_to_the_same_thing_and_is_kept_as_it_was_said(s, me):
    rows = [food(s, me), food(s, me)]
    wrote(amounts.first(s, rows[0], [Told("Zorbium", "label", 50, "\u00b5g")]))
    wrote(amounts.first(s, rows[1], [Told("Zorbium", "label", 0.05, "milligrams")]))
    assert [(r["value"], r["unit"], r["said_value"], r["said_unit"]) for r in read(s, me)] == [
        (50, "mcg", 50, "\u00b5g"), (50, "mcg", 0.05, "milligrams")]
    assert come_to(s, me)["Zorbium"].held.value == 100


@pytest.mark.parametrize("word, unit", [("mgs", "mg"), ("mcgs", "mcg"), ("gm", "g"), ("gms", "g"), ("mg.", "mg")])
def test_the_unit_after_a_short_form_is_taken_and_the_short_form_is_kept_as_it_was_said(s, me, word, unit):
    for said in (word, unit):
        wrote(amounts.first(s, food(s, me), [Told("Zorbium", "label", 5, said)]))
    assert [(r["value"], r["unit"], r["said_unit"]) for r in read(s, me)] == [(5, unit, word), (5, unit, unit)]


@pytest.mark.parametrize("holder", [food, taken, saved, pill])
def test_each_thing_that_can_hold_an_amount_holds_it(s, me, holder):
    row = holder(s, me)
    wrote(amounts.first(s, row, [ZORB]))
    assert held(s, row) == {"Zorbium": (10, "label")}
    assert len(read(s, me)) == (holder in (food, taken))  # what later entries are copied from is in no sum


def test_a_thing_that_others_hold_holds_nothing(s, me):
    zorb = things.make(s, me.id, "Zorbium", SUBSTANCE, "mg")[0]
    assert amounts.first(s, zorb, [Told("Quell", "label", 1, "mg")])[1]["error"] == "cannot_hold"


def test_what_a_food_keeps_in_columns_of_its_own_is_left_out_and_named(s, me):
    row = food(s, me)
    names = ["kcal", "Calories", "Protein", "carbs", "Carbohydrate", "FAT", "protein_g"]
    out = wrote(amounts.first(s, row, [ZORB, *(Told(name, "label", 5, "g") for name in names)]))
    assert out.elsewhere == names and held(s, row) == {"Zorbium": (10, "label")}
    assert s.scalars(select(Thing.name)).all() == ["Zorbium"]


@pytest.mark.parametrize("told, code", [
    (Told("Quell", "guess", 1, "mg"), "invalid_field"), (Told("Quell", "none", 1, "mg"), "invalid_field"),
    (Told("Quell", "label", -1, "mg"), "out_of_range"),
    (Told("Quell", "label", "lots", "mg"), "out_of_range"), (Told("Quell", "label", float("nan"), "mg"), "out_of_range"),
    (Told("Quell", "label", 1_000_000_000_000_001, "mg"), "out_of_range"), (Told("Quell", "label", 1, "mg", 0), "out_of_range"),
    (Told("Quell", "label", 900_000_000_000_000, "mg", 1), "out_of_range"),  # 2 of it is more than is kept
    (Told("Quell", "label", 1, "mg", 5e-324), "out_of_range"), (Told("Quell", "label", 1), "missing_field"),
    (Told("Quell", "none"), "missing_field"), (Told("", "label", 1, "mg"), "missing_field"),
    (Told("Zorbium", "label", 1, "IU"), "wrong_unit"), (Told("zorbiums", "label", 1, "mg"), "sent_twice")])
def test_one_amount_that_is_refused_refuses_the_whole_write(s, me, told, code):
    row = food(s, me)
    out, err = amounts.add(s, row, [ZORB, told], "web", count=2)
    assert out is None and err["error"] == code and err["message"] and err["fix"]
    assert s.scalars(select(Thing)).all() == s.scalars(select(Amount)).all() == s.scalars(select(Revision)).all() == []
    assert row.revision == 1


@pytest.mark.parametrize("mark", ["said", "label", "web", "estimate", "none", "guess", None])
@pytest.mark.parametrize("holder", [food, taken, saved, pill])
def test_an_amount_with_no_figure_is_not_known_whatever_mark_it_has(s, me, holder, mark):
    row = holder(s, me)
    wrote(amounts.first(s, row, [Told("Quell", mark, unit="mg"), ZORB]))
    assert held(s, row) == {"Quell": (None, "none"), "Zorbium": (10, "label")}
    assert wrote(amounts.add(s, row, [Told("Zorbium", mark)], "web")).written == []  # it writes over no figure
    assert held(s, row)["Zorbium"] == (10, "label")


def test_there_is_a_most_of_amounts_on_one_entry(s, me):
    row = food(s, me)
    many = [Told(f"Made up {n}x", "label", n, "mg") for n in range(amounts.AMOUNTS_MOST)]
    wrote(amounts.first(s, row, many))
    assert amounts.add(s, row, [ZORB], "web")[1]["error"] == "too_many_amounts"
    assert row.revision == 1 and len(wrote(amounts.change(s, row, many[:1] + [many[1]._replace(value=7)], "web")).written) == 1


def test_adding_never_writes_over_a_figure(s, me):
    row = food(s, me)
    wrote(amounts.first(s, row, [Told("Zorbium", "estimate", 10, "mg"), Told("Quell", "none", unit="mg")]))
    out = wrote(amounts.add(s, row, [ZORB._replace(value=99), Told("Quell", "web", 3, "mg"), Told("Flarn", "said", 1, "mg")], "web"))
    # The estimate stands and comes back with its entry, and what was not known is known now.
    assert [(a.value, a.source, a.food_log_id) for a in out.kept] == [(10, "estimate", row.id)] and row.revision == 2
    assert [t.name for t in out.written] == ["Quell", "Flarn"]
    assert held(s, row) == {"Zorbium": (10, "estimate"), "Quell": (3, "web"), "Flarn": (1, "said")}
    out = wrote(amounts.add(s, row, [ZORB._replace(value=99)], "web"))
    assert out.written == [] and len(out.kept) == 1 and row.revision == 2 and len(s.scalars(select(Revision)).all()) == 1


def test_changing_writes_over_and_moves_the_entry_on_once(s, me):
    row = food(s, me)
    wrote(amounts.first(s, row, [ZORB, Told("Quell", "web", 3, "mg")]))
    out = wrote(amounts.change(s, row, [ZORB._replace(value=12), Told("Quell", "web", 3, "mg"), Told("Flarn", "said", 1, "mg")], "web"))
    assert [t.name for t in out.written] == ["Zorbium", "Flarn"] and out.kept == []  # one that says the same is no change
    assert held(s, row) == {"Quell": (3, "web"), "Zorbium": (12, "label"), "Flarn": (1, "said")} and row.revision == 2
    wrote(amounts.change(s, row, [Told("Zorbium", "none")], "web"))
    assert held(s, row)["Zorbium"] == (None, "none") and row.revision == 3


@pytest.mark.parametrize("mark", ["said", "label", "web", "estimate", None])
@pytest.mark.parametrize("holder", [food, taken, saved, pill])
def test_no_figure_never_writes_over_a_figure(s, me, holder, mark):
    row = holder(s, me)
    wrote(amounts.first(s, row, [ZORB, Told("Quell", "label", 5, "mg")]))
    at = row.revision
    out = wrote(amounts.change(s, row, [Told("Zorbium", mark, unit="mg")], "web"))
    assert held(s, row)["Zorbium"] == (10, "label") and row.revision == at
    assert [a.value for a in out.kept] == [10] and out.written == []  # handed back, for the answer to say so
    told = [Told("Zorbium", mark), Told("Quell", "said", 7, "mg"), Told("Flarn", mark, unit="mg")]
    out = wrote(amounts.change(s, row, told, "web"))  # the rest is written, an empty place filled, all in one revision
    assert held(s, row) == {"Zorbium": (10, "label"), "Quell": (7, "said"), "Flarn": (None, "none")} and row.revision == at + 1
    assert wrote(amounts.change(s, row, [Told("Flarn", mark)], "web")) == ([], [], []) and row.revision == at + 1


@pytest.mark.parametrize("holder", [food, taken, saved, pill])
def test_a_figure_said_to_be_not_known_goes_in_a_change_and_stays_in_an_addition(s, me, holder):
    row = holder(s, me)
    wrote(amounts.first(s, row, [ZORB]))
    assert [a.value for a in wrote(amounts.add(s, row, [Told("Zorbium", "none")], "web")).kept] == [10]
    assert [t.name for t in wrote(amounts.change(s, row, [Told("Zorbium", "none")], "web")).written] == ["Zorbium"]
    assert held(s, row) == {"Zorbium": (None, "none")}


def test_a_joined_thing_is_one_with_the_other_when_it_is_written(s, me):
    row = food(s, me)
    wrote(amounts.first(s, row, [ZORB]))
    zorb, citrate = things.find(s, me.id, "Zorbium", SUBSTANCE), things.make(s, me.id, "Zorbium citrate", SUBSTANCE, "mg")[0]
    things.join(s, citrate, zorb, "web")
    assert len(wrote(amounts.add(s, row, [Told("Zorbium citrate", "web", 4, "mg")], "web")).kept) == 1
    wrote(amounts.change(s, row, [Told("Zorbium citrate", "web", 4, "mg")], "web"))
    assert held(s, row) == {"Zorbium citrate": (4, "web")}  # one amount, under the name it was given
    assert come_to(s, me)["Zorbium"].held == Sum(4, 4, 0, 1)


# ---------------------------------------------------------------- reading

def test_a_row_says_what_an_amount_is_of_and_where_it_is_from(s, me):
    row = taken(s, me, 2)
    wrote(amounts.first(s, row, [Told("Zorbium", "label", 200, "mg", 4)], count=2))
    [one] = read(s, me)
    assert dict(one) == {"date": TODAY, "id": row.id, "kind": "tally", "name": "Morning pill", "thing": "Zorbium", "value": 100,
                         "unit": "mg", "source": "label", "said_value": 200, "said_unit": "mg", "said_per": 4, "at": one["at"]}


def test_a_day_of_each_sort_of_amount_against_sums_by_hand(s, me):
    wrote(amounts.first(s, food(s, me, "Porridge"), [Told("Zorbium", "label", 0.1, "mg"), Told("Quell", "none", unit="mg")]))
    wrote(amounts.first(s, food(s, me, "Soup"), [Told("Zorbium", "estimate", 0.2, "mg")]))
    wrote(amounts.first(s, food(s, me, "Bread"), [Told("Zorbium", "none", unit="mg")]))
    gone = food(s, me, "Cake")
    wrote(amounts.first(s, gone, [Told("Zorbium", "label", 50, "mg")]))
    gone.deleted_at = db.utcnow()
    wrote(amounts.first(s, taken(s, me, 2), [Told("Zorbium citrate", "web", 2, "mg", 1)], count=2))
    food(s, me, "Water")  # it says nothing of either
    wrote(amounts.first(s, food(s, me, "Eggs", TODAY - timedelta(days=1)), [Told("Zorbium", "label", 7, "mg")]))
    s.flush()
    things.join(s, things.find(s, me.id, "Zorbium citrate", SUBSTANCE), things.find(s, me.id, "Zorbium", SUBSTANCE), "web")
    # 0.1 of a label, 0.2 estimated, 4 of the web, 1 with no figure of 4. Porridge, soup and bread of the 4 foods say something.
    # Quell: 1 entry that says it is not known, and 3 foods that do not say.
    assert come_to(s, me) == {"Zorbium": (Sum(4.3, 4.2, 1, 4), 1), "Quell": (Sum(None, 0, 1, 1), 3)}
    gone.deleted_at = None
    s.flush()
    assert come_to(s, me)["Zorbium"] == (Sum(54.3, 4.2, 1, 5), 1)


def test_days_nothing_was_said_of_come_to_nothing_and_never_to_0(s, me):
    assert read(s, me) == () and amounts.totals((), 0) == {}
    wrote(amounts.first(s, food(s, me), [ZORB._replace(value=0)]))
    assert come_to(s, me)["Zorbium"].held == Sum(0, 0, 0, 1)  # none of it is a figure


def test_the_days_read_are_those_asked_for_and_one_to_come_is_today_s(s, me):
    for days in (-2, -1, 0, 1):
        wrote(amounts.first(s, food(s, me, on=TODAY + timedelta(days=days)), [ZORB._replace(value=10 + days)]))
    yesterday = TODAY - timedelta(days=1)
    assert [r["value"] for r in read(s, me, yesterday, yesterday)] == [9]
    assert [r["value"] for r in read(s, me)] == [10, 11] and [r["value"] for r in read(s, me, None, None)] == [8, 9, 10, 11]
    assert amounts.foods(s, me, yesterday, yesterday, TODAY) == 1 and amounts.foods(s, me, TODAY, TODAY, TODAY) == 2


def test_a_deleted_thing_is_in_no_sum_until_it_comes_back(s, me):
    wrote(amounts.first(s, food(s, me), [ZORB]))
    zorb = things.find(s, me.id, "Zorbium", SUBSTANCE)
    things.delete(s, zorb, "web")
    assert read(s, me) == ()
    things.make(s, me.id, "Zorbium", SUBSTANCE, "mg")
    assert [r["value"] for r in read(s, me)] == [10]


def test_one_person_s_amounts_are_never_read_or_written_for_another(s, me, make_user):
    other = s.get(User, make_user().id)
    row, his = food(s, me), food(s, other)
    wrote(amounts.first(s, row, [ZORB])), wrote(amounts.first(s, his, [ZORB._replace(value=3, unit="g")]))
    assert [(r["value"], r["unit"]) for r in read(s, me)] == [(10, "mg")]
    assert [(r["value"], r["unit"]) for r in read(s, other)] == [(3, "g")]
    wrote(amounts.change(s, his, [ZORB._replace(value=4, unit="g")], "web"))
    assert held(s, row) == {"Zorbium": (10, "label")} and amounts.foods(s, other, TODAY, TODAY, TODAY) == 1


def test_a_nutrient_nobody_listed_goes_from_a_write_to_the_sum(s, me):
    name = "Vexaplimide"
    wrote(amounts.first(s, food(s, me), [Told(name, "label", 1.5, "drops")]))
    wrote(amounts.first(s, taken(s, me, 2), [Told(name.lower(), "estimate", 3, "drops", 4)], count=2))
    assert come_to(s, me) == {name: (Sum(3, 1.5, 0, 2), 0)}
    app = Path(amounts.__file__).parents[1]
    assert not [path for path in app.rglob("*") if path.suffix in (".py", ".js", ".html", ".md", ".json")
                and name.lower() in path.read_text(encoding="utf-8").lower()]


# ---------------------------------------------------------------- undo, delete, bring back, erase

TWENTY = [Told(f"Made up {n}x", "label", n, "mg") for n in range(1, 21)]
AS_LOGGED = {f"Made up {n}x": (n, "label") for n in range(1, 21)}


def undo(s, row) -> None:
    """What restore_entry with undo_edit does, for a kind no call reads yet."""
    version = common.newest_version(s, row)
    common.keep_version(s, row, "web", "undo")
    common.put_back(s, row, common.read_version(type(row), version))


def test_twenty_amounts_are_one_entry_one_revision_and_one_undo(s, me):
    row = taken(s, me)
    wrote(amounts.first(s, row, TWENTY))
    assert row.revision == 1 and held(s, row) == AS_LOGGED and len(s.scalars(select(Tally)).all()) == 1
    wrote(amounts.change(s, row, [told._replace(value=99) for told in TWENTY], "web"))
    assert row.revision == 2 and len(s.scalars(select(Revision)).all()) == 1 and set(held(s, row).values()) == {(99, "label")}
    undo(s, row)
    assert row.revision == 3 and held(s, row) == AS_LOGGED
    wrote(amounts.change(s, row, [TWENTY[4]._replace(value=7)], "web"))
    assert held(s, row) == {**AS_LOGGED, "Made up 5x": (7, "label")}
    assert (row.value, row.thing_id) == (1, pill(s, me).id)


@pytest.mark.parametrize("holder", [food, taken, saved, pill])
def test_an_undo_takes_off_what_was_added_and_keeps_the_figure_as_it_was_said(s, me, holder):
    row = holder(s, me)
    wrote(amounts.first(s, row, [Told("Zorbium", "label", 200, "mcg", 2)]))
    was = [thing_store.said(one) for one in amounts_of(s, [row])[row.id]]
    wrote(amounts.add(s, row, [Told("Quell", "web", 3, "mg")], "web"))
    undo(s, row)
    assert [thing_store.said(one) for one in amounts_of(s, [row])[row.id]] == was
    undo(s, row)  # what the undo took off is kept too
    assert set(held(s, row)) == {"Zorbium", "Quell"}


def test_a_version_says_nothing_of_amounts_there_never_were_and_leaves_them_as_they_are(s, me):
    row = food(s, me)
    common.keep_version(s, row, "web")
    version = s.scalars(select(Revision)).one()
    assert "amounts" not in json.loads(version.before)  # as one kept before there were any
    wrote(amounts.first(s, row, [ZORB]))
    common.put_back(s, row, common.read_version(FoodLog, version))
    assert held(s, row) == {"Zorbium": (10, "label")}


def test_an_undo_goes_back_one_change_at_a_time_whatever_changed(s, me):
    row = food(s, me)
    common.keep_version(s, row, "web")
    row.description = "Broth"  # a change of the words, while it holds none
    wrote(amounts.add(s, row, [ZORB], "web"))
    undo(s, row)
    assert held(s, row) == {} and row.description == "Broth"
    wrote(amounts.add(s, row, [ZORB], "web"))
    common.keep_version(s, row, "web")
    row.description = "Soup"  # and one while it holds some
    undo(s, row)
    assert held(s, row) == {"Zorbium": (10, "label")} and row.description == "Broth"


def test_many_entries_keep_their_versions_in_as_many_statements_as_one(s, me):
    rows = [food(s, me, f"Dish {n}") for n in range(12)]
    for n, row in enumerate(rows):
        wrote(amounts.first(s, row, [ZORB._replace(value=n)]))
    asked = []
    event.listen(db.get_engine(), "before_cursor_execute", listener := lambda *a: asked.append(a[2]))
    try:
        common.keep_versions(s, rows, "web")
    finally:
        event.remove(db.get_engine(), "before_cursor_execute", listener)
    assert len([one for one in asked if "FROM amount" in one]) == 1
    kept = s.execute(select(Revision.entry_id, Revision.before)).all()
    assert {at: json.loads(before)["amounts"][0]["value"] for at, before in kept} == {row.id: n for n, row in enumerate(rows)}


def test_an_edit_an_undo_a_delete_and_a_restore_by_the_entry_functions(make_user):
    """The door a person comes through: a food's amounts go and come back with it, and an edit of its words leaves them."""
    user_id = make_user().id
    with db.session_scope() as s:
        user = s.get(User, user_id)
        row = food(s, user)
        wrote(amounts.first(s, row, [ZORB]))
        at = row.id

    def stands() -> tuple:
        with db.session_scope() as s:
            user, row = s.get(User, user_id), s.get(FoodLog, at)
            return row.description, held(s, row), [r["value"] for r in amounts.load(s, user, None, None)]
    first = stands()
    assert first == ("Stew", {"Zorbium": (10, "label")}, [10])
    assert "error" not in entries.edit_entry(user_id, "food_entry", at, {"description": "Broth"}, "web")
    assert stands() == ("Broth", *first[1:])
    with db.session_scope() as s:
        wrote(amounts.change(s, s.get(FoodLog, at), [ZORB._replace(value=12)], "web"))
    assert entries.restore_entry(user_id, "food_entry", at, "web", undo_edit=True)["undone"]
    assert stands() == ("Broth", *first[1:])
    assert "error" not in entries.delete_entry(user_id, "food_entry", at, "web")
    assert stands() == ("Broth", first[1], [])  # kept with it, and in no sum
    assert "error" not in entries.restore_entry(user_id, "food_entry", at, "web")
    assert stands() == ("Broth", *first[1:])


@pytest.mark.parametrize("erase", [account.purge, account.delete_account])
def test_an_erase_leaves_no_row_of_one_person_and_every_row_of_the_other(make_user, erase):
    one, other = make_user().id, make_user().id
    for user_id in (one, other):
        with db.session_scope() as s:
            user = s.get(User, user_id)
            for holder in (food, taken, pill):
                wrote(amounts.first(s, holder(s, user), [ZORB]))
            things.join(s, things.make(s, user_id, "Zorb", SUBSTANCE, "mg")[0], things.find(s, user_id, "Zorbium", SUBSTANCE), "web")

    def rows(user_id: int) -> list[int]:
        with db.session_scope() as s:
            return [len(s.scalars(select(model).where(model.user_id == user_id)).all()) for model in (Thing, ThingName, Amount, Tally)]
    assert rows(one) == rows(other) == [3, 3, 3, 1]
    assert "error" not in erase(one)
    assert rows(one) == [0, 0, 0, 0] and rows(other) == [3, 3, 3, 1]


# ---------------------------------------------------------------- the download

THINGS_FILES = ("things.csv", "taken.csv", "amounts.csv")


def rows_of(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))


def test_the_download_has_what_was_taken_and_what_held_it_by_name(make_user):
    user_id = make_user().id
    with db.session_scope() as s:
        user = s.get(User, user_id)
        eaten, gone, took = food(s, user, "Stew"), food(s, user, "Cake"), taken(s, user, 2)
        took.notes = "with water"
        wrote(amounts.first(s, eaten, [Told("Vexaplimide", "label", 200, "drops", 100)], count=50))
        wrote(amounts.first(s, gone, [Told("Vexaplimide", "none")]))
        gone.deleted_at = db.utcnow()
        for holder in (took, saved(s, user), pill(s, user)):
            wrote(amounts.first(s, holder, [Told("Vexa", "web", 3, "drops")]))
        vexa, whole_ = things.named(s, user_id, "Vexa", SUBSTANCE), things.named(s, user_id, "Vexaplimide", SUBSTANCE)
        things.add_name(s, vexa, "Vex; two")
        things.join(s, vexa, whole_, "web")
        wrote(amounts.change(s, eaten, [Told("Vexaplimide", "label", 5, "drops")], "web"))
    files = export.export_data(user_id)["files"]
    assert [(r["name"], r["other_names"], r["unit"], r["followed"], r["joined_to"], r["deleted_at"]) for r in rows_of(files["things.csv"])] == [
        ("Morning pill", "", "pill", "no", "", ""), ("Vexaplimide", "", "drops", "no", "", ""),
        ("Vexa", '"Vex; two"', "drops", "no", "Vexaplimide", "")]
    assert [tuple(r.values()) for r in rows_of(files["taken.csv"])] == [("2026-12-20", "Morning pill", "2", "", "with water", "")]
    held_ = [tuple(r.values()) for r in rows_of(files["amounts.csv"])]
    assert [row[:-1] for row in held_] == [
        ("2026-12-20", "Cake", "Vexaplimide", "", "drops", "none", "", "", ""),
        ("2026-12-20", "Morning pill", "Vexa", "6", "drops", "web", "3", "drops", ""),
        ("", "Oats", "Vexa", "3", "drops", "web", "3", "drops", ""), ("", "Morning pill", "Vexa", "3", "drops", "web", "3", "drops", ""),
        ("2026-12-20", "Stew", "Vexaplimide", "5", "drops", "label", "5", "drops", "")]
    assert [bool(row[-1]) for row in held_] == [True, False, False, False, False]
    assert rows_of(files["day_facts.csv"]) == [] and "thing" not in files["day_facts.csv"]
    before = [json.loads(r["before"]) for r in rows_of(files["fitness_revisions.csv"])]
    assert before[0]["joined_to"] is None and before[1]["amounts"] == [
        {"thing": "Vexaplimide", "value": 100.0, "source": "label", "said_value": 200.0, "said_unit": "drops", "said_per": 100.0}]
    listed = {r["file"]: r["rows"] for r in rows_of(files["manifest.csv"])}
    assert [listed[name] for name in THINGS_FILES] == ["3", "1", "5"] and all(f"\n  {name} " in files["README.txt"] for name in THINGS_FILES)


def test_the_download_tells_a_pill_from_what_it_holds_and_gives_the_form_as_it_was_said(make_user):
    user_id = make_user().id
    with db.session_scope() as s:
        user = s.get(User, user_id)
        for word in ("heaped scoop", None, ""):
            taken(s, user, 2, name="Zorbium").word = word
        wrote(amounts.first(s, pill(s, user, "Zorbium"), [ZORB]))
        things.named(s, user_id, "Zorbium", SUBSTANCE).followed = "all"
    files = export.export_data(user_id)["files"]
    assert list(csv.reader(io.StringIO(files["things.csv"].lstrip("\ufeff")))) == [
        ["name", "other_names", "unit", "sort", "followed", "joined_to", "deleted_at"],
        ["Zorbium", "", "pill", "own", "no", "", ""], ["Zorbium", "", "mg", "substance", "all", "", ""]]
    assert list(csv.reader(io.StringIO(files["taken.csv"].lstrip("\ufeff")))) == [
        ["date", "thing", "count", "form", "note", "deleted_at"],
        *(["2026-12-20", "Zorbium", "2", form, "", ""] for form in ("heaped scoop", "", ""))]


def test_the_read_me_of_the_download_says_what_the_three_files_hold(make_user):
    user_id = make_user().id
    with db.session_scope() as s:
        taken(s, s.get(User, user_id))
    read_me = " ".join(export.export_data(user_id)["files"]["README.txt"].split())
    for words in (
            "things.csv what you take or follow: its name, the other names you use for it, its unit, its sort, whether you follow it, "
            "and the thing it was joined to. sort is own for what you take or do, and substance for what a food or a pill holds. "
            "followed is no, taken for only what you take, or all for food too taken.csv",
            "taken.csv each time you took or did one: the day, what it was, how many, its form in your own word, such as scoop, and "
            "your note amounts.csv",
            "goal, routine or the program held before each edit or undo, an exercise or a name of your own, something you take or "
            "follow, and a time you took it: kind and entry_id name it, by says"):
        assert words in read_me


def test_a_person_with_no_thing_has_none_of_the_three_files(make_user):
    one, other = make_user().id, make_user().id
    with db.session_scope() as s:
        wrote(amounts.first(s, food(s, s.get(User, other)), [ZORB]))
    files = export.export_data(one)["files"]
    assert not set(THINGS_FILES) & set(files) and not any(name in files["README.txt"] for name in THINGS_FILES)
    assert set(THINGS_FILES) <= set(export.export_data(other)["files"])


def test_the_download_reads_each_of_the_new_tables_in_batches(make_user):
    user_id, asked = make_user().id, []
    with db.session_scope() as s:
        wrote(amounts.first(s, taken(s, s.get(User, user_id)), [ZORB]))

    def seen(state):
        text = str(state.statement) if state.is_select else ""
        if any(f"FROM {name}" in text for name in ("thing", "thing_name", "amount")) or "shape = " in text or "shape IN" in text:
            asked.append(state.execution_options.get("yield_per"))
    event.listen(Session, "do_orm_execute", seen)
    try:
        export.export_data(user_id)
    finally:
        event.remove(Session, "do_orm_execute", seen)
    assert len(asked) >= 6 and set(asked) == {export.BATCH_ROWS}


def test_a_goal_s_thing_and_what_an_exercise_works_have_their_columns(make_user):
    user_id, now = make_user().id, db.utcnow()
    with db.session_scope() as s:
        thing = things.make(s, user_id, "Zorbium", SUBSTANCE, "mg")[0]
        s.add(PlanGoal(id=1, user_id=user_id, kind="amount", unit="own", thing_id=thing.id, start_value=0, start_date=now.date(),
                       target_value=300, direction="up", status="open", text="", revision=1, created_at=now, updated_at=now))
        s.add(Exercise(key="box_hold", name="Box hold", kind="lift", category="not linked", retired=False, user_id=user_id,
                       scope=user_id, records="reps", revision=1, created_at=now, updated_at=now, primary_muscles='["quads"]',
                       muscle_source="said"))
    files = export.export_data(user_id)["files"]
    assert [(r["kind"], r["thing"]) for r in rows_of(files["goals.csv"])] == [("amount", "Zorbium")]
    [own] = rows_of(files["own_exercises.csv"])
    assert (own["primary_muscles"], own["secondary_muscles"], own["muscle_source"]) == ('["quads"]', "", "said")


@needs_node
def test_the_import_page_says_of_each_file_that_it_is_not_brought_in(page, make_user):  # noqa: F811 - a fixture
    user_id = make_user().id
    with db.session_scope() as s:
        wrote(amounts.first(s, taken(s, s.get(User, user_id)), [ZORB]))
    files = export.export_data(user_id)["files"]
    for name in THINGS_FILES:
        said = page.read(zipped({name: files[name], "bodyweight.csv": files["bodyweight.csv"]}), name="export.zip")["said"]
        assert "Not imported: what you take or do, and what it and your food hold." in said, (name, said)
