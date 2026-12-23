"""One thing compared by another, over a period (Stage 10, the page contract, "A comparison"). Reads alone, on the switched
stores. A thing goes by its link name (app.pieces): food, sleep, lift:bench-press, activity:run.

daily(s, user, name, first, last, *, today) -> {day: Decimal}
    A thing's number for each day that has one. Where it comes from is the piece's own source, a field of get_data's list,
    so a new piece can be compared by its row alone. A level is averaged within a day, everything else added up; a lift is
    its best that day (lifts.by_day); bests is how many were set that day. first None is everything there is.
days_of(s, user, name, first, last, *, today) -> {day}
    The days a thing happened at all: for a lift, every day it was done, whatever could be measured.
sides(s, user, measure, by, first, last, *, today) -> {middle, true_middle, groups, unmatched}
    How pieces.grouping tells the days apart decides the groups, each {key, days, days_with, average, total, share}:
    number      key upper and lower: the days at or over the middle day's figure of by, and those under it
    days        with and without: the days by happened, and the others
    those days  those and others: that weekday or the weekend, and the rest
    weekday     monday to sunday
    group       what measure itself holds in a day, by its name, most first
    days: how many days of the period are in the group, worked out from its two ends and never listed: a link can ask for
    more than a century of them. first None is the first day of measure or by. days_with: those with a figure of measure.
    average: over days_with, None for a group. total and share, a whole percent: for a group alone. The figures are exact
    fractions, for the one rounding where they are shown.
    middle: by's own figure on the middle day, over every day of the period that has one: the middle one, or with an even
    number the higher of the two; a day on it goes to the upper side, and when none is under it, it is the next higher
    figure a day had. Days are compared as their figures are shown (seen). When every day shows the same there is one
    side, upper. true_middle: False when the sides are cut at that next higher figure, as it is then nobody's middle day.
    unmatched: the days with a figure of measure and none of by.
unlisted(s, user, measure, first, last, *, today) -> [(lift, total)]
    What of sets or volume is in no muscle's group: that of each lift with no muscle listed, the most first.
seen(name, value, units)
    A figure as its reader sees it, for telling two days apart: 7.16 and 7.17 hours are both 7 hours 10 minutes.
quantity(name, average=False)
    What app.formatting shows a figure of a thing at, but a lift's, which goes by its measure."""
from datetime import date
from decimal import Decimal
from fractions import Fraction

from app import exercises, formatting, measure_store, metrics, pieces, rules, users
from app.services import areas, context_activity, fields, lifts
from app.services.data import _exact, _shares

BODY_WEIGHT = "get_data weigh_ins weight_kg"  # its piece names body.current, which is one figure and no series
MEASURES = "measurements"


def _source(piece: pieces.Piece) -> tuple[fields.Area, str] | None:
    """(the area, the field or the kind) a piece's figures come from, or None for a source that is no field."""
    text = BODY_WEIGHT if piece.name == "weight" else piece.source.split(" | ")[1]
    door, _, rest = text.partition(" ")
    area, _, what = rest.partition(" ")
    return (fields.AREAS[area], what) if door == "get_data" else None


def names(which: str) -> frozenset[str]:
    """The record's names for the which of a lift or an activity: one exercise, one of the person's own (rules.OWN, loaded
    by the read), or every activity of a category. None for one this person does not have."""
    if which.startswith("own:"):
        row = rules.OWN.get().by_id(int(which[4:]))
        return frozenset((row.name,)) if row else frozenset()
    if which in pieces.CATEGORIES:
        return frozenset(name for name, category, _, _ in exercises.CARDIO if category == which)
    row = exercises.BY_KEY.get(which.replace("-", "_"))
    return frozenset((row.name,)) if row else frozenset()


def rows(s, user, name: str, first: date | None, last: date, *, today: date) -> list[dict]:
    """The rows of get_data's area behind a thing, each with its effective day."""
    thing, _, which = name.partition(":")
    area, what = _source(pieces.piece(pieces.NUMBERS.get(thing, thing)))
    if area.name == MEASURES:  # one value a day by the store's fold, over all that count for the day
        return [{"date": d.date, "day": d.date, "id": d.id, "kind": d.kind, "value": d.value, "unit": d.unit}
                for d in measure_store.days(s, user.id, kinds=(what,), start=first, end=areas.until(last, today), today=today)]
    held = area.load(s, user, first, areas.until(last, today))
    if which:
        wanted = names(which)
        held = [r for r in held if r["activity"] in wanted]
    return [{**r, "day": metrics.on_or_before(r["date"], today)} for r in held]


def _field(name: str) -> fields.Field:
    area, what = _source(pieces.piece(name.partition(":")[0]))
    return fields.field_named(area, "value" if area.name == MEASURES else what)


def _bests(s, user, first, last, today) -> dict[date, Decimal]:
    out: dict[date, Decimal] = {}
    for per_lift in lifts.once(s, user.id, today)["bests"].values():
        for best in per_lift:
            day = metrics.on_or_before(date.fromisoformat(best["date"]), today)
            if (first is None or day >= first) and day <= last:
                out[day] = out.get(day, Decimal(0)) + 1
    return out


def daily(s, user, name: str, first: date | None, last: date, *, today: date) -> dict[date, Decimal]:
    name = pieces.NUMBERS.get(name, name)
    thing, _, which = name.partition(":")
    if name == "bests":
        out = _bests(s, user, first, last, today)
    elif thing == "lift":
        history = lifts.once(s, user.id, today)
        out = {day: Decimal(str(value)) for lift in names(which)
               for day, value in lifts.by_day(history, lift, first, last)["days"].items()}
    elif thing == "climbs":
        out = {}
        for on, _, _, climbed, _ in context_activity.climbs_over_time(s, user.id, first, areas.until(last, today)):
            day = metrics.on_or_before(on, today)
            out[day] = out.get(day, Decimal(0)) + climbed
    else:
        value_of = _field(name).value
        held: dict[date, list[Decimal]] = {}
        for row in rows(s, user, name, first, last, today=today):
            value = value_of(row)
            if value is not None:
                held.setdefault(row["day"], []).append(Decimal(str(value)))
        level = pieces.piece(thing).daily == "level"
        out = {day: sum(values) / len(values) if level else sum(values) for day, values in held.items()}
    return dict(sorted(out.items()))


def days_of(s, user, name: str, first: date | None, last: date, *, today: date) -> set[date]:
    thing, _, which = name.partition(":")
    if thing != "lift":
        return set(daily(s, user, name, first, last, today=today))
    history = lifts.once(s, user.id, today)
    return {on for lift in names(which) for on, _, _ in history.sets.get(lift, ())
            if (first is None or on >= first) and on <= last}


def quantity(name: str, average: bool = False) -> str:
    thing = pieces.NUMBERS.get(name, name).partition(":")[0]
    if thing == "climbs" or name == "bests":
        kind = "count"
    elif (source := _source(pieces.piece(thing)))[0].name == MEASURES:
        kind = rules.UNIT_QUANTITIES[rules.MEASUREMENTS[source[1]][0]]
    else:
        kind = _field(thing).quantity
    if average:
        return {"count": "count_avg", "weigh_in": "bodyweight_derived"}.get(kind, kind)
    return kind


def hours(value) -> int:
    """A number of hours in whole minutes, as it is said."""
    return int(formatting.rounded(float(Fraction(str(value)) * 60), "count"))


def seen(name: str, value, units) -> int | float:
    kind = quantity(name)
    return hours(value) if kind == "hours" else formatting.shown_number(value, kind, units=units)


def _middle(figures: dict[date, Decimal], shown: dict[date, int | float]) -> tuple[int | float, Decimal, bool]:
    """The middle day's figure, as shown and as kept, and whether it is that day's own."""
    ranked = sorted(shown.values())
    middle = at = ranked[len(ranked) // 2]
    if at == ranked[0]:  # no day under it
        at = next((v for v in ranked if v > at), at)
    return at, min(figures[day] for day in figures if shown[day] == at), at == middle


def _grouped(s, user, measure: str, by: str, first, last, today) -> list[dict]:
    """What a day's amount is made of, each part with its total and its share, as get_data groups it."""
    amount, held = _field(measure), rows(s, user, measure, first, last, today=today)
    area, _ = _source(pieces.piece(pieces.NUMBERS.get(measure, measure)))
    part = fields.field_named(area, by)
    found: dict = {}
    for row in held:
        value = amount.value(row)
        if value is None:
            continue
        keys = part.fan(row) or [(None, 1)] if part.fan else [((part.key or part.value)(row), 1)]
        for key, weight in keys:
            group = found.setdefault(key, {"total": Fraction(0), "rows": []})
            group["total"] += _exact(value) * (_exact(weight) if amount.weighted else 1)
            group["rows"].append(row)
    out = [{"key": part.shown(g["rows"]) if part.shown else key, "total": g["total"],
            "days": len({r["day"] for r in g["rows"]})} for key, g in found.items()]
    out.sort(key=lambda g: (-g["total"], g["key"] is None, str(g["key"])))
    return [{"key": g["key"], "days": g["days"], "days_with": g["days"], "average": None, "total": g["total"], "share": share}
            for g, share in zip(out, _shares([g["total"] for g in out]))]


def unlisted(s, user, measure: str, first: date | None, last: date, *, today: date) -> list[tuple[str, Fraction]]:
    amount, out = _field(measure), {}
    for row in rows(s, user, measure, first, last, today=today):
        value = amount.value(row)
        if value and not fields._muscles(row):
            out[row["exercise"]] = out.get(row["exercise"], Fraction(0)) + _exact(value)
    return sorted(out.items(), key=lambda x: (-x[1], x[0]))


def _weekdays(first: date, last: date) -> list[int]:
    """How many Mondays, Tuesdays and so on there are from first to last."""
    weeks, more = divmod((last - first).days + 1, 7)
    return [weeks + ((n - first.weekday()) % 7 < more) for n in range(7)]


def sides(s, user, measure: str, by: str, first: date | None, last: date, *, today: date) -> dict:
    out = {"middle": None, "true_middle": True, "groups": [], "unmatched": 0}
    how = pieces.grouping(measure.partition(":")[0], by)
    if how == "group":
        return {**out, "groups": _grouped(s, user, measure, by, first, last, today)}
    figures = daily(s, user, measure, first, last, today=today)
    if not figures:
        return out

    if how == "number":
        other = daily(s, user, by, first, last, today=today)
        out["unmatched"] = len(figures.keys() - other.keys())
        if not other:
            return out
        shown = {day: seen(by, value, users.units_for(user)) for day, value in other.items()}
        at, out["middle"], out["true_middle"] = _middle(other, shown)
        both = {"upper": {d for d in shown if shown[d] >= at}, "lower": {d for d in shown if shown[d] < at}}
        told = {key: (len(days), days & figures.keys()) for key, days in both.items() if days}
    else:
        happened = days_of(s, user, by, first, last, today=today) if how == "days" else set()
        start = first or min({*figures, *happened})
        every, each = (last - start).days + 1, _weekdays(start, last)
        if how == "days":
            told = {"with": (len(happened), happened & figures.keys()),
                    "without": (every - len(happened), figures.keys() - happened)}
        elif how == "weekday":
            told = {name: (each[n], {d for d in figures if d.weekday() == n}) for n, name in enumerate(pieces.WEEKDAYS)}
        else:
            wanted = (5, 6) if by == "weekend" else (pieces.WEEKDAYS.index(by),)
            count, those = sum(each[n] for n in wanted), {d for d in figures if d.weekday() in wanted}
            told = {"those": (count, those), "others": (every - count, figures.keys() - those)}
    for key, (days, has) in told.items():
        held = [Fraction(figures[d]) for d in has]
        out["groups"].append({"key": key, "days": days, "days_with": len(held),
                              "average": sum(held) / len(held) if held else None, "total": None, "share": None})
    return out
