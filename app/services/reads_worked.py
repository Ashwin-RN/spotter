"""The answers of the sums in app/usual.py and app/worked.py (contract figures-phase-3, 3g): the usual range, calories for a
rate, the weekend against the week, a figure per kilo of body weight, metres per heartbeat and race time.

Each is a reader as page_reads has them: reader(m, want) -> [Read]. m is page_reads' _Moment, one person's record in one open
session. want is a pieces.Want whose by names the answer, with what the person named after a colon:

    usual_range        resting-heart-rate~usual-range
    calories_for_rate  food~rate:-0.5                    kg a week, under 0 to lose
    weekend_and_week   food~weekend-and-week
    per_kilo           protein~per-kilo, protein~per-kilo:breakfast, lift:bench-press~per-kilo
    per_beat           activity:run~per-beat
    race_time          activity:run~race:10              km

A reader reads the record through m and the services, hands plain figures to the sum and says what comes back. Which days of
food count, that today is not over, and what the calories that keep weight steady are, is days', compare's and metrics' to
say. "Now" is the last day of the period asked for, so one that ended is read as it stood then. A Read's says is the answer and
its rest what stands beside that (pieces.Read). Too few days is a Read with the counts in its sentence and no picture. Nothing
here is claimed and none of it is given a cause.

    how_much_to_eat    food~to-eat

to_eat(m) is what that last one says: what to eat today for the goal of body weight they have. to_eat_says is its sentences, which
bears_on puts beside any question about food too, and to_eat_part the same as the part of a card (contract card-says.md).

page_reads can not be imported here, since it imports the readers."""
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from fractions import Fraction
from statistics import median

from sqlalchemy import select

from app import chance, day_rules, exercises, formatting, metrics, pieces, rules, usual, worked
from app.models import Exercise
from app.pieces import Read, Want
from app.services import body, compare, days, fields, lifts, places, subjects, target_offer, trends

IN_A_ROW = 3           # days outside the usual range, one after the other, before the row is said
RATIO = "goal_target"  # how a figure by body weight is shown: 0.01, with no unit
# What a usual.Count is of, in words for many, and what else has to be said of it.
COUNTED = {usual.DAYS: "days", worked.WEEKEND: "weekend days", worked.WEEK: "other days", worked.FOOD: "whole days of food",
           worked.WEIGHED: "days with a recent weigh-in",
           worked.RUNS: "runs"}
COUNTED_HOW = {worked.WEIGHED: f"A weigh-in counts for its day and the {metrics.BODYWEIGHT_AVG_DAYS - 1} days after it."}
ONE_OF = {"days": "day", "runs": "run"}
# Why there is no figure for a rate. {}: the fastest loss one is given for.
REFUSED = {worked.TOO_FAST: f"Spotter gives none for a loss of over {100 // worked.FASTEST}% of body weight a week, which is about "
                            "{} a week now.",
           worked.TOO_LOW: f"It comes out under {formatting.show(worked.LOWEST, 'kcal')} a day, and Spotter gives none that low."}


# ------------------------------------------------ what every one of them says

def _thing(want: Want) -> str:
    return pieces.link_name(replace(want, by=None))


def _read(want: Want, title: str, says: Iterable[str], rest: Iterable[str] = (), *, series=None, groups=None,
          state: str = "ready", small=None) -> list[Read]:
    """small: the least change that matters of figures that are not the thing's own, in the unit they are drawn in."""
    return [Read(pieces.piece(want.name), f"{want.which or ''}~{want.by}", tuple(filter(None, says)), series,
                 tuple(groups) if groups else None, None, state, title, small=small and float(small), rest=tuple(filter(None, rest)))]


def _never(m, want: Want, title: str) -> list[Read]:
    from app.services import page_reads  # here, not above: it imports the readers
    return [page_reads._empty(m, f"{_thing(want)}~{want.by}", said=title)]


def _count(n: int, many: str) -> str:
    text = formatting.show(n, "count")
    return f"{text} {formatting.counted(text, many, ONE_OF)}"


def _too_few(title: str, short: usual.Short, where: str) -> tuple[tuple[str], list[str]]:
    """What there is of each thing there is too little of, "12 of the 20 days it takes", and how those are counted."""
    missing = [c for c in short.counts if c.missing]
    has = " and ".join(f"{formatting.show(c.have, 'count')} of the {_count(c.need, COUNTED[c.what])}" for c in missing)
    return (f"{title}: {has} it takes, {where}.",), [COUNTED_HOW[c.what] for c in missing if c.what in COUNTED_HOW]


def _left_out(m, thing: str, *span: date) -> str:
    """The days of the period, or of a span as m.figures has it, that have a figure and are in no average."""
    today = m.open_figure(thing, *span)
    left = {day: day_rules.NOT_OVER if day == m.today and today is not None else day_rules.NOT_SAID
            for day in m._amount(thing, *span)[1]}
    return f"Left out: {days.without(left)}." if left else ""


def _group(key: str, said: str, points: list[tuple], number, words: str, text: str) -> dict:
    """One row of the picture: a dot for each of its points. number: what its average line stands at, or None. days: how many
    days the points are of, which two runs in a day are not two of."""
    return {"key": key, "said": said, "value": number, "words": words, "days": len({day for day, _, _ in points}), "share": None,
            "text": text, "points": points}


# ------------------------------------------------ the usual range

def usual_range(m, want: Want) -> list[Read]:
    """The range of a thing's 28 days before now, and where now stands. It goes by the figures as the person sees them, so a
    day said to be over the range has a higher figure than its end."""
    thing = _thing(want)
    title, quantity = f"{m.said(thing)}, usual range", compare.quantity(thing)
    every = m.every(thing)
    if not every:
        return _never(m, want, title)
    kept, so_far = {**m.figures(thing, None, m.last)}, m.open_figure(thing, None, m.last)
    if so_far is not None:
        kept[m.today] = so_far
    seen = {day: compare.seen(thing, value, m.units) for day, value in kept.items()}
    logged = [day for day in every if day <= m.last]
    found = usual.usual(seen, m.last, logged, so_far=so_far is not None)
    now, on = ("today", "Today") if m.last == m.today else (m.on(m.last), f"On {m.on(m.last)}")
    left = _left_out(m, thing, m.last - timedelta(days=usual.WINDOW_DAYS), m.last - timedelta(days=1))
    if isinstance(found, usual.Short):
        says, how = _too_few(title, found, f"in the {usual.WINDOW_DAYS} days before {now}")
        return _read(want, title, says, (*how, left))
    low, high = (m.shown(thing, next(kept[day] for day in kept if seen[day] == end)) for end in (found.low, found.high))
    words = low if low == high else f"between {low} and {high}"
    text = f"{words} on {formatting.show(found.inside, 'count')} of your last {_count(found.days, 'logged days')}"
    says, rest = [f"{title}: {text}, {formatting.days(found.first, found.last, m.today)}."], []

    def points(held: Iterable[date]) -> list[tuple]:
        return [(day, m.plotted(kept[day], quantity), m.shown(thing, kept[day])) for day in held]
    before = [day for day in sorted(kept) if found.first <= day <= found.last]
    groups = [{**_group("usual", f"The days before {now}", points(before), None, words, text),
               "low": points([next(d for d in before if seen[d] == found.low)])[0][1],
               "high": points([next(d for d in before if seen[d] == found.high)])[0][1]}]
    if found.today is not None:
        figure = m.shown(thing, kept[m.last]) + (" so far" if so_far is not None else "")
        stands = {1: ", above it", 0: ", inside it", -1: ", below it", None: ""}[found.side]
        says.append(f"{on} {figure}{stands}.")
        groups.append(_group("now", on, points([m.last]), None, figure, f"{on} {figure}"))
    if len(found.row) >= IN_A_ROW:
        way = "above" if usual.usual(seen, found.row[-1], logged).side == 1 else "below"
        rest.append(f"{_count(len(found.row), 'days')} in a row were {way} the usual range as it stood on each, "
                    f"{formatting.days(found.row[0], found.row[-1], m.today)}.")
    return _read(want, title, says, (*rest, left), groups=groups)


# ------------------------------------------------ calories, by the figure that keeps weight steady

@dataclass(frozen=True)
class _Steady:
    """get_trends' maintenance estimate as it stood on the last day of the period, with what it rests on. eaten: the days of
    food that count, of its 21. figure: metrics.maintenance's answer, and with none, gap says what is missing. left: the
    sentence of the days left out."""
    first: date
    eaten: Mapping[date, float]
    figure: Mapping | None
    gap: str | None
    left: str


def _steady(m, last: date | None = None, weighed: list | None = None) -> _Steady:
    """last, weighed: a day in place of the last of the period, with the weigh-ins up to it."""
    last = last or m.last
    first = last - timedelta(days=metrics.MAINTENANCE_DAYS - 1)
    eaten = {day: float(kcal) for day, kcal in m.figures("food", first, last).items()}
    held = sorted(eaten.items()), body.series(m.weighed if weighed is None else weighed, m.today), last
    left = trends._left_out_text(trends._why_left(days.food(m.s, m.user.id, first, last, m.today), first), m.today)
    told = days.said(m.s, m.user.id, last - timedelta(days=trends.WINDOW_DAYS - 1), last, m.today).get(days.FOOD)
    growing = m.open_figure("food", first, last) is not None
    return _Steady(first, eaten, metrics.maintenance(*held),
                   metrics.maintenance_gap(*held, left if told else None, growing), left)


def _as_of(m) -> str:
    return f", as it stood on {m.on(m.last)}" if m.past else ""


def calories_for_rate(m, want: Want) -> list[Read]:
    a_week = float(want.by.partition(":")[2])
    title = f"Calories to {'lose' if a_week < 0 else 'gain'} {m.number(abs(a_week), 'weigh_in')} a week"
    if not m.every("food"):
        return _never(m, want, title)
    steady, head = _steady(m), f"{title}{_as_of(m)}"
    found = worked.for_rate(steady.figure, body.current(m.weighed, m.last), a_week)
    if isinstance(found, usual.Short):
        return _read(want, title, (f"{head}: no figure yet.", steady.gap))
    if found.refused:
        fastest = m.number(found.fastest, "weigh_in")
        return _read(want, title, (f"{head}: no figure.", *(REFUSED[why].format(fastest) for why in found.refused)))
    faster = ": weight often falls faster than this in the first month, then slower" if a_week < 0 else ""
    return _read(want, title, (
        f"{head}: about {formatting.show(found.kcal, 'maintenance')} a day, a place to start.", *found.notes), (
        f"About {formatting.show(found.steady, 'maintenance')} a day keeps your weight steady, from "
        f"{_count(len(steady.eaten), 'days')} of food, {formatting.days(steady.first, m.last, m.today)}.",
        steady.left, f"Look again after {worked.LOOK_AGAIN} weeks{faster}."))


def maintenance(m, want: Want) -> list[Read]:
    """What keeps body weight steady, by get_trends' estimate, with the food and the change of weight it is made of."""
    title = "Maintenance calories"
    if not m.every("food"):
        return _never(m, want, title)
    steady, head = _steady(m), f"{title}{_as_of(m)}"
    if steady.figure is None:
        return _read(want, title, (f"{head}: no figure yet.", steady.gap))
    held = steady.figure
    return _read(want, title, (
        f"{head}: about {formatting.show(held['kcal'], 'maintenance')} a day.",
        f"It is made of {formatting.show(held['intake_avg_kcal'], 'kcal')} eaten a day, on "
        f"{_count(held['days_logged'], 'days')} of the {formatting.show(held['window_days'], 'count')} from "
        f"{formatting.days(steady.first, m.last, m.today)}, and of body weight's change over them, "
        f"{m.number(held['weight_change_kg'], 'weight_change')}."), (steady.left,))


# ------------------------------------------------ what to eat to reach their goal, as it stands today

# What a way needs more of, over the days it is looked for in.
TO_LOG = {worked.FOOD: "more days of food in the last 7",
          worked.WEIGHED: f"more days with a weigh-in in the last {metrics.MAINTENANCE_DAYS + metrics.BODYWEIGHT_AVG_DAYS}"}
WALK = exercises.ACTIVITY_WORDS["walk"]  # the movement of a way, for who logs no cardio, or most of an activity with no MET


@dataclass(frozen=True)
class Own:
    """The calorie target the person set. side: "at most" or "at least", as they or their goal have it. answers: whether it is what to eat,
    in place of the figure of the sums. there: the day it gets them to their goal, where it answers and that day can be said."""
    kcal: float
    side: str
    answers: bool
    there: date | None

    @property
    def words(self) -> str:
        return f"{self.side} {formatting.show(self.kcal, 'kcal')}"


@dataclass(frozen=True)
class ToEat:
    """found: the answer of the sums, whose figure is own's where that answers. goal: the goal of body weight it is of, or None. pace:
    target_offer's, of that goal. own: their calorie target, or None.
    movement: the activity whose minutes a way adds to. workouts, minutes: a week, over the days that steady is of. lately: the
    same 2 of the last 7 days. gap: with nothing known, what is missing."""
    found: worked.Calories
    goal: dict | None
    pace: target_offer.Pace
    movement: str
    workouts: float
    minutes: float
    lately: tuple[float, float]
    gap: str | None
    own: Own | None

    @property
    def by_own(self) -> bool:
        return self.own is not None and self.own.answers


def _own(m, found: worked.Calories, goal: dict | None, pace: target_offer.Pace, now: float) -> Own | None:
    """Their calorie target is the answer inside the 2 limits every figure has, a day's least and a week's most of body weight, while it
    moves them towards the goal they have, and is in time for it as near as their scale can tell. A goal with no date that can be met, for
    which pace has its own day or none, has no time to miss. With what they burn not known, nothing says that it does not get there.
    now: their body weight."""
    kcal = m.held.aim("food", m.today)
    if kcal is None:
        return None
    answers, there = kcal >= worked.LOWEST, None
    if found.steady is not None:
        a_week = (kcal - found.steady) * 7 / metrics.KCAL_PER_KG
        answers &= formatting.rounded(abs(a_week), "weigh_in") <= formatting.rounded(now / worked.FASTEST, "weigh_in")
        if goal:
            to_go = goal["target_value"] - now
            dated = pace.kg is not None and pace.there is None
            missing = (found.need - kcal) * (1 if to_go > 0 else -1) if dated else 0
            answers &= a_week * to_go > 0 and missing <= (found.swings or 0)
            if answers:
                last = date.fromisoformat(goal["target_date"]) if dated else rules.goal_latest(m.today)
                weeks = to_go / a_week
                there = m.today + timedelta(weeks=weeks) if weeks <= (last - m.today).days / 7 else None
    return Own(kcal, "at least" if m.held.least("food", m.today) else "at most", answers, there)


def _movement(m, first: date) -> tuple[str, float, float]:
    """(the activity they log the most minutes of since a day, its MET, the easy minutes a week of all they log)."""
    minutes: dict[str, float] = {}
    for row in fields.load_cardio(m.s, m.user, first, m.today):
        minutes[row["activity"]] = minutes.get(row["activity"], 0) + float(row["minutes"])
    met = dict(m.s.execute(select(Exercise.name, Exercise.met).where(Exercise.name.in_((*minutes, WALK)), Exercise.met.is_not(None))).all())
    easy = sum(held * (2 if met.get(name, 0) >= worked.HARD else 1) for name, held in minutes.items())
    most = max(minutes, key=minutes.get, default=WALK)
    most = most if most in met else WALK
    return most, met[most], easy * 7 / metrics.MAINTENANCE_DAYS


def to_eat(m) -> ToEat | None:
    """What to eat today for the goal of body weight they have, whatever period is asked about. None with no food ever logged, and
    where calories or body weight are not to be brought up."""
    if m.unsaid & {"food", "weight"} or not m.every("food"):
        return None
    weighed = [(m.counts_for(row.date), row.kg) for row in body.weigh_ins(m.s, m.user.id, m.today)]
    steady, goal = _steady(m, m.today, weighed), target_offer.goal(m.s, m.user, m.today)
    pace = target_offer.pace(goal, m.today, m.units) if goal else target_offer.Pace(None)
    movement, met, easy = _movement(m, steady.first)
    easy = worked.MOST_MINUTES if "cardio" in m.unsaid else easy  # what is not brought up is no way either
    now, wanted = (goal["latest"], goal["target_value"]) if goal else (0, None)
    week = m.today - timedelta(days=6)

    def done(thing: str, first: date) -> float:
        return 0.0 if thing in m.unsaid else float(sum(m.figures(thing, first, m.today).values()))
    weeks = metrics.MAINTENANCE_DAYS / 7
    found = worked.to_goal(steady.figure, steady.eaten, body.series(weighed, m.today), m.today, now, wanted, pace.kg, met, easy)
    own = _own(m, found, goal, pace, now or metrics.bodyweight_now(weighed, m.today) or 0)
    if own and own.answers:
        found = replace(found, kcal=own.kcal, ways=())  # what goes with any figure goes with this one, and it is the way
    return ToEat(found, goal, pace, movement, done("workouts", steady.first) / weeks, done("cardio", steady.first) / weeks,
                 (done("workouts", week), done("cardio", week)), steady.gap, own)


def _kcal(value: float) -> str:
    return formatting.show(value, "maintenance")


def _training(workouts: float, minutes: float) -> str:
    """3 workouts and 85 minutes of cardio."""
    n = formatting.show(workouts, "count_avg")
    return f"{n} {formatting.counted(n, 'workouts', {'workouts': 'workout'})} and {formatting.show(minutes, 'week_minutes', unit=False)} minutes of cardio"


def way_words(m, held: ToEat, way: worked.Way) -> str:
    """One way to the goal: what to do, and the day or the days it gets there."""
    eat, move = f"{_kcal(way.kcal)} a day", f"{held.movement} {formatting.show(way.minutes, 'count')} minutes more a week"
    do = {worked.BY_FOOD: eat, worked.BY_MOVEMENT: move, worked.BY_BOTH: f"{eat} and {move}"}[way.way]
    return f"{do}: {'around ' if way.late is None else ''}{formatting.days(way.day, way.late or way.day, m.today)}"


def _missing(found: worked.Calories) -> str:
    return " and ".join(_count(one.missing, TO_LOG[one.what]) for one in found.short)


def _around(day: date, m) -> str:
    return f"around {formatting.days(day, day, m.today)}"


def _to_eat_first(m, held: ToEat) -> list[str]:
    """The answer of the case, the figure first, or what is missing. Their own target stands first where it is the answer, and after it where
    it is not."""
    found, limits = held.found, f"{formatting.show(worked.LOWEST, 'kcal')} a day"
    needs = None if found.need is None else (
        f"About {_kcal(found.need)} a day {held.pace.says}." if found.need >= worked.LOWEST else
        f"The pace of your goal needs less than {limits}, and Spotter gives no figure that low.")
    if held.by_own:
        return [f"Eat by your own target, {held.own.words} a day.", needs or held.gap,
                f"At your target you get there {_around(held.own.there, m)}." if held.own.there else None,
                *(_worked_out(m, held, needs, limits) if found.case == worked.UNDER_LOWEST else ())]
    return [*_worked_out(m, held, needs, limits), f"Your target is {held.own.words} a day." if held.own else None]


def _worked_out(m, held: ToEat, needs: str | None, limits: str) -> list[str]:
    found = held.found
    kcal = found.kcal and _kcal(found.kcal)
    if found.case == worked.NOT_KNOWN:
        return ["How much to eat is not known yet.", held.gap]
    if found.case == worked.HOLDS:
        return [f"About {kcal} a day holds your weight." if found.steady >= worked.LOWEST else
                f"Less than {limits} holds your weight, and Spotter gives no figure that low. Is all of your food logged?",
                "A gain needs a day on the goal that is not too soon." if held.goal else "To change it, set a goal for your body weight."]
    if found.case == worked.UNDER_LOWEST:
        return [f"You log about {_kcal(found.eats)} a day, and Spotter gives no figure under {limits}. Is all of your food logged?"]
    if found.case == worked.TOO_LITTLE:
        return [needs, f"The way there is not worked out yet: it takes {_missing(found)}."]
    if found.case == worked.NO_CHANGE:
        return [f"Nothing to change: stay at about {kcal} a day.", needs,
                f"What is between them is inside the normal swings of your scale, about {_kcal(found.swings)} a day."
                if found.chance else
                f"What is between them is under {formatting.show(worked.FOOD_STEP, 'kcal')} a day, too little to act on."]
    if found.case == worked.AT_LIMITS:
        there = (f"As you eat now you get there {_around(found.ways[0].day, m)}." if found.ways else
                 "As you eat now you do not get there. What is safe for you is for a doctor to say.")
        return [f"Stay at about {kcal} a day for now.", needs, f"Spotter has no way to that which it can count on, inside {limits} and "
                                                               f"{worked.MOST_MINUTES} minutes of cardio a week.", there]
    apart = found.kcal - found.eats
    than = f"{_kcal(abs(apart))} {'more' if apart > 0 else 'less'} than you eat now" if apart else "what you eat now, with more cardio"
    return [f"About {kcal} a day: {than}.", needs]


def to_eat_says(m, held: ToEat) -> list[str]:
    """What to eat, as sentences for an assistant: the answer, what it rests on, and the ways."""
    found = held.found
    out = [*_to_eat_first(m, held), held.pace.too_fast if found.need is not None else None, *found.notes]
    if found.steady is not None:
        eats = f"You eat about {_kcal(found.eats)} a day, by the last 7 days. " if found.eats is not None else ""
        out += [f"{eats}You burn about {_kcal(found.steady)} a day, by your own food and weight of the last {metrics.MAINTENANCE_DAYS} days.",
                f"{_training(held.workouts, held.minutes)} a week are in what you burn, so nothing is added for them. The last 7 days had "
                f"{_training(*held.lately)}."]
    ways = [way_words(m, held, way) for way in found.ways] if found.case == worked.WAYS else []
    out += [f"{'Ways to the goal' if len(ways) > 1 else 'The way to the goal'}. {'. '.join(ways)}."] if ways else []
    out += ["The minutes are a rough figure, so the days are far apart. Build up to them bit by bit."] if any(way.minutes for way in found.ways) else []
    out += [f"Look again after {worked.LOOK_AGAIN} weeks. {target_offer.NOT_FOR}"] if found.need is not None else []
    return subjects.without([x for x in out if x], m.unsaid)


def to_eat_part(m, held: ToEat) -> dict:
    """The same as the part of a card (app/services/places.py): the figure, their own target, what they eat, burn and train, and the ways,
    since the card is drawn before anybody has picked one: as many as leave room to offer another target, where theirs does not get there."""
    found, case = held.found, held.found.case

    def number(kcal: float) -> str:
        return formatting.show(kcal, "maintenance", unit=False)
    compared, note = [], [*found.notes]
    if found.steady is not None:
        done = [f"{n} {formatting.counted(n, 'workouts', {'workouts': 'workout'})}" for n in (formatting.show(held.workouts, "count_avg"),) if held.workouts]
        done += [f"{formatting.show(held.minutes, 'week_minutes', unit=False)} minutes of cardio"] if held.minutes else []
        compared = [("eaten", f"You eat {number(found.eats)}") if found.eats is not None else None, ("burned", f"You burn {number(found.steady)}"),
                    ("training", f"{' and '.join(done)} a week {'is' if done[0].startswith('1 ') and len(done) == 1 else 'are'} in it") if done else None]
    low = found.steady is not None and (found.need if found.need is not None else found.steady) < worked.LOWEST
    logged = "Is all of your food logged?"
    again = ("keep", f"Stay at this. Look again in {worked.LOOK_AGAIN} weeks")
    if held.own:
        compared.insert(0, ("target", "Your target" if held.by_own else f"Your target is {held.own.words}"))
    if case == worked.NOT_KNOWN:
        next_ = [("log", places.short(held.gap))]
    elif held.by_own and case != worked.UNDER_LOWEST:
        next_ = [("keep", f"At your target: {_around(held.own.there, m)}") if held.own.there else again]
    elif case == worked.HOLDS:
        next_ = [("ask", f"By your log, you need less than this. {logged}") if low else
                 ("goal", f"This holds your weight. {'To gain, pick a later date' if held.goal else 'Set a goal to change it'}")]
    elif case == worked.UNDER_LOWEST:
        next_ = [("ask", logged)]
    elif case == worked.TOO_LITTLE:
        note.insert(0, "Your goal needs less than this" if low else "What your goal needs")
        next_ = [("log", f"To work it out, Spotter needs {_missing(found)}")]
    elif case == worked.NO_CHANGE:
        next_ = [again]
    else:
        next_ = [("way", f"As you eat now: {_around(way.day, m)}" if way.way == worked.AS_NOW else way_words(m, held, way), {
            "way": way.way, "kcal": way.kcal, "minutes": way.minutes, "day": way.day.isoformat(),
            **({"late": way.late.isoformat()} if way.late else {})}) for way in found.ways] or [("ask", "Ask a doctor what is safe for you")]
    gets_there = found.need is not None or not held.goal and found.kcal is not None  # with no goal, there is where they are
    if held.own and not held.by_own and gets_there and found.kcal >= worked.DOCTORS:  # target_offer has none under that either
        next_ = [*next_[:places.NEXT - 1], ("ask", f"Set your target to {_kcal(found.kcal)}?")]
    answer = {"words": "Not known yet"} if found.kcal is None else places.done(
        found.kcal, "kcal", formatting.show(found.kcal, "kcal") if held.by_own else _kcal(found.kcal))
    return places.part("calories", "How much to eat", answer, [{"kind": kind, "words": words} for kind, words in filter(None, compared)],
                       [{"kind": kind, "words": places.cut(words, places.WORDS), **dict(*more)} for kind, words, *more in next_],
                       note=" ".join(f"{one.removesuffix('.')}." for one in note))


def weekend_and_week(m, want: Want) -> list[Read]:
    """What was eaten on weekend days and on the others, over the 21 days the steady figure is of."""
    title = f"{m.said(_thing(want))}, weekend against the week"
    if not m.every("food"):
        return _never(m, want, title)
    steady = _steady(m)
    found, dates = worked.weekend(steady.eaten, steady.figure), formatting.days(steady.first, m.last, m.today)
    if isinstance(found, usual.Short):
        says, how = _too_few(title, found, dates)
        return _read(want, title, says, (*how, steady.left))
    level = found.steady and formatting.rounded(found.steady, "maintenance")

    def over(side: worked.Side) -> str:
        """By the two figures as they are said, so that the three numbers agree."""
        apart = formatting.rounded(side.average, "kcal") - level
        return f"{formatting.show(abs(apart), 'kcal')} {'over' if apart > 0 else 'under'} it" if apart else "level with it"
    groups = []
    for key, side, said in (("weekend", found.weekend, "Weekend days"), ("week", found.week, "Other days")):
        points = [(day, m.plotted(kcal, "kcal"), m.number(kcal, "kcal")) for day, kcal in steady.eaten.items()
                  if (day.weekday() >= 5) is (key == "weekend")]
        words = m.number(side.average, "kcal")
        groups.append(_group(key, said, points, m.plotted(side.average, "kcal"), words,
                             f"{words} a day on {_count(side.days, said.lower())}"))
    apart = formatting.rounded(found.weekend.average, "kcal") - formatting.rounded(found.week.average, "kcal")
    said = (f"{formatting.show(abs(apart), 'kcal')} a day {'more' if apart > 0 else 'less'} on weekend days" if apart else
            "the same on weekend days as on the others")
    return _read(want, title, (
        f"{title}: {said}, {dates}.",
        f"About {formatting.show(level, 'maintenance')} a day keeps your weight steady: the weekend days are "
        f"{over(found.weekend)}, the other days {over(found.week)}." if level else
        f"What keeps your weight steady is not known yet. {steady.gap}"), (
        f"{groups[0]['text']}, {groups[1]['text']}.", steady.left), groups=groups)


# ------------------------------------------------ per kilo of body weight

def per_kilo(m, want: Want) -> list[Read]:
    """A day's food, a meal's or a lift by the 7-day average body weight of its day, over the period: per kg or per lb, and a
    lift as so many times body weight."""
    return (_lift_per_kilo if want.name == "lift" else _food_per_kilo)(m, want)


def _line(m, want: Want, by_day: Mapping[date, float], say: Callable, gaps: bool) -> tuple:
    """The line of an answer's own figures, one a day, which stops where the record of its thing breaks off."""
    broken = day_rules.breaks(day for day in compare.days_of(m.s, m.user, _thing(want), None, m.last, today=m.today))
    return (("", m.marks(f"{_thing(want)}~{want.by}", {day: Fraction(value) for day, value in by_day.items()}, say,
                         total=False, gaps=gaps, breaks=broken)),)


def _unweighed(n: int) -> str:
    return f"{_count(n, 'days')} {'has' if n == 1 else 'have'} no recent weigh-in. {COUNTED_HOW[worked.WEIGHED]}" if n else ""


def _food_per_kilo(m, want: Want) -> list[Read]:
    thing, meal = _thing(want), want.by.partition(":")[2]
    title = f"{m.said(thing)}{f' at {meal}' if meal else ''} per {formatting.unit_word('weight', m.units)} of body weight"
    if not m.every(thing):
        return _never(m, want, title)
    figures = {day: float(value) for day, value in m.figures(thing).items()}
    if meal:  # of the days that count, those with that meal logged: a day with none of it is no day of 0
        value_of, eaten = compare._field(thing).value, {}
        for row in compare.rows(m.s, m.user, thing, m.first, m.last, today=m.today):
            if row["meal"] == meal and row["day"] in figures and value_of(row) is not None:
                eaten[row["day"]] = eaten.get(row["day"], 0.0) + float(value_of(row))
        figures = eaten
    found = worked.per_kilo(figures, body.series(m.weighed, m.today), m.last)
    if isinstance(found, usual.Short):
        says, how = _too_few(title, found, m.within)
        return _read(want, title, says, (*how, _left_out(m, thing)))
    quantity, one = compare.quantity(thing), formatting.convert(1, "weigh_in", m.units)  # one: the units in 1 kg

    def say(value) -> tuple:
        return m.plotted(value / one, quantity), m.number(value / one, quantity)
    per_kg = sum(found.each.values())  # the least change of the thing itself, over the weight these figures are by
    small = per_kg and (chance.small(thing, 0) or 0) * Fraction(per_kg) / Fraction(sum(figures[day] for day in found.each))
    return _read(want, title, (
        f"{title}: {say(found.average)[1]} a day on average, over {_count(found.days, 'days')}, {m.dates}.",), (
        _unweighed(len(found.no_weight)), _left_out(m, thing)), series=_line(m, want, found.each, say, True),
        small=say(small)[0] if small else None)


def _lift_per_kilo(m, want: Want) -> list[Read]:
    exercise = m.exercise(_thing(want))
    title = f"{m.said(_thing(want))} by body weight"
    if exercise not in m.lifts_ever(exercise).sets:
        return _never(m, want, title)
    held = m.lifted(exercise)
    measure = held["measure"].replace("_", " ")
    if not held["days"]:
        return _read(want, title, (f"{title}: none {m.within}.",))
    if lifts.MOVES[held["measure"]] != ("kg", "up"):
        return _read(want, title, (f"{title}: no figure, since this lift goes by its {measure}, which is no weight lifted.",))
    weighed = sorted(body.series(m.weighed, m.today))
    dates, week = [day for day, _ in weighed], timedelta(days=metrics.BODYWEIGHT_AVG_DAYS - 1)
    each = {day: worked.by_weight(value, weighed[bisect_left(dates, day - week):bisect_right(dates, day)], day)
            for day, value in held["days"].items()}
    known = {day: by for day, by in each.items() if by.per_kg is not None}
    if not known:
        return _read(want, title, *_too_few(title, usual.Short((usual.Count(worked.WEIGHED, 0, 1),)), m.within))

    def say(value) -> tuple:
        text = formatting.show(float(value), RATIO)
        return m.plotted(value, RATIO), f"{text} times"
    top, latest = max(sorted(known), key=lambda day: known[day].per_kg), max(known)  # of two alike the first, as a best is
    of = f"{measure} {m.number(held['days'][top], 'estimated_max' if held['estimated'] else 'weight_kg')}"
    return _read(want, title, (
        f"{title}: {say(known[top].per_kg)[1]} on {m.on(top)}, the most {m.within}: {of} at "
        f"{m.number(known[top].kg, 'bodyweight_derived')}.",
        f"The latest is {say(known[latest].per_kg)[1]} on {m.on(latest)}." if latest != top else ""),
        [_unweighed(len(each) - len(known))],
        series=_line(m, want, {day: by.per_kg for day, by in known.items()}, say, False),
        small=chance.small(_thing(want), Fraction(median(by.per_kg for by in known.values()))))


# ------------------------------------------------ runs

def _runs(m, thing: str, first: date | None) -> list[worked.Run]:
    """Every run from first to now."""
    def number(value) -> float | None:
        return None if value is None else float(value)
    return [worked.Run(row["day"], float(row["minutes"]), number(row["distance_km"]), number(row["avg_hr"]))
            for row in compare.rows(m.s, m.user, thing, first, m.last, today=m.today)]


def _no_run(m, want: Want, title: str) -> list[Read] | None:
    """The answer for what is no run, or was never logged, else None."""
    if not compare.names(want.which) <= compare.names("run"):
        return _read(want, title, (f"{title}: Spotter works this out for running alone.",))
    return None if m.every(_thing(want)) else _never(m, want, title)


def per_beat(m, want: Want) -> list[Read]:
    """The period against as long a time just before it, each with its own figure where it has runs enough. All there is has
    no time before it."""
    thing = _thing(want)
    title = f"{m.said(thing)}, metres per heartbeat"
    if (none := _no_run(m, want, title)) is not None:
        return none
    before = max(rules.EARLIEST, m.start - timedelta(days=m.days))
    spans = [(m.start, m.last), *([(before, m.start - timedelta(days=1))] if m.first is not None and before < m.start else [])]
    runs = _runs(m, thing, spans[-1][0])
    groups, averages, counted = [], [], 0
    for key, (first, last) in zip(("first", "second"), spans):
        found, dates = worked.per_beat(runs, [(first, last)]), formatting.days(first, last, m.today)
        if isinstance(found, usual.Short):
            [short] = found.counts
            counted += short.have
            groups.append(_group(key, dates, [], None, "too few runs", f"{formatting.show(short.have, 'count')} of the "
                                 f"{_count(short.need, 'runs')} it takes, {dates}"))
            continue
        [beats] = found
        counted += len(beats.runs)
        averages.append(beats.average)
        words = m.number(beats.average, "metres")
        points = [(day, m.plotted(value, "metres"), m.number(value, "metres")) for day, value in beats.runs]
        groups.append(_group(key, dates, points, m.plotted(beats.average, "metres"), words,
                             f"{words} on {_count(len(points), 'runs')}, {dates}"))
    every = ", and ".join(group["text"] for group in groups)
    said, rest = every, []
    if len(averages) > 1:
        apart, (now, then) = m.apart(*averages, "metres"), (group["said"] for group in groups)
        said = (f"{m.number(abs(apart), 'metres')} {'more' if apart > 0 else 'less'} over {now} than over {then}" if apart else
                f"the same over {now} as over {then}")
        rest.append(f"{every}.")
    others = f" Left out: {_count(len(runs) - counted, 'other runs')}." if len(runs) > counted else ""
    rest.append(f"A run counts with {worked.BEAT_MINUTES} minutes or more, a distance and an average heart rate.{others}")
    return _read(want, title, (
        f"{title}: {said}.",
        f"{', '.join(worked.NOT_COUNTED[:-1]).capitalize()} and {worked.NOT_COUNTED[-1]} can each move it, and are not counted in."), rest,
        groups=groups if averages else None)


def race_time(m, want: Want) -> list[Read]:
    km, thing = float(want.by.partition(":")[2]), _thing(want)
    title = f"{m.said(thing)}, race time over {m.number(km, 'km')}"
    if (none := _no_run(m, want, title)) is not None:
        return none
    least, most = (m.number(end, "km") for end in (worked.RACE_FROM, worked.RACE_TO))
    if formatting.rounded(km, "km", step=worked.RACE_STEP) < worked.RACE_FROM:
        return _read(want, title, (f"{title}: no figure. Spotter gives a race time from {least} up, since the rule has no proof "
                                   "behind it under that.",))
    found = worked.race_time(_runs(m, thing, m.last - timedelta(days=worked.RACE_DAYS - 1)), km, m.last)
    head, among = f"{title}{_as_of(m)}", f"run of {least} to {most} in {worked.RACE_DAYS // 7} weeks"
    if isinstance(found, usual.Short):
        return _read(want, title, (f"{head}: no figure.", f"No {among}."))
    return _read(want, title, (
        f"{head}: about {m.number(found.minutes, 'session_time')}.",
        f"It goes by the best {among}: {m.number(found.run.km, 'km')} in {m.number(found.run.minutes, 'session_time')} on "
        f"{m.on(found.run.day)}.", *found.notes))


def how_much_to_eat(m, want: Want) -> list[Read]:
    """The advice as an answer of its own, in the sentences that stand beside any question about food. Nothing where it rests on
    what is not to be brought up."""
    if not m.every("food"):
        return _never(m, want, "How much to eat")
    held = to_eat(m)
    return _read(want, "How much to eat", to_eat_says(m, held)) if held else []


# By the names of pieces.ANSWERS.
READERS = {pieces.TO_EAT: how_much_to_eat, "usual-range": usual_range, "rate": calories_for_rate, "maintenance": maintenance, "weekend-and-week": weekend_and_week, "per-kilo": per_kilo,
           "per-beat": per_beat, "race": race_time}
