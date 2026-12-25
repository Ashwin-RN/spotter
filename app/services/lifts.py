"""Lift sessions: logging sets, and reading every session back as numbers.

log_lifts(user_id, data, by)
    data: date (YYYY-MM-DD; blank = the person's today; never after today, at most two years back),
    sets [{exercise, weight_kg or weight_lb, reps or time_s or distance_m and time_s, exact?}] (1 to 60; what a set
    takes is its lift's, rules.check_session), notes (optional, up to 2,000 characters),
    new_session (optional). allow_repeat is read by nothing: an old client may still send it. A weight_lb is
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
    There is no duplicate guard: a set said again is added, and duplicate is always false.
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

history(s, user_id, today)
    Every live session, whatever its date, worked through in the one order (effective date, then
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

A set far above everything the person has lifted waits for their yes, and the rest is written (slips, folded only).

Every write here locks the user row first (common.lock_user), then checks the write limit
(common.check_write_limit: 120 writes in 10 minutes), before any other read or work.
"""

from collections.abc import Iterable
from datetime import date
from functools import cached_property

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app import calllog, db, formatting, links, metrics, rules, users
from app.exercises import BY_NAME as LISTED, FAMILIES
from app import fitness_store
from app.models import IMPORTED, Exercise, LiftSession, LiftSet
from app.services import trends
from app.services.common import (
    check_by, check_data, check_write_limit, dedupe_key, exercises, keep_version, lock_user, no_account, own,
    row_dict, sent, truthy, with_units_note,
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


def best_phrase(p: dict, units=None, page: bool = False) -> str:
    """A best in words, after its lift: 'estimated max 81.7 kg, up from 70 kg'. The pair widens together (D5),
    judged in the shown unit. Give it the unrounded best: a figure rounded at a kg step can read 0.1 lb off in lb.
    The other kinds (exercise-list.md, "Bests") name where the best stands, so it never reads against the record
    beside it: 'longest hold 45 s at 10 kg, up from 30 s', 'longest hold 90 s at 10 kg, up from 60 s at 0 kg' when
    the earlier set was at another weight, 'heaviest load 36 kg over 40 m, up from 32 kg', 'most reps 20, up from
    15', 'most reps 8 with 20 kg help, up from 6', and help, a minus weight, as help that went down: 'least help
    20 kg, down from 30 kg', 'no help, down from 10 kg'. A distance is in metres on every account. page: a no-break
    space before each unit."""
    kind, wide = p["kind"], _widened(p, units)

    def show(value, quantity=None, widened=wide) -> str:
        return formatting.show(value, quantity or _quantity(p), page=page, widened=widened, units=units)

    if kind == "least_help":
        if p["value"] == 0:
            return f"no help, down from {show(abs(p['previous']))}"
        return f"least help {show(abs(p['value']))}, down from {show(abs(p['previous']))}"
    value, previous = show(p["value"]), show(p["previous"])
    if kind == "time":
        here, there = p.get("weight_kg"), p.get("previous_weight_kg")
        value += f" at {show(here, 'weight_kg', False)}" if here else ""
        previous += f" at {show(there, 'weight_kg', False)}" if there is not None and there != here else ""
    elif kind == "carry":
        here, there = p.get("distance_m"), p.get("previous_distance_m")
        value += f" over {show(here, 'metres', False)}" if here is not None else ""
        previous += f" over {show(there, 'metres', False)}" if there is not None and there != here else ""
    elif kind == "reps" and p.get("weight_kg") is not None:  # on an assisted lift: the help it was done with
        helped = p["weight_kg"]
        value += " with no help" if helped == 0 else f" with {show(abs(helped), 'weight_kg', False)} help"
    return f"{BEST_LABELS.get(kind, kind)} {value}, up from {previous}"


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
            kind = kinds.setdefault(name, best_kind(name))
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
    """'Back Squat 3 \u00d7 5 at 80 kg and Bench Press 60 kg \u00d7 5, 60 kg \u00d7 4' from (exercise,
    weight, reps[, time_s, distance_m]), in order: one part a lift, joined as a list. Sets are grouped by their shown
    words (R8), so two sets that read 225 lb \u00d7 5 read "2 \u00d7 5 at 225 lb" whatever kg they hold. In kg shown
    equals stored, so no kg text moves. Each kind's words (exercise-list.md R14): a pair "3 \u00d7 10 at 25 kg each",
    one side at a time "3 \u00d7 10 a side at 20 kg each", help "3 \u00d7 8 with 20 kg help", a hold
    "Plank 2 \u00d7 60 s" and "Plank 60 s at 10 kg", a carry "Farmer's Carry 2 \u00d7 40 m at 32 kg each in 45 s",
    a band "Band Pull-Apart 3 \u00d7 15". One set of time or distance reads with no count before it."""
    groups: dict[str, list[tuple]] = {}
    for name, w, r, *rest in sets:
        t, d = (list(rest) + [None, None])[:2]
        groups.setdefault(name, []).append(_set_words(name, w, r, t, d, units))
    times = "\u00d7"
    parts = []
    for name, rows in groups.items():
        if len(set(rows)) == 1:
            done, weight, after, of_reps = rows[0]
            count = f"{formatting.show(len(rows), 'count')} {times} " if of_reps or len(rows) > 1 else ""
            parts.append(" ".join(x for x in (f"{name} {count}{done}", weight, after) if x))
        else:
            parts.append(f"{name} " + ", ".join(_mixed(*row) for row in rows))
    return _joined(parts)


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
    """A session with its sets, in the order they were logged. time_s and distance_m are null on a set of reps."""
    out = row_dict(t)
    out["sets"] = [{"exercise": x.exercise.name, "set_number": x.set_number, "weight_kg": x.weight_kg,
                    "reps": x.reps, "time_s": x.time_s, "distance_m": x.distance_m}
                   for x in sorted(t.sets, key=lambda x: x.id)]
    return out


def number_sets(sets: list[dict], by_name: dict, after: dict | None = None) -> list[tuple]:
    """(exercise_id, set_number, weight_kg, reps, time_s, distance_m) for checked sets, numbered per exercise in the
    order given, from 1 or on from after {exercise_id: highest set number held}. Logging, editing and the import use
    it. The six items are a set as a version and the duplicate key hold it (exercise-list.md R15)."""
    counts = dict(after or {})
    keyed = []
    for x in sets:
        ex_id = by_name[x["exercise"]].id
        counts[ex_id] = counts.get(ex_id, 0) + 1
        keyed.append((ex_id, counts[ex_id], x["weight_kg"], x["reps"], x.get("time_s"), x.get("distance_m")))
    return keyed


def set_row(x: LiftSet) -> tuple:
    """A stored set as number_sets gives one: (exercise_id, set_number, weight_kg, reps, time_s, distance_m)."""
    return (x.exercise_id, x.set_number, x.weight_kg, x.reps, x.time_s, x.distance_m)


def new_set(keyed) -> LiftSet:
    """A set to store, from number_sets' six items."""
    LiftSession, LiftSet = fitness_store.lifts()
    e, n, w, r, t, d = keyed
    return LiftSet(exercise_id=e, set_number=n, weight_kg=w, reps=r, time_s=t, distance_m=d)


def text_rows(sets: list[dict]) -> list[tuple]:
    """Checked sets as sets_text reads them: (exercise, weight, reps, time_s, distance_m)."""
    return [(x["exercise"], x["weight_kg"], x["reps"], x.get("time_s"), x.get("distance_m")) for x in sets]


def session_key(on: date, notes: str, keyed: list[tuple]) -> str:
    """What makes two sessions the same: the date, the notes and the set list (order across lifts
    does not matter; the numbering within a lift does). A set with a time or a distance counts its six items, so two
    holds that differ only in time are two sets (exercise-list.md R15); a set of reps alone counts its first four, so
    its key is the key it had before time and distance."""
    return dedupe_key(on, notes, sorted(tuple(x[:4]) if all(v is None for v in x[4:]) else tuple(x) for x in keyed))


def _links(on: date, lifts: list[str]) -> dict:
    return {"day": links.page("day", date=on),
            "progress": {lift: links.lift_page(lift) for lift in lifts}}


class History(dict):
    """history's answer, with the today it was read on and every set by its lift, sorted out once when first asked for:
    {lift: [(effective date, date, [(weight, reps, time_s, distance_m)])]}, a row a session, in the one order."""

    def __init__(self, held: dict, today: date):
        super().__init__(held)
        self.today = today

    @cached_property
    def sets(self) -> dict[str, list[tuple]]:
        out: dict[str, list[tuple]] = {}
        for t in self["sessions"]:
            by_lift: dict[str, list[tuple]] = {}
            for x in sorted(t.sets, key=lambda x: x.id):
                by_lift.setdefault(x.exercise.name, []).append((x.weight_kg, x.reps, x.time_s, x.distance_m))
            for lift, rows in by_lift.items():
                out.setdefault(lift, []).append((metrics.on_or_before(t.date, self.today), t.date, rows))
        return out


def once(s: Session, user_id: int, today: date) -> History:
    """history, read once in a session that only reads and kept on it: for an answer that several sources make."""
    kept = s.info.setdefault("lift_history", {})
    if (user_id, today) not in kept:
        kept[user_id, today] = history(s, user_id, today)
    return kept[user_id, today]


def history(s: Session, user_id: int, today: date, last_day: date | None = None) -> dict:
    """Per lift, from the person's live sessions, in the one order: (effective date, id). Every
    value from metrics. No session is left out for its date: one after today (after a change of
    time zone) counts as today's, and sits after the sessions logged before it today.

    last_day (hardening D3): a day before today reads only the sessions dated on or before it, for get_log of an
    old day. A best depends only on the sessions before it in the one order, so theirs are the same. A last day of
    today or later reads every session: one dated after today counts as today's and can come first.

    One ordered pass (hardening D4): per lift, the best estimate so far, the heaviest weight so far and whether an
    earlier set exists; a session's new bests are judged against those (metrics.new_bests), as metrics.prs judges
    one session against every earlier set.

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
    LiftSession, LiftSet = fitness_store.lifts()
    own(s, user_id)  # the person's own lifts, for best_kind: each is its own line
    query = select(LiftSession).where(LiftSession.user_id == user_id, LiftSession.deleted_at.is_(None))
    if last_day is not None and last_day < today:
        query = query.where(LiftSession.date <= last_day)
    sessions = sorted(s.scalars(query.options(selectinload(LiftSession.sets).selectinload(LiftSet.exercise))),
                      key=lambda t: metrics.order_key(t.date, t.id, today))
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
    for t in sessions:
        by_lift: dict[str, list[tuple[float, int]]] = {}
        in_full: dict[str, list[tuple]] = {}
        for x in sorted(t.sets, key=lambda x: x.id):
            by_lift.setdefault(x.exercise.name, []).append((x.weight_kg, x.reps))
            in_full.setdefault(x.exercise.name, []).append((x.weight_kg, x.reps, x.time_s, x.distance_m))
            e = metrics.epley(x.weight_kg, x.reps)
            top = best_set.get(x.exercise.name)
            if e is not None and (top is None or e > top["estimated_max_kg"]):
                best_set[x.exercise.name] = {"weight_kg": x.weight_kg, "reps": x.reps,
                                             "date": t.date.isoformat(), "estimated_max_kg": e}
            if x.weight_kg is not None and x.weight_kg > 0:
                weighted.add(x.exercise.name)
            most = most_reps.get(x.exercise.name)
            if x.reps is not None and (most is None or x.reps > most["reps"]):
                most_reps[x.exercise.name] = {"reps": x.reps, "date": t.date.isoformat()}
        for lift, lift_sets in by_lift.items():
            logged[lift] = logged.get(lift, 0) + 1
            last[lift] = t.date
            best, heaviest = metrics.session_best(lift_sets), metrics.max_weight(lift_sets)
            if best is not None:
                points.setdefault(lift, []).append((t.date, best))
            kind = kinds.setdefault(lift, best_kind(lift))
            row = LISTED.get(lift)
            if kind == "standard" and row is not None and row.load_type == "bodyweight":
                most = _most_at_zero(in_full[lift], 1)
                if most is not None:
                    rep_points.setdefault(lift, []).append((t.date, most))
            elif kind == "hold":
                longest = _most_at_zero(in_full[lift], 2)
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
                for hit in metrics.prs(held, in_full[lift], kind):
                    bests.setdefault(lift, []).append({"date": t.date.isoformat(), "exercise": lift, **hit,
                                                       "session_id": t.id})
                held.extend(in_full[lift])
    # The loop compares the unrounded estimate; the output carries it at 1 dp, in a new dict.
    best_set = {lift: {**b, "estimated_max_kg": formatting.rounded(b["estimated_max_kg"], "estimated_max")}
                for lift, b in best_set.items()}
    # A lift of another kind than standard has its own record (records), never "needs added weight".
    reps_only = {lift: most for lift, most in most_reps.items() if lift not in weighted and kinds[lift] == "standard"}
    return History({"sessions": sessions, "points": points, "logged": logged, "last": last,
                    "best_set": best_set, "reps_only": reps_only, "bests": bests,
                    "rep_points": rep_points, "time_points": time_points}, today)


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
    LiftSession, LiftSet = fitness_store.lifts()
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
    LiftSession, LiftSet = fitness_store.lifts()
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
    LiftSession, LiftSet = fitness_store.lifts()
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


def _gained(s: Session, session: LiftSession, held: list[tuple], now: list[tuple], changed, by_name: dict, today: date,
            units=None) -> tuple[list[str], list[dict], list[str]]:
    """What a change of a session's sets, from held to now, makes of its lifts: (every lift of it, the bests it did not
    hold before, the words of each first session). changed: the ids of the lifts whose sets changed, in order."""
    name_of = {e.id: name for name, e in by_name.items()}
    prior = _prior(s, session.user_id, set(changed), name_of, session.date, today, before=session.id)
    new_bests, firsts = [], []
    for ex_id in changed:
        lift = name_of[ex_id]
        was, is_now = ([tuple(x[2:]) for x in rows if x[0] == ex_id] for rows in (held, now))
        if not prior.get(lift):
            firsts.append(first_text(lift, is_now, units))
            continue
        kind = best_kind(lift)
        before = {best_key(b): b["value"] for b in metrics.prs(prior[lift], was, kind)}
        new_bests += [_best(lift, hit, units) for hit in metrics.prs(prior[lift], is_now, kind)
                      if best_key(hit) not in before or hit["value"] > before[best_key(hit)]]
    return list(dict.fromkeys(name_of.get(ex_id) for ex_id, *_ in now)), new_bests, firsts


def put_sets(s: Session, user, session: LiftSession, lift: int, sets: list[dict], drops: list, by_name: dict, by: str,
             today: date) -> dict:
    """The sets of an edit that waited (slips), put into their session as it stands now, as an edit of it: each in the
    place of the set it was to replace when that one still stands, else after the lift's others; and drops, the sets the
    edit took out, gone where they still stand."""
    units = users.units_for(user)
    held = [set_row(x) for x in sorted(session.sets, key=lambda x: x.id)]
    gone = {tuple(row) for row in drops}
    place = {(lift, one["at"], *one["old"]): tuple(one["row"]) for one in sets if one["at"] is not None}
    put = [(row[0], place.pop(row, row[2:])) for row in held if row in place or row not in gone]
    put += [(lift, one["row"]) for one in sets if one["at"] is None or (lift, one["at"], *one["old"]) in place]
    counts: dict[int, int] = {}
    now = []
    for ex_id, values in put:
        counts[ex_id] = counts.get(ex_id, 0) + 1
        now.append((ex_id, counts[ex_id], *values))
    if len(now) > rules.SESSION_SETS[1]:
        return _too_many(session.date, today, len(held), len(now) - len(held))
    lifts, new_bests, firsts = _gained(s, session, held, now, [lift], by_name, today, units)
    keep_version(s, session, by)
    session.sets = []
    s.flush()  # old first, as an edit does it: no moment holds two sets with one session, lift and number
    session.sets = [new_set(row) for row in now]
    if session.logged_by != IMPORTED:
        session.dedupe_key = session_key(session.date, session.notes, now)
    session.updated_at = db.utcnow()
    s.flush()
    name = next(name for name, e in by_name.items() if e.id == lift)
    summary = (f"{sets_text([(name, *one['row']) for one in sets], units)} saved in the session on "
               f"{formatting.day(session.date, today)}.")
    return {"kind": KIND, "id": session.id, "duplicate": False, "session": session_dict(session),
            "new_bests": new_bests, "summary": summary + _tail(new_bests, firsts), "links": _links(session.date, lifts)}


def _too_many(on: date, today: date, had: int, more: int) -> dict:
    return rules.error(
        "sets_count_out_of_range",
        f"The session on {formatting.day(on, today)} has {_count(had)} set{'' if had == 1 else 's'}; {_count(more)} more "
        f"would make {_count(had + more)}, and a session holds at most {_count(rules.SESSION_SETS[1])}.",
        "Send new_session true to start another session that day, or send fewer sets.")


def _add(s: Session, session: LiftSession, sets: list[dict], notes: str, by_name: dict, by: str, today: date,
         units=None) -> dict:
    """The call's sets added to the date's session, as an edit of it (see the module notes). Refused past
    rules.SESSION_SETS[1] sets or rules.TEXT_MAX characters of notes, before anything is kept or written."""
    on, had = session.date, sorted(session.sets, key=lambda x: x.id)
    joined = "\n".join(t for t in (session.notes, notes) if t)
    errors = []
    if len(had) + len(sets) > rules.SESSION_SETS[1]:
        errors.append(_too_many(on, today, len(had), len(sets)))
    if len(joined) > rules.TEXT_MAX:
        errors.append(rules.error(
            "invalid_field", f"The session's notes would be {_count(len(joined))} characters; the most is "
                             f"{_count(rules.TEXT_MAX)}.",
            "Send shorter notes, or change the session's notes with edit_entry."))
    if errors:
        return rules.combine(errors)

    held = [set_row(x) for x in had]
    top: dict[int, int] = {}
    for ex_id, n, *_ in held:
        top[ex_id] = max(top.get(ex_id, 0), n)
    keyed = number_sets(sets, by_name, top)
    lifts, new_bests, firsts = _gained(s, session, held, held + keyed, {k[0]: None for k in keyed}, by_name, today, units)

    keep_version(s, session, by)  # every check has passed: the session as it stands is kept
    session.sets.extend(new_set(k) for k in keyed)
    if notes:
        session.notes = joined
    if session.logged_by != IMPORTED:  # an imported session keeps the key it was imported under, as an edit does
        session.dedupe_key = session_key(on, session.notes, held + keyed)
    session.updated_at = db.utcnow()
    s.flush()
    summary = (f"Added {sets_text(text_rows(sets), units)} to the "
               "session on "
               f"{formatting.day(on, today)}. It now has {_count(len(held) + len(keyed))} sets.")
    return {"kind": KIND, "id": session.id, "duplicate": False, "session": session_dict(session),
            "new_bests": new_bests, "summary": summary + _tail(new_bests, firsts), "links": _links(on, lifts)}



def _referenced_sets(session: LiftSession, rows: list[dict], rows_sent: list[dict], by_name: dict) -> tuple[list, dict | None]:
    seen = {(x.exercise_id, x.set_number): set_row(x)[2:] for x in session.sets}
    top: dict[int, int] = {}
    for movement, number in seen:
        top[movement] = max(top.get(movement, 0), number)
    fresh = []
    for row, raw in zip(rows, rows_sent, strict=True):
        set_number = raw.get("set_number")
        if type(set_number) is not int or not 1 <= set_number <= rules.SESSION_SETS[1]:
            return [], rules.error("invalid_set_reference", "Every targeted set needs a whole set number.",
                                   "Use the lift's next set number, or its original number to repeat a request.")
        movement = by_name[row["exercise"]].id
        key = movement, set_number
        value = _full(row)
        if key in seen:
            if seen[key] != value:
                return [], rules.error("set_reference_conflict", "That set number already has different values.",
                                       "Read the session and edit the existing set if it needs a correction.")
            continue
        if set_number != top.get(movement, 0) + 1:
            return [], rules.error("invalid_set_reference", "That set is not the next set for this lift.",
                                   "Read the current session and use the next set number.")
        top[movement] = set_number
        seen[key] = value
        fresh.append(row)
    return fresh, None


def _referenced_session(s: Session, user_id: int, session_id, on: date, today: date, data: dict, notes: str):
    LiftSession, LiftSet = fitness_store.lifts()
    if type(session_id) is not int or not 1 <= session_id < 2**63 or truthy(data.get("new_session")) or notes:
        return None, rules.error("invalid_session_reference", "A targeted set needs an existing session and no notes.",
                                 "Use its session id, or start a new session without a reference.")
    session = s.scalar(select(LiftSession).where(LiftSession.id == session_id, LiftSession.user_id == user_id,
                                                LiftSession.deleted_at.is_(None)))
    if session is None or session.date != today or on != today:
        return None, rules.error("invalid_session_reference", "There is no matching live session for today.",
                                 "Read today's session before sending a numbered set.")
    return session, None


def _set_replay(session: LiftSession) -> dict:
    lifts = list(dict.fromkeys(item.exercise.name for item in session.sets))
    return {"kind": KIND, "id": session.id, "duplicate": True, "session": session_dict(session),
            "new_bests": [], "summary": "Those sets are already logged.", "links": _links(session.date, lifts)}


def log_lifts(user_id: int, data: dict | None, by: str, no_load: bool = False) -> dict:
    """Log sets of lifting: into the date's session, or a new one. Returns {kind, id, duplicate (true for a numbered replay),
    session, new_bests, summary, links[, hand_check][, units_note]} or {error, message, fix}. See the module notes for
    the rules.
    no_load: a bodyweight or band lift sent with no weight is 0 (rules.check_session), asked for by log alone, folded."""
    LiftSession, LiftSet = fitness_store.lifts()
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
        if fitness_store.active("activity"):
            from app.services import weight
            if not weight._allowed(s, user, by):
                return weight._refused()
        today = users.today_for(user)
        by_name = {e.name: e for e in exercises(s, "lift", user.id)}
        referenced = data.get("session_id") is not None
        on, sets, err = rules.check_session(data.get("date"), data.get("sets"), list(by_name), today,
                                            logging=not referenced,
                                            last_logged=lambda names: last_logged(s, user.id, names),
                                            no_load=no_load)
        notes, notes_err = rules.text(data.get("notes"), "notes")
        if err or notes_err:
            return rules.combine((err["errors"] if err else []) + ([notes_err] if notes_err else []))

        session_id, rows = data.get("session_id"), data["sets"]
        if session_id is not None:
            target, err = _referenced_session(s, user.id, session_id, on, today, data, notes)
            if err:
                return err
            sets, err = _referenced_sets(target, sets, rows, by_name)
            if err:
                return err
            if not sets:
                return _set_replay(target)
        elif any(row.get("set_number") is not None for row in rows):
            return rules.error("invalid_session_reference", "Numbered sets need an existing session id.",
                               "Read today's session id, or leave out set numbers for ordinary logging.")
        else:
            target = None if truthy(data.get("new_session")) else session_of(s, user.id, on)
        units = users.units_for(user)
        from app.services import slips
        waits, places = slips.new(s, user, by, number_sets(sets, by_name), on)
        apart = truthy(data.get("new_session"))
        if waits and len(places) == len(sets):  # nothing else to write: the notes wait with the sets
            return slips.asked(slips.hold(s, user, by, waits, on=on, session=target.id if target else None,
                                          new_session=apart, notes=notes))
        sets = [x for i, x in enumerate(sets) if i not in places]
        check = hand_check(s, user.id, sets, by_name, units)  # before any write: the stored sets are earlier ones
        out = write_sets(s, user, target, on, sets, notes, by_name, by, today)
        if waits and "error" not in out:
            out = slips.beside(out, slips.hold(s, user, by, waits, on=on, session=out["id"], new_session=apart))
        return with_units_note(_with_hand_check(out, check), user, _sent_lb(data.get("sets")), False)


def session_of(s: Session, user_id: int, on: date) -> LiftSession | None:
    """The person's live session of that date, the last logged of several: the one a log adds to."""
    LiftSession = fitness_store.lifts()[0]
    return s.scalar(select(LiftSession).where(LiftSession.user_id == user_id, LiftSession.date == on,
                                              LiftSession.deleted_at.is_(None)).order_by(LiftSession.id.desc()).limit(1))


def write_sets(s: Session, user, target: LiftSession | None, on: date, sets: list[dict], notes: str, by_name: dict, by: str,
               today: date) -> dict:
    """Checked sets written: added to target, or as a new session of that day. log_lifts' own, and the yes to sets that
    waited (slips)."""
    units = users.units_for(user)
    if target is not None:
        return _add(s, target, sets, notes, by_name, by, today, units)
    LiftSession = fitness_store.lifts()[0]
    keyed = number_sets(sets, by_name)
    key = session_key(on, notes, keyed)
    lifts = list(dict.fromkeys(x["exercise"] for x in sets))
    prior = _prior(s, user.id, {k[0] for k in keyed}, {e.id: name for name, e in by_name.items()}, on, today)
    grouped: dict[str, list[tuple]] = {}
    for x in sets:
        grouped.setdefault(x["exercise"], []).append(_full(x))
    new_bests = [_best(lift, hit, units) for lift, lift_sets in grouped.items()
                 for hit in metrics.prs(prior.get(lift, []), lift_sets, best_kind(lift))]

    # Before the write (workout-streak.md), and only for a session in the current week: one dated in an earlier
    # week reads neither the check nor the dates.
    this_week = metrics.week_start(metrics.on_or_before(on, today)) == metrics.week_start(today)
    first_of_week = this_week and not trends.week_had_workout(s, user.id, today)
    session = LiftSession(user_id=user.id, date=on, notes=notes, logged_by=by, dedupe_key=key)
    session.sets = [new_set(k) for k in keyed]
    s.add(session)
    s.flush()

    summary = f"{sets_text(text_rows(sets), units)} on {formatting.day(on, today)}."
    firsts = [first_text(lift, lift_sets, units) for lift, lift_sets in grouped.items() if not prior.get(lift)]
    week = trends.first_workout_line(s, user.id, on, today) if first_of_week else ""
    return {"kind": KIND, "id": session.id, "duplicate": False, "session": session_dict(session),
            "new_bests": new_bests, "summary": summary + _tail(new_bests, firsts) + week, "links": _links(on, lifts)}
