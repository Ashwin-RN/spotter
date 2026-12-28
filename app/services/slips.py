"""A call that waits for the person's yes (contract figures-phase-1.md, 1i and 1p).

One wrong number typed in a chat, 171 kg for a 71 kg squat, was a new best and reached a goal. So a set an assistant sends,
new or by an edit, waits when its weight is over TIMES the heaviest of that lift in the last DAYS days (far).

The model: the call is kept as it was said, asked about once, and applied by a yes or dropped by a no. Nothing else is
done to it, and nothing that waits is written or read as if it were there.
    a log     Its other sets are written. The part kept is its session's whole list as it was said, with the places of the
              sets that wait, so each has its number, its place (placed) and its session. A session whose sets all wait has
              its id from the call on (started), so what is logged beside it meanwhile falls where it would have.
    an edit   Nothing of it is written. The part kept is the edit, with the revision it was made of. A yes sends that edit
              again, so one of a session that has changed since is refused as every edit of an old revision is.
A call of several entries makes one question of all its parts (joined), and they are applied together or not at all.

A part waits in one question only. Said again while it waits, alone or with others, it is asked by the question that holds
it (ask). A call that says more than one question holds makes one of them all, which takes the place of each (joined). The
new one keeps the tokens of those (took), since an assistant or a page may still hold one: an answer to it writes nothing,
as it was given to fewer weights, and is told the question its sets wait in now (settle). A kept answer that asked one of
them asks the new one.

It is a row of weight_proposal, spent once, as a doubtful weigh-in is (weight.pend, weight.resolve). What differs comes
from having no end (weight.NO_END). It stays until it is answered, so a change of the account's choices does not drop it.
The assistant or the person's own page may answer it. It goes with everything else at an erase, being of that table.
Its answer stands in the kept answers of the call that asked (answered), so that call sent again says what became of it.

What does not wait, and why:
    a lift with no weight above 0 in those days    nothing to judge it by: a first session, a first added weight, a year off
    help on an assisted lift, a band               no weight above 0 is ever kept for one
    reps, a time or a distance                     the contract covers the weight alone
    an import, a page of Spotter's, an undo        a file is shown before it is written; a page and an undo show the number

doubts(s, user, by, rows, on, first, had)
    Which of these sets wait, and the heaviest there is of the lift of each.
ask(s, user, by, parts)
    The question of an entry kept, once the rest is written: the row of an answer's held.
joined(s, user, by, asked)
    The one question of a call of several entries.
settle(s, user, token, action, by)
    The answer to it, from weight.resolve.
held(s, user)
    A read: the questions that wait, for the days they are of. No figure, chart, best, goal, count or file reads them.
"""
import json
from datetime import date, timedelta

from sqlalchemy import delete, func, select, update

from app import formatting, lifting, rules, users
from app.exercises import BY_NAME as LISTED
from app.fitness_store import ActivitySession as Session, ActivitySet as Set
from app.models import Exercise
from app.services import common, labels, weight
from app.weight_store import pending

OPERATION = "lifts"
TIMES, DAYS = 1.5, 365
BY = "claude"  # only what an assistant says is checked
# What became of the sets, in the one sentence every answer says it with, so a kept answer is put right by it (answered).
YET = "Not saved yet, until the person says it is right: "
SINCE = {True: "Saved since, on the person's yes: ", False: "Not saved, after the person's answer: "}
ASK = ("Tell the person what waits and why, and ask once: {is_} {weights} right? It could be {else_}. On their yes, call write_log "
       "with exactly log_if_yes. On their no, or when only some of it is right, call write_log with exactly log_if_no, then {then}.")
THEN = {"log": "log the right numbers", "edit": "send the edit again with the right numbers in those same sets"}
NO = {"log": ("Not saved.", "If the person gave the right number, log it."),
      "edit": ("Not saved: the session is as it was.",
               "If the person gave the right number, send the edit again with it in that same set: edit_entry, kind "
               "lift_session, entry_id {ids}.")}
AGAIN = "This is the question already waiting, not a second one."
TOOK = "It takes the place of a question that was waiting: this one names all of it, and one answer is for all of it."
SECOND = " If the person did it twice, log the second one after their yes."
MOVED = "That question is part of a later one now, so nothing was written."
GONE = "{why}, so nothing was written and the question is closed."
CLOSED = {"proposal_expired", "stale_revision"}  # the refusals of a yes that can no longer be given


# ---------------------------------------------------------------- the rule

def _tops(s, user_id: int, lifts: set[int], on: date) -> dict[int, tuple[float, date]]:
    """{lift: (its heaviest weight above 0, the last day it was lifted)} from DAYS days before on, later days too."""
    out: dict[int, tuple[float, date]] = {}
    for lift, day, kg in s.execute(
            select(Set.exercise_id, Session.date, func.max(Set.weight_kg)).join(Session, Session.id == Set.session_id)
            .where(Session.user_id == user_id, Session.deleted_at.is_(None), Set.exercise_id.in_(lifts), Set.weight_kg > 0,
                   Session.date >= on - timedelta(days=DAYS))
            .group_by(Set.exercise_id, Session.date).order_by(Session.date)):
        if lift not in out or kg >= out[lift][0]:
            out[lift] = kg, day
    return out


def far(kg, top: float) -> bool:
    """The rule, in its one place."""
    return kg is not None and kg > TIMES * top


def doubts(s, user, by: str, rows: list[tuple], on: date, first: int = 0, had=()) -> list[list]:
    """[its place in rows, the heaviest there is of its lift, that one's day] of each set that waits, from the place first
    on. rows: as lifts.number_sets gives them. had: the sets the session holds, whose weights are not new."""
    if by != BY:
        return []
    tops, held = _tops(s, user.id, {row[0] for row in rows}, on), {(row[0], row[2]) for row in had}
    out = []
    for a_set in lifting.whole(enumerate(rows), lambda at: at[1][0], lambda at: common.set_said(at[1])):
        lift, waits = a_set[0][1][0], False
        for place, (_, _, kg, *_) in a_set:  # what goes on from a set that waits waits with it
            waits = waits or place >= first and lift in tops and (lift, kg) not in held and far(kg, tops[lift][0])
            if waits:
                out.append([place, tops[lift][0], tops[lift][1].isoformat()])
    return sorted(out)


# ---------------------------------------------------------------- what waits

def _standing(s, user_id: int) -> list[tuple[str, dict]]:
    """(its token, what it keeps) of each question that waits, the first asked first."""
    rows = s.execute(select(pending.c.token, pending.c.payload).where(
        pending.c.user_id == user_id, pending.c.expires_at == weight.NO_END)).all()
    found = [(row.token, json.loads(row.payload)) for row in rows]
    return sorted((one for one in found if one[1].get("operation") == OPERATION), key=lambda one: one[1]["n"])


def rename(s, user_id: int, change) -> None:
    """One word of a label changed in every set that waits, as in every entry that is kept (labels.Change)."""
    for token, data in _standing(s, user_id):
        now = labels.renamed(data, change)
        if now != data:
            s.execute(update(pending).where(pending.c.user_id == user_id, pending.c.token == token).values(
                payload=weight._json(now)))


def _logs(s, user_id: int) -> list[dict]:
    return [part for _, data in _standing(s, user_id) for part in data["parts"] if "changes" not in part]


def started(s, user_id: int, on: date) -> int | None:
    """The id of the last session of this day that has no row yet, since all of its sets wait."""
    ids = {part["session"] for part in _logs(s, user_id) if part["date"] == on.isoformat()}
    return max(ids - set(s.scalars(select(Session.id).where(Session.id.in_(ids)))), default=None) if ids else None


def placed(rows: list[tuple], part: dict) -> list[tuple]:
    """rows, a session's sets, with those of a log that wait in their places: each right after the last set said before it
    that is there, by its lift and number, and first when none is."""
    out = list(rows)
    for place, *_ in part["waits"]:
        before = {tuple(row[:2]) for row in part["rows"][:place]}
        out.insert(max((n for n, row in enumerate(out, 1) if row[:2] in before), default=0), tuple(part["rows"][place]))
    return out


def whole(s, user_id: int, session: int | None, rows: list[tuple]) -> list[tuple]:
    """A session's list as it was said: rows, the sets it holds, and every set that waits for it."""
    for part in _logs(s, user_id):
        if part["session"] == session:
            rows = placed(rows, part)
    return rows


# ---------------------------------------------------------------- the question

def ask(s, user, by: str, parts: list[dict]) -> dict:
    """The question of one entry, kept, as the row of held that asks it. An entry said again while it waits is asked by the
    question that holds it. Called when the rest of the call is written, so a call refused keeps none.

    A part: {session: its id, date, rows: its sets as lifts.number_sets gives them, waits: doubts' own}; a log's with
    notes, details (the workout's own) and occurred_at, when they wait too, and apart, when it is to be a session of its
    own; an edit's with changes, as edit_entry takes them, revision included; and item, its place in a call of several."""
    said = set(map(_same, parts))
    again = next((one for one in _standing(s, user.id) if said <= set(map(_same, one[1]["parts"]))), None)
    if again is None:
        return _keep(s, user, by, parts)
    return {**_shown(s, user, *again), "note": AGAIN + _second(parts) + _lacking(s, user, parts, again[1]["parts"])}


def _lacking(s, user, parts: list[dict], waiting: list[dict]) -> str:
    """What an entry said again tells of its sets, or of the whole workout, that the one that waits does not have: a
    repeat writes nothing, so it is said, with the edit that adds it after a yes."""
    from app.services import lifts
    names, held, out = _names(s, parts), {_same(part): part for part in waiting}, ""
    for part in parts:
        kept, sets = held[_same(part)], []
        numbers = lifts.set_numbers(kept["rows"])
        for (place, *_), (was, *_) in zip(part["waits"], kept["waits"]):
            now, row = part["rows"][place], kept["rows"][was]
            if not lifting.goes_on(common.set_said(row)) and (lack := common.lacking(common.set_said(row), common.set_said(now))):
                sets.append({"exercise": names[row[0]], "set_number": numbers[was], **lack})
        out += lifts.not_added({"entry_id": kept["session"]}, sets, common.lacking(
            kept.get("details") or {}, part.get("details") or {}), users.units_for(user), "After a yes to it")
    return out


def _names(s, parts: list[dict]) -> dict[int, str]:
    """{an exercise: its name}, for the sets of these parts that wait."""
    ids = {part["rows"][place][0] for part in parts for place, *_ in part["waits"]}
    return dict(s.execute(select(Exercise.id, Exercise.name).where(Exercise.id.in_(ids))).all())


def _keep(s, user, by: str, parts: list[dict], took: tuple[str, ...] = ()) -> dict:
    """A new question of these parts, in place of those of the tokens in took."""
    n = 1 + max((data["n"] for _, data in _standing(s, user.id)), default=0)
    data = {"operation": OPERATION, "n": n, "parts": parts, "took": took}
    token, _ = weight.pend(s, user, by, data, [], duration=None)
    return _shown(s, user, token, data)


def _same(part: dict) -> str:
    """What makes two parts one: the numbers, not the place a set fell on, the set it was judged by or what was said of it
    beside them. A session of its own is any that is: each call that asks for one is given another id."""
    return json.dumps([None if part.get("apart") else part["session"], part["date"], part.get("notes"), part.get("changes"),
                       [(row[0], *row[2:6]) for row in (part["rows"][place] for place, *_ in part["waits"])]], sort_keys=True)


def _second(parts: list[dict]) -> str:
    """The way in for a true second set, where what waits can be one: an edit is of the sets there are."""
    return SECOND if _kind(parts) == "log" else ""


def joined(s, user, by: str, asked: dict[int, dict]) -> dict | None:
    """The questions of a call's items as one, in the place of each. asked: {item: the row of held that asks its own}. An
    entry said twice in the call is two; one that waited before the call is the one that waits."""
    rows, kept = [row for _, row in sorted(asked.items())], dict(_standing(s, user.id))
    new = {token_of(row) for row in rows if "note" not in row}
    waited = tuple(dict.fromkeys(token for token in map(token_of, rows) if token not in new))
    if len(rows) < 2 or not new and len(waited) == 1:  # one question already
        return next(iter(rows), None)
    before = [part for token in waited for part in kept[token]["parts"]]
    parts = [*({**part, "item": item} for item, part in enumerate(before, 1 + max(asked))),
             *({**part, "item": item} for item, row in sorted(asked.items()) if token_of(row) in new
               for part in kept[token_of(row)]["parts"])]
    s.execute(delete(pending).where(pending.c.user_id == user.id, pending.c.token.in_(new.union(waited))))
    row = _keep(s, user, by, parts, (*waited, *(token for one in waited for token in kept[one]["took"])))
    for token in waited:
        weight.put_right(s, user.id, token, lambda answer: _asks_now(answer, row))
    return {**row, "note": TOOK + _second(parts)} if waited else row


def _day(s, user_id: int, part: dict) -> date | None:
    """The day its session is of now, or None while that is deleted."""
    row = s.scalar(select(Session).where(Session.id == part["session"], Session.user_id == user_id))
    return date.fromisoformat(part["date"]) if row is None else None if row.deleted_at is not None else row.date


def _and(some: list[str]) -> str:
    return " and ".join(filter(None, (", ".join(some[:-1]), some[-1])))


def _shown(s, user, token: str, data: dict) -> dict:
    """One question as an assistant and the day page read it: what waits, why, what to ask, and the whole call of log
    for a yes and for a no, so nothing else has to be known to answer it."""
    from app.services import lifts
    today, units = users.today_for(user), users.units_for(user)
    waits = [(part, [(part["rows"][place], top, day) for place, top, day in part["waits"]]) for part in data["parts"]]
    names = _names(s, data["parts"])
    each = {lift: name in LISTED and LISTED[name].load_type == "per_hand" for lift, name in names.items()}

    def shown(kg) -> str:
        return formatting.show(kg, "weight_kg", units=units)

    what, why, weights = [], {}, []
    for part, some in waits:
        on = _day(s, user.id, part) or date.fromisoformat(part["date"])
        what.append(f"{lifts.sets_text([(names[row[0]], *row[2:]) for row, *_ in some], units)} "
                    f"{'in a change to the session of' if 'changes' in part else 'on'} {formatting.day(on, today)}")
        for (lift, _, kg, reps, *_), top, _ in some:
            if not far(kg, top):  # a part of a set that waits, and no question itself
                continue
            why.setdefault(f"far above your heaviest {names[lift]} in the last year, {shown(top)}", {})[
                shown(kg) + (f" for {formatting.show(reps, 'count')}" if reps else "")] = True
            weights.append(shown(kg) + (" in each hand" if each[lift] else ""))
    weights = list(dict.fromkeys(weights))
    other = "a slip, or a number in " + ("kg" if units.weight == "lb" else "lb")

    def call(action: str, word: str) -> dict:
        return {"kind": OPERATION, "details": {"action": action, "proposal": token}, "key": f"{word}-{token[:24]}"}

    return {"what": _and(what),
            "why": " ".join(f"{_and(list(sets))} {'is' if len(sets) == 1 else 'are'} {top}." for top, sets in why.items()),
            "ask": ASK.format(is_="is" if len(weights) == 1 else "are", weights=_and(weights), then=THEN[_kind(data["parts"])],
                              else_=("both hands together, " if any(each.values()) else "") + other),
            "log_if_yes": call("confirm", "yes"), "log_if_no": call("cancel", "no")}


def _kind(parts: list[dict]) -> str:
    return "edit" if "changes" in parts[0] else "log"  # a call is one function's, so its parts are of one kind


def said(held: list[dict]) -> str:
    """The sentence a summary ends with when sets wait."""
    return f" {YET}{_and([row['what'] for row in held])}."


def asked(row: dict) -> dict:
    """The answer when nothing of the call is written."""
    return rules.error("ask_first", f"{said([row]).strip()} {row['why']}", row["ask"], held=[row])


def beside(out: dict, row: dict) -> dict:
    """An answer that wrote the rest, with what waits."""
    return {**out, "held": [row], "summary": out["summary"] + said([row])}


def _asks_now(answer: dict, row: dict) -> dict:
    """A kept answer whose question another has taken in: what it wrote is still so, and it asks that one."""
    return asked(row) if "error" in answer else {**answer, "held": [row]}


def token_of(row: dict) -> str:
    return row["log_if_yes"]["details"]["proposal"]


def held(s, user) -> list[tuple[date, dict]]:
    """(a day it is of, its question) for each call that waits, the first asked first. It goes with its session's day, and
    is not shown while that is deleted."""
    return [(day, _shown(s, user, token, data)) for token, data in _standing(s, user.id)
            for day in sorted({_day(s, user.id, part) for part in data["parts"]} - {None})]


# ---------------------------------------------------------------- the answer

def settle(s, user, token, action: str, by: str) -> dict:
    """The person's yes or no. A no writes nothing. A yes writes the call as it was said, or nothing: one that is refused
    for what the person can put right, such as a session that is full, leaves the question waiting."""
    point = s.begin_nested()
    item = weight.take(s, user, token, by)
    if item is None:
        point.commit()
        now = next((one for one in _standing(s, user.id) if token in one[1]["took"]), None)
        if now is not None:
            out = asked(_shown(s, user, *now))
            return {**out, "message": f"{MOVED} {out['message']}"}
        return rules.error("proposal_expired", "This question was answered already, or there is no such question.",
                           "Read the day with read_log: a set that still waits is there, with what to send.")
    parts = json.loads(item.payload)["parts"]
    if action == "confirm":
        out = kept = _write(s, user, parts, by)
        if "error" in out and out["error"] not in CLOSED:
            point.rollback()
            return {**out, "fix": "The question still waits. Put that right with edit_entry, then send the same yes."}
    else:
        nothing, then = NO[_kind(parts)]
        then = then.format(ids=_and([str(part["session"]) for part in parts]))
        out = {"cancelled": True, "summary": f"{nothing} {then}"}
        kept = rules.error("proposal_expired", f"{nothing} The person said no to it.", f"{then} Use a new key.")
    point.commit()
    weight.put_right(s, user.id, token, lambda answer: answered(answer, kept))
    return out


def answered(answer: dict, out: dict) -> dict:
    """A kept answer that asked, once the person has answered: what it wrote is still so, and the sets that waited are said
    to be saved or not. One that wrote nothing was the question alone, so what the answer to it did, out, takes its place."""
    if "error" in answer:
        return out

    def since(row: dict) -> dict:
        if YET not in row["summary"]:  # it is of something else, such as a weigh-in that waits
            return row
        return {k: v for k, v in row.items() if k != "waiting"} | {
            "summary": row["summary"].replace(YET, SINCE["error" not in out])}
    kept = since({k: v for k, v in answer.items() if k != "held"})
    return kept | ({"results": [since(row) for row in answer["results"]]} if "results" in answer else {})


def _write(s, user, parts: list[dict], by: str) -> dict:
    """Every part written, or none and the refusal of the first that is not."""
    from app import items
    point, done = s.begin_nested(), []
    s.info[common.LIMIT_ASKED] = True  # weight.resolve has asked it, with the room an answer has
    try:
        for part in parts:
            sets, out = _part(s, user, part, by)
            if "error" in out:
                point.rollback()
                return out
            done.append(items.Done(part.get("item", 0), "lift_session", out, sets))
    finally:
        s.info.pop(common.LIMIT_ASKED, None)
    point.commit()
    return done[0].out if len(done) == 1 else items.answer(s, user, done)


def _part(s, user, part: dict, by: str) -> tuple[list[tuple], dict]:
    """(the sets that waited, as lifts.sets_text reads them, what writing the part answered)."""
    from app.services import entries, lifts

    def closed(why: str) -> tuple[list, dict]:
        return [], rules.error("proposal_expired", GONE.format(why=why), "If it is still wanted, send it again.")

    on = _day(s, user.id, part)
    if on is None:
        return closed("Its session was deleted")
    if "changes" in part:
        out = entries.edit_entry(user.id, lifts.KIND, part["session"], part["changes"], by, approved=True)
        out = entries.as_it_stands(out, user.id, "edit_entry", lifts.KIND, part["session"])
        return closed(out["message"].rstrip(".")) if out.get("error") not in {None, *CLOSED} else ([], out)
    by_name = {e.name: e for e in common.exercises(s, "lift", user.id)}
    names, rows = {e.id: name for name, e in by_name.items()}, [part["rows"][place] for place, *_ in part["waits"]]
    if not {row[0] for row in rows} <= set(names):
        return closed("The lift is no longer on the person's list")
    row = s.get(Session, part["session"])
    sets = [dict(zip(("exercise", "weight_kg", "reps", "time_s", "distance_m", "details"), (names[lift], *more)))
            for lift, _, *more in rows]
    last, now = {}, []
    for lift, number, *more in placed(lifts.set_rows(row), part):  # its own number, or the next where that is taken
        last[lift] = max(number, last.get(lift, 0) + 1)
        now.append((lift, last[lift], *more))
    return lifts.text_rows(sets), lifts.write_sets(s, user, row, part["session"], on, sets, now, part["notes"], by_name, by,
                                                   users.today_for(user), part.get("details"), part.get("occurred_at"))
