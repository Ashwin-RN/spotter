"""One thing compared by another, over a period (Stage 10, the page contract, "A comparison"). Reads alone. A thing
goes by its link name (app.pieces): food, sleep, lift:bench-press, activity:run.

daily(s, user, name, first, last, *, today, spans=()) -> {day: Decimal}
    A thing's number for each day that has one. Where it comes from is the piece's own source, a field of get_data's list,
    so a new piece can be compared by its row alone. A level is averaged within a day, but body weight, which
    is the day's later weigh-in (body.by_day), and everything else is added up; a lift is
    its best that day, in the one measure lifts.by_day picks by spans; bests is how many were set that day. A day of
    training of no known kind is one workout (days.unsure), and a day of nothing eaten is 0 of any food. first None is
    everything there is.
amounts(s, user, name, first, last, *, today, spans=()) -> ({day: Decimal}, {day: Decimal})
    The same for an average, and the days left out of it, each with its figure. What adds up through a day (GROWS) counts
    the days day_rules.food_days gives, food by days.food, and leaves today out until it is over. For anything else, daily's
    own and none.
told_of(s, user, names, on, *, today) -> {name: word}
    What the person said of a day for each of names, by the kind each is of: of most kinds nothing ever is said.
still_open(s, user, names, *, today) -> {name}
    Those of names that today can still have something of: each is open until the person said that today is over for its kind.
growing(s, user, *, today) -> {name}
    The things whose figure of today can still grow, so that it is said to be so far.
days_of(s, user, name, first, last, *, today) -> {day}
    The days a thing happened at all: for a lift, every day it was done, whatever could be measured.
unsure(name, trained) -> {day}
    The days of training a thing may have been done on or not, given days.trained's: those of no known kind, for anything
    narrower than a workout (pieces.narrower).
spoken(s, user, by, first, last, *, today) -> (with, without, other, unsure)
    The days by happened; those it is known not to have: said to be rest or missed with no training logged, or, for a new
    best, a day of lifting with none; those with other training and none of it; and those it may have been on (unsure). Any
    other day nobody spoke for, and it is in none of the four.
entries(s, user, first, last, *, today) -> {kind: how many}
    The live entries of training of each kind of days.RECORDS, counted by the database in one statement.
sides(s, user, measure, by, first, last, *, today) -> {middle, true_middle, groups, unmatched[, left_out][, today]
                                                       [, no_details][, first]}
    How pieces.grouping tells the days apart decides the groups, each {key, days, days_with, average, total, share, points}:
    number      key upper and lower: the days at or over the middle day's figure of by, and those under it
    limit       key inside and outside: the days whose figure of by keeps to a limit the person named, and the others that
                have one
    days        with, without, other and unknown: spoken's first three, and every other day. no_details: how many of
                those are its fourth
    those days  those and others: that weekday or the weekend, and the rest
    weekday     monday to sunday
    group       what measure itself holds in a day, by its name, most first
    days: how many days of the period are in the group, worked out from its two ends and never listed: a link can ask for
    more than a century of them. first None is the first day of measure or by. days_with: those with a figure of measure.
    average: over days_with, None for a group. total and share, a whole percent: for a group alone. The figures are exact
    fractions, for the one rounding where they are shown. points: (day, figure) of each of days_with, none for a group.
    A side some days after (pieces.LAGS) is what by was that many days before. With next-session a day of measure takes
    the days since the one before it: with when by happened on that one or since, without when it did not and each day
    between the two is known (spoken), else unknown; days are then those of measure alone. first: True when the first of
    them all, which has none before it, is in the period: it is one of unknown.
    left_out: how many of the days compared are in no average since the food of theirs, measure's or by's, may not be whole,
    when there are any. With a side some days after, one such day can be in two of them. today: True when today is in none,
    since it is not over and for no other reason; it is no day of left_out.
    middle: by's own figure on the middle day, over every day of the period that has one: the middle one, or with an even
    number the higher of the two; a day on it goes to the upper side, and when none is under it, it is the next higher
    figure a day had. Days are compared as their figures are shown (seen). When every day shows the same there is one
    side, upper. true_middle: False when the sides are cut at that next higher figure, as it is then nobody's middle day.
    unmatched: the days with a figure of measure and none of by.
times(s, user, measure, spans, *, today) -> [{first, last, days, days_with, average, total, weeks, known, left_out, today,
                                              so_far}]
    One stretch of time after another, each by its first and last day, all in one measure, which no day outside them
    chooses. average: over days_with; of a thing that is done, its total a week over the weeks it is known for
    (trends.week_blocks). known: how many of its weeks those are, spoken those training is known for, the number of all of
    them in weeks. A stretch that all must be read by its total has 7 days or fewer.
    left_out: how many of its days of food may not be whole. today: today's figure where it is left out, as the day is not
    over, else None. so_far: True for a stretch that is today alone, whose figure is today's own so far.
around_break(s, user, measure, last, *, today) -> {runs, longest, gap}
    runs: the days of a thing up to last, cut where its record breaks off (day_rules.runs), without any when it has been
    silent for a break up to last. longest: the longest gap that is no break here. gap: the first and last day either
    side of its longest gap, None with under two days.
unlisted(s, user, measure, first, last, *, today) -> [(lift, total)]
    What of sets or volume is in no muscle's group: that of each lift with no muscle listed, the most first.
seen(name, value, units)
    A figure as its reader sees it, for telling two days apart: 7.16 and 7.17 hours are both 7 hours 10 minutes.
quantity(name, average=False)
    What app.formatting shows a figure of a thing at, but a lift's, which goes by its measure."""
from bisect import bisect_left
from collections.abc import Callable, Collection, Iterable, Mapping
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from functools import lru_cache
from operator import ge, gt, le, lt

from sqlalchemy import func, literal, select, union_all

from app import day_rules, exercises, formatting, measure_store, metrics, pieces, rules, users
from app.services import areas, body, context_activity, days, fields, happened, lifts, trends
from app.services.data import _exact, _shares

BODY_WEIGHT = "get_data weigh_ins weight_kg"  # its piece names body.current, which is one figure and no series
MEASURES = "measurements"
FOODS = tuple(pieces.FOOD_NAMES)
# What adds up through a day, so today's figure is no whole day's yet. Anything else is whole when it is logged.
GROWS = frozenset(p.name for p in pieces.PIECES if pieces.grows(p))
WITHIN = {"under": lt, "over": gt, "from": ge, "upto": le}  # a limit, by its word of pieces.WAYS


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


def _once(s, user, today: date, key: tuple, first: date | None, last: date, read: Callable[[date | None, date], object],
          part: Callable[[object, date | None, date], object]):
    """What read(first, last) gives, kept for the answer (fields.kept). Where the answer has the whole record of it
    already, the days asked for are its part(whole, first, last), and nothing is read twice."""
    whole, last = s.info.setdefault("compared_whole", set()), min(last, today)
    mine = (user.id, today, *key)
    if first is None and last == today:
        whole.add(mine)
    elif mine in whole:
        return fields.kept(s, user, today, (*key, first, last), lambda: part(
            fields.kept(s, user, today, (*key, None, today), lambda: read(None, today)), first, last))
    return fields.kept(s, user, today, (*key, first, last), lambda: read(first, last))


def _within(day: date, first: date | None, last: date) -> bool:
    return (first is None or day >= first) and day <= last


def _days_within(by_day: Mapping[date, object], first: date | None, last: date) -> dict:
    return {day: value for day, value in by_day.items() if _within(day, first, last)}


def rows(s, user, name: str, first: date | None, last: date, *, today: date) -> list[dict]:
    """The rows of get_data's area behind a thing, each with its effective day."""
    thing, _, which = name.partition(":")
    held = _once(s, user, today, ("rows", *_place(thing)), first, last, lambda a, b: _rows(s, user, thing, a, b, today),
                 lambda whole, a, b: [r for r in whole if _within(r["day"], a, b)])
    if which:
        wanted = names(which)
        held = [r for r in held if r["activity"] in wanted]
    return list(held)


def _place(thing: str) -> tuple[str, str]:
    """The area behind a thing, and the kind of a measurement: things of one place have the same rows."""
    area, what = _source(pieces.piece(pieces.NUMBERS.get(thing, thing)))
    return area.name, what if area.name == MEASURES else ""


def _rows(s, user, thing: str, first: date | None, last: date, today: date) -> list[dict]:
    area, what = _source(pieces.piece(pieces.NUMBERS.get(thing, thing)))
    if area.name == MEASURES:  # one value a day by the store's fold, over all that count for the day
        return [{"date": d.date, "day": d.date, "id": d.id, "kind": d.kind, "value": d.value, "unit": d.unit}
                for d in measure_store.days(s, user.id, kinds=(what,), start=first, end=areas.until(last, today), today=today)]
    return [{**r, "day": metrics.on_or_before(r["date"], today)} for r in area.load(s, user, first, areas.until(last, today))]


def _field(name: str) -> fields.Field:
    area, what = _source(pieces.piece(name.partition(":")[0]))
    return fields.field_named(area, "value" if area.name == MEASURES else what)


def _bests(s, user, first, last, today) -> dict[date, Decimal]:
    out: dict[date, Decimal] = {}
    for per_lift in lifts.once(s, user.id, today)["bests"].values():
        for best in per_lift:
            day = metrics.on_or_before(date.fromisoformat(best["date"]), today)
            if _within(day, first, last):
                out[day] = out.get(day, Decimal(0)) + 1
    return out


def daily(s, user, name: str, first: date | None, last: date, *, today: date,
          spans: Iterable[tuple[date, date]] = ()) -> Mapping[date, Decimal]:
    name, spans = pieces.NUMBERS.get(name, name), tuple(spans)
    if name.partition(":")[0] == "lift":  # its days are in the one measure these days choose, so no part of a longer time
        return fields.kept(s, user, today, ("daily", name, first, last, spans),
                           lambda: _daily(s, user, name, first, last, today, spans))
    return _once(s, user, today, ("daily", name), first, last, lambda a, b: _daily(s, user, name, a, b, today, ()), _days_within)


def _daily(s, user, name: str, first: date | None, last: date, today: date, spans: tuple) -> dict[date, Decimal]:
    thing, _, which = name.partition(":")
    if name == "bests":
        out = _bests(s, user, first, last, today)
    elif thing == "lift":
        wanted = names(which)
        history = lifts.once(s, user.id, today, wanted)
        out = {day: Decimal(str(value)) for lift in wanted
               for day, value in lifts.by_day(history, lift, first, last, spans)["days"].items()}
    elif thing == "hard-sets":
        from app.services import reads_details  # which asks this module
        out = {day: Decimal(n.numerator) / n.denominator for day, n in reads_details.near_days(s, user, today).near.items()
               if (first is None or day >= first) and day <= last}
    elif thing == "weight":
        out = {day: Decimal(str(kg)) for day, kg in body.by_day(
            [(row["date"], row["kg"]) for row in rows(s, user, name, first, last, today=today)], today)}
    elif thing in happened.THINGS:
        out = happened.by_day(s, user, name, first, last, today=today)
    elif thing == "climbs":
        out = {}
        for on, _, _, climbed, _ in context_activity.climbs_over_time(s, user.id, first, areas.until(last, today)):
            day = metrics.on_or_before(on, today)
            out[day] = out.get(day, Decimal(0)) + climbed
    elif thing == "effort-minutes":
        out = _effort(s, user, first, last, today)
    else:
        value_of = _field(name).value
        held: dict[date, list[Decimal]] = {}
        for row in rows(s, user, name, first, last, today=today):
            value = value_of(row)
            if value is not None:
                held.setdefault(row["day"], []).append(Decimal(str(value)))
        level = pieces.piece(thing).daily == "level"
        out = {day: sum(values) / len(values) if level else sum(values) for day, values in held.items()}
        if thing == "workouts":
            out |= dict.fromkeys(days.unsure(_trained(s, user, first, last, today)), Decimal(1))
        elif name in FOODS:
            out = {**dict.fromkeys(_eaten(s, user, first, last, today).nothing, Decimal(0)), **out}
    return dict(sorted(out.items()))


def _told(s, user, subject: str, first: date | None, last: date, today: date) -> dict[date, str]:
    return days.said(s, user.id, first or rules.EARLIEST, last, today).get(subject, {})


def _eaten(s, user, first: date | None, last: date, today: date) -> days.Counted:
    """days.food, whose days are the same whatever stretch is asked for: it goes by whole weeks."""
    return _once(s, user, today, ("food days",), first, last,
                 lambda a, b: days.food(s, user.id, a or rules.EARLIEST, b, today), days.Counted.within)


def _effort(s, user, first: date | None, last: date, today: date) -> Mapping[date, Decimal]:
    from app.services import reads_labels  # at the call: it imports this module
    return _once(s, user, today, ("effort minutes",), first, last,
                 lambda a, b: reads_labels.load_by_day(s, user, a, b, today), _days_within)


def _trained(s, user, first: date | None, last: date, today: date) -> Mapping[date, frozenset[str]]:
    return _once(s, user, today, ("trained",), first, last, lambda a, b: days.trained(s, user.id, a, b, today), _days_within)


def told_of(s, user, names: Iterable[str], on: date, *, today: date) -> dict[str, str]:
    said = days.said(s, user.id, on, on, today)
    of = {name: source[0].name for name in names if (source := _source(pieces.piece(name.partition(":")[0])))}
    return {name: said[kind][on] for name, kind in of.items() if on in said.get(kind, {})}


def still_open(s, user, names: Iterable[str], *, today: date) -> frozenset[str]:
    names = frozenset(names)
    told = told_of(s, user, names, today, today=today)
    return frozenset(name for name in names if day_rules.not_over(today, {today: told[name]} if name in told else {}))


def growing(s, user, *, today: date) -> frozenset[str]:
    return still_open(s, user, GROWS, today=today)


def amounts(s, user, name: str, first: date | None, last: date, *, today: date,
            spans: Iterable[tuple[date, date]] = ()) -> tuple[Mapping[date, Decimal], Mapping[date, Decimal]]:
    name = pieces.NUMBERS.get(name, name)
    held = daily(s, user, name, first, last, today=today, spans=spans)
    if name not in GROWS:
        return held, {}
    counted = _eaten(s, user, first, last, today) if name in FOODS else days.Counted(left=day_rules.left_out(held, {}, today))
    return counted.split(held)


def days_of(s, user, name: str, first: date | None, last: date, *, today: date) -> set[date]:
    thing, _, which = name.partition(":")
    if thing != "lift":
        return set(daily(s, user, name, first, last, today=today))
    wanted = names(which)
    history = lifts.once(s, user.id, today, wanted)
    return {on for lift in wanted for on, _, _ in history.sets.get(lift, ()) if _within(on, first, last)}


def unsure(name: str, trained: Mapping[date, Collection[str]], s, user, *, today: date) -> set[date]:
    held = days.unsure(trained) if pieces.narrower(name) else set()
    if name == "hard-sets":
        from app.services import reads_details
        return held | reads_details.near_days(s, user, today).silent
    if name == "effort-minutes" and trained:
        return held | (trained.keys() - _effort(s, user, min(trained), max(trained), today).keys())
    return held


def entries(s, user, first: date, last: date, *, today: date) -> dict[str, int]:
    return {kind: n for kind, n in s.execute(union_all(*(select(literal(kind), func.count()).where(
        model.user_id == user.id, model.deleted_at.is_(None), model.date >= first,
        *([model.date <= last] if last < today else [])) for kind, model in days.RECORDS.items())))}


def spoken(s, user, by: str, first: date | None, last: date, *,
           today: date) -> tuple[set[date], set[date], set[date], set[date]]:
    trained, told = _trained(s, user, first, last, today), _told(s, user, days.TRAINING, first, last, today)
    happened = days_of(s, user, by, first, last, today=today)
    without = {day for day, word in told.items() if word in (days.REST, days.MISSED)} - trained.keys()
    may = unsure(by, trained, s, user, today=today) - happened
    other = trained.keys() - happened - may
    if by == "bests":
        lifted = {day for day in other if "lift" in trained[day]}
        without, other = without | lifted, other - lifted
    return happened, without, other, may


# How an average of a thing is shown, where that is not as one figure of it is.
AVERAGED = {"count": "count_avg", "weigh_in": "bodyweight_derived", "grams": "grams_avg", "minutes": "minutes_avg"}


@lru_cache(1000)  # asked for each mark of a line, and the same for everybody
def quantity(name: str, average: bool = False) -> str:
    thing = pieces.figure_of(name)
    source = thing and _source(thing)
    if thing is not None and thing.name in happened.THINGS:
        return happened.THINGS[thing.name]
    if source is None:  # no field holds a figure of it, so it is counted: climbs, new bests, and hard sets, which have halves
        kind = "count_avg" if thing is not None and thing.unit == "sets" else "count"
    elif source[0].name == MEASURES:
        kind = rules.UNIT_QUANTITIES[thing.unit]
    else:
        kind = _field(thing.name).quantity
    if average:
        return AVERAGED.get(kind, kind)
    return kind


def counted(name: str) -> bool:
    """Whether a thing is counted, whole or in halves, so that its name follows its number: 3 workouts, 1.5 sets."""
    return quantity(name) == "count" or pieces.unit_of(name) == "sets"


def hours(value) -> int:
    """A number of hours in whole minutes, as it is said."""
    return int(formatting.rounded(float(Fraction(str(value)) * 60), "count"))


def seen(name: str, value, units, average: bool = False) -> int | float:
    kind = quantity(name, average)
    return hours(value) if kind == "hours" else formatting.shown_number(value, kind, units=units)


def as_seen(name: str, units, average: bool = False) -> Callable[[float], int | float]:
    """seen for one thing, for a figure and its target to be judged by as they are printed (targets.meets)."""
    return lambda value: seen(name, float(value), units, average)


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
    return [{"key": g["key"], "days": g["days"], "days_with": g["days"], "average": None, "total": g["total"], "share": share,
             "points": []}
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


def _counted(whole: set[date], first: date, last: date) -> set[date]:
    return {day for day in whole if first <= day <= last}


def _since(s, user, measure: str, by: str, first: date | None, last: date, today: date) -> tuple[dict[str, set[date]], bool]:
    """The days of measure from first to last, by what is known of by since the day of measure before each, and whether the
    first of them all, with none before it, is one."""
    every = sorted(days_of(s, user, measure, None, last, today=today))
    happened, without, other, _ = spoken(s, user, by, None, last, today=today)
    did, known = sorted(happened), sorted(happened | without | other)

    def held(days_: list[date], a: date, b: date) -> int:
        """How many of these days are from a up to the day before b."""
        return bisect_left(days_, b) - bisect_left(days_, a)
    out: dict[str, set[date]] = {"with": set(), "without": set(), "other": set(), "unknown": set(every[:1])}
    for before, day in zip(every, every[1:]):
        between = before + timedelta(days=1)
        out["with" if held(did, before, day) else
            "without" if held(known, between, day) == (day - between).days else "unknown"].add(day)
    here = {key: {day for day in held_ if first is None or day >= first} for key, held_ in out.items()}
    return here, bool(here["unknown"].intersection(every[:1]))


def sides(s, user, measure: str, by: str, first: date | None, last: date, *, today: date) -> dict:
    out = {"middle": None, "true_middle": True, "groups": [], "unmatched": 0}
    by, lag = pieces.after(by)
    later = timedelta(days=lag.days or 0)
    how = pieces.grouping(measure.partition(":")[0], by)
    if how == "group":
        return {**out, "groups": _grouped(s, user, measure, by, first, last, today)}
    figures, left = amounts(s, user, measure, first, last, today=today)
    limit = pieces.limit(by) if how in ("number", "limit") else None
    by = limit[0] if limit else by
    growing_, open_, spoiled = growing(s, user, today=today), set(), set()

    def leave_out(name: str, held: Iterable[date], later: timedelta = timedelta(0)) -> None:
        """Notes the days compared that are left out for these days of one of the two things, each by its own reason: today,
        while that thing's figure of it can still grow, else a day whose food may not be whole, which today can be as well."""
        for day in held:
            (open_ if day == today and pieces.NUMBERS.get(name, name) in growing_ else spoiled).add(day + later)
        out.pop("today", None)
        out.update({"left_out": len(spoiled)} if spoiled else {}, **{"today": True} if open_ - spoiled else {})
    leave_out(measure, left)
    if not figures:
        return out

    if how in ("number", "limit"):
        other, by_left = amounts(s, user, by, first and first - later, last - later, today=today)
        other = {day + later: value for day, value in other.items()}
        leave_out(by, by_left, later)
        out["unmatched"] = len(figures.keys() - other.keys() - {day + later for day in by_left})
        if not other:
            return out
        units = users.units_for(user)
        shown = {day: seen(by, value, units) for day, value in other.items()}
        if limit:
            keeps, at = WITHIN[limit[1]], seen(by, Decimal(limit[2]), units)
            both = {"inside": {d for d in shown if keeps(shown[d], at)}, "outside": {d for d in shown if not keeps(shown[d], at)}}
        else:
            at, out["middle"], out["true_middle"] = _middle(other, shown)
            both = {"upper": {d for d in shown if shown[d] >= at}, "lower": {d for d in shown if shown[d] < at}}
        told = {key: (len(days), days & figures.keys()) for key, days in both.items() if days}
    elif lag.days is None:
        since, begins = _since(s, user, measure, by, first, last, today)
        told = {key: (len(held), held & figures.keys()) for key, held in since.items()}
        out |= {"first": True} if begins else {}
    else:
        *three, may = [{day + later for day in held} for held in spoken(
            s, user, by, first and first - later, last - later, today=today)] if how == "days" else [set()]
        start = first or min({*figures, *(three[0] if three else ())})
        every, each = (last - start).days + 1, _weekdays(start, last)
        if how == "days":
            told = {key: (len(held), held & figures.keys())
                    for key, held in zip(("with", "without", "other"), (_counted(held, start, last) for held in three))}
            told["unknown"] = (every - sum(n for n, _ in told.values()), figures.keys() - set().union(*three))
            may = _counted(may, start, last)
            out |= {"no_details": len(may)} if may else {}
        elif how == "weekday":
            told = {name: (each[n], {d for d in figures if d.weekday() == n}) for n, name in enumerate(pieces.WEEKDAYS)}
        else:
            wanted = (5, 6) if by == "weekend" else (pieces.WEEKDAYS.index(by),)
            count, those = sum(each[n] for n in wanted), {d for d in figures if d.weekday() in wanted}
            told = {"those": (count, those), "others": (every - count, figures.keys() - those)}
    for key, (n, has) in told.items():
        points = [(d, Fraction(figures[d])) for d in sorted(has)]
        out["groups"].append({"key": key, "days": n, "days_with": len(points), "points": points,
                              "average": sum(v for _, v in points) / len(points) if points else None, "total": None, "share": None})
    return out


def times(s, user, measure: str, spans: list[tuple[date, date]], *, today: date) -> list[dict]:
    first, last = min(a for a, _ in spans), max(b for _, b in spans)
    figures, left = amounts(s, user, measure, first, last, today=today, spans=spans)
    open_ = left.get(today) if measure in growing(s, user, today=today) else None
    done = pieces.done(pieces.piece(measure.partition(":")[0]))
    by_week = done and all((b - a).days >= trends.WEEK_DAYS for a, b in spans)
    held = _trained(s, user, first, last, today) if done else {}
    told = _told(s, user, days.TRAINING, first, last, today) if done else {}
    out = []
    for a, b in spans:
        so_far = a == b == today and open_ is not None  # today by itself has its own figure, and no average to spoil
        held_ = [(day, Fraction(v)) for day, v in (left if so_far else figures).items() if a <= day <= b]
        values = [v for _, v in held_]
        weeks, spoken_, _ = trends.week_blocks(held, told, a, b) if done else (0, 0, 0)
        _, known, spoken_days = trends.week_blocks(held, told, a, b, figures, unsure(measure, held, s, user, today=today)) if done else (0, 0, 0)
        total = sum(values, Fraction(0))
        average = (total * trends.WEEK_DAYS / spoken_days if known else None) if by_week else None if done else (
            total / len(values) if values else None)
        out.append({"first": a, "last": b, "days": (b - a).days + 1, "days_with": len(values), "average": average,
                    "total": total, "weeks": weeks, "spoken": spoken_, "known": known, "by_week": by_week, "points": held_,
                    "left_out": sum(a <= day <= b and (day != today or open_ is None) for day in left), "so_far": so_far,
                    "today": open_ if a <= today <= b and not so_far else None})
    return out


def around_break(s, user, measure: str, last: date, *, today: date) -> dict:
    held = sorted(days_of(s, user, measure, None, last, today=today))
    gaps = [(b - a, a, b) for a, b in zip(held, held[1:])]
    return {"runs": day_rules.runs(held) if day_rules.current_run(held, last) else [],
            "latest": held[-1] if held else None, "longest": day_rules.break_after(held),
            "gap": max(gaps, key=lambda g: (g[0], g[1]))[1:] if gaps else None}
