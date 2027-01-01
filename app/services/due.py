"""What is next in training, as the record has it, and the next step Spotter puts beside another answer (contract
first-time-set-up.md, piece 4). Read and never suggested: each sentence is a fact, and a next weight is the one the rule of
2009 gives (reads_details.rule_of) or is not said.

due(m, want) -> [Read]    workouts~due, "what should I lift today", a reader as page_reads has them. In this order:
    what was done today;
    with a program that is running: its words for today, then a line for each item of that routine, with its next weight by
        that routine's own reps. On a rest day the words name the next day, and so does a sentence after a day that is done;
    with none running: that, what became of the saved one, on how many of the last 8 of this weekday they trained, the last
        workout, the last one with lifts where that is another, and the 3 muscles trained longest ago. Who goes by a program
        alone gets no more than its state and the last workout;
    with no workout and no program: that.
    It is always about today, whatever days the rest of the call is about.
step(m, place, lifts=()) -> Due | None
    The next step beside a thing that was asked for, or that was logged, by the person's answer to next_step. UNASKED is the
    whole of what is added unasked: a place and an answer that are not in it add nothing.
beside(user_id, place, lifts=()) -> {next_step} or {}
    The same for an answer that is made somewhere else, in a read of its own, which never fails the answer. lifts: names, or
    a function of m that finds them, such as lifts_of the sessions a log wrote.

m is page_reads' _Moment. page_reads can not be imported by name here, since it imports the readers."""
import logging
from collections.abc import Callable, Collection, Iterable
from datetime import date
from typing import NamedTuple

from sqlalchemy import select

from app import formatting, lifting, pieces
from app.fitness_store import ActivitySession as Session, ActivitySet, PlanRoutine
from app.models import Exercise
from app.pieces import Ask, Read, Want
from app.wants import NEXT_STEP
from app.services import asks, days, page_reads, programs, reads_details, reads_labels, routines, wants

NAME = "workouts~due"
TITLE = pieces.answer("workouts", "due").words
NOTHING = "No workouts logged yet, and no program saved."
RULE = "Each next weight is by the usual rule, of 2009."
MUSCLES = 3
RECORD = "lift"  # the kind of a day of training with lifts on it (days.RECORDS)
LIFT, TODAY, LOGGED = "a lift asked for", "today asked for", "a workout logged"

log_ = logging.getLogger(__name__)


# ================================================================ the program

def _program(m) -> dict | None:
    """The saved program as get_routines gives it, or None."""
    def read() -> dict | None:
        row = programs.live_program(m.s, m.user.id)
        return row and programs.program_read(row, m.today, {x.name_key for x in reads_details.saved_routines(m)})
    return m._once("program", read)


def _running(m) -> dict | None:
    held = _program(m)
    return held if held and held["state"] == "running" else None


def _routine(m, name: str | None) -> PlanRoutine | None:
    return next((row for row in reads_details.saved_routines(m) if name and row.name_key == programs.name_key(name)), None)


def _its_routines(m) -> list[PlanRoutine]:
    """The routines of the program that is running."""
    held = _running(m)
    named = {programs.name_key(day["routine"]) for block in held["blocks"] for day in block["days"]} if held else ()
    return [row for row in reads_details.saved_routines(m) if row.name_key in named]


def _next_day(m) -> str:
    """The next day of the program that has a routine, or nothing: Next in Push Pull: Pull on Mon 28 Dec."""
    held = _program(m)
    if not held or not held["next"]:
        return ""
    name = held["next"]["routine"]
    gone = "" if _routine(m, name) else f" {name} is not saved now."
    return f"Next in {held['name']}: {name} on {formatting.day(held['next']['date'], m.today)}.{gone}"


# ================================================================ the next weight

def _rule(m, exercise: str, aim: int | None) -> lifting.Next | None:
    """What the rule gives for a lift, or None where it gives no weight."""
    found = reads_details._workouts(m, exercise) if aim else ()
    rule = reads_details.rule_of(m, exercise, aim, found) if found else None
    return rule if rule and not rule.stop else None


def _aim(m, exercise: str, rows: Iterable[PlanRoutine] | None = None) -> int | None:
    """The reps to go by when nobody said any: today's routine has the word where it holds the lift, then the routines
    (rows, or all there are) where they agree."""
    today = _routine(m, (_running(m) or {}).get("today"))
    held = reads_details.aims(m, exercise, [today]) if today else None
    return (held or reads_details.aims(m, exercise, rows)).one


def _short(m, exercise: str, aim: int | None) -> str:
    """62.5 kg, or 60 kg again (set 3 was 7 of 8 on 22 Dec), with the side it goes by where they differ; nothing where the rule
    gives no weight."""
    rule = _rule(m, exercise, aim)
    if rule is None:
        return ""
    weight = reads_details.weight_words(m, exercise, rule)
    if rule.rule == lifting.UP:
        said = weight + (", a large step of over 10%" if rule.large else "")
    else:
        said = f"{weight} again ({reads_details.lack_words(m, rule.lacks[0], aim)})"
    return ", ".join(filter(None, (said, reads_details.lighter_side(rule))))


def _lines(m, row: PlanRoutine | None) -> tuple[list[str], bool]:
    """(a line for each item of a routine, whether any has a next weight): Bench Press 3 x 8, next weight 62.5 kg."""
    out, given = [], False
    for item in reads_details.items_of(m, row) if row else ():
        weight = _short(m, item["exercise"], reads_details.aims(m, item["exercise"], [row]).one)
        plan = routines.item_text({**item, "weight_kg": None}, units=m.units)
        out.append(f"{m.called(item['exercise'])} {plan}" + (f", next weight {weight}" if weight else ""))
        given = given or bool(weight)
    return out, given


# ================================================================ what is due

class Due(NamedTuple):
    """says: the sentences, in the order they are needed. lines: today's routine, item by item, after them. empty: whether
    there is neither a workout nor a program."""
    says: Collection[str]
    lines: Collection[str] = ()
    empty: bool = False


def _did(m, day: date) -> str:
    """What was done on a day: Bench Press, Barbell Row, Outdoor Run and 5 climbs. Nothing when no details were given."""
    block = m.block(day)
    names = [m.called(x["exercise"]) for t in block["sessions"] for x in t["sets"]]
    names += [m.called(x["exercise"]) for x in block["cardio"]]
    climbs = len(block.get("climbs", ()))
    return formatting.joined([*dict.fromkeys(names), *([page_reads._count(climbs, "climbs")] if climbs else [])])


def _done(m, day: date, lead: str) -> str:
    did = _did(m, day)
    return f"{lead}: {did}." if did else f"{lead}, with no details."


def _last(m) -> list[str]:
    """The last workout before today, and, when it held no lifts, the last one that did."""
    before = [day for day in m.trained if day < m.today]
    lifted = [day for day in before if RECORD in m.trained[day]]
    says = [_done(m, before[-1], f"The last workout{' before today' if m.today in m.trained else ''} was on {m.on(before[-1])}")
            ] if before else []
    if lifted and lifted[-1] != before[-1]:
        says.append(_done(m, lifted[-1], f"The last with lifts was on {m.on(lifted[-1])}"))
    return says


def _longest_ago(m) -> str:
    """The muscles trained longest ago, by the rule of the days since each (lifting.days_since)."""
    rows = lifting.days_since(reads_labels.worked(reads_labels._lifted(m)), m.today)[:MUSCLES]
    said = [f"{x.name} {'today' if not x.days else page_reads._count(x.days, 'days') + ' ago'}" for x in rows]
    return (f"Trained longest ago, of the muscles trained on {lifting.TIMES} days or more: {', '.join(said)}." if said else "")


def _now(m):
    """The same person and record, today: what is next is asked of no other day."""
    if m.last == m.today:
        return m
    return page_reads._Moment(m.s, m.user, NO_ASK, m.today)


NO_ASK = Ask((), (), None, None, (), False, None, False)


def _due(m, *, whole: bool = True) -> Due:
    """whole: with no program running, all there is to say, and not the program's state and the last workout alone."""
    held, trained = _program(m), m.trained
    if not held and not trained:
        return Due([NOTHING], empty=True)
    says = [_done(m, m.today, "Done today")] if m.today in trained else []
    if _running(m):
        lines, given = _lines(m, _routine(m, held["today"]))
        after = _next_day(m) if says and held["today"] else ""  # a rest day's words name it already
        return Due([x for x in (*says, held["words"], given and RULE, after) if x], lines)
    says.append(" ".join(filter(None, ("No program is running.", held and held["words"]))))
    n, of = asks.on_this_weekday(trained, m.today)
    if whole and of > 1:  # one of them is no habit
        says.append(f"Training is on record for {n or 'none'} of the last {of} {m.today:%A}s.")
    says += _last(m)
    if whole:
        says.append(_longest_ago(m))
    return Due([x for x in says if x])


def _goes_by(m) -> str:
    return wants.of(m.s, m.user.id).acts(NEXT_STEP)


def due(m, want: Want) -> list[Read]:
    m = _now(m)
    held = _due(m, whole=_goes_by(m) != "program")
    return [read_of(m, NAME, TITLE, held)]


def read_of(m, name: str, title: str, held: Due) -> Read:
    return page_reads._read(m, name, held.says, said=title, state="empty" if held.empty else "ready",
                            entries=[page_reads._entry(line) for line in held.lines])


READERS = {"due": due}  # by the names of pieces.ANSWERS


# ================================================================ the next step

def _weight(m, lifts: Collection[str], rows: Iterable[PlanRoutine] | None = None) -> Due:
    """The next weight of each lift that has one, with why."""
    out = []
    for exercise in lifts:
        aim = _aim(m, exercise, rows)
        rule = _rule(m, exercise, aim)
        out += reads_details.given(m, exercise, f"{m.called(exercise)}, next weight", aim, rule) if rule else ()
    return Due(out)


def _weight_in_program(m, lifts: Collection[str]) -> Due:
    rows = _its_routines(m)
    return _weight(m, [x for x in lifts if reads_details.aims(m, x, rows)], rows)


def _of_today(m, lifts: Collection[str] = ()) -> Due:
    """What is due, as far as its first sentences go, while nothing is said of today's training."""
    if m.today in m.trained or m.today in days.said(m.s, m.user.id, m.today, m.today, m.today).get(days.TRAINING, {}):
        return Due(())
    held = _due(m)
    return Due(() if held.empty else page_reads._first("", held.says)[0], held.lines)


def _of_the_program(m, lifts: Collection[str] = ()) -> Due:
    return _of_today(m) if _running(m) else Due(())


def lifts_of(m, ids: Collection[int]) -> list[str]:
    """The lifts of some sessions, those of today, in the order they were done."""
    return list(dict.fromkeys(name for name, day in m.s.execute(
        select(Exercise.name, Session.date).join(ActivitySet, ActivitySet.exercise_id == Exercise.id).join(
            Session, Session.id == ActivitySet.session_id).where(
            Session.user_id == m.user.id, Session.id.in_(ids), Session.deleted_at.is_(None)).order_by(ActivitySet.id))
        if m.counts_for(day) == m.today))


def _after(m, lifts: Collection[str]) -> Due:
    """The next weight of each lift of a workout, or, with none to give, the program's next day."""
    given = [f"{m.called(x)} {weight}" for x in lifts if (weight := _short(m, x, _aim(m, x)))]
    said = f"Next time, by the usual rule of 2009: {', '.join(given)}." if given else _next_day(m) if lifts else ""
    return Due([said] if said else ())


# What is added unasked: by where, then by the person's answer to next_step (app/wants.py).
UNASKED: dict[str, dict[str, Callable[..., Due]]] = {
    LIFT: {"program": _weight_in_program, "when_asked": _weight, "always": _weight},
    TODAY: {"program": _of_the_program, "when_asked": _of_today, "always": _of_today},
    LOGGED: {"always": _after}}


def step(m, place: str, lifts: Collection[str] = ()) -> Due | None:
    m = _now(m)
    work = UNASKED[place].get(_goes_by(m))
    held = work(m, lifts) if work else None
    return held if held and held.says else None


def beside(user_id: int, place: str, lifts: Callable[..., Collection[str]] | Collection[str] = ()) -> dict:
    """{next_step} for an answer made somewhere else, or {}. A read that fails leaves it out: the answer it stands beside is
    whole without it, and what was logged is logged."""
    def work(s, user, today) -> str | None:
        m = page_reads._Moment(s, user, NO_ASK, today)
        held = step(m, place, lifts(m) if callable(lifts) else lifts)
        return held and " ".join([*held.says, *(f"{line}." for line in held.lines)])
    try:
        said = page_reads._open(user_id, work)
    except Exception as error:  # noqa: BLE001 - whatever it was, it is this sentence's alone
        log_.error("A next step could not be read: %s.", type(error).__name__)
        return {}
    return {"next_step": said} if isinstance(said, str) else {}
