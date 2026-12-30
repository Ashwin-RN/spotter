"""What a person takes, by the names they use for it (app/services/things.py): found by any name, made, named again, joined and
separated, deleted and brought back, and the units that turn into each other. Every thing and person is made up."""
import json
from decimal import Decimal

import pytest
from sqlalchemy import select

from app import db
from app.fitness_store import FoodLog, PlanGoal, Revision
from app.services import things
from app.services.things import OWN, SUBSTANCE
from app.thing_store import Amount, Thing, ThingName


@pytest.fixture
def s():
    with db.session_scope() as session:
        yield session


@pytest.fixture
def me(make_user) -> int:
    return make_user().id


def made(s, user_id: int, name: str, sort: str = SUBSTANCE, unit="mg", **more) -> Thing:
    thing, err = things.make(s, user_id, name, sort, unit, **more)
    assert err is None, err
    return thing


def code(answer: tuple) -> str:
    """The code of a refusal, which hands out no thing."""
    held, err = answer
    assert held is None
    return err["error"]


def target(s, thing: Thing, status: str = "open") -> PlanGoal:
    now = db.utcnow()
    row = PlanGoal(id=1 + len(s.scalars(select(PlanGoal)).all()), user_id=thing.user_id, kind="amount", unit="own", thing_id=thing.id,
                   start_value=0, start_date=now.date(), target_value=300, direction="up", status=status, text="", revision=1,
                   created_at=now, updated_at=now)
    s.add(row)
    s.flush()
    return row


def food(s, user_id: int, *held: Thing, deleted: bool = False) -> FoodLog:
    now = db.utcnow()
    row = FoodLog(id=1 + len(s.scalars(select(FoodLog)).all()), user_id=user_id, date=now.date(), meal="lunch", description="Stew",
                  kcal=300, source="stated", estimated=False, dedupe_key="x", notes="", logged_by="web", revision=1, zone="UTC",
                  created_at=now, updated_at=now, deleted_at=now if deleted else None)
    s.add(row)
    s.flush()
    s.add_all(Amount(user_id=user_id, thing_id=thing.id, food_log_id=row.id, value=10, source="label", created_at=now) for thing in held)
    s.flush()
    return row


# ---------------------------------------------------------------- names

def test_a_thing_is_found_by_each_of_its_names_however_it_is_written(s, me):
    thing = made(s, me, "  Zorbium   Citrate ")
    assert (thing.name, thing.unit, thing.followed, thing.revision) == ("Zorbium Citrate", "mg", "no", 1)
    assert things.add_name(s, thing, "Zorb B1.5") == (thing, None)
    for name in ("Zorbium Citrate", "zorbium-citrate", "ZORBIUM citrates", "zorb b1.5", "Zorb B1,5"):
        assert things.find(s, me, name, SUBSTANCE) is thing, name
    for name in ("zorb b15", "zorbium", ""):
        assert things.find(s, me, name, SUBSTANCE) is None, name
    assert things.find(s, me, "Zorbium Citrate", OWN) is None  # a pill of that name is another thing


def test_the_things_of_another_person_are_never_found_nor_counted(s, make_user):
    a, b = make_user().id, make_user().id
    hers = made(s, a, "Zorbium")
    assert things.find(s, b, "Zorbium", SUBSTANCE) is None
    his = made(s, b, "Zorbium", unit="g")
    assert his.id != hers.id and things.find(s, a, "Zorbium", SUBSTANCE) is hers
    assert things.roots(s, b) == {his.id: his.id}


def test_a_name_is_one_thing_s(s, me):
    first, second = made(s, me, "Zorbium"), made(s, me, "Quell")
    assert code(things.make(s, me, "zorbiums", SUBSTANCE, "mg")) == "name_taken"
    assert code(things.add_name(s, second, "ZORBIUM")) == "name_taken"
    assert things.add_name(s, first, "zorbium") == (first, None)
    assert sorted(s.scalars(select(ThingName.name))) == ["Quell", "Zorbium"]


@pytest.mark.parametrize("sent", [dict(name=""), dict(name="\u200b"), dict(name="z" * 201), dict(sort="pill"), dict(unit=None),
                                  dict(unit=" "), dict(unit="u" * 201), dict(followed="yes"), dict(name=None, sort=None)])
def test_what_cannot_be_a_thing_is_refused_and_nothing_is_written(s, me, sent):
    held, err = things.make(s, me, **{**dict(name="Zorbium", sort=SUBSTANCE, unit="mg"), **sent})
    assert held is None and err["error"] and err["fix"]
    assert s.scalars(select(Thing)).all() == [] and s.scalars(select(ThingName)).all() == []


def test_a_thing_that_is_taken_may_have_no_unit_or_any_word_for_one(s, me):
    assert made(s, me, "Cold bath", OWN, None).unit is None
    assert made(s, me, "Green powder", OWN, "heaped  scoop", followed="taken").unit == "heaped scoop"


def test_the_longest_name_fits_its_key(s, me):
    thing = made(s, me, "\u0390" * 200)  # a letter that folds to 3
    key = s.scalar(select(ThingName.name_key))
    assert len(key) == 600 == ThingName.__table__.c.name_key.type.length and things.find(s, me, thing.name, SUBSTANCE) is thing


def test_there_is_a_most_of_things_and_of_names(s, me, monkeypatch):
    monkeypatch.setattr(things, "THINGS_MOST", 2)
    first, second = made(s, me, "One"), made(s, me, "Two")
    things.delete(s, second, "web")
    assert code(things.make(s, me, "Three", SUBSTANCE, "mg")) == "too_many_things"  # a deleted one counts
    assert things.make(s, me, "Two", SUBSTANCE, "mg") == (second, None)  # and coming back needs no room
    monkeypatch.setattr(things, "NAMES_MOST", 3)
    assert things.add_name(s, first, "Uno")[1] is None
    assert code(things.add_name(s, first, "Un")) == "too_many_things"


# ---------------------------------------------------------------- joining

def test_a_join_reads_one_as_the_other_and_changes_no_row_but_its_own(s, me):
    a, b, c = (made(s, me, name) for name in ("Zorbium", "Zorbium citrate", "Zorb"))
    food(s, me, a)

    def rest():
        return [[tuple(row) for row in s.execute(select(model.__table__).order_by(model.id))] for model in (Amount, ThingName, FoodLog)]
    before = rest()
    assert things.join(s, b, a, "web") == (b, None) and things.join(s, c, b, "web") == (c, None)
    assert things.roots(s, me) == {a.id: a.id, b.id: a.id, c.id: a.id}
    assert all(things.find(s, me, name, SUBSTANCE) is a for name in ("Zorbium", "zorbium citrate", "zorb"))
    assert things.named(s, me, "Zorb", SUBSTANCE) is c  # to separate it by its name
    assert (a.revision, b.revision, c.revision) == (1, 2, 2) and rest() == before
    assert things.join(s, b, a, "web") == (b, None) and b.revision == 2  # joined that way already

    assert things.separate(s, b, "web") == (b, None)
    assert things.roots(s, me) == {a.id: a.id, b.id: b.id, c.id: b.id} and rest() == before
    assert things.separate(s, b, "web") == (b, None) and b.revision == 3  # nothing left to undo
    kept = s.execute(select(Revision.kind, Revision.entry_id, Revision.before).order_by(Revision.id)).all()
    assert [(kind, at, json.loads(held)["same_as"]) for kind, at, held in kept] == [
        ("thing", b.id, None), ("thing", c.id, None), ("thing", b.id, a.id)]


def test_a_join_that_would_mix_or_go_round_is_refused(s, me):
    a, b, c = (made(s, me, name) for name in ("A one", "B one", "C one"))
    pill, grams = made(s, me, "A one", OWN, "pill"), made(s, me, "D one", unit="g")
    for one, other in ((a, a), (pill, a), (a, pill), (grams, a)):
        assert code(things.join(s, one, other, "web")) == "cannot_join"
    things.join(s, b, a, "web"), things.join(s, c, b, "web")
    for other in (b, c):
        assert code(things.join(s, a, other, "web")) == "cannot_join"
    assert [t.same_as for t in (a, b, c, pill, grams)] == [None, a.id, b.id, None, None]
    assert things.join(s, made(s, me, "Scoops", OWN, "scoop"), pill, "web")[1] is None  # units of the person's own words may differ
    assert things.join(s, made(s, me, "E one", unit=" MG"), a, "web")[1] is None


def test_two_with_an_open_target_each_are_not_joined(s, me):
    a, b, c = (made(s, me, name) for name in ("A one", "B one", "C one"))
    things.join(s, b, a, "web")
    target(s, b)  # on one that is read as another
    mine = target(s, c)
    assert code(things.join(s, c, a, "web")) == "cannot_join"
    mine.status, mine.closed_at = "dropped", db.utcnow()
    s.flush()
    assert things.join(s, c, a, "web")[1] is None


@pytest.mark.parametrize("deleted", [False, True])
def test_two_that_one_entry_holds_are_not_joined(s, me, deleted):
    a, b, c = (made(s, me, name) for name in ("A one", "B one", "C one"))
    things.join(s, b, a, "web")
    food(s, me, b, c, deleted=deleted)
    assert code(things.join(s, c, a, "web")) == "cannot_join"
    assert code(things.join(s, a, c, "web")) == "cannot_join"
    d = made(s, me, "D one")
    food(s, me, d)
    assert things.join(s, d, a, "web")[1] is None  # each on an entry of its own


# ---------------------------------------------------------------- deleting

def test_a_deleted_thing_comes_back_as_it_was_when_it_is_made_again(s, me):
    a, b = made(s, me, "Zorbium", followed="all"), made(s, me, "Quell")
    things.add_name(s, a, "Zorb")
    things.join(s, a, b, "web")
    assert things.delete(s, a, "web") == (a, None)
    assert a.deleted_at is not None and a.same_as is None and a.revision == 3
    assert things.find(s, me, "Zorbium", SUBSTANCE) is None and things.find(s, me, "Quell", SUBSTANCE) is b
    assert code(things.add_name(s, b, "Zorb")) == "name_taken"
    assert things.make(s, me, "zorb", SUBSTANCE, "g") == (a, None)
    assert (a.name, a.unit, a.followed, a.deleted_at, a.revision) == ("Zorbium", "mg", "all", None, 4)


def test_a_thing_in_use_is_not_deleted(s, me):
    a, b = made(s, me, "A one"), made(s, me, "B one")
    things.join(s, b, a, "web")
    assert code(things.delete(s, a, "web")) == "in_use"
    mine = target(s, b)
    assert code(things.delete(s, b, "web")) == "in_use"
    mine.status, mine.closed_at = "dropped", db.utcnow()
    s.flush()
    assert things.delete(s, b, "web")[1] is None and things.delete(s, a, "web")[1] is None


# ---------------------------------------------------------------- units

@pytest.mark.parametrize("value, unit, to, comes", [
    (0.1, "g", "mg", "100"), (250, "mcg", "mg", "0.25"), (1.1, " MG ", "mcg", "1100"), (3, "g", "mcg", "3000000"), (7, "mg", "mg", "7"),
    (400, "iu", "IU", "400"), (2, "Heaped  scoop", "heaped scoop", "2")])
def test_an_amount_in_another_unit(value, unit, to, comes):
    assert things.in_unit(value, unit, to) == (Decimal(comes), None)


@pytest.mark.parametrize("unit, words", [
    ("mcg", ("mcg", "\u00b5g", "\u03bcg", "\u00b5G", "ug", "UG", "microgram", "Micrograms", " mcg ")),
    ("mg", ("mg", "MG", "milligram", "Milligrams")), ("g", ("g", "G", "gram", "Grams"))])
def test_the_first_unit_of_a_thing_may_be_spelled_any_way(s, me, unit, words):
    first = {word: made(s, me, f"Made up {n}x", unit=word) for n, word in enumerate(words)}
    assert {word: thing.unit for word, thing in first.items()} == dict.fromkeys(words, unit)
    for one in words:
        for other in words:
            assert things.in_unit(5, one, other) == (Decimal(5), None), (one, other)
    a, *others = first.values()
    assert all(things.join(s, each, a, "web")[1] is None for each in others)


@pytest.mark.parametrize("unit, word", [
    ("mcg", "mcgs"), ("mcg", "\u00b5g."), ("mcg", "micrograms."), ("mg", "mgs"), ("mg", "mg."), ("mg", "MGS."), ("mg", "mg ."), ("g", "gm"),
    ("g", "Gms"), ("g", "gm."), ("g", "g.")])
def test_a_short_form_or_a_point_at_the_end_is_no_other_unit(s, me, unit, word):
    first, plain = made(s, me, "Zorbium", unit=word), made(s, me, "Quell", unit=unit)
    assert first.unit == plain.unit == unit and things.join(s, first, plain, "web")[1] is None
    assert things.in_unit(5, unit, word) == things.in_unit(5, word, unit) == (Decimal(5), None)


@pytest.mark.parametrize("word, kept", [("tab.", "tab"), ("Heaped scoops.", "Heaped scoops"), ("fl. oz.", "fl. oz"), (".", ".")])
def test_a_point_at_the_end_falls_away_from_any_unit_and_leaves_one(s, me, word, kept):
    assert made(s, me, "Zorbium", unit=word).unit == kept
    assert things.in_unit(5, word, kept) == (Decimal(5), None)


@pytest.mark.parametrize("unit", ["scoop", "Heaped scoop", "IU", "mcg DFE", "mg/ml", "grain", "drops"])
def test_a_unit_that_is_none_of_the_three_stays_as_the_person_wrote_it(s, me, unit):
    assert made(s, me, "Zorbium", unit=unit).unit == unit
    assert code(things.in_unit(5, unit, "mcg")) == "wrong_unit"


@pytest.mark.parametrize("unit, to", [("IU", "mcg"), ("mg", "IU"), ("ml", "mg"), ("mcg DFE", "mcg"), (None, "mg"), ("mg", None)])
def test_a_pair_spotter_does_not_know_is_refused_never_guessed(unit, to):
    assert code(things.in_unit(5, unit, to)) == "wrong_unit"
