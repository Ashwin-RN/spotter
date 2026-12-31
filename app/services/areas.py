"""The areas of the body over a period, for the body's page and an area's (Stage 10, the page contract). Reads alone, on
the record; body.py is the weigh-in service.

areas(s, user, first, last, *, today, area=None)
    {muscles, areas, no_muscle, done, warm_ups: how many sets were left out as such}. first None is everything there is.
    muscles    {name: sets} for each of the 17: get_data's own numbers, a set counting 1 for a primary muscle and 0.5 for
               a secondary one.
    areas      one row for each of exercises.AREAS in their order, or for the one asked for, a word of exercises.WIDER
               too: {area, sets, last_trained, tape, lifts, half}.
        sets   each set once, by its own id, at the most it counts for any one muscle there. So a squat is 1 for the
               thighs, never 1.5, and a row's sets are not its muscles' added up.
        last_trained  the day of the latest set counted, or None.
        tape   readings' answer for each tape measurement of that place: none, one, or two for the legs.
        lifts  the lifts with a primary muscle there, most sets first: {name, sets, sessions, moved}, moved as lifts.moved.
        half   the lifts that count at half there, the same order: {name, sets}, sets as they were done.
    no_muscle  the lifts with no muscle listed, such as a person's own that is linked to none: {name, sets}. They are in
               no area, and are said so.
    done       the names of the lifts whose sets are counted here, in the same order.
readings(s, user_id, kind, first, last, *, today)
    One kind of measurement over the period: {kind, points: [(day, value)], before, change}. before: the last one earlier
    than the period, (day, value) or None. change: the latest less the first of the points, from the stored figures, None
    with fewer than 2. It is rounded only where it is shown, so 84.01 to 84.04 cm is no change.
sets(s, user, first, last, *, today)
    The sets of the period, each as {day: its effective day, id, session_id, exercise, share: what it counts as by what
    was said of it (lifting.share)}, a drop being in its set (lifting.goes_on), from the one read of the lifts (lifts.once), which says how each lift moved too.
counted(row, muscles)
    What one set counts for a place: its share of the most it counts for any one of its muscles, or 0.

A day is an entry's effective date: one dated after today counts as today's (metrics.on_or_before)."""
from datetime import date
from decimal import Decimal
from fractions import Fraction

from app import details, exercises, lifting, measure_store, metrics
from app.services import fields, lifts


def until(last: date, today: date) -> date | None:
    """A range's end as a loader takes it: open when it is today, as an entry dated after today is today's."""
    return last if last < today else None


def places(area: str) -> tuple[str, ...]:
    """The areas a word names: itself, or each that a wider word holds."""
    return exercises.WIDER.get(area, (area,))


def muscles_of(area: str) -> frozenset[str]:
    return frozenset(m for place in places(area) for m in exercises.AREAS[place])


def sets(s, user, first: date | None, last: date, *, today: date) -> list[dict]:
    held = ((metrics.on_or_before(t.date, today), t) for t in lifts.once(s, user.id, today)["sessions"])
    return [{"day": day, "id": x.id, "session_id": t.id, "exercise": x.exercise.name, "share": fields.set_share(said)}
            for day, t in sorted(held, key=lambda at: at[1].id) if (first is None or day >= first) and day <= last
            for x in t.sets if not lifting.goes_on(said := details.load(x.details))]


def counted(row: dict, muscles: frozenset[str]) -> Fraction:
    most = max((Fraction(weight) for muscle, weight in fields._muscles(row) if muscle in muscles), default=Fraction(0))
    return most * Fraction(row["share"])


def readings(s, user_id: int, kind: str, first: date | None, last: date, *, today: date) -> dict:
    held = [(d.date, d.value) for d in measure_store.days(s, user_id, kinds=(kind,), end=until(last, today), today=today)]
    points = [p for p in held if first is None or p[0] >= first]
    before = held[len(held) - len(points) - 1] if len(points) < len(held) else None
    change = Decimal(str(points[-1][1])) - Decimal(str(points[0][1])) if len(points) > 1 else None
    return {"kind": kind, "points": points, "before": before, "change": change}


def _by_lift(rows: list[dict]) -> list[dict]:
    """[{name, sets, sessions, last, weights}] of some sets, most sets first, then by name. What a set counts for a
    muscle is its lift's, so the rest is worked out a lift at a time."""
    out: dict[str, dict] = {}
    for row in rows:
        if not row["share"]:  # a warm-up is in no count
            continue
        lift = out.get(row["exercise"])
        if lift is None:
            lift = out[row["exercise"]] = {"name": row["exercise"], "sets": 0, "sessions": set(), "last": row["day"],
                                           "weights": {m: Fraction(w) for m, w in fields._muscles(row)}}
        lift["sets"] += row["share"]
        lift["sessions"].add(row["session_id"])
        lift["last"] = max(lift["last"], row["day"])
    return [{**lift, "sessions": len(lift["sessions"])}
            for lift in sorted(out.values(), key=lambda lift: (-lift["sets"], lift["name"]))]


def _total(held: list[tuple[dict, Fraction]]) -> int | float:
    """The sets of some lifts, each at what it counts: a whole number, or a half."""
    n = sum((Fraction(lift["sets"]) * weight for lift, weight in held), Fraction(0))
    return int(n) if n.denominator == 1 else float(n)


def areas(s, user, first: date | None, last: date, *, today: date, area: str | None = None) -> dict:
    held = sets(s, user, first, last, today=today)
    done, warm = _by_lift(held), sum(not row["share"] for row in held)
    history = lifts.once(s, user.id, today)
    out = {"muscles": {m: _total([(x, x["weights"][m]) for x in done if m in x["weights"]]) for m in exercises.MUSCLE_NAMES},
           "areas": [], "warm_ups": warm, "done": [x["name"] for x in done],
           "no_muscle": [{"name": x["name"], "sets": x["sets"]} for x in done if not x["weights"]]}
    for name in exercises.AREAS if area is None else (area,):
        muscles = muscles_of(name)
        held = [(x, max(x["weights"][m] for m in x["weights"].keys() & muscles)) for x in done
                if x["weights"].keys() & muscles]
        out["areas"].append({
            "area": name, "sets": _total(held), "last_trained": max((x["last"] for x, _ in held), default=None),
            "tape": [readings(s, user.id, kind, first, last, today=today)
                     for kind, place in exercises.TAPE.items() if place in places(name)],
            "lifts": [{"name": x["name"], "sets": x["sets"], "sessions": x["sessions"],
                       "moved": lifts.moved(history, x["name"], first, last)} for x, n in held if n == 1],
            "half": [{"name": x["name"], "sets": x["sets"]} for x, n in held if n < 1]})
    return out
