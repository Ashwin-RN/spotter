"""The slip check: a set far above everything the person has lifted waits for their yes (contract figures-phase-1.md, 1i).

One wrong number typed in a chat, 171 kg for a 71 kg squat, was a new best and reached a goal. So a set an assistant
sends, new or by an edit, waits when its weight is over TIMES the heaviest of that lift in the last DAYS days, and more
than SMALL_KG above it. The rest of the call is written.

It waits as a doubtful weigh-in does: a row of weight_proposal, spent once (weight.pend, weight.resolve). Three things
differ, all from having no end (weight.NO_END). It stays until it is answered, so a change of the account's choices does
not drop it. The assistant or the person's own page may answer it. And its yes is judged against the record as it
stands then, not as it stood. It goes with everything else at an erase, being of that table.

What does not wait, and why:
    a lift with no weight above 0 in those days    nothing to judge it by: a first session, a first added weight, a year off
    a step of SMALL_KG or less                     one pair of dumbbells to the next is over 1.5 times at 6 kg, and no slip
    help on an assisted lift, a band               no weight above 0 is ever kept for one
    reps, a time or a distance                     the contract covers the weight alone
    an import, a page of Spotter's, an undo        a file is shown before it is written; a page and an undo show the number

new(s, user, by, rows, on) and edited(s, user, by, session, rows, on)
    What of these sets (lifts.number_sets) waits: [Waits], one a lift, and the sets to write now.
hold(s, user, by, waits, ...)
    The questions kept, once the rest is written: the rows of an answer's held.
settle(s, user, token, action, by)
    The answer to one, from weight.resolve.
held(s, user, today, units)
    A read: the sets that wait, for the days they are of. No figure, chart, best, goal, count or file reads them.
"""
import dataclasses
import json
from datetime import date, timedelta

from sqlalchemy import func, select

from app import db, fitness_store, formatting, import_store, rules, users
from app.exercises import BY_NAME as LISTED
from app.models import Exercise
from app.services import common, weight
from app.weight_store import pending

OPERATION = "lifts"
TIMES, DAYS, SMALL_KG = 1.5, 365, 10
BY = "claude"  # only what an assistant says is checked
ASK = "Tell the person what waits and why, and ask once: is {shown} right? It could be {else_}. "
THEN = ("On their yes, call log with exactly log_if_yes. On their no, call log with exactly log_if_no, then log the right "
        "number.")
FIX = "Each row of held is one question: ask it, then send its log_if_yes or its log_if_no."
CANCELLED = {"cancelled": True, "summary": "Not saved. If the person gave the right number, log it as a new set."}
AGAIN = "These sets were already waiting: this is the same question, not a second one."
WAITS = "Not saved yet, until the person says it is right: {what}."
GONE = "That set can no longer be saved: {why}. Nothing was written and the question is closed."


@dataclasses.dataclass
class Waits:
    """One lift's sets that wait: its exercise id, each set as {row: its weight, reps, time and distance, at and old:
    the set number it takes the place of and that set as it stood, both None for a new one}, the heaviest there is and
    its day, and the sets of a session that go when the yes is given (edited)."""
    lift: int
    sets: list[dict]
    top: tuple[float, date]
    drops: list = dataclasses.field(default_factory=list)


def _tops(s, user_id: int, lifts: set[int], on: date) -> dict[int, tuple[float, date]]:
    """{lift: (its heaviest weight above 0, the last day it was lifted)} from DAYS days before on, later days too."""
    Session, Set = fitness_store.lifts()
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
    """The rule, in its one place: over TIMES the heaviest, and more than SMALL_KG above it."""
    return kg is not None and kg > TIMES * top and kg - top > SMALL_KG


def _checked(by: str) -> bool:
    return by == BY and import_store.folded()


def new(s, user, by: str, rows: list[tuple], on: date) -> tuple[list[Waits], list[int]]:
    """(the lifts that wait, the places in rows of the sets that do) for new sets, as lifts.number_sets gives them."""
    if not _checked(by):
        return [], []
    tops = _tops(s, user.id, {row[0] for row in rows}, on)
    waits: dict[int, Waits] = {}
    places = [i for i, (lift, _, kg, *_) in enumerate(rows) if lift in tops and far(kg, tops[lift][0])]
    for i in places:
        lift = rows[i][0]
        waits.setdefault(lift, Waits(lift, [], tops[lift])).sets.append({"row": list(rows[i][2:]), "at": None, "old": None})
    return list(waits.values()), places


def edited(s, user, by: str, had: list[tuple], rows: list[tuple], on: date) -> tuple[list[Waits], list[tuple]]:
    """(the lifts that wait, the sets to write now) for a session's whole new list. A weight the session already holds
    of that lift is not new. A set that waits leaves the one it would replace as it was, by its lift and number; with
    none there it is left out. When that leaves nothing, the session stays as it is and its sets go at the yes."""
    if not _checked(by):
        return [], rows
    tops = _tops(s, user.id, {row[0] for row in rows}, on)
    old, held = {row[:2]: row for row in had}, {(row[0], row[2]) for row in had}
    waits, kept = {}, []
    for row in rows:
        lift, number, kg, *_ = row
        if (lift, kg) in held or lift not in tops or not far(kg, tops[lift][0]):
            kept.append(row)
            continue
        was = old.get((lift, number))
        waits.setdefault(lift, Waits(lift, [], tops[lift])).sets.append(
            {"row": list(row[2:]), "at": number if was else None, "old": list(was[2:]) if was else None})
        if was:
            kept.append(was)
    if waits and not kept:
        kept = had
        for one in waits.values():
            one.drops = [list(row) for row in had]
    numbers: dict[int, int] = {}
    out = []
    for lift, _, *rest in kept:  # a set left out leaves no gap in its lift's numbers
        numbers[lift] = numbers.get(lift, 0) + 1
        out.append((lift, numbers[lift], *rest))
    return list(waits.values()), out


# ---------------------------------------------------------------- the question

def hold(s, user, by: str, waits: list[Waits], *, on: date, session: int | None, edit=False, new_session=False,
         notes="") -> list[dict]:
    """The questions kept, one a lift, and the rows of held that ask them. The same sets sent again while they wait are
    the same question. Called when the rest of the call is written, so a call refused keeps none."""
    standing = {_same(data): token for token, data in _standing(s, user.id)}
    out = []
    for one in waits:
        data = {"operation": OPERATION, "lift": one.lift, "sets": one.sets, "drops": one.drops, "date": on.isoformat(),
                "session": session, "edit": edit, "new_session": new_session, "notes": notes,
                "top": [one.top[0], one.top[1].isoformat()], "asked": db.utcnow().isoformat()}
        token = standing.get(_same(data))
        again = token is not None
        if not again:
            token, _ = weight.pend(s, user, by, data, [], duration=None)
        out.append({**_shown(s, user, token, data), **({"note": AGAIN} if again else {})})
    return out


def _same(data: dict) -> str:
    """What makes two questions one: all but when it was asked and the heaviest set it was judged by, which the rest of a
    call can move."""
    return json.dumps({k: v for k, v in data.items() if k not in ("asked", "top")}, sort_keys=True)


def _standing(s, user_id: int) -> list[tuple[str, dict]]:
    rows = s.execute(select(pending.c.token, pending.c.payload).where(
        pending.c.user_id == user_id, pending.c.expires_at == weight.NO_END)).all()
    found = [(row.token, json.loads(row.payload)) for row in rows]
    return sorted(((token, data) for token, data in found if data.get("operation") == OPERATION),
                  key=lambda one: (one[1]["asked"], one[0]))


def _shown(s, user, token: str, data: dict) -> dict:
    """One question as an assistant and the day page read it: what waits, why, what to ask, and the whole call of log
    for a yes and for a no, so nothing else has to be known to answer it."""
    from app.services import lifts
    today, units = users.today_for(user), users.units_for(user)
    name = s.scalar(select(Exercise.name).where(Exercise.id == data["lift"])) or "That lift"
    kg = max(one["row"][0] for one in data["sets"])
    top, day = data["top"]
    shown = formatting.show(kg, "weight_kg", units=units)
    other = "kg" if shown.endswith("lb") else "lb"
    each = LISTED.get(name) is not None and LISTED[name].load_type == "per_hand"
    if each:
        shown += " in each hand"
    since = date.fromisoformat(data["date"]) - timedelta(days=DAYS)

    def call(action: str, word: str) -> dict:
        return {"kind": OPERATION, "details": {"action": action, "proposal": token}, "key": f"{word}-{token[:24]}"}

    return {"what": f"{lifts.sets_text([(name, *one['row']) for one in data['sets']], units)} on "
                    f"{formatting.day(date.fromisoformat(data['date']), today)}",
            "why": f"The heaviest {name} since {formatting.day(since, today)} is "
                   f"{formatting.show(top, 'weight_kg', units=units)}, on {formatting.day(date.fromisoformat(day), today)}, "
                   f"and this is over {TIMES} times that.",
            "ask": ASK.format(shown=shown, else_=f"{'both hands together, ' if each else ''}a slip, or a number in {other}")
                   + THEN,
            "log_if_yes": call("confirm", "yes"), "log_if_no": call("cancel", "no")}


def said(held: list[dict]) -> str:
    """The sentence a summary ends with when sets wait."""
    return " " + WAITS.format(what=" and ".join(row["what"] for row in held))


def several(count: int) -> str:
    """The same for a call of several entries, whose summary has room for a count alone. still takes it off by it."""
    return f"{formatting.show(count, 'count')} {'lift waits' if count == 1 else 'lifts wait'} for the person's yes: see held."


def asked(held: list[dict]) -> dict:
    """The answer when nothing else of the call was there to write."""
    return rules.error("ask_first", " ".join([said(held).strip(), *(row["why"] for row in held)]),
                       held[0]["ask"] if len(held) == 1 else FIX, held=held)


def beside(out: dict, held: list[dict]) -> dict:
    """An answer that wrote the rest, with what waits."""
    return {**out, "held": held, "summary": out["summary"] + said(held)} if held else out


def still(s, user_id: int, answer: dict) -> dict:
    """A kept answer sent again, without the questions answered since."""
    open_now = {token for token, _ in _standing(s, user_id)}
    left = [row for row in answer["held"] if token_of(row) in open_now]
    if left == answer["held"]:
        return answer
    summary = answer["summary"].replace(said(answer["held"]), said(left) if left else "")
    summary = summary.replace(f" {several(len(answer['held']))}", f" {several(len(left))}" if left else "")
    out = {**answer, "summary": summary}
    if left:
        return {**out, "held": left}
    return {k: v for k, v in out.items() if k not in ("held",)}


def token_of(row: dict) -> str:
    return row["log_if_yes"]["details"]["proposal"]


def held(s, user) -> list[tuple[date, dict]]:
    """(the day it is of, its question) for each set that waits, the first asked first. A change of a session goes with
    the session's day, and is not shown while the session is deleted."""
    if not import_store.folded():
        return []
    Session = fitness_store.lifts()[0]
    out = []
    for token, data in _standing(s, user.id):
        day = date.fromisoformat(data["date"])
        if data["session"] is not None:
            row = s.scalar(select(Session).where(Session.id == data["session"], Session.user_id == user.id,
                                                 Session.deleted_at.is_(None)))
            if row is None and data["edit"]:
                continue
            day = row.date if row is not None else day
        out.append((day, _shown(s, user, token, {**data, "date": day.isoformat()})))
    return out


# ---------------------------------------------------------------- the yes

def _gone(why: str) -> dict:
    return rules.error("proposal_expired", GONE.format(why=why), "Log the set again if it is still wanted.")


def settle(s, user, token, action: str, by: str) -> dict:
    """The person's yes or no. A no writes nothing. A yes that is refused for what the person can put right, such as a
    session that is full, leaves the question waiting."""
    point = s.begin_nested()
    item = weight.take(s, user, token, by)
    if item is None:
        point.commit()
        return rules.error("proposal_expired", "This question was answered already, or there is no such question.",
                           "Read the day with get_log: a set that still waits is there, with what to send.")
    out = CANCELLED if action == "cancel" else _write(s, user, json.loads(item.payload), by)
    point.commit() if out.get("error") in (None, "proposal_expired") else point.rollback()
    return dict(out)


def _write(s, user, data: dict, by: str) -> dict:
    """The sets written: into their session where it stands, else as log would write them now."""
    from app.services import lifts
    today = users.today_for(user)
    by_name = {e.name: e for e in common.exercises(s, "lift", user.id)}
    name = next((name for name, e in by_name.items() if e.id == data["lift"]), None)
    if name is None:
        return _gone("the lift is no longer on the person's list")
    Session = fitness_store.lifts()[0]
    session = None if data["session"] is None else s.scalar(select(Session).where(
        Session.id == data["session"], Session.user_id == user.id, Session.deleted_at.is_(None)))
    if data["edit"]:
        if session is None:
            return _gone("its session was deleted")
        return lifts.put_sets(s, user, session, data["lift"], data["sets"], data["drops"], by_name, by, today)
    on = date.fromisoformat(data["date"])
    if session is None and not data["new_session"]:
        session = lifts.session_of(s, user.id, on)
    sets = [dict(zip(("weight_kg", "reps", "time_s", "distance_m"), one["row"]), exercise=name) for one in data["sets"]]
    return lifts.write_sets(s, user, session, on, sets, data["notes"], by_name, by, today)
