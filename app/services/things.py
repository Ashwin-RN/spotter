"""What a person takes or follows, by the names they use for it (migration 0044). Nothing here names one: a thing is what the person,
or their assistant, called it.

named     the thing a name belongs to. find: the one it is read as, which is another where the two were joined.
make      a new thing, or a deleted one of that name brought back as it was.
add_name  one more name for a thing. rename: it goes by another one, and the old one stays its own.
follow    whether it is added up: no, from what is taken, or from food too. What has an open target is, so it cannot be stopped, and
          follow_aimed keeps that so where a join or an undo moves the target to another thing.
word_for_one   the person's word for one of what they take, such as scoop, from now on. What was logged before keeps its own.
join      one thing is read as another from now on, and separate undoes it. It sets same_as and nothing else here. What a join tells
          of earlier entries is amounts.fill's, and they keep it once the two are separate.
joined_to   a thing and all that was joined to it. tracked: what is added up.
food_from   the day from which a food is asked about each thing: always for a weight, else from the first food or pill that says how much of it
          it holds.
in_use    why a thing cannot be deleted. delete: it is out of use. Its names stay its own, so making one of that name brings it back.
follow_named  what a pill is named for is followed from what is taken, unless the person stopped that, or what is joined to it. The choice is a row of its
          own (wants.stop), kept with every change of followed (_follow_moved), so it stands however old it is.
twice     two of some things that are read as one: nothing that is not deleted ever has a figure for each. The writer, a join, an undo
          and what comes back all keep to it. standing: which amount counts, where one is a figure and others are not known.
no_way_in     why something deleted cannot come back, asked before it does.
no_way_back   why an undo cannot put a version of a row back, asked before it writes. undo: the last change of a thing, undone.
in_unit   an amount in another unit that measures the same (MEASURED). Any other pair is refused, never guessed.

Each works in the caller's transaction, under the person's lock, on that person's rows alone. Each gives (the answer, None) or
(None, an error of rules.error), and an error has written nothing."""
import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select

from app import db, formatting, reading, rules, users
from app.fitness_store import FoodLog, FoodSaved, PlanChange, PlanGoal
from app.models import User
from app.services import common, happened, wants
from app.thing_store import Amount, Tally, Thing, ThingName, amounts_of, link
from migrations.things_v1 import FOLLOWED, HOLDERS, SORTS, WORDS

SUBSTANCE, OWN = SORTS
HOLD = (FoodLog, FoodSaved, Tally, Thing)  # what holds an amount, in the order a refused join names them
NOT_FOLLOWED, WHEN_TAKEN, IN_FOOD_TOO = FOLLOWED
TRACKED = "tracked"  # the one word for followed, in what is said
THINGS_MOST = 500  # a person's things, deleted ones too, as own exercises count hidden ones
NAMES_MOST = 1_000  # the names of all of them: as many as own exercises may have
IN_MCG = {"mcg": 1, "mg": 1_000, "g": 1_000_000}  # what a food or a pill holds is weighed in these
# How each of them is written. Its two signs for micro, U+00B5 and U+03BC, are one in lower case.
UNIT_WORDS = {"mcg": ("mcg", "mcgs", chr(0x3bc) + "g", "ug", "microgram", "micrograms"),
              "mg": ("mg", "mgs", "milligram", "milligrams"), "g": (*reading.UNIT_WORDS["grams"]["g"], "gm", "gms")}
# Every unit that Spotter measures with: (what it measures, how many it is of the first of its sort). A mass that something holds and a
# weight that a person lifts are 2 sorts. A count, such as times or reps, measures nothing.
MEASURED = {unit: ("mass", by) for unit, by in IN_MCG.items()} | {
    unit: (one.sort, one.by) for unit, one in happened.UNITS.items() if one.sort != "count"}
_UNIT_OF = {said.casefold(): unit for unit in MEASURED for said in (UNIT_WORDS[unit] if unit in UNIT_WORDS else happened.UNITS[unit].words)}
WROTE_NOTHING = "Nothing was saved."


def line(value, field: str, where: str = "") -> tuple[str | None, dict | None]:
    """Words as the person wrote them, on one line with their spaces folded. where: whose they are, for a refusal."""
    kept, err = rules.required_text(value, field, where, limit=WORDS)
    return (None, err) if err else (" ".join(kept.split()), None)


def _one_of(value, field: str, words: tuple) -> dict | None:
    return None if value in words else rules.error(
        "invalid_field", f"{field} '{rules.quote(value)}' is not one of {', '.join(words)}.", f"Send {field}: {', '.join(words)}.")


# ---------------------------------------------------------------- units

def one_unit(unit) -> str:
    """The one reading of a unit, before it is kept or compared: a known one by its own word, however it was written, and any other
    in the person's words, on one line. A point at the end is no part of it."""
    said = " ".join(str(unit or "").split())
    words = said.rstrip(" .") or said
    return _UNIT_OF.get(words.casefold(), words)


def unit_key(unit) -> str:
    return one_unit(unit).casefold()


def same_word(unit, other) -> bool:
    """Whether two words for one are the same: "session" and "sessions" are."""
    return rules.words_key(one_unit(unit)) == rules.words_key(one_unit(other))


def amount_unit(unit, name) -> tuple[str | None, dict | None]:
    """The unit an amount of a thing of that name was sent in."""
    said, err = line(unit, "unit", rules.quote(name))
    if err and err["error"] == "missing_field":
        err["fix"] = f"{WROTE_NOTHING} Send unit, such as mg."
    return said, err


def in_unit(value, unit, to) -> tuple[Decimal | None, dict | None]:
    """value, said in unit, in the unit to. Worked out as it is written, so 0.1 g is 100 mg."""
    held, said, wanted = Decimal(str(value)), unit_key(unit), unit_key(to)
    if said == wanted:
        return held, None
    (of, by), (into, each) = (MEASURED.get(one, (None, 1)) for one in (said, wanted))
    if of is not None and of == into:
        return held * Decimal(str(by)) / Decimal(str(each)), None
    return None, rules.error("wrong_unit", f"Spotter cannot turn {rules.quote(unit)} into {rules.quote(to)}.",
                             f"{WROTE_NOTHING} Give the amount in {rules.quote(to)}.")


# ---------------------------------------------------------------- finding one

def _links(s, user_id: int) -> dict[int, int | None]:
    return dict(s.execute(select(Thing.id, Thing.same_as).where(Thing.user_id == user_id)).all())


def _chain(links: dict, thing_id: int) -> list[int]:
    """A thing, the one it was joined to, and so on to the one they are all read as. join lets no loop in."""
    chain = [thing_id]
    while (after := links[chain[-1]]) is not None:
        chain.append(after)
    return chain


def roots(s, user_id: int) -> dict[int, int]:
    """{each of a person's things: the one it is read as}, by their ids."""
    links = _links(s, user_id)
    return {thing_id: _chain(links, thing_id)[-1] for thing_id in links}


def joined_to(s, thing: Thing) -> list[int]:
    """A thing and each that was joined to it, straight or through another, by their ids: before any join of its own."""
    links = _links(s, thing.user_id)
    return [each for each in links if thing.id in _chain(links, each)]


def names_of(s, user_id: int) -> dict[int, list[str]]:
    """{each thing that is read as itself: every name that is read as it, in the order they came}."""
    into, out = roots(s, user_id), {}
    for thing_id, name in s.execute(select(ThingName.thing_id, ThingName.name).where(ThingName.user_id == user_id).order_by(
            ThingName.id)):
        out.setdefault(into[thing_id], []).append(name)
    return out


def tracked(s, user_id: int) -> list[Thing]:
    """What a food or a pill holds that a person tracks, each as it is read now, in the order they came."""
    return [*s.scalars(select(Thing).where(Thing.user_id == user_id, Thing.sort == SUBSTANCE, Thing.followed != NOT_FOLLOWED,
                                           Thing.same_as.is_(None), Thing.deleted_at.is_(None)).order_by(Thing.id))]


def id_of(thing: Thing) -> str:
    """What a card, a look and a figure have for it."""
    return f"{Thing.public_kind}:{thing.id}"


def twice(roots: dict[int, int], ids: Iterable[int]) -> tuple[int, int] | None:
    """The first two of these things that are read as one, or one sent twice, or None. roots: roots()."""
    seen: dict[int, int] = {}
    for thing_id in ids:
        if roots[thing_id] in seen:
            return seen[roots[thing_id]], thing_id
        seen[roots[thing_id]] = thing_id
    return None


def standing(roots: dict[int, int], held: Iterable[Amount]) -> list[Amount]:
    """Of these amounts, the one that counts for each thing on each row, where several names are read as one: the figure, which a
    name whose amount is not known gives way to. The others stay on the row, for when the names are separated."""
    out: dict[tuple, Amount] = {}
    for one in held:
        at = (roots[one.thing_id], *(getattr(one, on) for on in HOLDERS.values()))
        if at not in out or out[at].value is None and one.value is not None:
            out[at] = one
    return list(out.values())


def named(s, user_id: int, name, sort: str, *, deleted: bool = False) -> Thing | None:
    """The person's thing a name belongs to, before any join. deleted: one that was deleted too."""
    query = select(Thing).join(ThingName, (ThingName.thing_id == Thing.id) & (ThingName.user_id == Thing.user_id)).where(
        ThingName.user_id == user_id, ThingName.sort == sort, ThingName.name_key == rules.words_key(name))
    return s.scalar(query if deleted else query.where(Thing.deleted_at.is_(None)))


def gone(s, user_id: int, name, sort: str) -> Thing | None:
    """The person's thing of a name that was deleted."""
    thing = named(s, user_id, name, sort, deleted=True)
    return thing if thing is not None and thing.deleted_at is not None else None


def find(s, user_id: int, name, sort: str) -> Thing | None:
    """The person's thing a name is read as."""
    thing = named(s, user_id, name, sort)
    return None if thing is None else s.get(Thing, roots(s, user_id)[thing.id])


# ---------------------------------------------------------------- making and naming one

def _add_name(s, thing: Thing, name: str) -> None:
    s.add(ThingName(user_id=thing.user_id, thing_id=thing.id, sort=thing.sort, name=name, name_key=rules.words_key(name),
                    created_at=db.utcnow()))
    s.flush()


def _full(s, model, user_id: int, most: int, what: str) -> dict | None:
    held = s.scalar(select(func.count()).select_from(model).where(model.user_id == user_id))
    return None if held < most else rules.error(
        "too_many_things", f"The person has {formatting.show(held, 'count')} {what}, the most Spotter keeps.",
        f"{WROTE_NOTHING} Use a name they have only if it is the same thing, or leave the new one out and say so.")


def _taken(thing: Thing, name: str) -> dict:
    its = rules.quote(thing.name)
    was, then = (("", f"Use {its} if they mean {its}, or choose another name.") if thing.deleted_at is None else
                 (", which was deleted", f"Choose another name. Logging {its} would bring it back."))
    return rules.error("name_taken", f"'{rules.quote(name)}' already names {its}{was}.", f"{WROTE_NOTHING} {then}")


def make(s, user_id: int, name, sort: str, unit=None, followed: str = "no") -> tuple[Thing | None, dict | None]:
    """A new thing. unit: what an amount of a substance is kept in, or the person's own word for one of what they take. A deleted
    thing of that name comes back as it was, with the unit its amounts are in."""
    kept, no_name = line(name, "name")
    said, no_unit = (amount_unit(unit, name) if sort == SUBSTANCE else line(unit, "unit") if unit not in (None, "") else (None, None))
    errors = [err for err in (no_name, _one_of(sort, "sort", SORTS), no_unit, _one_of(followed, "followed", FOLLOWED)) if err]
    if errors:
        return None, rules.combine(errors)
    held = named(s, user_id, kept, sort, deleted=True)
    if held is not None:
        if held.deleted_at is None:
            return None, _taken(held, kept)
        err = no_way_in(s, held)
        if err:
            return None, err
        held.deleted_at = None
        common.turn(held)
        s.flush()
        return held, None
    full = _full(s, Thing, user_id, THINGS_MOST, "things") or _full(s, ThingName, user_id, NAMES_MOST, "names of things")
    if full:
        return None, full
    now = db.utcnow()
    thing = Thing(user_id=user_id, sort=sort, name=kept, unit=said and one_unit(said), followed=followed, revision=1, created_at=now,
                  updated_at=now)
    s.add(thing)
    s.flush()
    _add_name(s, thing, kept)
    return thing, None


def add_name(s, thing: Thing, name) -> tuple[Thing | None, dict | None]:
    """One more name for a thing. One it has is no change."""
    kept, err = line(name, "name")
    if err:
        return None, err
    held = named(s, thing.user_id, kept, thing.sort, deleted=True)
    if held is not None:
        return (thing, None) if held.id == thing.id else (None, _taken(held, kept))
    full = _full(s, ThingName, thing.user_id, NAMES_MOST, "names of things")
    if full:
        return None, full
    _add_name(s, thing, kept)
    return thing, None


# ---------------------------------------------------------------- changing one

def _changed(s, thing: Thing, by: str | None, **columns) -> Thing:
    """The one change of a thing that is there: its version kept, then the new values. by None: the version is kept already, for a call
    that changes more of it than this."""
    if by is not None:
        common.keep_version(s, thing, by)
    was = thing.followed
    for column, value in columns.items():
        setattr(thing, column, value)
    s.flush()
    _follow_moved(s, thing, was)
    return thing


COUNTS = "counts"  # the field of a dated change of a target that says what counts for it


def _follow_moved(s, thing: Thing, was: str) -> None:
    """What goes with every change of whether a thing is followed, an undo too: that it was stopped is kept, until it is followed again, and
    what counts for an open target of it is dated, so that no day before is judged by it (amounts.in_food_on)."""
    if thing.followed == was:
        return
    wants.stop(s, thing.user_id, thing.id, thing.followed == NOT_FOLLOWED)
    today = users.today_for(s.get(User, thing.user_id))
    for goal_id in s.scalars(select(PlanGoal.id).where(PlanGoal.user_id == thing.user_id, PlanGoal.status == "open",
                                                       PlanGoal.thing_id.in_(joined_to(s, thing)))).all():
        s.add(PlanChange(user_id=thing.user_id, kind=PlanGoal.public_kind, entry_id=goal_id, on_date=today, field=COUNTS, old=was,
                         new=thing.followed, created_at=db.utcnow()))
    s.flush()


def rename(s, thing: Thing, name, by: str | None) -> tuple[Thing | None, dict | None]:
    """An entry names the thing by its id, so none is touched."""
    _, err = add_name(s, thing, name)
    if err:
        return None, err
    kept, _ = line(name, "name")
    return (thing if kept == thing.name else _changed(s, thing, by, name=kept)), None


def _held_to(s, thing: Thing) -> dict | None:
    """The refusal to stop following what an open target is of, or None."""
    return rules.error("in_use", f"{rules.quote(thing.name)} has an open target, so it is {TRACKED}.", f"{WROTE_NOTHING} The target must end first.") \
        if thing.same_as is None and _with_target(s, thing.user_id, {*joined_to(s, thing)}) else None


def food_from(s, user_id: int, today: date) -> dict[int, date]:
    """{each thing that a food can hold, by what the record shows: the day from which}, by the ids of what they are read as. One kept in a
    weight, always. Any other from the first day that a food or a pill said how much of it it holds. "Not known" says no such thing.
    today: the one its answer began with, so that no answer is of 2 days."""
    ends = roots(s, user_id)
    out = {id_: date.min for id_, unit in s.execute(select(Thing.id, Thing.unit).where(
        Thing.user_id == user_id, Thing.sort == SUBSTANCE)) if ends[id_] == id_ and unit_key(unit) in IN_MCG}
    for model in (FoodLog, Tally):
        for id_, day in s.execute(select(Amount.thing_id, func.min(model.date)).join(model, (model.user_id == Amount.user_id) & (
                model.id == getattr(Amount, link(model)))).where(Amount.user_id == user_id, Amount.value.is_not(None), model.deleted_at.is_(None))
                .group_by(Amount.thing_id)):
            out[ends[id_]] = min(day, today, out.get(ends[id_], today))
    return out


def follow_aimed(s, user_id: int, by: str) -> None:
    """What an open target is of is followed: the thing it is read as, after a join or an undo made that another."""
    for own in s.scalars(select(Thing).join(PlanGoal, (PlanGoal.user_id == Thing.user_id) & (PlanGoal.thing_id == Thing.id)).where(
            PlanGoal.user_id == user_id, PlanGoal.status == "open").order_by(PlanGoal.id)).all():
        thing = s.get(Thing, roots(s, user_id)[own.id])
        if thing.followed == NOT_FOLLOWED:
            _changed(s, thing, by, followed=own.followed if own.followed != NOT_FOLLOWED else IN_FOOD_TOO if thing.sort == SUBSTANCE else WHEN_TAKEN)


def follow(s, thing: Thing, followed, by: str | None) -> tuple[Thing | None, dict | None]:
    err = _one_of(followed, "followed", FOLLOWED) or (_held_to(s, thing) if followed == NOT_FOLLOWED != thing.followed else None)
    if err:
        return None, err
    return (thing if followed == thing.followed else _changed(s, thing, by, followed=followed)), None


def _named_for(name: str, keys: set[str]) -> bool:
    """Whether some words of a name, in their order, are one of these names."""
    words = [rules.words_key(word) for word in re.split(r"[\s/&,+()-]+", name) if word]
    return any("".join(words[at:end]) in keys for at in range(len(words)) for end in range(at + 1, len(words) + 1))


def _was_followed(s, thing: Thing) -> bool:
    """Whether it, or what is joined to it, was followed until somebody stopped it. thing: one that is not followed now."""
    return wants.stopped(s, thing.user_id, joined_to(s, thing))


def named_for(s, taken: Thing, held: Iterable[Thing]) -> list[Thing]:
    """Of what a pill holds, that which it is named for. held: each as it is read now."""
    ends, out = roots(s, taken.user_id), []
    for thing in {thing.id: thing for thing in held}.values():
        same = [each for each, root in ends.items() if root == thing.id]
        if _named_for(taken.name, set(s.scalars(select(ThingName.name_key).where(ThingName.user_id == thing.user_id, ThingName.thing_id.in_(same))))):
            out.append(thing)
    return out


def follow_named(s, taken: Thing, held: Iterable[tuple[Amount, Thing]], by: str) -> None:
    """Of what a pill holds, that which it is named for is followed from now on in what is taken. One that somebody stopped following
    stays so. held: what it holds, as holding.held gives it."""
    for thing in named_for(s, taken, [thing for _, thing in held if thing.followed == NOT_FOLLOWED]):
        if not _was_followed(s, thing):
            _changed(s, thing, by, followed=WHEN_TAKEN)


def word_for_one(s, thing: Thing, word, by: str | None) -> tuple[Thing | None, dict | None]:
    """The unit the amounts of a substance are kept in is no such word, and stays."""
    said, err = line(word, "unit")
    if err:
        return None, err
    said = one_unit(said)
    if said == thing.unit or thing.sort == SUBSTANCE and unit_key(said) == unit_key(thing.unit):
        return thing, None
    if thing.sort == SUBSTANCE:
        return None, rules.error("unit_kept", f"The amounts of {rules.quote(thing.name)} are kept in {rules.quote(thing.unit)}.",
                                 f"Give each amount in {rules.quote(thing.unit)}. {WROTE_NOTHING}")
    return _changed(s, thing, by, unit=said), None


def counted_by(s, thing: Thing, word: str | None) -> Thing:
    """The word for one as a step of a call that keeps the version, and None for none (amounts._write)."""
    return _changed(s, thing, None, unit=word)


# ---------------------------------------------------------------- joining two

def _with_target(s, user_id: int, ids: set[int]) -> bool:
    return s.scalar(select(PlanGoal.id).where(PlanGoal.user_id == user_id, PlanGoal.status == "open",
                                              PlanGoal.thing_id.in_(ids)).limit(1)) is not None


def _holders(s, user_id: int, ids: set[int]) -> set[tuple]:
    """What has a figure for any of these things, (its place in HOLD, its id), and is not deleted."""
    return {(at, row_id) for at, model in enumerate(HOLD) for row_id in s.scalars(select(model.id).join(
        Amount, (Amount.user_id == model.user_id) & (getattr(Amount, link(model)) == model.id)).where(
        model.user_id == user_id, model.deleted_at.is_(None), Amount.thing_id.in_(ids), Amount.value.is_not(None)))}


def _on_both(s, user_id: int, holders: set[tuple], thing: str, into: str) -> tuple[str, str]:
    """(what has a figure for both of two, how it is put right), by the first of these (_holders) and how many more there are."""
    (at, row_id), more = min(holders), len(holders) - 1
    row = s.scalar(select(HOLD[at]).where(HOLD[at].user_id == user_id, HOLD[at].id == row_id))
    on = "" if isinstance(row, (FoodSaved, Thing)) else f" on {formatting.on_day(row.date, users.today_for(s.get(User, user_id)))}"
    others, hold, then = (f" and {formatting.show(more, 'count')} more", "hold", ", then the others") if more else ("", "holds", "")
    editor = "save_food" if isinstance(row, FoodSaved) else "edit_entry"
    return (f"{rules.quote(_called(s, row))}{on} (id {row_id}){others} {hold} an amount of both",
            f"{WROTE_NOTHING} Correct it with {editor} first{then}: send the amount that counts as {into}, and {thing} with from: none. "
            f"If they are parts of 1 total, send the total as {into}.")


def _apart(thing: Thing, into: Thing, why: str, fix: str = f"Keep them apart. {WROTE_NOTHING}") -> dict:
    return rules.error("cannot_join", f"{rules.quote(thing.name)} and {rules.quote(into.name)} cannot be joined: {why}.", fix)


def _no_join(s, thing: Thing, into: Thing) -> dict | None:
    """Why thing cannot be read as into, or None."""
    if thing.deleted_at is not None or into.deleted_at is not None:
        return _apart(thing, into, "one of them was deleted")
    if thing.sort != into.sort:
        return _apart(thing, into, "one is what a food or a pill holds, and the other is what is taken or done")
    if thing.sort == SUBSTANCE and unit_key(thing.unit) != unit_key(into.unit):
        return _apart(thing, into, f"one is in {rules.quote(thing.unit)} and the other in {rules.quote(into.unit)}")
    links = _links(s, thing.user_id)
    chains = {each: _chain(links, each) for each in links}
    if thing.id in chains[into.id]:
        return rules.error("cannot_join", f"{rules.quote(into.name)} is joined to {rules.quote(thing.name)} already.",
                           "Nothing is left to do.")
    moving = {each for each, chain in chains.items() if thing.id in chain}
    staying = {each for each, chain in chains.items() if chain[-1] == chains[into.id][-1]} - moving
    if _with_target(s, thing.user_id, moving) and _with_target(s, thing.user_id, staying):
        return _apart(thing, into, "both have an open target", f"{WROTE_NOTHING} Ask which target to end first.")
    both = _holders(s, thing.user_id, moving) & _holders(s, thing.user_id, staying)
    if both:
        return _apart(thing, into, *_on_both(s, thing.user_id, both, rules.quote(thing.name), rules.quote(into.name)))
    return None


def join(s, thing: Thing, into: Thing, by: str | None) -> tuple[Thing | None, dict | None]:
    """thing, and all that was joined to it, is read as into from now on. Gives thing."""
    if thing.same_as == into.id:
        return thing, None
    err = _no_join(s, thing, into)
    return (None, err) if err else (_changed(s, thing, by, same_as=into.id), None)


def separate(s, thing: Thing, by: str | None) -> tuple[Thing, None]:
    """A join undone: thing is read as itself again, with what was joined to it."""
    return (thing if thing.same_as is None else _changed(s, thing, by, same_as=None)), None


def in_use(s, thing: Thing) -> dict | None:
    """Why a thing cannot be deleted, or None."""
    used = (("it has an open target", "The target must end first.") if _with_target(s, thing.user_id, {thing.id}) else
              ("another is joined to it", "They must be separated first.") if s.scalar(select(Thing.id).where(
                  Thing.user_id == thing.user_id, Thing.same_as == thing.id).limit(1)) else None)
    return used and rules.error("in_use", f"{rules.quote(thing.name)} cannot be deleted: {used[0]}.", f"{WROTE_NOTHING} {used[1]}")


def delete(s, thing: Thing, by: str) -> tuple[Thing | None, dict | None]:
    """A thing deleted. It is joined to nothing from then on, so nothing in use is ever read as a deleted one. That is the only change
    an undo could put back, so only then is a version kept."""
    err = in_use(s, thing)
    if err:
        return None, err
    if thing.same_as is not None:
        return _changed(s, thing, by, same_as=None, deleted_at=db.utcnow()), None
    common.move_on(s, thing, by, "delete")
    thing.deleted_at = db.utcnow()
    s.flush()
    return thing, None


# ---------------------------------------------------------------- undoing a change

def _called(s, row) -> str:
    """What holds amounts, in the person's words: a food by its description, a time a thing was taken by the thing."""
    return s.get(Thing, row.thing_id).name if isinstance(row, Tally) else row.description if isinstance(row, FoodLog) else row.name


def _both_figures(s, row, held: Iterable[tuple[int, float | None]]) -> tuple[str, str] | None:
    """The names of 2 things read as one that a row would have a figure for each of, or None. held: (a thing's id, its figure)."""
    two = twice(roots(s, row.user_id), [thing_id for thing_id, value in held if value is not None])
    return two and tuple(rules.quote(s.get(Thing, thing_id).name) for thing_id in two)


def no_way_in(s, row) -> dict | None:
    """The refusal when a deleted row cannot come back, as what it has 2 figures of was joined since, or None."""
    two = _both_figures(s, row, [(one.thing_id, one.value) for one in amounts_of(s, [row])[row.id]]) if link(row) else None
    return two and rules.error("held_twice", f"{rules.quote(_called(s, row))} cannot come back: it holds both {two[0]} and {two[1]}, "
                                             "which are joined now.", f"{WROTE_NOTHING} Separate them first, then send this again.")


def no_way_back(s, row, values: dict, editor: str = "edit_entry") -> dict | None:
    """The refusal when a row cannot take a version's values (common.read_version) back, or None. Asked by every undo before it
    writes, of what its values say of amounts and of a join: what stood then may be what the writer or a join refuses now. editor:
    the function that changes such a row."""
    two = _both_figures(s, row, [(one["thing_id"], one["value"]) for one in values.get("amounts") or ()])
    if two:
        one, other = two
        return rules.error("held_twice", f"This undo would give {rules.quote(_called(s, row))} both {one} and {other}, which are "
                                         f"joined now.", f"{WROTE_NOTHING} Separate them first, or correct the amount with {editor}.")
    if isinstance(row, Thing) and values["same_as"] not in (None, row.same_as):
        return _no_join(s, row, s.get(Thing, values["same_as"]))
    if isinstance(row, Thing) and values["followed"] == NOT_FOLLOWED != row.followed:
        return _held_to(s, row)
    if isinstance(row, PlanGoal) and row.thing_id is not None and values["status"] == "open" != row.status:
        return no_target(s, s.get(Thing, row.thing_id))
    return None


def no_target(s, thing: Thing) -> dict | None:
    """Why no target on a thing can become open, or None, asked by every way in: the thing was deleted, or has an open one, itself or by
    a thing it is joined to."""
    thing = s.get(Thing, roots(s, thing.user_id)[thing.id])
    its = rules.quote(thing.name)
    if thing.deleted_at is not None:
        return rules.error("in_use", f"{its} was deleted.", f"{WROTE_NOTHING} Logging {its} would bring it back.")
    if _with_target(s, thing.user_id, {*joined_to(s, thing)}):
        return rules.error("in_use", f"{its} has an open target.", f"{WROTE_NOTHING} The target must end first.")
    return None


def undo(s, thing: Thing, by: str) -> tuple[Thing | None, dict | None]:
    """The last change of a thing undone, one step and once, as entries._undo_edit does it for an entry. A join comes back only
    where join would make it."""
    version = common.newest_version(s, thing)
    if version is None:
        return None, rules.error("nothing_to_undo", f"{rules.quote(thing.name)} has no earlier values kept.", WROTE_NOTHING)
    if version.why == "undo":
        return thing, None
    values = common.read_version(Thing, version)
    err = no_way_back(s, thing, values)
    if err:
        return None, err
    common.keep_version(s, thing, by, "undo")
    was = thing.followed
    common.put_back(s, thing, values)
    _follow_moved(s, thing, was)
    return thing, None
