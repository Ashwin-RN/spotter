"""Lift sessions: logging sets, and reading every session back as numbers.

log_lifts(user_id, data, by)
    data: date (YYYY-MM-DD; blank = the person's today; never after today, at most two years back),
    sets [{exercise, weight_kg or weight_lb, reps or time_s or distance_m and time_s, exact?}] (1 to 60; what a set
    takes is its lift's, rules.check_session), notes (optional, up to 2,000 characters),
    new_session (optional), details (optional, of a set in it and of the whole workout beside date), occurred_at.
    What was said of a set or of the workout beside its numbers (shapes.DETAILS) comes under one name, details, and is
    checked by details.check. A set's go where its weight goes: it is the last of its items (common.set_row). A workout's
    are its row's own. An add's go over those the session has, as an edit's do. occurred_at, when it started, is an ISO
    time with its UTC offset on the session's day, as a cardio entry's is. An add that names one keeps the earlier.
    allow_repeat is read by nothing: an old client may still send it. A weight_lb is
    kept in kg (rules.check_session); the summary and every best's text are in the person's units
    (contract units.md), and a set sent in lb while the person has not chosen carries units_note.
    Which session (contract gym-logging.md): the person's live session with that date as stored, the
    highest id, under the lock. new_session true, or no such session: a new one, its sets numbered per
    exercise in the order given. Otherwise an add to it, whoever started it (web, import, assistant).
    An add is an edit of the session: the session as it stands is kept as a version (why edit), the new
    sets are appended and carry each exercise's set numbers on, the notes are joined on a new line, the
    key is worked out again over the whole session (an imported one keeps its key), and updated_at moves.
    It is refused, with nothing written, when the session would pass 60 sets or its notes 2,000
    characters.
    A set's exercise is the person's own word or a listed name (contract exercise-list.md, R3 to R5, note (i)): a
    plain word, a default's own name too, takes the lift the person's live sets point to among the candidates that
    fit the set (rules.check_session with logging, the history from last_logged): none of those logged, the first
    that fits; one, that one; two or more, the call is refused as pick_lift and nothing is written. A set with exact
    true is taken as written.
    There is no duplicate guard: a set said again is added, and duplicate is false but for a numbered set sent again.
    That one is a repeat and writes nothing. What was said of it that the kept one lacks is named in the summary, with
    the edit_entry that adds it (not_added). A label's word that is new to the person ends the summary with those of that
    kind they held before (labels.new_words), and is in new_words for an answer of several.
    A set with no reps (a hold, a carry) has no estimated max and no heaviest weight: metrics.epley and
    metrics.max_weight count only sets of reps, so history and _prior read it and Epley skips it. A lift of another
    kind (best_kind: help, band, hold, carry) takes its own bests instead (contract exercise-list.md, "Bests";
    metrics.other_bests): least help or most reps at it, most reps, the longest hold at a weight, the heaviest load
    over a distance. Its first session names its record's figure as the mark to beat.
    The per-hand check (contract exercise-list.md, decision 32, R12, R13; hand_check): a set of a per_hand lift
    (dumbbells, kettlebells, two cables) is stored as sent, one hand's weight. Its heaviest set in the call, doubled,
    is the pair total, compared with the person's heaviest live set of one bar lift (compared_lift), the call's own
    sets of it counted, each figure as the person sees it. Above it, the result carries hand_check, one line a lift,
    asking once: no line when an earlier live set of the same lift, logged after the bar lift's first live set above
    0 kg (set ids, the order of logging), doubled, is already above that bar best, since the person was asked then.
    Whenever the bar lift is logged above 0 kg the call log notes that the check ran (pair_note): the bare marker
    pair=ran, no figure of the person's.
    New bests are found against every earlier set of each lift: every session that comes before this
    one in the one order (see metrics.on_or_before). For a new session dated today that is every
    session, a later-dated one included; for a back-dated one, the ones on or before its date. An add
    reports the bests of the whole session that it did not hold before the add.
    A new session that is the current Monday-to-Sunday week's first workout ends its summary with the weeks in a
    row with a workout (contract workout-streak.md; trends.week_had_workout, then trends.first_workout_line). An add
    never does: its session already counted in its week. A session dated in an earlier week reads neither.

history(s, user_id, today, last_day=None, names=None)
    Every live session, or those with one of the lifts of these names, whatever its date, worked through in the one order (effective date, then
    id; see metrics.on_or_before): one point per session per lift (that session's best estimated
    max), the best set, the most reps of a lift never done above 0 kg (reps_only), and the new bests
    with their dates. today orders; it never drops a row.
    The best set's estimated max comes back at 1 dp; every other value at the working precision.

records(sessions)
    From history's sessions, no read of its own: each lift of another kind than standard with its best set by its
    kind, for get_progress' summary and the pages. record_figure and record_words say one in words.

moved(history, name, first, last)
    How one lift moved over a period, for every answer and page that says so: its best in the period's last days
    against its best in the days before the period began (metrics.windows), by the lift's own measure (best_kind).

rounded_best(best) and best_text(best, units=None)
    A new best for a result: an estimated max and the one it beat at 1 dp together, or both at 2 dp
    when they would read the same at 1 dp (D5). best_text says the pair the same way, in the person's
    units, from the unrounded best: a pair that reads the same in lb widens to 0.01 lb (decision 10).

A set far above everything the person has lifted waits for their yes, and the rest is written (slips).

Every write here locks the user row first (common.lock_user), then checks the write limit
(common.check_write_limit: 120 writes in 10 minutes), before any other read or work.
"""

from collections import Counter, namedtuple
from collections.abc import Collection, Iterable, Sequence
from datetime import date, datetime, timezone
from types import SimpleNamespace
from typing import NamedTuple

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app import calllog, db, details, formatting, lifting, links, metrics, rules, users, weight_store
from app.exercises import BY_NAME as LISTED, FAMILIES
from app.fitness_store import ActivitySession as LiftSession, ActivitySet as LiftSet, PlanGoal
from app.models import IMPORTED, Exercise
from app.services import labels, slips, trends, weight
from app.services.common import (
    SET_FIELDS, check_by, check_data, check_write_limit, dedupe_key, details_sent, exercises, keep_version, lacking,
    lock_user, new_set, no_account, own, row_dict, said_after, said_left_out, sent, set_row, set_said, stated_time, truthy,
    with_details, with_units_note,
)

KIND = "lift_session"
BEST_LABELS = {"estimated_max": "estimated max", "weight": "heaviest weight", "least_help": "least help",
               "reps": "most reps", "time": "longest hold", "carry": "heaviest load"}
# A best's quantity, by its kind: the value and the one it beat are shown at it.
BEST_QUANTITIES = {"estimated_max": "estimated_max", "reps": "reps", "time": "seconds"}
# Which bests a lift takes, by what a set of it records (contract exercise-list.md, "Bests"); help comes first.
KIND_OF_MEASURES = {("reps",): "band", ("weight", "time"): "hold", ("weight", "distance", "time"): "carry"}
# Why a lift of another kind than standard has no estimated max, on the Progress page's Lifts card.
NO_ESTIMATE = {"help": "Not worked out with help", "band": "Not worked out for a band",
               "hold": "Not worked out for a hold", "carry": "Not worked out for distance"}


def best_kind(name) -> str:
    """Which bests a lift takes (metrics.prs' kind): help on Assisted Pull-Up and Assisted Dip, band on a lift of
    reps alone, hold on a lift of weight and time, carry on a carry or a sled (weight, distance and time), else
    standard (the estimated max and the heaviest weight). A name not on the list, a retired one, is standard."""
    if rules.takes_help(name):
        return "help"
    return KIND_OF_MEASURES.get(rules.measures_of(name), "standard")


def _quantity(p: dict) -> str:
    return BEST_QUANTITIES.get(p["kind"], "weight_kg")


def _widened(p: dict, units=None) -> bool:
    """Whether a best and the one it beat read the same in the shown unit: then both widen. In kg only an
    estimated max can (at 1 dp, so both show and round at 2 dp); a heaviest weight is shown at its stored 2 dp.
    In lb either can: 102.06 and 102.05 kg are both 225 lb. metrics.prs needs the new one strictly above at
    2 dp, and 0.01 lb tells two such numbers apart (decision 10)."""
    quantity = _quantity(p)
    return (formatting.show(p["value"], quantity, units=units)
            == formatting.show(p["previous"], quantity, units=units))


def rounded_best(p: dict) -> dict:
    """A copy of a best with value and previous rounded together for a result (D5). A heaviest weight
    stays as entered."""
    if p["kind"] != "estimated_max":
        return dict(p)
    wide = _widened(p)  # in kg: the number fields never move with the units
    return {**p, "value": formatting.rounded(p["value"], "estimated_max", widened=wide),
            "previous": formatting.rounded(p["previous"], "estimated_max", widened=wide)}


def best_text(p: dict, units=None) -> str:
    """'Back Squat estimated max 81.7 kg, up from 70 kg': the lift, then best_phrase."""
    return f"{p['exercise']} {best_phrase(p, units)}"


# The keys a best carries for its words only, never in a result: a hold's weight, a carry's distance, help.
BEST_PLACES = ("weight_kg", "previous_weight_kg", "distance_m", "previous_distance_m")


def best_said(p: dict, units=None, page: bool = False) -> tuple[str, str, str | None]:
    """A best in words, in pieces: (its name, its figure, the figure it beat or None), as ('estimated max', '81.7 kg', '70 kg').
    The pair widens together (D5), judged in the shown unit. Give it the unrounded best: a figure rounded at a kg step can read
    0.1 lb off in lb. The other kinds (exercise-list.md, "Bests") name where the best stands, so it never reads against the record
    beside it: '45 s at 10 kg', and '60 s at 0 kg' for an earlier hold at another weight, '36 kg over 40 m', '8 with 20 kg help',
    and help, a minus weight, as help: '20 kg', 'no help'. A distance is in metres on every account. page: a no-break space
    before each unit."""
    kind, beat = p["kind"], p["previous"]
    wide = beat is not None and _widened(p, units)

    def show(value, quantity=None, widened=wide) -> str:
        return formatting.show(value, quantity or _quantity(p), page=page, widened=widened, units=units)

    if kind == "least_help":
        return BEST_LABELS[kind], show(abs(p["value"])) if p["value"] else "no help", None if beat is None else show(abs(beat))
    value, previous = show(p["value"]), None if beat is None else show(beat)
    if kind == "time":
        here, there = p.get("weight_kg"), p.get("previous_weight_kg")
        value += f" at {show(here, 'weight_kg', False)}" if here else ""
        if previous is not None and there is not None and there != here:
            previous += f" at {show(there, 'weight_kg', False)}"
    elif kind == "carry":
        here, there = p.get("distance_m"), p.get("previous_distance_m")
        value += f" over {show(here, 'metres', False)}" if here is not None else ""
        if previous is not None and there is not None and there != here:
            previous += f" over {show(there, 'metres', False)}"
    elif kind == "reps" and p.get("weight_kg") is not None:  # on an assisted lift: the help it was done with
        helped = p["weight_kg"]
        value += " with no help" if helped == 0 else f" with {show(abs(helped), 'weight_kg', False)} help"
    return BEST_LABELS.get(kind, kind), value, previous


def best_phrase(p: dict, units=None, page: bool = False) -> str:
    """A best in words, after its lift (best_said): 'estimated max 81.7 kg, up from 70 kg', 'longest hold 90 s at 10 kg, up from
    60 s at 0 kg', 'most reps 8 with 20 kg help, up from 6', and help that went down: 'least help 20 kg, down from 30 kg', 'no
    help, down from 10 kg'."""
    name, value, previous = best_said(p, units, page)
    if p["kind"] == "least_help":
        return f"{f'{name} {value}' if p['value'] else value}, down from {previous}"
    return f"{name} {value}, up from {previous}"


def first_text(lift: str, lift_sets: list[tuple], units=None) -> str:
    """'First Back Squat session: estimated max 70 kg is the mark to beat.' Heaviest weight when no set
    is 1 to 10 reps; nothing to measure when no set counts at all. A lift of another kind than standard (best_kind)
    names its record's figure: 'First Plank session: longest hold 60 s is the mark to beat.' Sets are (weight,
    reps) or (weight, reps, time_s, distance_m)."""
    kind = best_kind(lift)
    if kind != "standard":
        top = record_of(kind, [(x[0], x[1], *(list(x[2:]) + [None, None])[:2]) for x in lift_sets])
        if top is not None:
            return f"First {lift} session: {record_figure(kind, top, units)} is the mark to beat."
        return f"First {lift} session."
    estimate, heaviest = metrics.session_best(lift_sets), metrics.max_weight(lift_sets)
    if estimate is not None:
        return (f"First {lift} session: estimated max {formatting.show(estimate, 'estimated_max', units=units)} "
                "is the mark to beat.")
    if heaviest is not None:
        return f"First {lift} session: {formatting.show(heaviest, 'weight_kg', units=units)} is the mark to beat."
    return f"First {lift} session."


def _record_key(kind: str, x: tuple) -> tuple | None:
    """A set's place in its kind's order (exercise-list.md, "Bests"), higher is better, or None when it does not
    count: help the weight then the reps, band the reps, hold the time then the weight, carry the weight then the
    distance."""
    w, r, t, d = x
    picked = {"help": (w, r), "band": (r,), "hold": (t, w), "carry": (w, d)}.get(kind)
    return None if picked is None or None in picked else picked


def record_of(kind: str, sets: list[tuple]) -> tuple | None:
    """The best of these (weight, reps, time_s, distance_m) sets by the kind's order, the first on a tie. None with
    none that counts, or for the standard kind."""
    best = None
    for x in sets:
        key = _record_key(kind, x)
        if key is not None and (best is None or key > best[0]):
            best = (key, x)
    return None if best is None else best[1]


def record_figure(kind: str, x: tuple, units=None, page: bool = False) -> str:
    """A record's figure in words, where it stands named as a best names it: 'least help 20 kg' ('no help' at
    0 kg), 'most reps 15', 'longest hold 90 s' ('longest hold 60 s at 10 kg' with weight), 'heaviest load 32 kg
    over 40 m'."""
    w, r, t, d = x

    def show(value, quantity):
        return formatting.show(value, quantity, page=page, units=units)

    if kind == "help":
        return "no help" if w == 0 else f"least help {show(abs(w), 'weight_kg')}"
    if kind == "band":
        return f"most reps {show(r, 'reps')}"
    if kind == "hold":
        return f"longest hold {show(t, 'seconds')}" + (f" at {show(w, 'weight_kg')}" if w else "")
    return f"heaviest load {show(w, 'weight_kg')}" + (f" over {show(d, 'metres')}" if d is not None else "")


def record_words(lift: str, rec: dict, units=None, page: bool = False) -> str:
    """A record's set in words, as the set reads (R14): '90 s', '60 s at 10 kg', '40 m at 32 kg each in 45 s',
    '8 reps with 20 kg help', '15 reps', with ' a side' for one side at a time. page: a no-break space before each
    unit, for a page."""
    row = LISTED.get(lift)
    w, r, t, d = rec["weight_kg"], rec["reps"], rec["time_s"], rec["distance_m"]
    space = "\u00a0" if page else " "

    def show(value, quantity):
        return formatting.show(value, quantity, page=page, units=units)

    if d is not None:
        done = show(d, "metres")
    elif t is not None:
        done = show(t, "seconds")
    else:
        done = f"{show(r, 'reps')}{space}{formatting.counted(show(r, 'reps'), 'reps')}"
    if row is not None and row.sides == "each":
        done += " a side"
    if w is not None and w < 0:
        weight = f"with {show(-w, 'weight_kg')} help"
    elif w:
        weight = f"at {show(w, 'weight_kg')}{' each' if row is not None and row.load_type == 'per_hand' else ''}"
    else:
        weight = None
    after = f"in {show(t, 'seconds')}" if d is not None and t is not None else None
    return " ".join(x for x in (done, weight, after) if x)


def records(sessions: list[LiftSession]) -> dict[str, dict]:
    """{lift: {kind, weight_kg, reps, time_s, distance_m, date}}: for each lift of another kind than standard
    (best_kind) in these sessions, its best set by its kind's order (record_of), with its session's real date. The
    sessions in the one order, as history gives them, so a tie keeps the earlier set. No read of its own."""
    kinds: dict[str, str] = {}
    best: dict[str, tuple] = {}
    for t in sessions:
        for x in sorted(t.sets, key=lambda x: x.id):
            name = x.exercise.name
            kind = kinds.get(name) or kinds.setdefault(name, best_kind(name))
            if kind == "standard":
                continue
            row = (x.weight_kg, x.reps, x.time_s, x.distance_m)
            key = _record_key(kind, row)
            if key is not None and (name not in best or key > best[name][0]):
                best[name] = (key, row, t.date)
    return {name: {"kind": kinds[name], "weight_kg": row[0], "reps": row[1], "time_s": row[2],
                   "distance_m": row[3], "date": on.isoformat()} for name, (_, row, on) in best.items()}


def _joined(items: list[str]) -> str:
    """'A', 'A and B', 'A, B and C'; '' for none."""
    if len(items) < 2:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _set_words(name: str, w, r, t, d, units=None) -> tuple:
    """One set's words (contract exercise-list.md R14): (what is done, its weight, what follows the weight, whether
    it is a set of reps). What is done is the reps, the seconds or the metres, with " a side" for a lift done one side
    at a time. The weight is "at 25 kg", "at 25 kg each" for a pair, "with 20 kg help" for a minus weight, or None at
    0 kg. After the weight, a carry's time: "in 45 s". The load type and sides are the list's; a name not on it, a
    retired one or "?", reads plain."""
    row = LISTED.get(name)
    side = " a side" if row is not None and row.sides == "each" else ""
    if d is not None:
        done = formatting.show(d, "metres")
    elif t is not None:
        done = formatting.show(t, "seconds")
    else:
        done = formatting.show(r, "reps") if r is not None else ""
    if w is not None and w < 0:
        weight = f"with {formatting.show(-w, 'weight_kg', units=units)} help"
    elif w:
        each = " each" if row is not None and row.load_type == "per_hand" else ""
        weight = f"at {formatting.show(w, 'weight_kg', units=units)}{each}"
    else:
        weight = None
    after = f"in {formatting.show(t, 'seconds')}" if d is not None and t is not None else None
    return done + side, weight, after, t is None and d is None


def sets_text(sets: list[tuple], units=None) -> str:
    """The sets of (exercise, weight, reps[, time_s, distance_m[, details]]) in words, a lift at a time. All alike are
    counted (_alike): "Back Squat 3 \u00d7 5 at 80 kg, paused". Sets that differ stand in their order (_in_order): "Bench Press
    70 kg \u00d7 5, 5, 5, then 60 \u00d7 6". Lifts are joined as a list, or are a sentence each where something was said of a
    set."""
    by_lift: dict[str, list] = {}
    for rows in lifting.whole(sets, lambda x: x[0], _told):
        by_lift.setdefault(rows[0][0], []).append(rows)
    lines = [f"{name} {_alike(held, units) or _in_order(held, units)}" for name, held in by_lift.items()]
    return ". ".join(lines) if any(map(_told, sets)) else _joined(lines)


def _told(x: Sequence) -> dict:
    """What was said of a set, from the tuple sets_text takes."""
    return x[5] if x[5:] and x[5] else {}


def set_text(rows: Sequence[tuple], units=None) -> tuple[str, str]:
    """(one set in one line, what was said of the whole of it), from its rows, the first and then each drop or rest-pause, as
    sets_text takes them: ("80 kg \u00d7 8, then 60 \u00d7 6, then 40 \u00d7 8", "drop set"). Of the whole are the
    words for how the first was done, and those that every part after it shares. The rest stands beside its own numbers."""
    parts, said = _parts(rows, units), _of_whole(rows)
    return ", then ".join(short if n else full for n, (full, short) in enumerate(parts)), ", ".join(said)


def _of_whole(rows: Sequence[tuple]) -> list[str]:
    if len(rows) == 1:
        return []
    first, *then = (_told(x).get(HOW) or [] for x in rows)
    return list(dict.fromkeys([*first, *(word for word in (then or [[]])[0] if all(word in some for some in then))]))


def _parts(rows: Sequence[tuple], units=None) -> list[tuple[str, str]]:
    """Each row of one set in words, in full and with no unit after its weight, with what was said of it alone (_rows_said)."""
    return [tuple(", ".join(filter(None, (text, own))) for text in (full, short)) for full, short, own in _rows_said(rows, units)]


def _rows_said(rows: Sequence[tuple], units=None) -> list[tuple[str, str, str]]:
    """Each row of one set: its numbers in full, the same with no unit after its weight, and what was said of it and not of the
    whole set (_of_whole)."""
    whole, out = _of_whole(rows), []
    for name, w, r, *rest in rows:
        (t, d), told = (*rest[:2], None, None)[:2], rest[2] if rest[2:] and rest[2] else {}
        own = {k: v for k, v in told.items() if k not in (lifting.SAME_SET, HOW)}
        own |= {HOW: how} if (how := [word for word in told.get(HOW) or () if word not in whole]) else {}
        full = short = _mixed(*_set_words(name, w, r, t, d, units))
        if w is not None and w > 0 and t is None and d is None:
            short = full.replace(formatting.show(w, "weight_kg", units=units),
                                 formatting.show(w, "weight_kg", unit=False, units=units), 1)
        out.append((full, short, details.words(own, units)))
    return out


HOW = "technique"  # the label for how a set was done (shapes.DETAILS)


def _alike(held: list[Sequence[tuple]], units=None) -> str | None:
    """A lift's sets, each its rows, when all read alike and none went on, else None. They are alike by their shown words (R8),
    so two sets that read 225 lb \u00d7 5 read "2 \u00d7 5 at 225 lb" whatever kg they hold. Each kind's words
    (exercise-list.md R14): a pair "3 \u00d7 10 at 25 kg each", one side at a time "3 \u00d7 10 a side at 20 kg each", help
    "3 \u00d7 8 with 20 kg help", a hold "2 \u00d7 60 s" and "60 s at 10 kg", a carry "2 \u00d7 40 m at 32 kg each in 45 s".
    One set of time or distance reads with no count before it."""
    alike = {(_words_of(first, units), details.words(_told(first), units)) for first, *_ in held}
    if len(alike) > 1 or any(len(rows) > 1 for rows in held):
        return None
    [((done, weight, after, of_reps), said)] = alike
    count = f"{formatting.show(len(held), 'count')} \u00d7 " if of_reps or len(held) > 1 else ""
    return ", ".join(filter(None, (" ".join(filter(None, (f"{count}{done}", weight, after))), said)))


def _in_order(held: list[Sequence[tuple]], units=None) -> str:
    """A lift's sets one after the other: "60 kg \u00d7 5, 4, 70 \u00d7 3". A weight is said once for the sets that follow at it,
    and its unit once in the line. What was said of a set is in brackets after it. A drop or rest-pause follows its set by
    "then", and the next set after one says its weight again."""
    texts, at, unit = [], None, True
    for rows in held:
        _, weight, _, of_reps = _words_of(rows[0], units)
        weight = weight if of_reps and weight and weight.startswith("at ") else None  # help is said with every set
        words = []
        for full, short, own in _rows_said(rows, units):
            text = full if unit else short
            if not words and weight and weight == at:
                text = text.partition(" \u00d7 ")[2]
            words.append(f"{text} ({own})" if own else text)
            unit = unit and not weight
        texts.append(", then ".join(words) + (f" ({whole})" if (whole := ", ".join(_of_whole(rows))) else ""))
        at = weight if len(rows) == 1 else None
    return ", ".join(texts)


def _words_of(x: Sequence, units=None) -> tuple:
    return _set_words(*(*x[:5], None, None)[:5], units)


def _mixed(done: str, weight, after, of_reps: bool) -> str:
    """One set among a lift's sets that differ: "60 kg \u00d7 5", "25 kg each \u00d7 10 a side", "8 reps",
    "8 reps with 20 kg help", "60 s at 10 kg", "40 m at 32 kg each in 45 s"."""
    if of_reps and weight and weight.startswith("at "):
        return f"{weight[3:]} \u00d7 {done}"
    if of_reps:
        number, side = done.removesuffix(" a side"), " a side" if done.endswith(" a side") else ""
        done = f"{number} {formatting.counted(number, 'reps')}{side}"
    return " ".join(x for x in (done, weight, after) if x)


def session_dict(t: LiftSession) -> dict:
    """A session with its sets, in the order they were logged. time_s and distance_m are null on a set of reps. What was
    said of the workout and of a set is in its details, there only when there is any."""
    out = with_details(row_dict(t), t.details)
    out["sets"] = set_dicts(t.sets)
    return out


def set_dicts(stored: Iterable) -> list[dict]:
    """A session's stored sets as every answer gives them, a row each, in the order they were logged. A drop or a rest-pause
    is a row with the number of its set, and same_set true in its details."""
    rows = sorted(stored, key=lambda x: x.id)
    numbers = lifting.numbers((x.exercise.name, x.set_number, details.load(x.details)) for x in rows)
    return [with_details({"exercise": x.exercise.name, **{f: getattr(x, f) for f in SET_FIELDS[1:]}, "set_number": n}, x.details)
            for x, n in zip(rows, numbers)]


def whole_sets(sets: Iterable[dict], units=None) -> list[dict]:
    """The rows of set_dicts as a page or a card draws them, a set each, in the order they began: {exercise, set_number,
    said: what was said of the whole of a set with parts, such as "drop set", else "", parts: its rows, the first and then
    each drop or rest-pause, each with its words, "60 kg \u00d7 6, 1 left", and text: the set in one line, "Set 3, drop set:
    80 kg \u00d7 8, then 60 \u00d7 6, then 40 \u00d7 8"}. A warm-up is a set of its own and has a number."""
    out = []
    for rows in lifting.whole(sets, lambda x: x["exercise"], lambda x: x.get("details") or {}):
        given = [(x["exercise"], x["weight_kg"], x["reps"], x["time_s"], x["distance_m"], x.get("details")) for x in rows]
        if len(rows) > 1:
            (line, said), words = set_text(given, units), [full for full, _ in _parts(given, units)]
        else:
            told = {k: v for k, v in _told(given[0]).items() if k != lifting.SAME_SET}
            line = ", ".join(filter(None, (_mixed(*_set_words(*given[0][:5], units)), details.words(told, units))))
            said, words = "", [line]
        number = rows[0]["set_number"]
        out.append({"exercise": rows[0]["exercise"], "set_number": number, "said": said,
                    "parts": [{**x, "words": text} for x, text in zip(rows, words)],
                    "text": f"Set {formatting.show(number, 'count')}{f', {said}' if said else ''}: {line}"})
    return out


def only_part(said) -> dict:
    """Of what was said of a set, whether it is a part of the one before it, for a line that says a set's numbers alone."""
    return {lifting.SAME_SET: True} if lifting.goes_on(said or {}) else {}


def begun(rows: Iterable[tuple], seen: Collection[int] = ()) -> list[tuple]:
    """Sets, from their items, with the first of each lift a set of its own whatever was said: nothing is before it that
    could go on. seen: the lifts with a set before these."""
    out, seen = [], set(seen)
    for row in rows:
        if row[0] not in seen and lifting.goes_on(set_said(row)):
            row = with_said(row, {lifting.SAME_SET: None})
        seen.add(row[0])
        out.append(row)
    return out


def number_sets(sets: list[dict], by_name: dict, after: dict | None = None) -> list[tuple]:
    """The items (common.SET_FIELDS, then its details when it has any) of checked sets, numbered per exercise in the
    order given, from 1 or on from after {exercise_id: highest set number held}. Logging, editing and the import use
    it. The first six are a set as the duplicate key holds it (exercise-list.md R15)."""
    counts = dict(after or {})
    keyed = []
    for x in sets:
        ex_id = by_name[x["exercise"]].id
        counts[ex_id] = counts.get(ex_id, 0) + 1
        keyed.append(_items(ex_id, counts[ex_id], x))
    return begun(keyed, after or ())


def _items(ex_id: int, number: int, x: dict) -> tuple:
    """A checked set as its items."""
    return (ex_id, number, *_full(x), *([x["details"]] if x.get("details") else ()))


def set_rows(session: LiftSession | None) -> list[tuple]:
    """The sets of a session in the order they were logged, each as set_row gives it. None of no session."""
    return [set_row(x) for x in sorted(session.sets, key=lambda x: x.id)] if session is not None else []


def still_whole(had: Sequence[tuple], sent: Sequence[tuple], kept: details.Carried, said: Sequence[dict]) -> list[dict]:
    """What is kept of each set of an edited list (details.carried), with a part of a set still one only where it follows its
    own set: the first part of a set whose beginning was taken out is the set now, and the rest go on from it. A part the
    edit itself names one is what it says. had, sent: the old list and the new one, from their items."""
    of, out, before = {}, [], {}  # the old set each old row is of; the set that each lift is at in the new list
    for n, rows in enumerate(lifting.whole(enumerate(had), lambda at: at[1][0], lambda at: set_said(at[1]))):
        of |= {place: n for place, _ in rows}
    for n, (row, told, was, named) in enumerate(zip(sent, kept.details, kept.was, said)):
        its = of.get(was, ("new", n))
        if lifting.goes_on(told):
            if lifting.goes_on(named):
                its = before.get(row[0], its)
            elif before.get(row[0]) != its:
                told = {k: v for k, v in told.items() if k != lifting.SAME_SET}
        before[row[0]] = its
        out.append(told)
    return out


def set_numbers(rows: Iterable[tuple]) -> list[int]:
    """The number of the set each of a session's rows is of, from their items, as every answer gives it."""
    return lifting.numbers((row[0], row[1], set_said(row)) for row in rows)


def highest(rows: Iterable[tuple]) -> dict[int, int]:
    """{exercise id: its highest set number} in these rows, which the next set of it goes on from."""
    top: dict[int, int] = {}
    for ex_id, n, *_ in rows:
        top[ex_id] = max(top.get(ex_id, 0), n)
    return top


def with_said(row: tuple, said: dict) -> tuple:
    """A set's items with these details over those it has, None clearing one."""
    now = details.load(details.dump({**set_said(row), **said}))
    return (*row[:len(SET_FIELDS)], *([now] if now else ()))


def set_words(w, r, t, d, units=None) -> str:
    """A set by its weight, "100 kg", or by what was done where it has none above 0: "8 reps", "60 s"."""
    if w is not None and w > 0:
        return formatting.show(w, "weight_kg", units=units)
    return _mixed(*_set_words("", w, r, t, d, units))


def text_rows(sets: list[dict]) -> list[tuple]:
    """Checked sets as sets_text reads them: (exercise, weight, reps, time_s, distance_m, details)."""
    return [(x["exercise"], *_full(x), x.get("details") or {}) for x in sets]


def stored_text(session: LiftSession, units=None) -> str:
    """sets_text of the sets a session holds."""
    return sets_text([(x.exercise.name, *set_row(x)[2:]) for x in sorted(session.sets, key=lambda x: x.id)], units)


def counted_text(rows: list[tuple]) -> str:
    """How many sets these are, from their items, by the one rule of what a set counts for (lifting.share): "12 sets",
    "4.5 sets, 2 warm-ups left out"."""
    sets = [SimpleNamespace(details=set_said(row)) for row in rows]

    def many(n, noun: str) -> str:
        shown = formatting.show(float(n), "count_avg")
        return f"{shown} {noun}{'' if shown == '1' else 's'}"

    warm = lifting.warm_ups(sets)
    return many(lifting.counted(sets), "set") + (f", {many(warm, 'warm-up')} left out" if warm else "")


def session_key(on: date, notes: str, keyed: list[tuple]) -> str:
    """What makes two sessions the same: the date, the notes and the set list (order across lifts
    does not matter; the numbering within a lift does). A set with a time or a distance counts its six items, so two
    holds that differ only in time are two sets (exercise-list.md R15); a set of reps alone counts its first four, so
    its key is the key it had before time and distance. What was said of a set is in no key."""
    return dedupe_key(on, notes, sorted(tuple(x[:4]) if all(v is None for v in x[4:6]) else tuple(x[:6]) for x in keyed))


def _links(on: date, lifts: list[str]) -> dict:
    return {"day": links.page("day", date=on),
            "progress": {lift: links.lift_page(lift) for lift in lifts}}


class SetRow(namedtuple("SetRow", [*LiftSet.__table__.columns.keys(), "exercise"])):
    """A set as history reads it: every column of its table by its name, and its lift, which has its name."""
    __slots__ = ()
    __table__ = LiftSet.__table__


class SessionRow(namedtuple("SessionRow", [*LiftSession.__table__.columns.keys(), "sets"])):
    """A session as history reads it: every column of its table by its name, and its sets in the order they were logged.
    session_dict and records read it as they read a stored one."""
    __slots__ = ()
    __table__ = LiftSession.__table__


class Lift(NamedTuple):
    name: str


class History(dict):
    """history's answer, with what it was asked: the today it was read on and names, the lifts it holds, None for every
    one. sets has every set by its lift, {lift: [(effective date, date, [(weight, reps, time_s, distance_m)])]}, a row a
    session, in the one order."""

    def __init__(self, held: dict, today: date, names: frozenset[str] | None, sets: dict[str, list[tuple]]):
        super().__init__(held)
        self.today, self.names, self.sets = today, names, sets
        self._cuts: dict[date, History] = {}

    def holds(self, names: Collection[str] | None) -> bool:
        """Whether every lift of these names is in it, None for every lift there is."""
        return self.names is None or names is not None and self.names.issuperset(names)

    def up_to(self, last_day: date | None) -> "History":
        """The same as history gives it with this last_day, from the rows held: nothing is read again."""
        if last_day is None or last_day >= self.today:
            return self
        if last_day not in self._cuts:
            self._cuts[last_day] = _worked([t for t in self["sessions"] if t.date <= last_day], self.today, self.names)
        return self._cuts[last_day]


def of_goals(s: Session, user_id: int) -> set[str]:
    """The exercises any goal of the person's is about, open or closed. One that is no lift has no sets."""
    return set(s.scalars(select(Exercise.name).join(PlanGoal, PlanGoal.exercise_id == Exercise.id).where(
        PlanGoal.user_id == user_id)))


def once(s: Session, user_id: int, today: date, names: Collection[str] | None = None,
         last_day: date | None = None) -> History:
    """history, for an answer that several sources make: kept on a session that only reads, so no set is read twice. A
    lift that was not asked for before is read and joined to those that were, so it can hold more lifts than names."""
    kept = s.info.setdefault("lift_history", {})
    held = kept.get((user_id, today))
    if held is None:
        held = kept[user_id, today] = history(s, user_id, today, names=names)
    elif not held.holds(names):
        more = _read(s, user_id, None, names, held.names)
        held = kept[user_id, today] = _worked(_together(held["sessions"], more), today,
                                              None if names is None else held.names.union(names))
    return held.up_to(last_day)


def _together(held: list[SessionRow], more: list[SessionRow]) -> list[SessionRow]:
    """The sessions of two reads of different lifts, one that is in both with the sets of both."""
    out = {t.id: t for t in held}
    for t in more:
        was = out.get(t.id)
        out[t.id] = t if was is None else t._replace(sets=sorted((*was.sets, *t.sets), key=lambda x: x.id))
    return list(out.values())


def _read(s: Session, user_id: int, last_day: date | None, names: Collection[str] | None,
          without: Collection[str] = ()) -> list[SessionRow]:
    """The person's live sessions as rows of columns, in no order, in two statements whatever there is: those dated on or
    before last_day (None: all), with their sets of the lifts of these names. names None: every session, one with no set
    too. without: lifts whose sets are left out, since they are held already."""
    if names is not None and not (names := sorted(set(names).difference(without))):
        return []
    live = [LiftSession.user_id == user_id, LiftSession.deleted_at.is_(None)]
    if last_day is not None:
        live.append(LiftSession.date <= last_day)
    wanted = [Exercise.name.in_(names)] if names is not None else [Exercise.name.not_in(sorted(without))] if without else []
    sets: dict[int, list[SetRow]] = {}
    lifts: dict[str, Lift] = {}
    for *columns, name in s.execute(
            select(*(getattr(LiftSet, key) for key in SetRow._fields[:-1]), Exercise.name)
            .join(LiftSession, and_(LiftSession.id == LiftSet.session_id, LiftSession.user_id == LiftSet.user_id))
            .join(Exercise, Exercise.id == LiftSet.exercise_id)
            .where(*live, *wanted).order_by(LiftSet.id)):
        row = SetRow._make((*columns, lifts.get(name) or lifts.setdefault(name, Lift(name))))
        sets.setdefault(row.session_id, []).append(row)
    query = select(*(getattr(LiftSession, key) for key in SessionRow._fields[:-1])).where(*live)
    if names is not None:
        query = query.where(select(LiftSet.id).join(Exercise, Exercise.id == LiftSet.exercise_id).where(
            LiftSet.user_id == user_id, LiftSet.session_id == LiftSession.id, *wanted).exists())
    return [SessionRow(*columns, sets.get(columns.id, [])) for columns in s.execute(query)]


def history(s: Session, user_id: int, today: date, last_day: date | None = None,
            names: Collection[str] | None = None) -> History:
    """Per lift, from the person's live sessions, in the one order: (effective date, id). Every
    value from metrics. No session is left out for its date: one after today (after a change of
    time zone) counts as today's, and sits after the sessions logged before it today.

    names: the lifts it is asked about, None for every one. A lift's figures go by its own sets alone, so what is given
    of these is that part of the whole one, in the same order: the sessions that hold one of them, each with its sets of
    them. Ask for every lift only where every lift is needed: the bests of a day, the areas, a summary.

    last_day (hardening D3): a day before today reads only the sessions dated on or before it, for get_log of an
    old day. A best depends only on the sessions before it in the one order, so theirs are the same. A last day of
    today or later reads every session: one dated after today counts as today's and can come first.

    One ordered pass (hardening D4): per lift, the best estimate so far, the heaviest weight so far and whether an
    earlier set exists; a session's new bests are judged against those (metrics.new_bests), as metrics.prs judges
    one session against every earlier set. It stands on rows of columns (SessionRow, SetRow), never on stored objects.

    sessions:  the sessions used, oldest first
    points:    {lift: [(date, session best)]}   one point per session with a set of 1 to 10 reps
    logged:    {lift: sessions that include the lift, at any reps}
    last:      {lift: the real date of the latest session (in the one order) that trained it}
    best_set:  {lift: {weight_kg, reps, date, estimated_max_kg}}
    reps_only: {lift: {reps, date}}  a lift with no set above 0 kg: the most reps in one set, and
               the real date of its session. A tie keeps the earlier set in the one order, as best_set
               does. A lift leaves it once any live set of it is above 0 kg. Web only: get_progress does
               not copy it. It exists because Epley is None at 0 kg, so such a lift has no best_set. A lift
               of another kind than standard (best_kind: help, band, hold, carry) is never in it: records
               gives its best set.
    bests:     {lift: [{date, exercise, kind, value, previous, session_id}]}  kind estimated_max or weight; on a
               lift of another kind, its own (metrics.other_bests), against every earlier set of it
    rep_points:  {lift: [(date, most reps)]}  a standard lift whose list row's load_type is bodyweight: the most reps
               in one set at 0 kg, one point per session with such a set (contract plateau-read.md). A retired lift,
               not on the list, has none
    time_points: {lift: [(date, longest time_s)]}  a hold (best_kind hold): the longest time of one set at 0 kg, one
               point per session with such a set
    The answer is a History: these keys, and every set by its lift for moved and by_day.
    """
    own(s, user_id)  # the person's own lifts, for best_kind: each is its own line
    names = None if names is None else frozenset(names)
    return _worked(_read(s, user_id, last_day if last_day is not None and last_day < today else None, names), today, names)


def _worked(sessions: Iterable[SessionRow], today: date, names: frozenset[str] | None) -> History:
    """history's figures, from the rows of its sessions."""
    sessions = sorted(sessions, key=lambda t: metrics.order_key(t.date, t.id, today))
    points: dict[str, list[tuple[date, float]]] = {}
    logged: dict[str, int] = {}
    last: dict[str, date] = {}
    best_set: dict[str, dict] = {}
    bests: dict[str, list[dict]] = {}
    so_far: dict[str, tuple[float | None, float | None]] = {}  # per lift with an earlier set: best estimate, heaviest
    most_reps: dict[str, dict] = {}   # per lift, the most reps in one set, whatever the weight
    weighted: set[str] = set()        # lifts with a set above 0 kg
    kinds: dict[str, str] = {}        # per lift, its bests' kind (best_kind)
    earlier: dict[str, list[tuple]] = {}  # per lift of another kind than standard: every earlier set, in full
    rep_points: dict[str, list[tuple[date, int]]] = {}   # a bodyweight lift's most reps at 0 kg, a session
    time_points: dict[str, list[tuple[date, int]]] = {}  # a hold's longest time at 0 kg, a session
    sets: dict[str, list[tuple]] = {}  # per lift, every set of each session, in full
    for t in sessions:
        by_lift: dict[str, list[tuple]] = {}
        for x in t.sets:
            name, w, r = x.exercise.name, x.weight_kg, x.reps
            by_lift.setdefault(name, []).append((w, r, x.time_s, x.distance_m))
            e = metrics.epley(w, r)
            top = best_set.get(name)
            if e is not None and (top is None or e > top["estimated_max_kg"]):
                best_set[name] = {"weight_kg": w, "reps": r, "date": t.date.isoformat(), "estimated_max_kg": e}
            if w is not None and w > 0:
                weighted.add(name)
            most = most_reps.get(name)
            if r is not None and (most is None or r > most["reps"]):
                most_reps[name] = {"reps": r, "date": t.date.isoformat()}
        on = metrics.on_or_before(t.date, today)
        for lift, lift_sets in by_lift.items():
            sets.setdefault(lift, []).append((on, t.date, lift_sets))
            logged[lift] = logged.get(lift, 0) + 1
            last[lift] = t.date
            best, heaviest = metrics.session_best(lift_sets), metrics.max_weight(lift_sets)
            if best is not None:
                points.setdefault(lift, []).append((t.date, best))
            if lift not in kinds:
                kinds[lift] = best_kind(lift)
            kind, row = kinds[lift], LISTED.get(lift)
            if kind == "standard" and row is not None and row.load_type == "bodyweight":
                most = _most_at_zero(lift_sets, 1)
                if most is not None:
                    rep_points.setdefault(lift, []).append((t.date, most))
            elif kind == "hold":
                longest = _most_at_zero(lift_sets, 2)
                if longest is not None:
                    time_points.setdefault(lift, []).append((t.date, longest))
            if lift in so_far:  # a lift's first session has no baseline, so it sets no best (metrics.prs)
                was_best, was_heaviest = so_far[lift]
                for hit in metrics.new_bests(was_best, was_heaviest, best, heaviest):
                    bests.setdefault(lift, []).append({"date": t.date.isoformat(), "exercise": lift, **hit,
                                                       "session_id": t.id})
            else:
                was_best = was_heaviest = None
            so_far[lift] = (_higher(was_best, best), _higher(was_heaviest, heaviest))
            if kind != "standard":  # its own bests, against every earlier set of it (exercise-list.md, "Bests")
                held = earlier.setdefault(lift, [])
                for hit in metrics.prs(held, lift_sets, kind):
                    bests.setdefault(lift, []).append({"date": t.date.isoformat(), "exercise": lift, **hit,
                                                       "session_id": t.id})
                held.extend(lift_sets)
    # The loop compares the unrounded estimate; the output carries it at 1 dp, in a new dict.
    best_set = {lift: {**b, "estimated_max_kg": formatting.rounded(b["estimated_max_kg"], "estimated_max")}
                for lift, b in best_set.items()}
    # A lift of another kind than standard has its own record (records), never "needs added weight".
    reps_only = {lift: most for lift, most in most_reps.items() if lift not in weighted and kinds[lift] == "standard"}
    return History({"sessions": sessions, "points": points, "logged": logged, "last": last,
                    "best_set": best_set, "reps_only": reps_only, "bests": bests,
                    "rep_points": rep_points, "time_points": time_points}, today, names, sets)


# What a lift is measured by, over any sets of it: measure -> (unit, better). Each kind of best_kind has its own, tried in
# order (MEASURED): the first that any of the sets has.
MOVES = {"estimated_max": ("kg", "up"), "heaviest_weight": ("kg", "up"), "most_reps": ("reps", "up"),
         "least_help": ("kg", "down"), "longest_hold": ("s", "up"), "heaviest_load": ("kg", "up"),
         "longest_distance": ("m", "up")}
MEASURED = {
    "standard": (("estimated_max", lambda w, r, t, d: metrics.epley(w, r)),
                 ("heaviest_weight", lambda w, r, t, d: w if w and w > 0 and r else None),
                 ("most_reps", lambda w, r, t, d: r)),
    "help": (("least_help", lambda w, r, t, d: w),),  # a minus weight: the highest is the least help
    "band": (("most_reps", lambda w, r, t, d: r),),
    "hold": (("longest_hold", lambda w, r, t, d: t if not w else None), ("longest_hold", lambda w, r, t, d: t)),
    "carry": (("heaviest_load", lambda w, r, t, d: w if w and w > 0 else None),
              ("longest_distance", lambda w, r, t, d: d)),
}
# The terms a measure holds under: two figures are compared only at the same ones. Among sets that tie, the most of it.
TERMS = {"longest_hold": ("weight_kg", 0), "heaviest_load": ("distance_m", 3)}


def _top(kind: str, sets: list[tuple]) -> dict | None:
    """The best of some sets (weight, reps, time_s, distance_m) of one lift, by its kind's own measure:
    {measure, value, terms: {weight_kg | distance_m} | None}. None when no set counts."""
    for measure, figure in MEASURED[kind]:
        held = [(value, x) for x in sets if (value := figure(*x)) is not None]
        if not held:
            continue
        name, at = TERMS.get(measure, (None, 0))
        value, best = max(held, key=lambda h: (h[0], h[1][at] or 0))
        return {"measure": measure, "value": abs(value) if measure == "least_help" else value,
                "terms": {name: best[at]} if name and best[at] else None}
    return None


def by_day(history: History, name: str, first: date | None, last: date, spans: Iterable[tuple] = ()) -> dict:
    """One lift's figure for each day it was done from first (None: the first there is) to last, for its line and for a
    comparison: {measure, unit, better, estimated, terms, days: {effective date: value}, others}.

    One measure under the same terms throughout, so that the days can be compared: the first of its kind's own (MEASURED)
    that any day has, and of its terms those that most days hold, the better figure on a tie. spans: the (first, last) of
    each stretch to be compared, in place of the one from first to last: no day outside them is read, and what the most of
    them hold comes first. others: the days it was done with no figure in that. A help is a plain number of kg. days is
    empty for a lift not done."""
    spans = list(spans) or [(first, last)]

    def held_by(days_: Iterable[date]) -> int:
        return sum(any((a is None or on >= a) and on <= b for on in days_) for a, b in spans)
    rows = [row for row in history.sets.get(name, ()) if held_by(row[:1])]
    kind, choices = best_kind(name), []
    for order, (measure, figure) in enumerate(MEASURED[kind]):
        term, at = TERMS.get(measure, (None, 0))
        found: dict = {}
        for on, _, sets in rows:
            for x in sets:
                value = figure(*x)
                if value is not None:
                    held = found.setdefault(x[at] or None if term else None, {})
                    held[on] = max(held.get(on, value), value)
        choices += [((held_by(held), -order, len(held), max(held.values())), measure, {term: holds} if holds else None, held)
                    for holds, held in found.items()]
    _, measure, terms, days = max(choices, key=lambda c: c[0], default=(None, MEASURED[kind][0][0], None, {}))
    unit, better = MOVES[measure]
    return {"measure": measure, "unit": unit, "better": better, "estimated": measure == "estimated_max", "terms": terms,
            "days": {on: abs(v) if measure == "least_help" else v for on, v in sorted(days.items())},
            "others": len({on for on, _, _ in rows} - set(days))}


def moved(history: History, name: str, first: date | None, last: date) -> dict:
    """How one lift moved over the period from first to last, first None for the whole record. history: history's, read
    up to last or later.

    {measure, unit, better: "up" | "down", estimated, now, then, last, change, last_done, first_logged}
    now, then: the best of the last and the earlier window (metrics.windows), last: of its latest session in or before
        the period, each {measure, value, terms: {weight_kg | distance_m} | None}, or None with no set there. A help is a
        plain number of kg. Full precision.
    measure, unit, better, estimated: what now is in, or then or last where there is no now.
    change: now less then at 2 dp, only when both are the same measure under the same terms. Two measures, two holds at
        two weights and two loads over two distances are two facts.
    last_done, first_logged: real dates, None for a lift not logged by last."""
    rows = [row for row in history.sets.get(name, ()) if row[0] <= last]
    out = dict.fromkeys(("now", "then", "last", "change", "last_done", "first_logged"))
    kind = best_kind(name)
    if rows:
        earlier, recent = metrics.windows(first, last, rows[0][0]) or (None, (last, last))  # a record of one day

        def best(span) -> dict | None:
            return span and _top(kind, [x for on, _, sets in rows if span[0] <= on <= span[1] for x in sets])

        out |= {"now": best(recent), "then": best(earlier), "last": _top(kind, rows[-1][2]), "last_done": rows[-1][1],
                "first_logged": rows[0][1]}
        now, then = out["now"], out["then"]
        if now and then and (now["measure"], now["terms"]) == (then["measure"], then["terms"]):
            out["change"] = round(now["value"] - then["value"], 2) + 0.0
    measure = next((end["measure"] for end in (out["now"], out["then"], out["last"]) if end), MEASURED[kind][0][0])
    unit, better = MOVES[measure]
    return {"measure": measure, "unit": unit, "better": better, "estimated": measure == "estimated_max", **out}


def _most_at_zero(sets: list[tuple], figure: int) -> int | None:
    """The highest of one figure (1 reps, 2 time_s) among sets of (weight, reps, time_s, distance_m) at 0 kg."""
    held = [x[figure] for x in sets if x[0] == 0 and x[figure] is not None]
    return max(held) if held else None


def last_logged(s: Session, user_id: int, names: list[str]) -> dict[str, date]:
    """{lift: the date of its latest live session} for those of these lifts the person has logged: the history a
    plain word's step reads in log_lifts (exercise-list.md R5). One statement."""
    if not names:
        return {}
    return dict(s.execute(
        select(Exercise.name, func.max(LiftSession.date))
        .select_from(LiftSet).join(LiftSession, LiftSession.id == LiftSet.session_id)
        .join(Exercise, Exercise.id == LiftSet.exercise_id)
        .where(LiftSession.user_id == user_id, LiftSession.deleted_at.is_(None), Exercise.name.in_(names))
        .group_by(Exercise.name)).all())


def _higher(a: float | None, b: float | None) -> float | None:
    """The higher of two values, either of which may be None."""
    return b if a is None else a if b is None else max(a, b)


def _prior(s: Session, user_id: int, exercise_ids: set, name_of: dict, on: date, today: date,
           before: int | None = None) -> dict[str, list[tuple]]:
    """{lift: [(weight, reps, time_s, distance_m)]}: every set of these lifts in the person's live sessions that come
    before the session in the one order (effective date, then id). A new session (before None): every session whose
    effective date is on or before its date, so for one dated today every session, a later-dated one included. An add
    to session `before`: the sessions dated before it, and those of its effective date with a lower id. One query."""
    query = select(LiftSet.exercise_id, LiftSet.weight_kg, LiftSet.reps, LiftSet.time_s,
                   LiftSet.distance_m).join(LiftSession).where(
        LiftSession.user_id == user_id, LiftSession.deleted_at.is_(None), LiftSet.exercise_id.in_(exercise_ids))
    if before is not None:
        same_day = LiftSession.date == on if on < today else LiftSession.date >= on  # after today counts as today
        query = query.where(or_(LiftSession.date < on, and_(same_day, LiftSession.id < before)))
    elif on < today:
        query = query.where(LiftSession.date <= on)
    prior: dict[str, list[tuple]] = {}
    for exercise_id, weight, reps, time_s, distance_m in s.execute(query):
        prior.setdefault(name_of[exercise_id], []).append((weight, reps, time_s, distance_m))
    return prior


def _full(x: dict) -> tuple:
    """A checked set as metrics.prs reads it: (weight, reps, time_s, distance_m)."""
    return x["weight_kg"], x["reps"], x.get("time_s"), x.get("distance_m")


def _best(lift: str, hit: dict, units=None) -> dict:
    return shown_best({"exercise": lift, **hit}, units)


def shown_best(raw: dict, units=None) -> dict:
    """A new best for a result, from one of history's or metrics.prs': its numbers rounded in kg, its text in the
    person's units from the unrounded one, naming where it stands. NewBest's fields alone: no place key."""
    shown = {k: v for k, v in rounded_best(raw).items() if k in ("exercise", "kind", "value", "previous")}
    return {**shown, "text": best_text(raw, units)}


def best_key(hit: dict) -> tuple:
    """What a best is a best of: its kind, and for a hold its weight, for a carry its distance (metrics.other_bests
    gives one of each). An add reports a best only when the session did not already hold it, at that figure."""
    return hit["kind"], hit.get("weight_kg") if hit["kind"] == "time" else hit.get("distance_m")


def _sent_lb(sets) -> bool:
    """Whether any set the caller sent gave its weight in lb: for units_note."""
    return isinstance(sets, list) and any(isinstance(x, dict) and sent(x.get("weight_lb")) for x in sets)


def _tail(new_bests: list[dict], firsts: list[str]) -> str:
    """What follows the sets in a summary. A lift's first session has nothing to beat, so it sets the mark rather
    than a best; the summary says so, or "No new bests" reads as a missed one."""
    tail = "".join(f" New best: {p['text']}." for p in new_bests)
    if firsts:
        tail += " " + " ".join(firsts)
    return tail or " No new bests."


def _count(n: int) -> str:
    return formatting.show(n, "count")


# ---------------------------------------------------------------- the per-hand check

PAIR_NOTE = "pair"  # the call log's key for the per-hand ratios (R12)


def compared_lift(name) -> str | None:
    """The bar lift a per_hand lift's pair total is compared with (exercise-list.md, "The per-hand check"): in the
    lift's own family its bar_total lift, the barbell one where the family holds two, else its only one; in a family
    with no bar_total lift, the same in the family its compare_with names. None for a lift that is not per_hand, a
    name not on the list, or a family with neither."""
    row = LISTED.get(name) if isinstance(name, str) else None
    if row is None or row.load_type != "per_hand":
        return None
    for family in (row.family, row.compare_with):
        bars = [m for m in FAMILIES.get(family, ()) if m.load_type == "bar_total"]
        if bars:
            return next((m for m in bars if m.equipment == "barbell"), bars[0]).name
    return None


def _live_sets(s: Session, user_id: int, names: set[str]) -> dict[str, list[tuple[int, float]]]:
    """{lift: [(set id, weight)]} for every live set of these lifts, this person's only. A set's id is the order it
    was logged in, whatever its date. One statement."""
    found: dict[str, list[tuple[int, float]]] = {}
    if not names:
        return found
    for name, set_id, weight in s.execute(
            select(Exercise.name, LiftSet.id, LiftSet.weight_kg)
            .select_from(LiftSet).join(LiftSession, LiftSession.id == LiftSet.session_id)
            .join(Exercise, Exercise.id == LiftSet.exercise_id)
            .where(LiftSession.user_id == user_id, LiftSession.deleted_at.is_(None), Exercise.name.in_(names))):
        found.setdefault(name, []).append((set_id, weight))
    return found


def _ratio(pair: float, bar: float) -> str:
    """The pair total over the bar best at 2 dp, no needless zeros and no comma: '1.25', '0.8', '2'."""
    return str(formatting.shown_number(pair / bar, "rate"))


def pair_note(items: list[str]) -> str:
    """The call log's word for the per-hand check: the bare marker 'ran' when the check had any item, '' for none.
    No id and no ratio: the call log keeps no figure of the person's (consent-and-policy.md, D22)."""
    return "ran" if items else ""


def hand_check(s: Session, user_id: int, sets: list[dict], by_name: dict,
               units=None) -> tuple[str | None, list[str]]:
    """The per-hand check over a call's checked sets, read before anything is written (module notes):
    (hand_check's text or None, the pair note's items). A lift's line: 'Dumbbell Bench Press: 50 kg each is 100 kg in
    both hands, above the heaviest Bench Press set logged, 80 kg. Ask the person once: 50 a hand, or 25 a hand? If 25,
    change it with edit_entry.' Weights in the person's units; the number stored is never changed.

    Every compare is of the figures as the person sees them, in their units at the shown step (formatting.shown_number),
    so 92.5 lb each against a 185 lb bench is at it, not above (found at C4f's review). An earlier set of the lift
    stops the line only when it was logged after the bar lift's first live set above 0 kg, in the order sets were
    logged (set ids), whatever their dates: a set logged before the bar lift was was never asked about. When the call
    holds the bar lift's first set above 0 kg, no stored set of the lift counts (exercise-list.md, note of 2026-11-19,
    C4f)."""
    heaviest: dict[str, float] = {}  # the call's heaviest set of each lift, in the order sent
    for x in sets:
        w = x["weight_kg"]
        if w is not None:
            heaviest[x["exercise"]] = max(w, heaviest.get(x["exercise"], w))
    compared = {lift: bar for lift in heaviest if (bar := compared_lift(lift)) is not None}
    if not compared:
        return None, []
    stored = _live_sets(s, user_id, set(compared) | set(compared.values()))
    lines, items = [], []

    def show(value, unit: bool = True) -> str:
        return formatting.show(value, "weight_kg", unit=unit, units=units)

    def seen(value) -> float:
        """A weight as the person sees it: in their units, at the shown step."""
        return formatting.shown_number(value, "weight_kg", units=units)

    for lift, bar in compared.items():
        bar_sets = [(i, x) for i, x in stored.get(bar, []) if x is not None and x > 0]
        bar_best = _higher(max((x for _, x in bar_sets), default=None), heaviest.get(bar))  # the call's own count
        if bar_best is None or bar_best <= 0:  # the bar lift never logged above 0 kg: nothing to compare with
            continue
        w = heaviest[lift]
        items.append(f"{by_name[lift].id}:{_ratio(2 * w, bar_best)}")
        first_bar = min((i for i, _ in bar_sets), default=None)  # None: the call holds the bar lift's first such set
        earlier = None if first_bar is None else max(
            (x for i, x in stored.get(lift, []) if i > first_bar and x is not None), default=None)
        if seen(2 * w) <= seen(bar_best) or (earlier is not None and seen(2 * earlier) > seen(bar_best)):
            continue  # not above, or the person was asked before and kept the weight
        half = show(w / 2, unit=False)
        lines.append(f"{lift}: {show(w)} each is {show(2 * w)} in both hands, above the heaviest {bar} set logged, "
                     f"{show(bar_best)}. Ask the person once: {show(w, unit=False)} a hand, or {half} a hand? "
                     f"If {half}, change it with edit_entry.")
    return (" ".join(lines) or None), items


def _with_hand_check(out: dict, check: tuple[str | None, list[str]]) -> dict:
    """A written result with the per-hand check: hand_check when a line fired, and pair=ran noted on the call's
    row. A refusal carries neither."""
    if "error" in out or "errors" in out:
        return out
    text, items = check
    if items:
        calllog.note(PAIR_NOTE, pair_note(items))
    return {**out, "hand_check": text} if text else out


def _add(s: Session, session: LiftSession, sets: list[dict], whole: list[tuple], notes: str, by_name: dict, by: str,
         today: date, units=None, said: dict | None = None, start: str | None = None) -> dict:
    """The call's sets added to the date's session, as an edit of it (see the module notes): whole is its list with them.
    Refused past rules.SESSION_SETS[1] sets or rules.TEXT_MAX characters of notes, before anything is kept or written."""
    on, held = session.date, set_rows(session)
    joined = "\n".join(t for t in (session.notes, notes) if t)
    most, errors = rules.SESSION_SETS[1], []
    if len(whole) > most:
        errors.append(rules.error(
            "sets_count_out_of_range",
            f"The session on {formatting.day(on, today)} has {_count(len(held))} set{'' if len(held) == 1 else 's'}. "
            f"{_count(len(sets))} more would "
            f"make {_count(len(whole))}, and a session holds at most {_count(most)}.",
            "Send new_session true to start another session that day, or send fewer sets."))
    if len(joined) > rules.TEXT_MAX:
        errors.append(rules.error(
            "invalid_field", f"The session's notes would be {_count(len(joined))} characters, and the most is "
                             f"{_count(rules.TEXT_MAX)}.",
            "Send shorter notes, or change the session's notes with edit_entry."))
    if errors:
        return rules.combine(errors)

    name_of = {e.id: name for name, e in by_name.items()}
    prior = _prior(s, session.user_id, {by_name[x["exercise"]].id for x in sets}, name_of, on, today, before=session.id)
    new_bests, firsts = [], []
    for lift in dict.fromkeys(x["exercise"] for x in sets):
        was = [row[2:6] for row in held if name_of.get(row[0]) == lift]
        now = was + [_full(x) for x in sets if x["exercise"] == lift]
        if not prior.get(lift):
            firsts.append(first_text(lift, now, units))
            continue
        kind = best_kind(lift)
        before = {best_key(b): b["value"] for b in metrics.prs(prior[lift], was, kind)}
        new_bests += [_best(lift, hit, units) for hit in metrics.prs(prior[lift], now, kind)
                      if best_key(hit) not in before or hit["value"] > before[best_key(hit)]]

    keep_version(s, session, by)  # every check has passed: the session as it stands is kept
    if whole[:len(held)] != held:  # a set goes in among them: all are written again, old first, as an edit does it
        session.sets = []
        s.flush()
    session.sets.extend(new_set(k) for k in whole[len(session.sets):])
    if notes:
        session.notes = joined
    if said:
        session.details = details.dump({**details.load(session.details), **said})
    if start and (session.occurred_at is None or datetime.fromisoformat(start) < session.occurred_at):
        _began(session, start)
    if session.logged_by != IMPORTED:  # an imported session keeps the key it was imported under, as an edit does
        session.dedupe_key = session_key(on, session.notes, whole)
    s.flush()
    summary = (f"Added {sets_text(text_rows(sets), units)} to the "
               "session on "
               f"{formatting.day(on, today)}. It now has {counted_text(whole)}.")
    summary = said_after(summary, said or {}, units, OF_ALL)
    lifts = list(dict.fromkeys(name_of.get(ex_id) for ex_id, *_ in whole))
    return {"kind": KIND, "id": session.id, "duplicate": False, "session": session_dict(session),
            "new_bests": new_bests, "summary": summary + _tail(new_bests, firsts), "links": _links(on, lifts)}


OF_ALL = "The workout"  # its own words stand after its sets', so whose they are is said


def _began(session: LiftSession, start: str) -> None:
    """When a workout started: kept in UTC, as the store reads it back, and as it was sent beside it."""
    session.occurred_at, session.original_time = datetime.fromisoformat(start).astimezone(timezone.utc), start


def _referenced_sets(stored: list[tuple], said: list[tuple], rows: list[dict], rows_sent: list[dict],
                     by_name: dict) -> tuple[list[tuple], list[dict], dict | None]:
    """([(a set not there yet, its row by the number it was sent with)], what was said of those that are there and they
    do not have, as edit_entry's set_details takes it, a refusal). stored: the session's sets. said: those and the ones
    that wait (slips.whole), whose numbers are taken: one of them sent again goes on waiting."""
    kept, top = {row[:2] for row in stored}, highest(said)  # each row by the number it is kept under
    held: dict[tuple[int, int], list[tuple]] = {}  # each set by the number the person is told, with its parts
    told = {row[:2]: n for rows in (said, stored) for row, n in zip(rows, set_numbers(rows))}  # as a read says the saved ones
    for row in said:
        held.setdefault((row[0], told[row[:2]]), []).append(row)
    last = highest(held)
    fresh, lacks, met = [], [], Counter()
    for row, raw in zip(rows, rows_sent, strict=True):
        set_number = raw.get("set_number")
        if type(set_number) is not int or not 1 <= set_number <= rules.SESSION_SETS[1]:
            return [], [], rules.error("invalid_set_reference", "Every targeted set needs a whole set number.",
                                       "Use the lift's next set number, or its original number to repeat a request.")
        movement = by_name[row["exercise"]].id
        part = lifting.goes_on(row.get("details") or {}) and movement in last
        if part and set_number == last[movement] + 1:  # numbered on, as a set would be: it is of the last one there is
            set_number -= 1
        key = movement, set_number
        one, there = _items(*key, row), held.get(key, [])
        if part:  # it has its set's number, so which part it is goes by its values, each of those there once
            alike = [x for x in there[1:] if x[2:6] == one[2:6]]
            was = alike[met[key, one[2:6]]] if len(alike) > met[key, one[2:6]] else None
            met[key, one[2:6]] += 1
        else:
            was = there[0] if there else None
        if was is not None:
            if was[:2] not in kept and was[:2] not in {x[:2] for _, x in fresh}:  # it goes on waiting
                fresh.append((row, (*was[:2], *one[2:])))
                continue
            if was[2:6] != one[2:6]:
                return [], [], rules.error("set_reference_conflict", "That set number already has different values.",
                                           "Read the session and edit the existing set if it needs a correction.")
            if not part and (lack := lacking(set_said(was), set_said(one))):
                lacks.append({"exercise": row["exercise"], "set_number": set_number, **lack})
            continue
        if set_number != last.get(movement, 0) + (not part):
            return [], [], rules.error("invalid_set_reference", "That set is not the next set for this lift.",
                                       "Read the current session and use the next set number.")
        top[movement], last[movement] = top.get(movement, 0) + 1, set_number
        one = (movement, top[movement], *one[2:])
        held.setdefault(key, []).append(one)
        fresh.append((row, one))
    return fresh, lacks, None


def _as_kept(x: dict, row: tuple) -> dict:
    """A checked set with what is kept of what was said of it, from its items."""
    told = set_said(row)
    return {**{k: v for k, v in x.items() if k != "details"}, **({"details": told} if told else {})}


def not_added(entry: dict, sets: list[dict], said: dict, units=None, when: str = "To add it") -> str:
    """The end of a repeat's summary: what it said of these sets, and of the whole workout, that is not kept, with the
    call that adds it (common.said_left_out). entry: the id and the revision that call names. sets: as edit_entry's
    set_details takes them."""
    words = [f"{x['exercise']} set {x['set_number']}, "
             + details.words({k: v for k, v in x.items() if k not in WHICH_SET}, units) for x in sets]
    words += [f"{OF_ALL}: {details.words(said, units)}"] if said else []
    return said_left_out(words, {"kind": KIND, **entry, **({"set_details": sets} if sets else {}),
                                 **({"details": said} if said else {})}, when)


WHICH_SET = ("exercise", "set_number")  # what names a set in a row of set_details: all else in it was said of the set


def _referenced_session(s: Session, user_id: int, session_id, on: date, today: date, data: dict, notes: str):
    if type(session_id) is not int or not 1 <= session_id < 2**63 or truthy(data.get("new_session")) or notes:
        return None, rules.error("invalid_session_reference", "A targeted set needs an existing session and no notes.",
                                 "Use its session id, or start a new session without a reference.")
    session = s.scalar(select(LiftSession).where(LiftSession.id == session_id, LiftSession.user_id == user_id,
                                                LiftSession.deleted_at.is_(None)))
    if session is None or session.date != today or on != today:
        return None, rules.error("invalid_session_reference", "There is no matching live session for today.",
                                 "Read today's session before sending a numbered set.")
    return session, None


def _set_replay(session: LiftSession, lacks: list[dict], said: dict, units) -> dict:
    lifts = list(dict.fromkeys(item.exercise.name for item in session.sets))
    left = not_added({"entry_id": session.id, "revision": session.revision}, lacks,
                     lacking(details.load(session.details), said), units)
    return {"kind": KIND, "id": session.id, "duplicate": True, "session": session_dict(session),
            "new_bests": [], "summary": "Those sets are already logged." + left, "links": _links(session.date, lifts)}


def sets_sent(rows, checked: list[dict]) -> tuple[list[dict], list[dict]]:
    """(checked, rules.check_session's sets, each with what its row as sent said of it in details, errors, which are found
    whether the numbers passed or not)."""
    rows = [row if isinstance(row, dict) else {} for row in rows[:rules.SESSION_SETS[1]]] if isinstance(rows, list) else []
    found = [details_sent("set", row.get("details"), where=f"Set {n}") for n, row in enumerate(rows, 1)]
    return ([{**x, "details": said} if said else x for x, (said, _) in zip(checked, found)],
            [err for _, errors in found for err in errors])


def log_lifts(user_id: int, data: dict | None, by: str, no_load: bool = False) -> dict:
    """Log sets of lifting: into the date's session, or a new one. Returns {kind, id, duplicate (true for a numbered replay),
    session, new_bests, summary, links[, hand_check][, units_note]} or {error, message, fix}. See the module notes for
    the rules.
    no_load: a bodyweight or band lift sent with no weight is 0 (rules.check_session), asked for by log alone."""
    data, err = check_data(data)
    err = err or check_by(by)
    if err:
        return err
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        limited = check_write_limit(s, user.id)
        if limited:
            return limited
        if not weight._allowed(s, user, by):
            return weight._refused()
        today = users.today_for(user)
        by_name = {e.name: e for e in exercises(s, "lift", user.id)}
        referenced = data.get("session_id") is not None
        on, sets, err = rules.check_session(data.get("date"), data.get("sets"), list(by_name), today,
                                            logging=not referenced,
                                            last_logged=lambda names: last_logged(s, user.id, names),
                                            no_load=no_load)
        sets, set_errs = sets_sent(data.get("sets"), sets)
        whole_said, said_errs = details_sent(KIND, data.get("details"))
        notes, notes_err = rules.text(data.get("notes"), "notes")
        if err or set_errs or said_errs or notes_err:
            return rules.combine((err["errors"] if err else []) + set_errs + said_errs + ([notes_err] if notes_err else []))
        instant, err = stated_time(user, data.get("occurred_at"), on)
        if err:
            return err
        start = instant.isoformat() if instant is not None else None
        lacks = []

        session_id, rows, apart = data.get("session_id"), data["sets"], truthy(data.get("new_session"))
        if session_id is not None:
            target, err = _referenced_session(s, user.id, session_id, on, today, data, notes)
            if err:
                return err
            stored = set_rows(target)
            said = slips.whole(s, user.id, session_id, stored)
            fresh, lacks, err = _referenced_sets(stored, said, sets, rows, by_name)
            if err:
                return err
            if not fresh:
                return _set_replay(target, lacks, whole_said, users.units_for(user))
        elif any(row.get("set_number") is not None for row in rows):
            return rules.error("invalid_session_reference", "Numbered sets need an existing session id.",
                               "Read today's session id, or leave out set numbers for ordinary logging.")
        else:
            target, session_id = (None, None) if apart else session_of(s, user.id, on)
            stored = set_rows(target)
            said = slips.whole(s, user.id, session_id, stored)
            fresh = list(zip(sets, number_sets(sets, by_name, highest(said))))  # on from a set that waits, too
        seen = {row[0] for row in said}
        fresh = [(_as_kept(x, row), row) for (x, _), row in zip(fresh, begun((row for _, row in fresh), seen))]
        said = [*said, *(row for _, row in fresh)]
        waits = slips.doubts(s, user, by, said, on, len(said) - len(fresh))
        part = {"date": on.isoformat(), "rows": said, "waits": waits}

        def left(revision: int) -> str:
            """What was said of the sets that are there already and is not kept."""
            return not_added({"entry_id": session_id, "revision": revision}, lacks, {}, users.units_for(user))
        if len(waits) == len(fresh):  # nothing else to write: the notes wait too, and a session it starts has its id
            session_id = session_id or weight_store.allocate(s, KIND)
            part |= {"session": session_id, "apart": apart, "notes": notes, **({"details": whole_said} if whole_said else {}),
                     **({"occurred_at": start} if start else {})}
            out = slips.asked(slips.ask(s, user, by, [part]))
            return {**out, "message": out["message"] + left(target.revision)} if lacks else out
        places = {place for place, *_ in waits}
        fresh = [one for place, one in enumerate(fresh, len(said) - len(fresh)) if place not in places]
        sets = [x for x, _ in fresh]
        check = hand_check(s, user.id, sets, by_name, users.units_for(user))  # before any write, so against earlier sets
        out = write_sets(s, user, target, session_id, on, sets, stored + [row for _, row in fresh], notes, by_name, by, today,
                         whole_said, start)
        if lacks and "error" not in out:
            out["summary"] += left(out["session"]["revision"])
        if waits and "error" not in out:
            out = slips.beside(out, slips.ask(s, user, by, [{**part, "session": out["id"], "apart": False, "notes": ""}]))
        return with_units_note(_with_hand_check(out, check), user, _sent_lb(data.get("sets")), False)


def session_of(s: Session, user_id: int, on: date) -> tuple[LiftSession | None, int | None]:
    """The session of that date a log adds to, the last started of several, as (its row, its id). One whose sets all wait
    has an id and no row yet (slips.started); with none that day, neither."""
    live = s.scalar(select(LiftSession).where(LiftSession.user_id == user_id, LiftSession.date == on,
                                              LiftSession.deleted_at.is_(None)).order_by(LiftSession.id.desc()).limit(1))
    waits = slips.started(s, user_id, on)
    if waits is not None and (live is None or waits > live.id):
        return None, waits
    return live, live.id if live is not None else None


def write_sets(s: Session, user, target: LiftSession | None, session_id: int | None, on: date, sets: list[dict],
               whole: list[tuple], notes: str, by_name: dict, by: str, today: date, said: dict | None = None,
               start: str | None = None) -> dict:
    """Checked sets written, whole being the session's list with them: added to target, or as a new session of that day,
    by session_id when an id is kept for it. log_lifts' own, and the yes to sets that waited (slips). said: the workout's
    own details. start: when it began."""
    units, whole = users.units_for(user), begun(whole)
    new = labels.new_words(s, user.id, [said or {}, *(x.get("details") or {} for x in sets)])
    if target is not None:
        return labels.told(_add(s, target, sets, whole, notes, by_name, by, today, units, said, start), new)
    key = session_key(on, notes, whole)
    lifts = list(dict.fromkeys(x["exercise"] for x in sets))
    prior = _prior(s, user.id, {k[0] for k in whole}, {e.id: name for name, e in by_name.items()}, on, today)
    grouped: dict[str, list[tuple]] = {}
    for x in sets:
        grouped.setdefault(x["exercise"], []).append(_full(x))
    new_bests = [_best(lift, hit, units) for lift, lift_sets in grouped.items()
                 for hit in metrics.prs(prior.get(lift, []), lift_sets, best_kind(lift))]

    first_of_week = trends.starts_the_week(s, user, on, today)  # before the write (workout-streak.md)
    session = LiftSession(id=session_id, user_id=user.id, date=on, notes=notes, logged_by=by, dedupe_key=key,
                          details=details.dump(said))
    if start:
        _began(session, start)
    session.sets = [new_set(k) for k in whole]
    s.add(session)
    s.flush()

    summary = said_after(f"{sets_text(text_rows(sets), units)} on {formatting.day(on, today)}.", said or {}, units, OF_ALL)
    firsts = [first_text(lift, lift_sets, units) for lift, lift_sets in grouped.items() if not prior.get(lift)]
    week = trends.first_workout_line(s, user.id, on, today) if first_of_week else ""
    return labels.told({
        "kind": KIND, "id": session.id, "duplicate": False, "session": session_dict(session),
        "new_bests": new_bests, "summary": summary + _tail(new_bests, firsts) + week, "links": _links(on, lifts)}, new)
