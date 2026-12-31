"""Several entries in one call: log, edit_entry and restore_entry with items.

One call is one write: an item that is wrong refuses all of it. One that only waits for the person does not: the rest is
written. The parts, in the order a call meets them:

shape      what is wrong with the list itself, before anything is read: every fault in one refusal.
write      the call from its look-ups to its kept answer. A USDA food is looked up before the account's lock, never under
           it, for a call of several entries and for a single log (looked_up). A key sent again is answered before that.
run        under the lock, inside weight.atomic: the write limit asked once, then each item by the caller's own step, in
           a savepoint of its own, and the answer built from what stands when all are written.

Why run judges the end and not each step. A service answers for its own moment: a later item can take the place of what
an earlier one wrote, while both say they were written. So every entry an item wrote is looked at again at the end, and
one that is no longer live refuses the call. And an item refused at its turn may pass once another has moved out of its
way, whichever was sent first, so the refused ones are tried again for as long as a pass writes anything.

Weigh-ins run first: a cardio session's calories read the body weight. One far from the recent average is a question,
not a fault: it goes back to its savepoint, the rest is written, and all that wait make one question for the person
(weight.hold_all), judged against the final rows. A set far above everything lifted waits too (slips): its item writes
the rest of its sets, or nothing when no set is left or it is an edit, and all of the call that waits is one question, in held.

A log's item with something left out, and nothing else wrong, waits too (_left_out): a walk with no minutes, an estimate with no
portion. Its row says what is missing and how to go on, and it is sent alone once the person has said it. When no item of the call
can be written, or one is wrong, the call is refused and each fault is named, what was left out too.

An item is an object of the function's own fields, already read: canonical names, a date as a date. step(item) runs one
as the single call would, and gives that kind's own answer; run reads from it what was written and nothing else. It may
add said, a list of sentences for the item's summary (the exercises of the person's own it made). A goal, a target, a saved
food, a routine, a delete, a change of a note, and a yes or a no are never items: each goes in a call of its own.

A new note is an item of log's (contract notebook, D). It is written, or refuses the call, as an entry is. It is no entry: it
takes no entry's place, and its row is what its own step answered.

It imports the services and is imported by none of them but weight.resolve, which writes a yes with answer."""

import dataclasses
import re
from typing import Callable

from sqlalchemy import func, select
from sqlalchemy.orm import object_session

from app import db, details, fitness_store, formatting, lifting, log_shape, reading, rules, shapes, users
from app.fitness_store import ActivitySet as Set
from app.models import User
from app.services import body, cardio, common, context_activity, day_facts, entries, food, happened, holding, lifts, measure, measurements, memory, own_works, slips, taken, targets, things
from app.services import trends
from app.services import usda, weight
from app.thing_store import Tally, Thing

ITEMS_MAX = common.COUNTED["log"]["items"]  # items in one call
USDA_MAX = 30  # different USDA foods in one call: one food log's own limit, which usda.ACCOUNT_BUDGET is sized for
SUMMARY_BYTES, NOTE_BYTES = 480, 240  # of a summary and a note, as sent: 20 of each are always kept for a retry
ENTRIES_BYTES = 30_000  # of the entries a refusal shows as they stand; past it an item keeps the refusal alone
BY = "claude"  # only an assistant sends items
WEIGH_IN = weight.KIND
NOTE = "context"
# The entries edit_entry and restore_entry change, by their table word: what an item of theirs may name.
KINDS = tuple(dict.fromkeys((*entries.EDITABLE, *entries.OWN_EDIT)))
LABELS = {kind: words[0].capitalize() for kind, words in common.KIND_LABELS.items()}
ALONE = "Send it in a call of its own, without items."
AGAIN = "Nothing was written: send every item again, the right ones too."
_IN_IT = re.compile(r"(?:details\.)?(?:parts|entries)\[\d+\](?:\.|: )")  # where in an item a field is: said in the note, not to a person
LATER = "The rest of the call is saved: then send this item alone, whole."
ONE_PLACE = "Send one of the two."
ONE_TOTAL = ("Send the day's total alone, or each amount to add with mode increment, and allow_repeat true in the second of "
             "two that are the same.")
BESIDE_TOTAL = ("Leave out an amount that the day's total holds already. One that came after it goes in a call of its own, "
                "after this one.")


@dataclasses.dataclass
class Done:
    """An item that ran: its place in the list as sent, the table word of what it wrote, its step's own answer, and for a lifts
    item the sets it added, as lifts.sets_text reads them."""
    item: int
    kind: str
    out: dict
    sets: list = dataclasses.field(default_factory=list)

    @property
    def ids(self) -> list[int]:
        return self.out["ids"] if "ids" in self.out else [self.out["id"]]

    @property
    def edited(self) -> bool:
        return "changed" in self.out

    @property
    def restored(self) -> bool:
        return "restored" in self.out

    @property
    def again(self) -> bool:
        """It was there already, or undone already: nothing was written for it."""
        return bool(self.out.get("duplicate"))

    @property
    def wrote(self) -> bool:
        return not self.again and (not self.edited or bool(self.out["changed"]))


# ---------------------------------------------------------------- what an item is

def _kind(function: str, item: dict):
    """The item's kind by its table word, or None for a word the function's items do not take."""
    word = item.get("kind")
    if function == "log":
        if memory.is_context(word):
            return NOTE
        found = log_shape.resolve_kind(word)
        return log_shape.TABLE_WORDS[found[0]] if found else log_shape.shape_of(word)
    word = log_shape.table_word(word)
    return word if isinstance(word, str) and word in KINDS else None


def _details(item: dict) -> dict:
    details = common.listed(item.get("details"))
    return details if isinstance(details, dict) else {}


def _routed(item: dict) -> log_shape.Routed:
    """A log item in its kind's own shape. A note has none here: its own step reads it."""
    return log_shape.Routed(NOTE, None, None, None, NOTE) if memory.is_context(item.get("kind")) else log_shape.route(item)


def _food(routed: log_shape.Routed) -> dict | None:
    """What food.log_food is sent for this item, nulls left out, or None when it is no food log."""
    if routed.kind != "food" or routed.arguments is None:
        return None
    data = {k: v for k, v in routed.arguments.items() if k != "key" and v is not None}
    eaten = common.listed(data.get("entries"))
    if isinstance(eaten, list):
        data["entries"] = [{k: v for k, v in e.items() if v is not None} if isinstance(e, dict) else e for e in eaten]
    return data


def _usda_foods(datas) -> list[int]:
    """The different USDA foods of these food logs, in the order named: of each, as many as one log may name."""
    return list(dict.fromkeys(i for data in datas for i in food._usda_ids(data.get("entries"))[:food.ENTRIES[1]]))


# ---------------------------------------------------------------- a refusal

def _problem(i: int, refused: dict, message: str = "", **more) -> dict:
    """One item's refusal: its own code and words, once, with its place in the list."""
    kept = {k: v for k, v in refused.items() if k != "errors"}
    return {"item": i, **kept, "message": f"items[{i}]: {refused['message']}{message}", **more}


def _refusal(problems: list[dict]) -> dict:
    """Every item's refusal in one, by its place. The first gives the code."""
    problems = sorted(problems, key=lambda p: p["item"])
    fixes = dict.fromkeys(p["fix"] for p in problems)
    return rules.error(problems[0]["error"], " ".join(p["message"] for p in problems), " ".join([*fixes, AGAIN]),
                       errors=problems)


def _left_out(function: str, items: list[dict], refused: list[tuple]) -> bool:
    """Whether all that is wrong with a call of several, in (its place, its refusal) pairs, is something left out of entries to log:
    those wait for it, and hold up no other. A note does not wait: what it lacks, such as how long it holds, is the
    assistant's to say."""
    return function == "log" and len(items) > 1 and all(
        _kind(function, items[i]) not in (None, NOTE) and all(p["error"] == "missing_field" for p in out.get("errors", [out]))
        for i, out in refused)


def _lacks(i: int, kind: str, item: dict, refused: dict) -> dict:
    """The row of an item that waits for what was left out: what it is of, in the person's words, and what is missing."""
    inside = [part for held in (item.get("parts"), _details(item).get("entries")) for part in common.listed(held) or ()
              if isinstance(part, dict)]
    named = next((part[name] for part in inside for name in ("movement", "exercise", "description") if part.get(name)), None)
    missing = " ".join(dict.fromkeys(_IN_IT.sub("", p["message"]) for p in refused.get("errors", [refused])))
    of = rules.quote(named) if isinstance(named, str) else common.KIND_LABELS[kind][0]
    of = of[:1].upper() + of[1:]
    fix = refused["fix"].replace(f" {rules.NOT_LOGGED}", "").replace(f"{things.WROTE_NOTHING} ", "")
    return {"item": i, "kind": kind, "waiting": True, "summary": _or(f"{of}: {missing}", f"{of}: something is missing."),
            "note": _or(f"{fix} {LATER}", LATER, NOTE_BYTES)}


def one_alone(arguments: dict) -> dict:
    """A list of one entry that takes a call of its own, as that call: a yes or a no to what waits, or a note alone. For a
    function whose line in the list shows items alone (short_list.shows_only_items), where such an entry comes as one."""
    if not isinstance(arguments, dict) or set(arguments) - {"items", "key"}:
        return arguments
    held = common.listed(arguments.get("items"))
    if not isinstance(held, list) or len(held) != 1 or not isinstance(held[0], dict) or {"items", "key"} & set(held[0]):
        return arguments
    [item] = held
    if not (reading.key(item.get("kind")) in reading.NOTE_WORDS or _details(item).get("proposal") is not None):
        return arguments
    return {**item, **{name: value for name, value in arguments.items() if name == "key"}}


def shape(function: str, items) -> dict | None:
    """What is wrong with the list itself, every fault in one refusal, or None: nothing is read and no lock is taken.
    items as sent, a list or its JSON text (common.listed gives the list to go on with). What is wrong inside an item
    is its step's to say. That other fields came beside items, only the function can see."""
    items = common.listed(items)
    if not isinstance(items, list) or not 1 <= len(items) <= ITEMS_MAX:
        held = f"items holds {len(items)}" if isinstance(items, list) else "items is not a list"
        return rules.error("invalid_field", f"{held}: it takes 1 to {ITEMS_MAX}.",
                           "Send items as a list, each an object of this function's own fields. More go in a second "
                           "call.", field="items")
    problems, seen = [], {}

    def refuse(i, code, message, fix):
        problems.append(_problem(i, rules.error(code, message, fix)))

    for i, item in enumerate(items):
        if not isinstance(item, dict):
            refuse(i, "invalid_field", "it is not an object.",
                   "Send each item as an object of this function's own fields.")
            continue
        for name in ("key", "items"):
            if name in item:
                refuse(i, "invalid_field", f"{name} does not go in an item.",
                       "One key goes beside items and covers the whole call.")
        if memory.is_context(item.get("kind")) and function != "log":
            refuse(i, "invalid_field", "a change of a note does not go in items.", ALONE)
        elif function == "log":
            details, found = _details(item), log_shape.resolve_kind(item.get("kind"))
            if found and (alone := log_shape.action_alone(found[0], details)):  # before any other check of the item
                refuse(i, alone["error"], alone["message"], alone["fix"])
            elif details.get("proposal") is not None and not memory.is_context(item.get("kind")):  # a note's own step says so
                refuse(i, "invalid_field", "a yes or a no does not go in items.", ALONE)
            elif _kind(function, item) == WEIGH_IN and details.get("mode") not in (None, "reading"):
                refuse(i, "invalid_field", "in items a weigh-in is a reading of its own: it replaces no other.",
                       "Leave mode out. To correct a weigh-in, use edit_entry with its id.")
        elif (kind := _kind(function, item)) is None:
            refuse(i, "unknown_kind", f"'{rules.quote(item.get('kind'))}' does not go in items.",
                   f"items takes {', '.join(KINDS)}. Anything else goes in a call of its own.")
        else:
            if type(item.get("revision")) is not int:
                refuse(i, "missing_field", "it needs the entry's revision, a whole number.",
                       "Send each entry's revision as read_log, or the answer that wrote it, gives it.")
            entry = common.entry_id(item.get("entry_id"))
            first = seen.setdefault((kind, entry), i) if entry is not None else i
            if first != i:
                refuse(i, "invalid_field", f"items[{first}] names the same entry, {entry}.",
                       "Send one item an entry, with every change to it.")
    if function == "log":
        named = _usda_foods(data for item in items if isinstance(item, dict)
                            if (data := _food(_routed(item))) is not None)
        if len(named) > USDA_MAX:
            whole = rules.error("invalid_field", f"The items name {len(named)} different USDA foods: one call takes "
                                f"{USDA_MAX}.", "Send some of the food in a second call.", field="items")
            return whole if not problems else {**_refusal(problems), "message": " ".join(
                [whole["message"], *(p["message"] for p in problems)]), "errors": [whole, *problems]}
    return _refusal(problems) if problems else None


# ---------------------------------------------------------------- before the lock

def _over_limit(user_id: int, items: list, limited: dict) -> dict:
    """The rows' refusal of a call that memory let in as len(items) writes, which happens after a restart: it counts
    as one in both, so the others are given back."""
    admission = common.ADMISSION.get()
    if admission is not None:
        admission.give_back("w", user_id, min(len(items), ITEMS_MAX) - 1)
    return limited


def looked_up(user_id: int, function: str, items: list, unread: dict | None = None) -> tuple[dict, dict | None]:
    """The USDA foods a call names, {fdc_id: usda.food's answer}, looked up outside any lock, or the call's refusal.
    items: the items of a list, or a list of the one call. unread as run's. Nothing is asked for a call that names none.

    Before the first look-up: the account, the write limit (the check under the lock is the one that counts), and every
    check an item can fail without one, so a call that would be refused spends none of the USDA quota. Then the foods of
    the whole call, each once; the first that fails ends them and refuses the item that named it. A list of one is
    refused in the words of a single call."""
    assert db.transaction.get() is None, "a look-up under the account's lock"
    routed = [_routed(item) for item in items] if function == "log" else []
    meals = [(i, data) for i, r in enumerate(routed) if (data := _food(r)) is not None]
    wanted = _usda_foods(data for _, data in meals)
    if not wanted:
        return food.Foods(), None
    with db.new_session() as s:
        user = s.get(User, user_id)
        refused = common.no_account() if user is None else None if weight._allowed(s, user, BY) else weight._refused()
        limited = None if refused else common.check_write_limit(s, user_id)
    if refused:
        return {}, refused
    if limited:
        return {}, _over_limit(user_id, items, limited)

    def said(i, out):
        return log_shape.said_as_sent(out, routed[i].kind, routed[i].converted)

    problems = [(i, r.refusal) for i, r in enumerate(routed) if r.refusal is not None]
    problems += [(i, said(i, out)) for i, data in meals if (out := food.unlooked(user_id, data, BY)) is not None]
    problems += [(i, out) for i, r in enumerate(routed) if r.kind == NOTE
                 and (out := memory.refused_beside(user_id, items[i], (unread or {}).get(i, ()))) is not None]
    foods = {}
    if _left_out(function, items, problems):  # run writes the rest, and says what waits
        problems = []
    if not problems:
        foods = food._looked_up(wanted)
        failed = (food.unlooked(user_id, data, BY, foods) for _, data in meals)
        problems = next(([(i, said(i, out))] for (i, _), out in zip(meals, failed)
                         if out is not None and not _left_out(function, items, [(i, out)])), [])
    if not problems:
        return foods, None
    return {}, problems[0][1] if len(items) == 1 else _refusal([_problem(i, out) for i, out in problems])


def write(user_id: int, function: str, key, sent, items: list, work: Callable[[dict], dict], *, gate=None,
          validate=None, unread: dict | None = None) -> dict:
    """An assistant's write, from its look-ups to its kept answer: weight.atomic with work(foods), and what goes before
    it. items: the items of a list, or a list of the one call, as read; unread as run's. A kept answer is given before any look-up, so
    a call sent again fetches nothing. A food that left the cache between the look-up and the lock takes the whole
    call back: it is looked up again and run once more, once."""
    def once(foods):
        return weight.atomic(user_id, function, key, sent, lambda: work(foods), gate=gate, validate=validate)

    if key is not None and function == "log" and _usda_foods(
            data for item in items if (data := _food(_routed(item))) is not None):
        kept = weight.atomic(user_id, function, key, sent, None, gate=gate, lookup_only=True)
        if kept is not None:
            return kept
    foods, refused = looked_up(user_id, function, items, unread)
    if refused is not None:
        return refused
    try:
        return once(foods)
    except usda.FoodGone:
        foods, refused = looked_up(user_id, function, items, unread)
    if refused is not None:
        return refused
    foods.again = False
    return once(foods)


# ---------------------------------------------------------------- under the lock

def run(s, user, function: str, items: list, step: Callable[..., dict], foods: dict, unread: dict | None = None) -> dict:
    """Every item written, and the answer (answer), or a refusal that names each item refused and nothing written.
    unread: {item: what the reader refused of it}, of the notes alone, for their step to say (step(item, refused)).
    Called inside weight.atomic, which holds the account's lock, with a list shape has passed. weight.atomic commits
    whatever stands after a refusal, so what a refused call wrote is taken back here, to the savepoint it began at."""
    limited = common.check_write_limit(s, user.id)
    if limited:
        return _over_limit(user.id, items, limited)
    if foods:  # before the first savepoint, so the share locks last as long as the account's
        usda.hold_foods(s, foods, getattr(foods, "again", True))
    first_of_week = function == "log" and not trends.week_had_workout(s, user.id, users.today_for(user))
    s.info[common.LIMIT_ASKED] = True
    whole = s.begin_nested()
    try:
        done, refused, waiting, asked = _passes(s, user.id, function, items, step, unread or {})
        lacking = []
        if (done or waiting or asked) and _left_out(function, items, [*refused.items()]):
            lacking, refused = [_lacks(i, _kind(function, items[i]), items[i], refused[i]) for i in sorted(refused)], {}
        notes, done = [d for d in done if d.kind == NOTE], [d for d in done if d.kind != NOTE]
        problems = _named(function, items, done, refused) + _displaced(s, user.id, done)
        if function == "log":
            problems += _beside_a_total(s, user, done)
        if problems:
            whole.rollback()
            return _refusal(_as_they_stand(user.id, function, items, problems))
        whole.commit()
        return answer(s, user, done, waiting, asked, notes, lacking, first_of_week=first_of_week)
    finally:
        s.info.pop(common.LIMIT_ASKED, None)


def _passes(s, user_id: int, function: str, items: list, step, unread: dict) -> tuple[list[Done], dict, dict, dict]:
    """(what ran, in the order it ran; {item: its last refusal}; {item: the change of a weigh-in that waits}; {item: its
    kind and its own question, for one of which nothing is written until the person's yes})."""
    kinds = [_kind(function, item) for item in items]
    left = sorted(range(len(items)), key=lambda i: kinds[i] != WEIGH_IN)  # stable: else in the order sent
    done, refused, waiting, asked = [], {}, {}, {}
    while left:
        wrote, again = False, []
        for i in left:
            item = items[i]
            if function == "log" and kinds[i] == WEIGH_IN:  # never one that takes another's place
                item = {**item, "details": {**_details(item), "mode": "reading"}}
            logs_sets = function == "log" and kinds[i] == lifts.KIND
            newest = s.scalar(select(func.max(Set.id)).where(Set.user_id == user_id)) or 0 if logs_sets else 0
            point = s.begin_nested()
            out = step(item, unread[i]) if i in unread else step(item)
            if out.get("error") == "ask_first" and "proposal" in out:
                point.rollback()
                waiting[i] = out["change"]
            elif out.get("error") == "ask_first" and "held" in out:  # nothing written but its question, which stays
                point.commit()
                refused.pop(i, None)
                asked[i] = kinds[i], out["held"][0]
            elif "error" in out or "errors" in out:
                point.rollback()
                refused[i] = out
                again.append(i)
            else:
                point.commit()
                refused.pop(i, None)
                wrote = True
                added = s.scalars(select(Set).where(Set.user_id == user_id, Set.id > newest).order_by(
                    Set.id)).all() if logs_sets else ()
                done.append(Done(i, out["kind"] if "changed" in out else kinds[i], out, [_set(x) for x in added]))
        if not wrote:
            break
        left = again
    return done, refused, waiting, asked


def _named(function: str, items: list, done: list[Done], refused: dict) -> list[dict]:
    """Each refused item's refusal. One refused for an entry that another item wrote, or names, names that item too."""
    wrote = {(d.kind, entry): d.item for d in done for entry in d.ids}
    names = {(_kind(function, item), common.entry_id(item.get("entry_id"))): i for i, item in enumerate(items)}
    problems = []
    for i, out in refused.items():
        entry = (_kind(function, items[i]), out.get("entry_id"))
        other = wrote.get(entry, names.get(entry) if entry[1] is not None else None)
        if other in (None, i):
            problems.append(_problem(i, out))
        else:
            fix = {"fix": ONE_PLACE} if entry in wrote else {}
            problems.append(_problem(i, out, f" That entry is of items[{other}].", **fix))
    return problems


def _stored(s, user_id: int, wanted) -> dict:
    """{(kind, id): the entry as it stands}, live or not, for these (kind, id)."""
    ids: dict[str, set] = {}
    for kind, entry in wanted:
        ids.setdefault(kind, set()).add(entry)
    models = {**entries._deletable(), **{kind: way.MODEL for kind, way in entries.OWN_WAY.items()}}
    return {(kind, row.id): row for kind, some in ids.items() for row in s.scalars(select(models[kind]).where(
        models[kind].user_id == user_id, models[kind].id.in_(some)))}


def _displaced(s, user_id: int, done: list[Done]) -> list[dict]:
    """A problem for each item whose entry is no longer live now that all have run, naming the item that took its
    place."""
    rows = _stored(s, user_id, ((d.kind, entry) for d in done for entry in d.ids))
    problems = []
    for d in done:
        gone = [entry for entry in d.ids if (row := rows.get((d.kind, entry))) is None or getattr(row, "deleted_at", None) is not None]
        if not gone:
            continue
        by = next((o.item for o in done if o.item != d.item and o.kind == d.kind and set(gone) & set(_replaced(o))),
                  None)
        other = "another item" if by is None else f"items[{by}]"
        problems.append(_problem(d.item, rules.error(
            "day_taken", f"{other} takes the place of what this one writes: a day holds one.", ONE_PLACE)))
    return problems


def _beside_a_total(s, user, done: list[Done]) -> list[dict]:
    """A problem for each item of a kind that adds up (measure.ADDING) beside one that is that day's total: two totals
    cannot both be the day, and an amount beside a total counts or not by which of them was written first. Read from the
    rows, so the kind, the day and the mode are what was written, however each was sent."""
    rows = _stored(s, user.id, ((d.kind, entry) for d in done if d.kind == measure.KIND for entry in d.ids))
    days: dict[tuple, list] = {}
    for d in sorted(done, key=lambda d: d.item):
        row = rows.get((d.kind, d.ids[0]))
        if row is not None and row.kind in measure.ADDING:
            days.setdefault((row.kind, row.date), []).append((d.item, row.mode == "total"))
    problems = []
    for (kind, on), held in days.items():
        first = next((i for i, total in held if total), None)
        if first is None:
            continue
        said = (f"items[{first}] is the day's total of {measurements.kind_word(kind).lower()} for "
                f"{formatting.day(on, users.today_for(user))}")
        for i, total in held:
            if i != first:
                problems.append(_problem(i, rules.error(
                    "day_taken", f"{said}, and so is this one: a value with no mode is the whole day so far.", ONE_TOTAL)
                    if total else rules.error(
                    "day_taken", f"{said}. Whether that holds this amount too is not said.", BESIDE_TOTAL)))
    return problems


def _replaced(d: Done) -> list[int]:
    """The entries this item's write set aside."""
    out = d.out.get("replaced")
    return [e["id"] for e in (out if isinstance(out, list) else [out] if out else [])]


def _as_they_stand(user_id: int, function: str, items: list, problems: list[dict]) -> list[dict]:
    """The problems, each stale one with its entry as it stands (entries.as_it_stands), so the next call needs no read
    between. Read once the call is taken back and still under the lock, so it is what the next call will meet. Past
    ENTRIES_BYTES of entries, a problem stays as it was."""
    out, held = [], 0
    for p in sorted(problems, key=lambda p: p["item"]):
        item = items[p["item"]]
        shown = entries.as_it_stands(p, user_id, function, item.get("kind"), item.get("entry_id"),
                                     undo_edit=item.get("undo_edit"))
        size = _bytes(shown["entry"]) if "entry" in shown else 0
        if held + size > ENTRIES_BYTES:
            shown, size = p, 0
        held += size
        out.append(shown if shown is p else {**shown, "message": f"items[{p['item']}]: {shown['message']}"})
    return out


# ---------------------------------------------------------------- the answer

def _bytes(value) -> int:
    """The bytes of a value as it is sent."""
    return len(weight._json(value).encode("utf-8"))


def _fits(text: str, most: int) -> bool:
    return _bytes(text) - 2 <= most  # less its quotes


def _or(text: str, short: str, most: int = SUMMARY_BYTES) -> str:
    """The text, or its short form when it is too long to send."""
    return text if _fits(text, most) else short


def _n(count: int, noun: str, many: str | None = None) -> str:
    return f"{formatting.show(count, 'count')} {noun if count == 1 else many or noun + 's'}"


def answer(s, user, done: list[Done], waiting: dict | None = None, asked: dict | None = None, notes: list[Done] = (),
           lacking: list[dict] = (), *, first_of_week=False) -> dict:
    """{results, summary[, undo][, proposal, expires_at, note][, held]}, from the entries as they stand: a row an item, in the
    order sent; undo, what restore_entry takes to put back each edit that changed something, the last one first; and
    with weigh-ins that wait ({item: the change weight.hold would ask about}), their one question; held, the one of the
    sets that wait (slips.joined). No entry and no link, so it is small enough to be kept for a retry. done: in the order they
    ran, less the notes, whose rows are their own (memory.row). lacking: the rows of what waits for something left out."""
    waiting, asked = waiting or {}, asked or {}
    today, units = users.today_for(user), users.units_for(user)
    held = slips.joined(s, user, BY, {i: row for i, (_, row) in asked.items()} | {
        d.item: d.out["held"][0] for d in done if "held" in d.out})
    rows = _stored(s, user.id, ((d.kind, entry) for d in done for entry in d.ids))
    results = {d.item: _row(d, [rows[d.kind, entry] for entry in d.ids], today, units) for d in done}
    results.update({i: _waits(i, change, today, units) for i, change in waiting.items()})
    results.update({i: {"item": i, "kind": kind, "waiting": True, "summary": _waiting(row)} for i, (kind, row) in asked.items()})
    _units_notes(done, [results[i] for i in sorted(results)])
    results.update({d.item: {"item": d.item, "kind": NOTE, **memory.row(d.out)} for d in notes})
    results.update({row["item"]: row for row in lacking})
    results = [results[i] for i in sorted(results)]
    out = {"results": results, "summary": _joined(_summary(
        s, user, done, rows, len(waiting), held, [d.out for d in notes], [row["summary"] for row in lacking], first_of_week, today,
        units))}
    undo = [{"kind": d.kind, "entry_id": d.ids[0], "revision": rows[d.kind, d.ids[0]].revision, "undo_edit": True}
            for d in reversed(done) if d.edited and d.wrote]
    if undo:
        out["undo"] = undo
    if waiting:
        token, ends = weight.hold_all(s, user, BY, [
            {"item": i, "date": c["date"], "entry_id": c["entry_id"], "changes": c["changes"]} if "entry_id" in c else
            {"item": i, "date": c["date"], "new": {k: v for k, v in c.items() if k != "date"}}
            for i, c in sorted(waiting.items())])
        out |= {"proposal": token, "expires_at": ends.isoformat(),
                "note": weight.HELD_BESIDE if any(d.wrote for d in done) or any(memory.wrote(d.out) for d in notes)
                else weight.HELD}
    return {**out, "held": [held]} if held else out


def _waiting(row: dict) -> str:
    """The sentence of what waits, by the row of held that asks it."""
    return _or(slips.said([row]).strip(), slips.said([{"what": "what is far above the rest"}]).strip())


def _row(d: Done, held: list, today, units) -> dict:
    """One item's row of results, from its entries as they stand."""
    row = {"item": d.item, "kind": d.kind, **({"ids": d.ids} if "ids" in d.out else {"id": d.ids[0]})}
    revisions = {e.revision for e in held}
    if len(revisions) == 1:  # foods logged as one can have been edited apart since: no one number is all of theirs
        row["revision"] = revisions.pop()
    if d.edited:
        row["changed"] = d.wrote
    elif d.again:
        row["duplicate"] = True
    said = d.out.get("said") or []
    text = _said(d, held, today, units)
    short, new = _in_short(d, held, today), d.out.get("new_words")
    if new:  # an edit's summary ends with them already
        text, short = text if d.edited else f"{text} {new}", _or(f"{short} {new}", short, SUMMARY_BYTES - 60)
    row["summary"] = _or(" ".join([*said, text]), " ".join(
        [*([f"{_n(len(said), 'name')} of the person's own can be used now."] if said else []),
         _or(text, short, SUMMARY_BYTES - 60)]))
    if d.out.get("hand_check"):
        each = _n(d.out["hand_check"].count("Ask the person once"), "lift")
        row["note"] = _or(d.out["hand_check"], f"{each}: both hands together are above the bar lift's heaviest set. "
                          "Ask the person once: is the weight for one hand, or for both? If for both, halve it with "
                          "edit_entry.", NOTE_BYTES)
    if d.kind == food.KIND and d.wrote and "day" in d.out and (asked := food.asked(held, d.out["day"])):
        row["note"] = _or(asked, "", NOTE_BYTES)
    if "held_note" in d.out:  # whole, as taken's
        row["note"] = " ".join(filter(None, (row.get("note"), d.out["held_note"])))
    if d.kind in (taken.KIND, Thing.public_kind) and "note" in d.out:  # whole, as what to do about a new name is its end
        row["note"] = d.out["note"]
    if ask := own_works.asked(object_session(held[0]), held[0].user_id, d.out["new_lifts"]) if d.out.get("new_lifts") else "":
        row["note"] = " ".join(filter(None, (row.get("note"), ask)))  # whole, as its end is how to send it
    if "new" in d.out:
        row["new"] = d.out["new"]
    return row


def _said(d: Done, held: list, today, units) -> str:
    """What the item did, in one sentence or two, never what is true of a whole day or session (_summary)."""
    if d.edited:
        return _changes(d, today, units) if d.kind == WEIGH_IN and d.wrote else d.out["summary"]
    if d.restored:
        if d.again:
            return "The last edit was undone already, so nothing changed."
        return ("The edit was undone: " if d.out.get("undone") else "Restored: ") + _entry(held[0], today, units)
    if d.kind == lifts.KIND:
        if d.again:
            return d.out["summary"]
        return _workout(d.sets, held[0], today, units)
    text = " ".join(filter(None, (_foods(held, today), holding.of_foods(object_session(held[0]), held)))) if d.kind == food.KIND else _entry(
        held[0], today, units)
    replaced = d.out.get("replaced")
    if replaced and d.kind == day_facts.KIND:
        text += f" It was {replaced['shown']} before, id {replaced['id']}."
    elif replaced:
        text += f" It took the place of {measurements.shown(replaced['kind'], replaced['value'])}, id {replaced['id']}."
    if d.again:
        left_out = common.left_out(d.out["summary"])
        text = f"Already logged: {text}{left_out}"
    return text


def _entry(e, today, units) -> str:
    """One entry in one sentence, in the person's units."""
    on = formatting.day(e.date, today)
    if isinstance(e, weight.Weight):
        return f"{formatting.show(e.kg, 'weigh_in', units=units)} on {on}."
    if isinstance(e, measure.Event):
        added = " added" if e.mode == "increment" else ""
        return f"{measurements.kind_word(e.kind)} {measurements.shown(e.kind, e.value)}{added} on {on}."
    if isinstance(e, fitness_store.FoodLog):
        return f"{rules.quote(e.description)}, {_foods([e], today, count=False)}"
    if isinstance(e, day_facts.Said):
        return f"{on}: {shapes.shown(e.name, e.word)}."
    if isinstance(e, happened.ROWS):
        return happened.sentence(e, today)
    if isinstance(e, Tally):
        return taken.sentence(e, today)
    if isinstance(e, fitness_store.ActivityClimb):
        return common.said_after(context_activity.climb_words(common.row_dict(e), today), details.load(e.details), units)
    if isinstance(e, fitness_store.ActivityCardio):
        return common.said_after(cardio.summary(e, today, units), details.load(e.details), units)
    return _workout([_set(x) for x in sorted(e.sets, key=lambda x: x.id)], e, today, units)


def _set(x) -> tuple:
    return x.exercise.name, *lifts.set_row(x)[2:]


def _workout(sets: list, session, today, units) -> str:
    """Sets of a session and its day, with what was said of each, and of the whole workout."""
    return common.said_after(f"{lifts.sets_text(sets, units)} on {formatting.day(session.date, today)}.",
                             details.load(session.details), units, lifts.OF_ALL)


def _foods(held: list, today, count=True) -> str:
    """'2 foods, 610 kcal, 370 kcal of it estimated, on Tue 22 Dec.'"""
    kcal = lambda of: formatting.show(sum(int(e.kcal) for e in of), "kcal")  # noqa: E731
    guesses = [e for e in held if e.estimated]
    parts = [_n(len(held), "food")] if count else []
    parts.append(kcal(held))
    if guesses:
        parts.append("estimated" if len(guesses) == len(held) else f"{kcal(guesses)} of it estimated")
    return f"{', '.join(parts)}, on {formatting.day(held[0].date, today)}."


def _changes(d: Done, today, units) -> str:
    """A weigh-in's edit, which the service answers without its numbers."""
    was, now = d.out["before"], d.out["after"]
    parts = []
    if "kg" in d.out["changed"]:
        parts.append("weight from {} to {}".format(*common.pair(was["kg"], now["kg"], "weigh_in", units=units)))
    if "date" in d.out["changed"]:
        parts.append(f"date from {formatting.day(was['date'], today)} to {formatting.day(now['date'], today)}")
    if "notes" in d.out["changed"]:
        parts.append("notes changed")
    return f"{LABELS[d.kind]} changed: {'. '.join(parts)}."


def _in_short(d: Done, held: list, today) -> str:
    """A row's summary as counts, for one whose words are too long to send."""
    if d.edited:
        return f"{LABELS[d.kind]} changed: {_n(len(d.out['changed']), 'field')}."
    on = formatting.day(held[0].date, today)
    if d.kind != lifts.KIND:
        return f"{LABELS[d.kind]} of {on}."
    sets = d.sets or [_set(x) for x in held[0].sets]
    done = "The edit was undone: " if d.out.get("undone") else "Restored: " if d.restored else ""
    n = len(lifting.whole(sets, lambda x: x[0], lambda x: x[5] if x[5:] and x[5] else {}))
    return f"{done}{_n(n, 'set')} of {_n(len({x[0] for x in sets}), 'lift')} on {on}."


def _waits(i: int, change: dict, today, units) -> dict:
    """The row of a weigh-in that waits for the person's answer."""
    shown = lambda kg: formatting.show(kg, "weigh_in", units=units)  # noqa: E731
    edits = "entry_id" in change
    kg = change["kg"] if edits else body.check_weight(change)[0]
    what = f"{shown(change['before']['kg'])} to {shown(kg)}" if edits else shown(kg)
    return {"item": i, "kind": WEIGH_IN, **({"id": change["entry_id"]} if edits else {}), "waiting": True,
            "summary": f"{what} on {formatting.day(change['date'], today)}: more than 3% from your recent daily average."}


def _units_notes(done: list[Done], results: list[dict]) -> None:
    """The question about units, once a call whatever raised it: each of its two sentences on the first row that has no
    note, from the one that raised it on. With no such row it is left for the next write, which asks it again."""
    for text in (common.WEIGHT_UNITS_NOTE, common.DISTANCE_UNITS_NOTE):
        raised = [d.item for d in done if text in d.out.get("units_note", "")]
        free = [r for r in results if raised and r["item"] >= min(raised) and "note" not in r]
        if free:
            free[0]["note"] = text


def _summary(s, user, done: list[Done], rows: dict, waiting: int, held: dict | None, notes: list[dict], lacking: list[str],
             first_of_week: bool, today, units) -> list[str]:
    """The call in a line, then its notes, then each sentence about a whole day or session once, however many items it is
    about. That nothing is written, or changed, is said only when no note was saved either."""
    logged = [d for d in done if not d.edited and not d.restored]
    fresh = {(d.kind, entry) for d in logged if d.wrote for entry in d.ids}
    changed, restored = [d for d in done if d.edited and d.wrote], [d for d in done if d.restored and d.wrote]
    days = {row.date for key in [*fresh, *((d.kind, d.ids[0]) for d in [*changed, *restored])] if hasattr(row := rows[key], "date")}
    when = "" if not days else f" for {formatting.day(next(iter(days)), today)}" if len(days) == 1 else f" over {_n(len(days), 'day')}"
    undone = [d for d in restored if d.out.get("undone")]
    did = [f"{_n(n, noun, many)} {verb}" for n, noun, many, verb in (
        (len(fresh), "entry", "entries", "written"), (len(changed), "entry", "entries", "changed"),
        (len(restored) - len(undone), "entry", "entries", "restored"), (len(undone), "edit", None, "undone")) if n]
    nothing = "Nothing is written yet." if waiting or lacking and not done else None if held or (notes and not done) else "Nothing changed."
    lines = [f"{' and '.join(did)}{when}."] if did else [nothing] if nothing and not any(map(memory.wrote, notes)) else []
    lines += memory.counted(notes)
    there = sum(d.again for d in logged)
    if there:
        lines.append(f"{_n(there, 'item')} {'was' if there == 1 else 'were'} there already.")
    as_sent = sum(not d.wrote for d in done) - there
    if as_sent and did:
        lines.append(f"{_n(as_sent, 'item')} changed nothing.")
    if waiting:
        lines.append(f"{_n(waiting, 'weigh-in')} {'waits' if waiting == 1 else 'wait'} for the person's answer.")
    if held:
        lines.append(_waiting(held))
    if lacking:
        lines.append(f"Not logged yet: {' '.join(lacking)}")
    return [*lines, *_wholes(s, user, [d for d in logged if d.wrote], rows, first_of_week, today, units)]


def _wholes(s, user, logged: list[Done], rows: dict, first_of_week: bool, today, units) -> list[str]:
    """What the entries logged make of their sessions, days and week, worked out from the final state."""
    lines = []
    sessions = {d.ids[0]: rows[d.kind, d.ids[0]] for d in logged if d.kind == lifts.KIND}
    for entry, session in sessions.items():
        if any(len(session.sets) > len(d.sets) for d in logged if d.kind == lifts.KIND and d.ids[0] == entry):
            lines.append(f"The session on {formatting.day(session.date, today)} now has "
                         f"{lifts.counted_text(lifts.set_rows(session))}.")
    totals = dict.fromkeys((e.kind, e.date) for d in logged for e in [rows[d.kind, d.ids[0]]]
                           if d.kind == measure.KIND and e.kind in measure.ADDING)
    for kind, on in totals:
        total = measurements.shown(kind, measure.day_of(s, user.id, kind, on)["value"])
        lines.append(f"{measurements.kind_word(kind)} on {formatting.day(on, today)}: {total} in all.")
    for on in dict.fromkeys(rows[d.kind, d.ids[0]].date for d in logged if d.kind == food.KIND):
        day = food.day_numbers(user, *food._day_rows(s, user.id, on), targets.held(s, user, today).on(on))
        lines.append(f"{formatting.day(on, today)}.{food.day_text(day)}")
    written = [rows[d.kind, d.ids[0]] for d in logged]
    for on, part in dict.fromkeys((e.date, day_facts.part_of(e)) for e in written):
        lines += day_facts.clashes(s, user.id, on, part, today) if part else []
    lines += [f"New best: {text}." for text in _bests(s, user, logged, sessions, today, units)]
    if first_of_week:
        workouts = [rows[d.kind, d.ids[0]].date for d in logged if d.kind in (lifts.KIND, cardio.KIND)]
        lines += list(filter(None, dict.fromkeys(trends.first_workout_line(s, user.id, on, today).strip()
                                                 for on in workouts)))[:1]
    return lines


def _bests(s, user, logged: list[Done], sessions: dict, today, units) -> list[str]:
    """The new bests the items reported that stand once all are written, each once: a later item can beat one, or be of
    an earlier day and leave none."""
    reported = {(hit["exercise"], hit["kind"]) for d in logged for hit in d.out.get("new_bests") or ()}
    if not reported:
        return []
    found = {}
    for lift, hits in lifts.history(s, user.id, today, names={lift for lift, _ in reported})["bests"].items():
        for hit in hits:
            if hit["session_id"] in sessions and (lift, hit["kind"]) in reported:
                found[(lift, *lifts.best_key(hit))] = lifts.shown_best(hit, units)["text"]
    return list(found.values())


def _joined(lines: list[str]) -> str:
    """The lines as one summary; as many as fit, in order, then where the rest is."""
    rest = " read_log and get_figures have the rest."
    text = " ".join(lines)
    if _fits(text, SUMMARY_BYTES):
        return text
    text = lines[0]
    for line in lines[1:]:
        if not _fits(f"{text} {line}{rest}", SUMMARY_BYTES):
            break
        text += f" {line}"
    return text + rest
