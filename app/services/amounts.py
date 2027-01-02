"""How much of a thing a food or a thing that is taken holds (migration 0044): the one writer and the one reader. Nothing here
names one, but for what a food keeps in columns of its own (KEPT).

first     the amounts a new entry comes with. One of something taken has what the thing holds, times the count, and a food logged from
          a saved one what a serving of that holds, times the servings. An amount sent with it stands in place of that one, for that
          entry alone. A count by another word is never multiplied by it.
add       an amount where there is none, or none known. One that has a figure stays as it is, an estimate too, and is handed back.
change    an amount written over. One sent with no figure leaves a figure as it is, unless it was said that none is known.
of_one    what 1 of each thing taken holds, by every name read as it. It was said for 1 by the word the thing has, such as tablet: of_each
          says what 1 by another word holds, and is the one place that does.
holds     what 1 of a thing holds, said after it was first taken: add or change, then fill. corrected: the same as a step of an edit.
fill      each earlier entry that has no figure takes one that came where none was known, with a label, a join or an undo. A figure in
          place of another counts from then on, and no earlier entry moves.
planned   what change would write, worked out and not written: for an edit of more than the amounts, whose one version is its own.
moved     what each figure of an entry says once there is more or less of the same, for an edit of how much there was.
load      each amount of the live entries of some days, food and what was taken alike. The one read of them. A count said in the unit a
          thing is kept in is an amount of it too: counted.
totals    what they come to, a thing.
added     what a day had of one thing before some of its entries, and what those add.
tracked   by_day of each thing the person tracks.
by_day    what one thing comes to each day, from what was taken alone or from food too, and which of those days no average counts.
of_days   the same of a thing that is tracked, each day by what counted on it: food, or not, could change under a target.
count_by_day  how many of a thing were taken or done each day.

What holds an amount is a food eaten, one time a thing was taken, a saved food or a thing. Of the first two it is for the whole
entry, of the last two for 1 of it, and only the first two are ever added up. Two things that were joined are one here.

The writers work in the caller's transaction, under the person's lock. Each gives (a Wrote, None) or (None, an error of
rules.error), and an error has written nothing, a new thing included. add and change keep the entry as it stood and move it to its
next revision once, however many they write, and not at all where they write none."""
import dataclasses
from collections.abc import Callable, Iterable, Mapping
from datetime import date, timedelta
from decimal import Decimal
from itertools import batched
from math import isclose
from types import MappingProxyType
from typing import NamedTuple

from sqlalchemy import and_, func, or_, select

from app import day_rules, fitness_store, formatting, metrics, pieces, rules, users, whole
from app.fitness_store import FoodLog, FoodSaved, PlanChange, PlanGoal
from app.models import User
from app.services import common, days, things
from app.thing_store import SAID, Amount, Tally, Thing, ThingName, amounts_of, link, replace, replace_each, said
from migrations.things_v1 import MOST, SOURCES

NONE = "none"  # the source of an amount nobody knows
KNOWN_FROM = tuple(source for source in SOURCES if source != NONE)
SAID_SO = "said"  # the source of one the person said
ESTIMATED = ("web", "estimate")  # the sources a sum counts as estimated
# What each number of a call is, for whoever sends it again.
ASKED = {"amount": " as a number alone, such as 200.", "per": ", how many the label's amount is for, such as 2.",
         "count": ", how many they took, such as 2.", "one_is": ", how many of the unit it is kept in 1 of this unit is, such as 28.35."}
COUNT_MOST = 1_000_000  # of a thing in one entry: what the table of entries takes (migrations/shapes_v1.py)
NOT_ALL_KNOWN = "not every amount known"  # why a day is in no average of a thing, beside the whys of day_rules
# What is added up, a thing that happened on a day, and what each is called: its own words, or the thing that was taken.
ENTRIES = {FoodLog: FoodLog.description, Tally: Tally.thing_id}
AMOUNTS_MOST = 150  # on one entry or thing
ROWS_AT_ONCE = 1_000  # entries that one statement reads or fills
# What a food keeps in columns of its own, by the words people use and by those of a label: energy, and the total of each. Here and
# not in pieces, where energy may be how somebody feels. {what it is called: its column}.
_COLUMNS = {"kcal": ("energy", *pieces.SIDES["calories"]),
            **{f"{name}_g": (f"{name}_g", name, *pieces.ALSO.get(name, ())) for name in pieces.SEVERAL["macros"]}}
KEPT = {rules.words_key(said): column for column, words in _COLUMNS.items() for word in words for said in (word, f"total {word}")}


class Told(NamedTuple):
    """One amount as it was said: a name, and the figure on the label or from wherever it came. per: how many the figure is for,
    as in 200 mg per 2. None: for 1 of what is taken, and for the whole portion of a food. one_is: how many of the unit the thing is kept
    in 1 of this unit is, read only where Spotter cannot turn the one into the other."""
    name: str
    source: str
    value: float | None = None
    unit: str | None = None
    per: float | None = None
    one_is: float | None = None


HOLDS = ("name", "amount", "unit", "one_is", "from")  # the fields of one amount in a call


class Wrote(NamedTuple):
    """written: the things whose amount was written. kept: the amounts that had a figure and stay. elsewhere: the names that are
    columns of a food, and are not kept here."""
    written: list[Thing]
    kept: list[Amount]
    elsewhere: list[str]


class Plan(NamedTuple):
    """gone: the amounts that go off the row. new: what each that comes on says (SAID). wrote: the same as an answer needs it.
    stated: the figures that stay though there is more or less of the entry, as they were said of it."""
    gone: list[Amount]
    new: list[dict]
    wrote: Wrote
    stated: list[Amount] = []


# ---------------------------------------------------------------- writing

def number(value, field: str, name: str | None = None, *, above: bool = False) -> tuple[float | None, dict | None]:
    """A number the database takes, as it was sent. field: its name in the call, one of ASKED. name: of the thing it is of. above: 0
    is refused too."""
    held, limit = rules.to_float(value), COUNT_MOST if field == "count" else MOST
    if held is None or not 0 <= held <= limit or above and held == 0:
        most = formatting.show(limit, "count")
        ends = f"from 0 to {most}" if not above else f"up to {most}" if held is not None and held > limit else "above 0"
        at = "" if name is None else f"{rules.quote(name)}: "
        return None, rules.error("out_of_range", f"{at}{field} '{rules.as_sent(value)}' is not a number {ends}.",
                                 f"{things.WROTE_NOTHING} Send {field}{ASKED[field]}")
    return held, None


def of_a_food(name) -> bool:
    """Whether a name is of a number that a food keeps in a column of its own."""
    return rules.words_key(name) in KEPT


def sent(holds, per=None) -> tuple[list[Told], list[dict]]:
    """(the amounts of a call, its errors). holds: a list of {name, amount, unit, one_is, from}, as text of a list too. per: how many every
    figure is for. A figure with no mark is an estimate, and one that is not there is not known, whatever its mark. A wrong amount
    or per is refused here, so also where nothing is worked out with it. one_is is read only where it is needed."""
    held, per = common.listed(holds), per if common.sent(per) else None
    held = [] if held is None else held
    if not isinstance(held, list) or not all(isinstance(one, dict) for one in held):
        return [], [rules.error("invalid_field", "holds is not a list.",
                                f"{things.WROTE_NOTHING} Send holds as a list: name, amount, unit and from for each thing.")]
    told, errors = [], []
    for one in held:
        unknown = [field for field in one if field not in HOLDS]
        errors += [rules.error("invalid_field", f"'{rules.quote(unknown[0])}' is not a field of holds.",
                               f"{things.WROTE_NOTHING} For each thing send {formatting.joined(HOLDS)}.")] if unknown else []
        name, err = things.line(one.get("name"), "name", "holds")
        errors += [err] if err else []
        value = one.get("amount") if common.sent(one.get("amount")) else None
        source = str(one["from"]).strip().casefold() if common.sent(one.get("from")) else "estimate"
        told.append(Told(name or "", source, value, one.get("unit"), per, one.get("one_is") if common.sent(one.get("one_is")) else None))
    numbers = [*((one.value, "amount", one.name) for one in told), (per, "per", told[0].name if told else None)]
    errors += [err for value, field, name in numbers if value is not None
               for err in [number(value, field, name, above=field == "per")[1]] if err]
    return told, errors


def there_already(s, row, told: Iterable[Told], kept: Iterable[Amount], kind: str, called: str) -> dict | None:
    """The refusal of a figure sent to be added where there is one, or None: only an edit writes over. kept: a Wrote's. kind and
    called: the row's, as a call and the person name it."""
    roots = things.roots(s, row.user_id)
    figures = {things.named(s, row.user_id, one.name, things.SUBSTANCE) for one in told if one.value is not None and not of_a_food(one.name)}
    sent_again = {roots[thing.id] for thing in figures if thing is not None}
    held = [one for one in kept if roots[one.thing_id] in sent_again]
    if not held:
        return None
    said = [f"{formatting.amount(one.value, of.unit)} {rules.quote(of.name)}" for one in held for of in [s.get(Thing, roots[one.thing_id])]]
    return rules.error("already_known", f"{rules.quote(called)} (id {row.id}) already holds {formatting.joined(said)}.",
                       f"{things.WROTE_NOTHING} Only if the person gave a different amount: edit_entry, kind {kind}, entry_id {row.id}, "
                       f"revision {row.revision}, with the new amount in holds.", entry_id=row.id)


def _times(row, told: Told, count: float | None) -> tuple[float | None, float]:
    """(how many a figure is for, how many of those there were). Something taken has its own count where no other is given, and a thing
    or a serving of a saved food is always 1."""
    count = 1 if isinstance(row, (Thing, FoodSaved)) else count if count is not None else row.value if isinstance(row, Tally) else 1
    return (1 if told.per is None and not isinstance(row, FoodLog) else told.per), count


def _too_much(name: str, figure: float, unit: str, count: float, word: str) -> dict:
    return rules.error("out_of_range", f"{rules.quote(name)}: amount '{formatting.amount(figure, unit)}' is more than the "
                       f"{formatting.amount(count, word)} it is in.",
                       f"{things.WROTE_NOTHING} Send how much all of it holds, or send form, the word for 1 that holds this, such as tablet.")


def _known(s, told: Told, of: Thing, row, count: float | None, word: str | None, whole: bool) -> tuple[dict | None, dict | None]:
    """The columns of a figure: its value in the unit of what it is of, and the figure as it was said. word: what one of the row is counted by.
    whole: whether the figures sent are of all of it (for_one). There a count of that thing itself is the amount."""
    unit = of.unit
    figure, err = number(told.value, "amount", told.name)
    per, count = _times(row, told, count)
    per, wrong = (None, None) if per is None else number(per, "per", told.name, above=True)
    if err or wrong:
        return None, err or wrong
    words, no_unit = things.amount_unit(told.unit, told.name)
    held, err = (None, no_unit) if no_unit else things.in_unit(figure, words, unit)
    if err and not no_unit and told.one_is is not None:
        one_is, err = number(told.one_is, "one_is", told.name, above=True)
        if err:
            return None, err
        held = Decimal(str(figure)) * Decimal(str(one_is))
    if err:
        return None, err if no_unit else {
            **err, "message": f"{rules.quote(told.name)} is kept in {rules.quote(unit)}. {err['message']}",
            "fix": f"{things.WROTE_NOTHING} Send the amount as it was given again, with one_is: how many {rules.quote(unit)} 1 "
                   f"{rules.quote(words)} of {rules.quote(told.name)} is. Spotter works it out. If you do not know it, ask for the amount "
                   f"in {rules.quote(unit)}."}
    as_said = dict(said_value=figure, said_unit=words, said_per=told.per)
    if whole:
        roots = things.roots(s, row.user_id)
        itself = counted_as(s, s.get(Thing, roots[row.thing_id]), word) if isinstance(row, Tally) else None
        most = things.in_unit(count, word, words)[0]
        if itself is not None and itself.id == roots[of.id]:
            held, as_said = Decimal(str(_come_to(count, word, unit))), dict(said_value=1, said_unit=word, said_per=None)
        elif most is not None and Decimal(str(figure)) > most:
            return None, _too_much(told.name, figure, words, count, word)
        else:
            as_said["said_per"] = count
    elif per is not None:
        held = held / Decimal(str(per)) * Decimal(str(count))
    value, err = number(float(held), "amount", told.name)
    return (None, err) if err else (dict(value=value, **as_said), None)


class Beside(NamedTuple):
    """The names of the figures sent beside a row: others than the one it holds, and those it holds none for."""
    others: list[str]
    lacks: list[str]


def beside(s, row, told: Iterable[Told], count: float | None = None) -> Beside:
    """What a repeat brings that the row does not hold. count: as first takes it."""
    roots, told, word = things.roots(s, row.user_id), list(told), _word_of(row)
    held = {roots[one.thing_id]: one.value for one in amounts_of(s, [row])[row.id] if one.value is not None}
    others, lacks = [], []
    for one in (one for one in told if one.value is not None and not of_a_food(one.name)):
        thing = things.named(s, row.user_id, one.name, things.SUBSTANCE)
        if thing is None or roots[thing.id] not in held:
            lacks.append(one.name)
            continue
        figure, err = _known(s, one, thing, row, count, word, not for_one(told, word))
        if err is not None or not isclose(figure["value"], held[roots[thing.id]]):
            others.append(one.name)
    return Beside(others, lacks)


def answered(s, row, told: Iterable[Told]) -> set[int]:
    """What these say a figure of, or that none is known, by the id of the thing each is read as."""
    named = [things.named(s, row.user_id, one.name, things.SUBSTANCE) for one in told if says(one)]
    roots = things.roots(s, row.user_id)
    return {roots[thing.id] for thing in named if thing is not None}


def _worked_out(s, row, told: Told, count: float | None, word: str | None, whole: bool) -> tuple[tuple[Thing, dict] | None, dict | None]:
    """The thing an amount is of, made where the person has none of that name, and the columns of the amount. One with no value is
    not known, whatever its source was said to be."""
    at = rules.quote(told.name)
    source = NONE if told.value is None else told.source
    if source not in SOURCES:
        return None, rules.error("invalid_field", f"{at}: from '{rules.quote(told.source)}' is not one of {', '.join(SOURCES)}.",
                                 f"{things.WROTE_NOTHING} Send from as one of them.")
    if source == NONE and told.value is not None:
        return None, rules.error("invalid_field", f"{at}: an amount came with from: {NONE}, which means not known.",
                                 f"{things.WROTE_NOTHING} Send the amount with from ({', '.join(KNOWN_FROM[:-1])} or "
                                 f"{KNOWN_FROM[-1]}), or from: {NONE} with no amount.")
    thing = things.named(s, row.user_id, told.name, things.SUBSTANCE)
    if thing is None:
        thing, err = things.make(s, row.user_id, told.name, things.SUBSTANCE, told.unit)
        if err:
            return None, err
    figure, err = ({}, None) if told.value is None else _known(s, told, thing, row, count, word, whole)
    return (None, err) if err else ((thing, {**dict.fromkeys(SAID), "thing_id": thing.id, "source": source, **figure}), None)


def says(one: Told) -> bool:
    """Whether what was sent is an answer, a figure or that none is known, and not a name alone."""
    return one.value is not None or one.source == NONE


def _planned(s, row, told: Iterable[Told], count: float | None, over: bool, anew: bool = False,
             moves: Mapping[int, dict | None] = MappingProxyType({}), word: str | None = None) -> tuple[Plan | None, dict | None]:
    """What a write would do, with each new thing made. over: whether a figure is replaced, by another or by word that none is known.
    No figure alone never replaces one: it may be only a field nobody filled in. anew: the row holds what is sent and nothing else.
    moves: what else becomes of a figure that nothing sent replaces (moved). word: what one of the row is counted by once it is written."""
    kept, elsewhere, sent, told = [], [], [], list(told)
    whole = not for_one(told, word)
    if isinstance(row, Thing) and row.sort != things.OWN:
        return None, rules.error("cannot_hold", f"{rules.quote(row.name)} is what a food or a pill holds, so it holds nothing itself.",
                                 f"{things.WROTE_NOTHING} Put holds on the food or on what they took.")
    _, err = (None, None) if count is None else number(count, "count")
    if err:
        return None, err
    for one in told:
        if of_a_food(one.name):
            elsewhere.append(one.name)
            continue
        found, err = _worked_out(s, row, one, count, word, whole)
        if err:
            return None, err
        sent.append((*found, over and says(one)))
    roots = things.roots(s, row.user_id)
    two = things.twice(roots, [thing.id for thing, *_ in sent])
    if two:
        return None, rules.error("sent_twice", f"{rules.quote(s.get(Thing, two[1]).name)} was sent twice for one entry.",
                                 f"{things.WROTE_NOTHING} Send it once. Add the amounts only if they are separate parts of the total.")
    new = {roots[thing.id]: (thing, columns, replaces) for thing, columns, replaces in sent}
    held: dict[int, list[Amount]] = {}
    for amount in amounts_of(s, [row])[row.id]:
        held.setdefault(roots[amount.thing_id], []).append(amount)
    leaves = [amount for root in held if anew and root not in new for amount in held[root]]
    still = [amount for root in held if not (root in new and new[root][2]) for amount in held[root] if amount.id in moves]
    moving = [amount for amount in still if moves[amount.id] is not None]
    comes = [columns for at, columns in moves.items() if at < 0 and roots[-at] not in new]
    if len(held.keys() | new.keys()) > AMOUNTS_MOST:
        return None, rules.error("too_many_amounts", f"One entry holds {AMOUNTS_MOST} amounts at most.",
                                 f"{things.WROTE_NOTHING} Send fewer.")
    for root in [*new]:
        there, (_, columns, replaces) = held.get(root, []), new[root]
        known = [amount for amount in there if amount.value is not None]
        if known and not replaces and not anew:
            kept += known
            del new[root]
        elif [said(amount) for amount in known] == [columns] or there and not known and columns["value"] is None:
            del new[root]  # it says so already
    kept = [amount for amount in kept if amount.id not in moves]
    # What is written takes the place of the figure that stands and of its own name's: another name joined to it stays not known.
    gives_way = [amount for root, (thing, *_) in new.items() for amount in held.get(root, [])
                 if anew or amount.value is not None or amount.thing_id == thing.id]
    return Plan([*leaves, *moving, *gives_way],
                [*(moves[amount.id] for amount in moving), *comes, *(columns for _, columns, _ in new.values())],
                Wrote([thing for thing, *_ in new.values()], kept, elsewhere), [amount for amount in still if moves[amount.id] is None]), None


def _word_of(row) -> str | None:
    """What one of a row is counted by, where it is something taken."""
    return row.word if isinstance(row, Tally) else row.unit if isinstance(row, Thing) else None


def _write(s, row, told: Iterable[Told], count: float | None, by: str | None, over: bool, anew: bool = False,
           word: str | None = None) -> tuple[Wrote | None, dict | None]:
    """The one writer. by: who, for an entry that was there before, and None for a new one. word: a thing's own from now on, in the one
    version of the call, '' for none, and None where it stays."""
    now = _word_of(row) if word is None else things.one_unit(word) or None
    plan, err = _planned(s, row, told, count, over, anew, word=now)
    if err:
        return None, err
    if plan.new or now != _word_of(row):
        if by is not None:
            common.keep_version(s, row, by, of_amounts=True)
        if now != _word_of(row):
            things.counted_by(s, row, now)
        replace(s, row, plan.gone, plan.new)
    return plan.wrote, None


def whole_or_none(s, write, *of_one) -> tuple:
    """All of a write or none of it."""
    point = s.begin_nested()
    out = write(s, *of_one)
    point.commit() if out[1] is None else point.rollback()
    return out


def first(s, row, told: Iterable[Told], *, count: float | None = None,
          like: tuple[FoodLog, float] | None = None) -> tuple[Wrote | None, dict | None]:
    """The amounts a new entry or thing comes with. count: how many of what a label's figure is per were eaten or taken. like: the
    earlier food it is some of, and how much of it."""
    return whole_or_none(s, _first, row, told, count, like)


def add(s, row, told: Iterable[Told], by: str, *, count: float | None = None) -> tuple[Wrote | None, dict | None]:
    return whole_or_none(s, _write, row, told, count, by, False)


def change(s, row, told: Iterable[Told], by: str, *, count: float | None = None) -> tuple[Wrote | None, dict | None]:
    return whole_or_none(s, _write, row, told, count, by, True)


def planned(s, row, told: Iterable[Told], *, count: float | None = None, anew: bool = False,
            moves: Mapping[int, dict | None] = MappingProxyType({}), word: str | None = None) -> tuple[Plan | None, dict | None]:
    return whole_or_none(s, _planned, row, told, count, True, anew, moves, word)


# ---------------------------------------------------------------- an entry, from what 1 of it holds

def for_one(told: Iterable[Told], word: str | None) -> bool:
    """Whether figures sent together are for 1 by this word, and not for all there was: 1 mg holds no more than 1 mg, so 200 mg sent with a
    count in mg are not what one of them holds."""
    if things.one_unit(word) not in things.MEASURED:
        return True
    each = [things.in_unit(rules.to_float(one.value) / (rules.to_float(one.per) or 1), one.unit, word)[0]
            for one in told if one.value is not None and not of_a_food(one.name)]
    return all(held is None or held <= 1 for held in each)


def misfit(s, thing: Thing) -> dict | None:
    """The refusal of a unit as the word for 1 of a thing where 1 of it cannot hold what is kept, or None."""
    held = [(s.get(Thing, one.thing_id), one) for one in amounts_of(s, [thing])[thing.id] if one.value is not None]
    return next((_too_much(of.name, one.value, of.unit, 1, thing.unit) for of, one in held
                 if not for_one([Told(of.name, one.source, one.value, of.unit)], thing.unit)), None)


def is_one(word: str | None, of: str | None) -> bool:
    """Whether 1 by a word is the 1 that a thing's figures were said for. of: the word the thing has. With none, any word for one is it, and a
    unit is not: 200 mg of a pill are not 200 pills."""
    return word is None or (things.same_word(word, of) if of else things.one_unit(word) not in things.MEASURED)


def _many(count: float, word: str | None, of: str | None) -> float | None:
    """How many by the word a figure was said for a count by another word is, 5 of 5,000 mg where it was for 1 g, or None."""
    return count if is_one(word, of) else _come_to(count, word, of) if word and of else None


def _said_of(s, one: Amount) -> str | None:
    """The word for the 1 that a thing's figure was said for."""
    return s.get(Thing, getattr(one, link(Thing))).unit


def _by(one: dict, many: float) -> dict:
    """The columns of a figure for 1, for many of it: said for as many as make the 1 it was said for."""
    return one if many == 1 else {**one, "value": float(Decimal(str(one["value"])) * Decimal(str(many))), "said_per": (one["said_per"] or 1) / many}


def _of_1(one: dict, of: str | None, word: str | None, itself: int | None, unit: str | None) -> dict:
    """What 1 by a word says of one thing: the figure for 1 of another where the word turns into that, or that amount itself where the count is of
    the thing itself (200 mg are 200 mg). Else it is not known, until the person says so."""
    many = None if one["value"] is None else _many(1, word, of)
    if many is not None:
        return _by(one, many)
    none = {**dict.fromkeys(SAID), "thing_id": one["thing_id"], "source": NONE}
    return none if itself is None else {**none, "source": SAID_SO, "value": _come_to(1, word, unit), "said_value": 1, "said_unit": word}


def of_each(s, thing: Thing, word: str | None, also: Iterable[int] = ()) -> list[dict]:
    """What 1 of a thing holds where one is counted by this word. also: what else is asked of, that the thing says nothing of."""
    roots = things.roots(s, thing.user_id)
    thing = s.get(Thing, roots[thing.id])
    itself = counted_as(s, thing, word) if word else None
    held = [(said(one), _said_of(s, one)) for one in of_one(s, thing.user_id, thing, word)[thing.id]]
    had = {roots[one["thing_id"]] for one, _ in held}
    held += [({"thing_id": each, "value": None}, None) for each in dict.fromkeys(also) if each not in had]
    return [_of_1(one, of, word, itself.id if itself is not None and roots[one["thing_id"]] == itself.id else None, itself and itself.unit)
            for one, of in held]


def can_be_its(told: Iterable[Told], word: str) -> bool:
    """Whether a word said with these can be a thing's own: a unit only with a figure for 1 of it."""
    return things.one_unit(word) not in things.MEASURED or any(
        one.value is not None and not of_a_food(one.name) for one in told) and for_one(told, word)


def takes_word(s, thing: Thing, told: Iterable[Told], word: str) -> bool:
    """Whether a time logged by a word makes it the thing's own: not where that would say what is known of one of another."""
    return can_be_its(told, word) and (thing.unit is None and is_one(word, None) or all(
        one.value is None for one in of_one(s, thing.user_id, thing)[thing.id]))


def learned(s, thing: Thing, told: Iterable[Told], word: str | None) -> list[Told]:
    """What the first time of a thing says that 1 of it holds. A figure of all there was says none, but for one beside a count of that thing
    itself: 200 mg sent with 200 mg are what one of it holds, whatever one is called."""
    if for_one(told, word):
        return [*told]
    itself, roots = counted_as(s, thing, word), things.roots(s, thing.user_id)
    of = {one: things.named(s, thing.user_id, one.name, things.SUBSTANCE) for one in told}
    return [one if itself is not None and of[one] is not None and roots[of[one].id] == itself.id else one._replace(value=None, source=NONE)
            for one in told]


def _copied(s, one: dict, count: float) -> tuple[dict | None, dict | None]:
    """What an entry of count says, by what 1 of it holds. Its mark and the figure as it was said stay."""
    if one["value"] is None:
        return one, None
    value, err = number(float(Decimal(str(one["value"])) * Decimal(str(count))), "amount", s.get(Thing, one["thing_id"]).name)
    return (None, err) if err else ({**one, "value": value}, None)


def _all_copied(s, held: Iterable[dict], count: float) -> tuple[list[dict] | None, dict | None]:
    out = [_copied(s, one, count) for one in held]
    err = next((err for _, err in out if err), None)
    return (None, err) if err else ([columns for columns, _ in out], None)


def _made_of(s, row) -> tuple[list[dict], float] | None:
    """(what 1 of what an entry is some of holds, how many of it there are), or None for a food of its own."""
    if isinstance(row, Tally):
        return of_each(s, s.get(Thing, row.thing_id), row.word), row.value
    if isinstance(row, FoodLog) and row.saved_food_id is not None:
        return [said(one) for one in amounts_of(s, [s.get(FoodSaved, row.saved_food_id)])[row.saved_food_id]], row.servings
    return None


def _of_the_whole(s, was: FoodLog, much: float, columns: dict) -> dict:
    """What is copied from an earlier food, where its figure was said of all there was then: it is said of that many servings or
    grams, or, of a food with neither, worked out for what there is now."""
    if columns["value"] is None or columns["said_per"] is not None or much == 1:
        return columns
    there = was.servings or was.grams
    return {**columns, **({"said_per": there} if there else {
        "said_value": columns["value"], "said_unit": s.get(Thing, columns["thing_id"]).unit})}


def _first(s, row, told: Iterable[Told], count: float | None, like: tuple[FoodLog, float] | None) -> tuple[Wrote | None, dict | None]:
    made_of = ([said(one) for one in amounts_of(s, [like[0]])[like[0].id]], like[1]) if like else _made_of(s, row)
    if made_of is not None:
        new, err = _all_copied(s, *made_of)
        if err:
            return None, err
        if like:
            new = [_of_the_whole(s, *like, columns) for columns in new]
        elif isinstance(row, FoodLog):  # on a food no per is the whole of it, and these figures are for 1 serving
            new = [{**columns, "said_per": columns["said_per"] or 1} if columns["value"] is not None else columns for columns in new]
        replace(s, row, [], new)
    return _write(s, row, told, count, None, made_of is not None) if told else (Wrote([], [], []), None)


def _of_all_of_it(row, amount: Amount) -> bool:
    """Whether the person stated a figure of the whole of a food, as no label and no serving of it has one."""
    return isinstance(row, FoodLog) and amount.source == SAID_SO and amount.said_per is None


def moved(s, row, was: float, now: float, word: str | None = None) -> tuple[dict[int, dict | None] | None, dict | None]:
    """{the id of each figure of an entry: what it says for now of what there was, or None where it stays}, and below 0 the id of each thing it
    had nothing of. What the person stated of the whole of what there was stays. Each other one goes by itself, whatever else the entry says:
    one that is still what 1 of it holds is worked out from that again, and any other by how much the count moved. word: of something taken,
    the one it is counted by from now on. By one that the old does not turn into, a figure goes by what 1 of that holds."""
    made_of, roots, out = _made_of(s, row), things.roots(s, row.user_id), {}
    by_root = lambda held: {roots[one["thing_id"]]: one for one in held}  # noqa: E731
    one_holds, held, anew, step = {} if made_of is None else by_root(made_of[0]), amounts_of(s, [row])[row.id], None, 1
    if isinstance(row, Tally) and word != row.word:
        thing = s.get(Thing, roots[row.thing_id])
        anew = by_root(of_each(s, thing, word, [roots[amount.thing_id] for amount in held]))
        step = _many(1, word, row.word or thing.unit)
        lacks = anew.keys() - {roots[amount.thing_id] for amount in held}
        comes, err = _all_copied(s, [anew[at] for at in lacks], now)
        if err:
            return None, err
        out = {-at: one for at, one in zip(lacks, comes)}
    for amount in held:
        one, new = one_holds.get(roots[amount.thing_id], {}).get("value"), anew and anew[roots[amount.thing_id]]
        again = one is None if amount.value is None else one is not None and isclose(one * was, amount.value)
        if new and (again or amount.value is None or step is None and (was != now or new["said_unit"] == word)):
            out[amount.id], err = _copied(s, {**new, "thing_id": amount.thing_id}, now)
            if err:
                return None, err
            continue
        if amount.value is None or step is None or was == now and step == 1:
            continue
        if _of_all_of_it(row, amount) or not (again or was):
            out[amount.id] = None
            continue
        held_by = Decimal(str(one)) if again else Decimal(str(amount.value)) / Decimal(str(was))
        value, err = number(float(held_by * Decimal(str(now)) * Decimal(str(step))), "amount", s.get(Thing, amount.thing_id).name)
        if err:
            return None, err
        said_per = was if amount.said_per is None and isinstance(row, FoodLog) else amount.said_per  # it was said of the whole, as it was
        out[amount.id] = {**said(amount), "value": value, "said_per": said_per if step == 1 else (said_per or 1) / step}
    return out, None


def _known_of(roots: dict[int, int], held: Iterable[Amount]) -> set[int]:
    """What these amounts have a figure for."""
    return {roots[one.thing_id] for one in held if one.value is not None}


def _by_names(s, user_id: int, group: Thing | None, word: str | None) -> tuple[dict[int, int], list[Thing]]:
    """(things.roots, each thing taken, as of_one reads them: one whose word this turns into first, then the one they are read as)."""
    roots = things.roots(s, user_id)
    names = select(Thing).where(Thing.user_id == user_id, Thing.sort == things.OWN)
    if group is not None:
        names = names.where(Thing.id.in_([each for each, root in roots.items() if root == roots[group.id]]))
    return roots, sorted(s.scalars(names), key=lambda row: (_many(1, word, row.unit) is None, roots[row.id] != row.id, row.id))


def of_one(s, user_id: int, group: Thing | None = None, word: str | None = None) -> dict[int, list[Amount]]:
    """{each thing taken: what 1 of it holds}: what any name read as it holds, the one they are read as first, so a figure beside
    another gives way to that one's. group: only what is read as this one. word: how one is counted, and a figure said for that comes first."""
    roots, rows = _by_names(s, user_id, group, word)
    held, out = amounts_of(s, rows), {roots[row.id]: {} for row in rows}
    for row in rows:
        ours = out[roots[row.id]]
        known = _known_of(roots, ours.values())
        ours |= {one.thing_id: one for one in held[row.id]
                 if roots[one.thing_id] not in known and (one.value is not None or one.thing_id not in ours)}
    return {row.id: list(out[roots[row.id]].values()) for row in rows}


Figures = dict[int, dict[tuple[str | None, int], float]]


def figures_of_one(s, user_id: int, group: Thing | None = None) -> Figures:
    """{each thing taken: {(the word for 1, each thing 1 by it has a figure for): that figure}}, by every name read as it, the one they are read
    as first."""
    roots, rows = _by_names(s, user_id, group, None)
    held, out = amounts_of(s, rows), {roots[row.id]: {} for row in rows}
    for row in rows:
        for one in held[row.id]:
            if one.value is not None:
                out[roots[row.id]].setdefault((row.unit, one.thing_id), one.value)
    return {row.id: out[roots[row.id]] for row in rows}


def _fill(s, thing: Thing, had: set[tuple], has: set[tuple], roots: dict[int, int], by: str, filled_on: list[date]) -> tuple[int | None, dict | None]:
    """Each live entry under one name with no figure for a thing takes what 1 by its word holds, where that was not known before, and its
    day goes on filled_on. had, has: (the word for 1, a thing as it is read) of each figure, before and now. How many did."""
    filled, by_word = 0, {}
    entries = s.scalars(select(Tally).where(Tally.user_id == thing.user_id, Tally.deleted_at.is_(None), Tally.thing_id == thing.id)
                        .order_by(Tally.id)).all()
    for word in {row.word for row in entries}:
        before, now = ({at for of, at in some if _many(1, word, of) is not None} for some in (had, has))
        by_word[word] = [one for one in (of_each(s, thing, word) if now - before else ()) if roots[one["thing_id"]] in now - before]
    for rows in batched([row for row in entries if by_word[row.word]], ROWS_AT_ONCE):
        held, changes = amounts_of(s, rows), []
        for row in rows:
            known = _known_of(roots, held[row.id])
            lacks = {one["thing_id"]: one for one in by_word[row.word] if roots[one["thing_id"]] not in known}
            new, err = _all_copied(s, lacks.values(), row.value)
            if err:
                return None, err
            if new:
                changes.append((row, [one for one in held[row.id] if one.thing_id in lacks], new))
        common.keep_versions(s, [row for row, *_ in changes], by, of_amounts=True)
        replace_each(s, changes)
        filled_on += [row.date for row, *_ in changes]
        filled += len(changes)
    return filled, None


def fill(s, user_id: int, before: Figures, by: str, group: Thing | None = None,
         filled_on: list[date] | None = None) -> tuple[int | None, dict | None]:
    """Whatever brought it, a label, a word, a join or an undo: where 1 of a thing by a word has a figure it had not, each earlier entry by that
    word with none takes it. before: figures_of_one, from the start of the change. How many entries did, and filled_on, when it is given,
    gets the day of each."""
    roots, filled, filled_on = things.roots(s, user_id), 0, [] if filled_on is None else filled_on
    for thing_id, figures in figures_of_one(s, user_id, group).items():
        had, has = ({(word, roots[at]) for word, at in some} for some in (before.get(thing_id, ()), figures))
        count, err = _fill(s, s.get(Thing, thing_id), had, has, roots, by, filled_on) if has - had else (0, None)
        if err:
            return None, err
        filled += count
    return filled, None


def _holds(s, thing: Thing, told: Iterable[Told], by: str, over: bool, filled_on: list[date] | None, word: str | None) -> tuple[tuple[Wrote, int] | None, dict | None]:
    before, anew = figures_of_one(s, thing.user_id, thing), bool(word and told) and not is_one(word, thing.unit)
    out, err = _write(s, thing, told, 1, by, over or anew, anew, word)
    filled, err = (None, err) if err else fill(s, thing.user_id, before, by, thing, filled_on)
    return (None, err) if err else ((out, filled), None)


def holds(s, thing: Thing, told: Iterable[Told], by: str, *, over: bool = False,
          filled_on: list[date] | None = None, word: str | None = None) -> tuple[tuple[Wrote, int] | None, dict | None]:
    """((what was written of the thing, how many earlier entries took a figure), None). over: as change, and else as add. filled_on: as fill
    has it. word: for one of what it was said, as _write has it: by another than the thing had, both it and what was said for it go."""
    return whole_or_none(s, _holds, thing, told, by, over, filled_on, word)


def corrected(s, thing: Thing, told: Iterable[Told]) -> tuple[Wrote | None, dict | None]:
    """What 1 of a thing holds, as one step of an edit, which keeps the version and fills once all its steps are done."""
    return whole_or_none(s, _write, thing, told, 1, None, True)


# ---------------------------------------------------------------- reading

class Entries(NamedTuple):
    """count: the live entries of a thing. hold: whether any of them holds something."""
    count: int
    hold: bool


def entries_of(s, thing: Thing) -> Entries:
    """The live entries that hold a thing, a count that is an amount of it among them (counted), or for what is taken its own: before any join."""
    if thing.sort == things.OWN:
        mine = select(Tally.id).where(Tally.user_id == thing.user_id, Tally.thing_id == thing.id, Tally.deleted_at.is_(None))
        some = s.scalar(select(Amount.id).where(Amount.user_id == thing.user_id, getattr(Amount, link(Tally)).in_(mine)).limit(1))
        return Entries(s.scalar(select(func.count()).select_from(mine.subquery())), some is not None)
    count = sum(s.scalar(select(func.count()).select_from(Amount).join(model, and_(
        model.user_id == Amount.user_id, model.id == getattr(Amount, link(model)))).where(
        Amount.user_id == thing.user_id, Amount.thing_id == thing.id, model.deleted_at.is_(None))) for model in ENTRIES)
    every = {each.id: each for each in s.scalars(select(Thing).where(Thing.user_id == thing.user_id))}
    user = s.get(User, thing.user_id)
    said = counted(s, user, None, None, users.today_for(user), every, {each: each for each in every})
    count += sum(row["thing"] == thing.name for row in said)
    return Entries(count, count > 0)


def unused(s, thing: Thing) -> bool:
    """Whether nothing was ever logged of a thing, nothing holds it, it holds nothing, and no other is read with it."""
    return not (entries_of(s, thing).count or [*things.joined_to(s, thing)] != [thing.id]
                or s.scalar(select(Tally.id).where(Tally.user_id == thing.user_id, Tally.thing_id == thing.id).limit(1))
                or s.scalar(select(Amount.id).where(Amount.user_id == thing.user_id, or_(
                    Amount.thing_id == thing.id, getattr(Amount, link(Thing)) == thing.id)).limit(1)))


def with_figure(s, thing: Thing, of: Iterable[int]) -> int:
    """How many live entries of something taken, under its name or one joined to it, have a figure of their own for any of these things,
    by their ids."""
    roots, same = things.roots(s, thing.user_id), things.joined_to(s, thing)
    ends = {roots[each] for each in of}
    wanted = [each for each, root in roots.items() if root in ends]
    return s.scalar(select(func.count(Tally.id.distinct())).join(Amount, and_(
        Amount.user_id == Tally.user_id, getattr(Amount, link(Tally)) == Tally.id)).where(
        Tally.user_id == thing.user_id, Tally.deleted_at.is_(None), Tally.thing_id.in_(same), Amount.thing_id.in_(wanted),
        Amount.value.is_not(None)))


def _between(model, user_id: int, first_: date | None, last: date | None, today: date) -> tuple:
    """A person's live entries of some days, both ends taken. One dated after today is today's."""
    return (model.user_id == user_id, model.deleted_at.is_(None), *((model.date >= first_,) if first_ is not None else ()),
            *((model.date <= last,) if last is not None and last < today else ()))


def _kept(s, user, today: date, key: tuple, read):
    from app.services import fields  # here: its areas load what is read from modules such as this one
    return fields.kept(s, user, today, ("amounts", *key), read)


def _roots(s, user, today: date) -> Mapping[int, int]:
    """things.roots, read once for an answer, however many things it is about."""
    return _kept(s, user, today, ("roots",), lambda: things.roots(s, user.id))


def _same(s, user, thing: Thing, today: date) -> set[int]:
    """Every thing that is read as this one, by their ids, itself too."""
    return {each for each, root in _roots(s, user, today).items() if root == thing.id}


def _come_to(count, word, unit) -> float | None:
    """What a count in a word is in the unit a thing is kept in, or None where it says nothing of it."""
    turned, _ = (count, None) if things.same_word(word, unit) else things.in_unit(count, word, unit)
    return None if turned is None else float(turned)


def _kept_by_name(s, user_id: int, roots: Mapping[int, int]) -> dict[int, set[int]]:
    """{each thing that is taken or done: what is kept by a name of it}, by the ids of what they are read as."""
    by_name = {sort: {} for sort in things.SORTS}
    for thing_id, sort, key in s.execute(select(ThingName.thing_id, ThingName.sort, ThingName.name_key).where(ThingName.user_id == user_id)):
        by_name[sort].setdefault(key, set()).add(roots[thing_id])
    of: dict[int, set[int]] = {}
    for key, own in by_name[things.OWN].items():
        for thing_id in own:
            of.setdefault(thing_id, set()).update(by_name[things.SUBSTANCE].get(key, ()))
    return of


def counted_as(s, thing: Thing, word: str) -> Thing | None:
    """What a count of a thing they take or do is an amount of, as counted has it, or None."""
    kept = (s.get(Thing, id_) for id_ in sorted(_kept_by_name(s, thing.user_id, things.roots(s, thing.user_id)).get(thing.id, ())))
    return next((one for one in kept if one.deleted_at is None and _come_to(1, word, one.unit) is not None), None)


def unit_of(s, thing: Thing, word: str) -> str | None:
    """The unit a count of a thing is said in: the one it is kept in where the word is that same unit, so that it is said 1 way wherever it
    stands. Else the word, where Spotter measures with it. None where the word is no unit, but a thing."""
    kept = counted_as(s, thing, word)
    return kept.unit if kept is not None and things.same_word(word, kept.unit) else word if things.one_unit(word) in things.MEASURED else None


def counted(s, user, first_: date | None, last: date | None, today: date, every: Mapping[int, Thing], roots: Mapping[int, int]) -> list[dict]:
    """A count said in the unit a thing is kept in, or in one that turns into it, is an amount of that thing: load's rows of those, "10 min"
    and "half an hour" of what is kept in min. A count in any other unit says nothing of it, and neither does one of an entry that says itself what it holds of that thing.
    every: the things by their ids. A row of one that was deleted is here too: whoever adds up leaves it out. roots: things.roots."""
    of = _kept_by_name(s, user.id, roots)
    asked = [thing_id for thing_id, root in roots.items() if of.get(root)]
    if not asked:
        return []
    mine = (*_between(Tally, user.id, first_, last, today), Tally.thing_id.in_(asked))
    held = {(entry, roots[thing_id]) for entry, thing_id in s.execute(select(Tally.id, Amount.thing_id).join(Amount, and_(
        Amount.user_id == Tally.user_id, getattr(Amount, link(Tally)) == Tally.id)).where(*mine))}
    return [{"date": on, "id": entry, "kind": Tally.public_kind, "name": every[roots[thing_id]].name, "thing": every[each].name,
             "value": figure, "unit": every[each].unit, "source": SAID_SO, "said_value": 1, "said_unit": word, "said_per": None, "at": entry}
            for entry, on, thing_id, count, word in s.execute(select(Tally.id, Tally.date, Tally.thing_id, Tally.value, Tally.word).where(
                *mine, Tally.word.is_not(None)).order_by(Tally.id))
            for each in sorted(of[roots[thing_id]])
            if (entry, each) not in held and (figure := _come_to(count, word, every[each].unit)) is not None]


def load(s, user, first_: date | None, last: date | None, today: date | None = None) -> Iterable[Mapping]:
    """fields.Area's loader: a row for each amount of a live entry, by day, then as they were written. Not of a deleted thing."""
    today = today or users.today_for(user)

    def read():
        every = {thing.id: thing for thing in s.scalars(select(Thing).where(Thing.user_id == user.id))}
        roots, out = things.roots(s, user.id), []
        names = {thing_id: every[root].name for thing_id, root in roots.items()}
        for model, called in ENTRIES.items():
            found = [row for row in s.execute(
                select(Amount, model.date, model.id, called).join(model, and_(
                    model.user_id == Amount.user_id, model.id == getattr(Amount, link(model)))).where(
                    Amount.user_id == user.id, *_between(model, user.id, first_, last, today)).order_by(Amount.id))
                if every[row[0].thing_id].deleted_at is None]
            counts = {amount.id for amount in things.standing(roots, [amount for amount, *_ in found])}
            for amount, on, entry, name in found:
                if amount.id in counts:
                    thing = every[roots[amount.thing_id]]
                    out.append({"date": on, "id": entry, "kind": fitness_store.kind_of(model),
                                "name": names.get(name, name), "thing": thing.name,
                                "value": amount.value, "unit": thing.unit, "source": amount.source, "said_value": amount.said_value,
                                "said_unit": amount.said_unit, "said_per": amount.said_per, "at": amount.id})
        out.sort(key=lambda row: row["at"])
        gone = {thing.name for thing in every.values() if thing.sort == things.SUBSTANCE and thing.deleted_at is not None}
        said = [row for row in counted(s, user, first_, last, today, every, roots) if row["thing"] not in gone]
        return sorted(out + said, key=lambda row: row["date"])
    return _kept(s, user, today, ("rows", first_, last), read)


def _foods_by_day(s, user, first_: date | None, last: date | None, today: date) -> Mapping[date, int]:
    def read():
        out: dict[date, int] = {}
        for on, count in s.execute(select(FoodLog.date, func.count()).where(
                *_between(FoodLog, user.id, first_, last, today)).group_by(FoodLog.date)):
            day = metrics.on_or_before(on, today)
            out[day] = out.get(day, 0) + count
        return out
    return _kept(s, user, today, ("foods", first_, last), read)


def foods(s, user, first_: date | None, last: date | None, today: date | None = None) -> int:
    """How many foods were eaten on some days."""
    return sum(_foods_by_day(s, user, first_, last, today or users.today_for(user)).values())


class Total(NamedTuple):
    """held: the sum of a thing, out of the entries that say something of it. unsaid: how many foods beside them say nothing."""
    held: whole.Sum
    unsaid: int

    @property
    def every(self) -> whole.Sum:
        """The same with each food that says nothing of it as one more that is not known."""
        return dataclasses.replace(self.held, without=self.held.without + self.unsaid, of=self.held.of + self.unsaid)


def totals(rows: Iterable[Mapping], eaten: int) -> dict[str, Total]:
    """{each thing: what the rows of load come to}. eaten: how many foods there were on those days (foods)."""
    by: dict[str, list[Mapping]] = {}
    for row in rows:
        by.setdefault(row["thing"], []).append(row)
    food = fitness_store.kind_of(FoodLog)
    return {thing: Total(whole.added((row["value"], row["source"] in ESTIMATED) for row in held),
                         eaten - len({row["id"] for row in held if row["kind"] == food})) for thing, held in by.items()}


class ByDay(NamedTuple):
    """sums: {day: Total} of the days that have an entry the thing is asked of, in order. counted: the days no average counts, and
    why, and those of nothing eaten where food is asked."""
    sums: Mapping[date, Total]
    counted: days.Counted

    def average(self) -> tuple[float | None, float, int]:
        """(a day's average, how much of it is estimated, over how many days). With no day that counts it is None, never 0."""
        counts, _ = self.counted.split(self.sums)
        if not counts:
            return None, 0, 0
        held = whole.together(*(self.sums[day].held for day in counts if day in self.sums))
        return (held.value or 0) / len(counts), held.estimated / len(counts), len(counts)


def _asked(s, user, thing: Thing, first_: date, last: date, today: date, food: bool) -> tuple[str, list[Mapping]]:
    """(the name a thing is read by, the rows of load that count for it). food: as by_day has it."""
    name = s.get(Thing, _roots(s, user, today)[thing.id]).name
    return name, [row for row in load(s, user, first_, last, today)
                  if row["thing"] == name and (food or row["kind"] != fitness_store.kind_of(FoodLog))]


def tracked(s, user, first_: date, last: date, today: date) -> list[tuple[Thing, ByDay]]:
    """Each thing the person tracks by its days, from food too where they said so."""
    return [(thing, of_days(s, user, thing, first_, last, today)) for thing in things.tracked(s, user.id)]


def _counted_from(s, user, thing: Thing, today: date) -> list[tuple[date, bool]]:
    """(a day, whether food counts for a thing from then on), in order, of the changes that are dated (things.COUNTS). The first is
    what counted before any of them. A food is asked of no thing before the day that one can hold it (things.food_from)."""
    def read():
        return s.execute(select(PlanGoal.thing_id, PlanChange.on_date, PlanChange.old).join(PlanGoal, and_(
            PlanGoal.user_id == PlanChange.user_id, PlanGoal.id == PlanChange.entry_id)).where(
            PlanChange.user_id == user.id, PlanChange.kind == PlanGoal.public_kind, PlanChange.field == things.COUNTS).order_by(PlanChange.id.desc())).all()
    changes = _kept(s, user, today, (things.COUNTS,), read)
    mine = _same(s, user, thing, today) if changes else ()
    food, latest, since = thing.followed == things.IN_FOOD_TOO, date.max, {}
    for thing_id, day, was in changes:
        if thing_id in mine:
            latest = min(latest, metrics.on_or_before(day, today))
            since.setdefault(latest, food)  # of two on one day, the later
            food = was == things.IN_FOOD_TOO
    held = _kept(s, user, today, ("food from",), lambda: things.food_from(s, user.id, today)).get(_roots(s, user, today)[thing.id], date.max)
    said, out = {date.min: food} | since, []
    said.setdefault(held, said[max(day for day in said if day <= held)])
    for day, food in sorted(said.items()):
        if not out or (food and day >= held) != out[-1][1]:
            out.append((day, food and day >= held))
    return [(day, food) for day, food in out if day < date.max]


def in_food_on(s, user, thing: Thing, today: date) -> Callable[[date], bool]:
    """Whether food counts for a thing on a day."""
    since = _counted_from(s, user, thing, today)
    return lambda day: next(food for start, food in reversed(since) if start <= day)


def of_days(s, user, thing: Thing, first_: date, last: date, today: date) -> ByDay:
    return in_parts(s, user, thing, _counted_from(s, user, thing, today), first_, last, today)


def in_parts(s, user, thing: Thing, since: list[tuple[date, bool]], first_: date | None, last: date | None, today: date) -> ByDay:
    """by_day of days that food counts on for some and not for others. since: as _counted_from has it. first_, last: None is all there are."""
    parts = [by_day(s, user, thing, begin, end, today, food=food) for (start, food), after in zip(since, [*(day for day, _ in since[1:]), None])
             for begin, end in [(first_ if start <= (first_ or date.min) else start,
                                 last if after is None or last and last < after else after - timedelta(days=1))]
             if begin is None or end is None or begin <= end]
    if len(parts) == 1:
        return parts[0]
    return ByDay({day: total for part in parts for day, total in part.sums.items()}, days.Counted(
        frozenset().union(*(part.counted.nothing for part in parts)), {day: why for part in parts for day, why in part.counted.left.items()}))


def count_by_day(s, user, thing: Thing, first_: date, last: date, today: date) -> ByDay:
    """How many of a thing were taken or done, by every name read as it."""
    def read():
        return s.execute(select(Tally.thing_id, Tally.date, Tally.value).where(*_between(Tally, user.id, first_, last, today)).order_by(Tally.id)).all()
    held: dict[date, list] = {}
    mine = _same(s, user, thing, today)
    for thing_id, on, count in _kept(s, user, today, ("counts", first_, last), read):
        if thing_id in mine:
            held.setdefault(metrics.on_or_before(on, today), []).append((count, False))
    return ByDay({day: Total(whole.added(some), 0) for day, some in sorted(held.items())}, days.growing(s, user.id, first_, last, today))


def added(s, user, thing: Thing, on: date, new: list, today: date, together: tuple[date, date]) -> tuple[whole.Sum, whole.Sum]:
    """(what the day had of a tracked thing before some of its entries, what those add). Of none of them the second is of nothing.
    together: as measure.counted has it."""
    food, ids = in_food_on(s, user, thing, today)(on), {(fitness_store.kind_of(type(e)), e.id) for e in new}
    name, asked = _asked(s, user, thing, *together, today, food)
    day = metrics.on_or_before(on, today)
    rows = [row for row in asked if metrics.on_or_before(row["date"], today) == day]
    ate = len({key for key in ids if key[0] == fitness_store.kind_of(FoodLog)}) if food else 0
    mine = [row for row in rows if (row["kind"], row["id"]) in ids]
    parts = ([row for row in rows if row not in mine], _foods_by_day(s, user, *together, today).get(day, 0) - ate if food else 0), (mine, ate)
    was, now = (totals(some, eaten).get(name, Total(whole.Sum(), eaten)).every for some, eaten in parts)
    return was, now


def lacking(s, user, thing: Thing, on: date, eaten: Iterable[FoodLog], today: date) -> list[str]:
    """The names of those entries of a day that added counts as without: what says that it does not know the figure, then each food that
    says nothing of the thing. eaten: the foods of the day."""
    food, day, kind = in_food_on(s, user, thing, today)(on), metrics.on_or_before(on, today), fitness_store.kind_of(FoodLog)
    rows = [row for row in _asked(s, user, thing, on, on, today, food)[1] if metrics.on_or_before(row["date"], today) == day]
    says = {row["id"] for row in rows if row["kind"] == kind}
    return [row["name"] for row in rows if row["value"] is None] + [e.description for e in eaten if food and e.id not in says]


def by_day(s, user, thing: Thing, first_: date, last: date, today: date | None = None, *, food: bool) -> ByDay:
    """food: whether it is added up from food too. A day counts when each entry the thing is asked of has a figure for it: of what was
    taken those that hold it, of food every one. With food asked, the day's food has to be whole as well."""
    from app.services import fields  # here: its areas load what is read from modules such as this one
    today = today or users.today_for(user)
    name, asked = _asked(s, user, thing, first_, last, today, food)
    eaten = _foods_by_day(s, user, first_, last, today) if food else {}
    rows: dict[date, list[Mapping]] = {day: [] for day in eaten}
    for row in asked:
        rows.setdefault(metrics.on_or_before(row["date"], today), []).append(row)
    sums = {day: totals(rows[day], eaten.get(day, 0)).get(name, Total(whole.Sum(), eaten.get(day, 0))) for day in sorted(rows)}
    counted = fields.food_days(s, user.id, first_, last, today) if food else days.growing(s, user.id, first_, last, today)
    left = {day: NOT_ALL_KNOWN for day, total in sums.items() if total.held.without or total.unsaid}
    if food:
        left |= {day: day_rules.NOT_OVER if day == today else day_rules.NONE_LOGGED
                 for day in sums.keys() - eaten.keys() - counted.nothing}
    return ByDay(sums, days.Counted(counted.nothing, dict(sorted({**left, **counted.left}.items()))))
