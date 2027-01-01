"""The days every figure rests on: what a person said of each, whose food an average counts, and which were trained. One
source of each, for get_trends, get_progress, get_data, get_figures, the logs and the pages, so that no two of them can count
a day in two ways. day_facts keeps what was said and lists it.

An entry dated after the person's today, for one who has moved west since, is today's (metrics.on_or_before). It is folded
by one today for a whole answer. today: that day, when several sources make it. Left out, it is theirs now.

said(s, user_id, first, last, today=None) -> {subject: {day: word}}
    food        all, part or nothing
    training    rest, missed or trained
    Only the days somebody spoke of, from first to last. A day that is not there is a day nobody spoke for: it is never
    read as rest, nor as a day with no food. Of two words for one day, the one said last.
food(s, user_id, first, last, today=None) -> Counted
    Whose food an average, a sum over days or a comparison leaves out, and the days of nothing eaten: day_rules.food_days,
    asked of whole weeks, since a day can be left out for what is said of the rest of its week.
growing(s, user_id, first, last, today=None) -> Counted
    The same for what else adds up through a day, water and steps, of which nothing is said: today alone is left out.
trained(s, user_id, first=None, last=None, today=None) -> {day: kinds}
    The days of training, in order, each with the kinds logged on it, of lift, cardio and climb. A day said to be trained
    with none of them logged is a workout of no known kind, and has none here.
is_workout(row) -> bool
    Whether a row makes its day one of these: a lift, a cardio or a climb session, or what was said of it, trained.
unsure(trained) -> {day}
    Those of no known kind. They are in the count of workouts, and what is narrower may have been done on each: its figure is
    not known there, and is never 0.
without(left) -> str
    What a figure leaves out, after its "without": '1 day that may not be whole and today, which is not over yet'.
only(left) -> str
    Why there is no average, where those left out are all the days with food there are."""
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import literal, select, union_all

from app import day_rules, formatting, metrics, rules, shape_store, shapes, users
from app.fitness_store import ActivityCardio, ActivityClimb, ActivitySession, FoodLog
from app.models import User

FOOD, TRAINING = "food", "training"
REST, MISSED, TRAINED = "rest", "missed", "trained"
RECORDS = {"lift": ActivitySession, "cardio": ActivityCardio, "climb": ActivityClimb}  # what a workout of each kind is logged in


def in_turn(rows: Iterable) -> list:
    """Rows of what was said of a day in the turn they were said, so that of two for one thing the last wins."""
    return sorted(rows, key=lambda row: (row.updated_at, row.id))


def _today(s, user_id: int) -> date:
    return users.today_for(s.get(User, user_id))


def said(s, user_id: int, first: date, last: date, today: date | None = None) -> dict[str, dict[date, str]]:
    today, out = today or _today(s, user_id), {}
    fact = shape_store.MODELS[shapes.DAY]
    for row in in_turn(s.execute(select(fact.id, fact.on_date, fact.name, fact.word, fact.updated_at).where(
            fact.user_id == user_id, fact.deleted_at.is_(None), fact.on_date >= first))):
        day = metrics.on_or_before(row.on_date, today)
        if first <= day <= last:
            out.setdefault(row.name, {})[day] = row.word
    return out


@dataclass(frozen=True)
class Counted:
    """nothing: the days of nothing eaten. left: {day: why} of those in no average (day_rules.left_out)."""
    nothing: frozenset[date] = frozenset()
    left: Mapping[date, str] = field(default_factory=dict)
    # Whether a row is of the one thing these days are asked of, all of which goes with a day left out. None: they are asked of all that
    # is eaten, and only what grows with a day goes with it (fields.Field.grows).
    of: Callable[[Mapping], bool] | None = None

    def split(self, by_day: Mapping[date, object]) -> tuple[dict, dict]:
        """A figure by day, as the days that count, 0 where nothing was eaten, and those left out that have one."""
        every = dict(sorted({**dict.fromkeys(self.nothing, 0), **by_day}.items()))
        return ({day: value for day, value in every.items() if day not in self.left},
                {day: value for day, value in every.items() if day in self.left})

    def within(self, first: date | None, last: date) -> "Counted":
        """The same of the days from first to last, first None for all up to last."""
        def among(day: date) -> bool:
            return (first is None or day >= first) and day <= last
        return Counted(frozenset(filter(among, self.nothing)), {day: why for day, why in self.left.items() if among(day)})


def food(s, user_id: int, first: date, last: date, today: date | None = None) -> Counted:
    today, entry = today or _today(s, user_id), FoodLog
    start, end = first - timedelta(days=first.weekday()), last + timedelta(days=6 - last.weekday())
    dates = select(entry.date).where(entry.user_id == user_id, entry.deleted_at.is_(None), entry.date >= start).distinct()
    logged = {metrics.on_or_before(day, today) for day in s.scalars(dates if end >= today else dates.where(entry.date <= end))}
    told = said(s, user_id, start, min(end, today), today).get(FOOD, {})
    return Counted(frozenset(day for day in day_rules.food_days(logged, told, today) - logged if first <= day <= last),
                   {day: why for day, why in day_rules.left_out(logged, told, today).items() if first <= day <= last})


def growing(s, user_id: int, first: date, last: date, today: date | None = None) -> Counted:
    today = today or _today(s, user_id)
    return Counted(left=day_rules.left_out({today}, {}, today) if first <= today <= last else {})


def trained(s, user_id: int, first: date | None = None, last: date | None = None,
            today: date | None = None) -> dict[date, frozenset[str]]:
    today = today or _today(s, user_id)
    first, last = first or rules.EARLIEST, last or today
    found: dict[date, set[str]] = {day: set() for day, word in said(s, user_id, first, last, today).get(TRAINING, {}).items()
                                   if word == TRAINED}
    for kind, on in s.execute(union_all(*(select(literal(kind), model.date).where(
            model.user_id == user_id, model.deleted_at.is_(None), model.date >= first,
            *([model.date <= last] if last < today else [])) for kind, model in RECORDS.items()))):
        found.setdefault(metrics.on_or_before(on, today), set()).add(kind)
    return {day: frozenset(found[day]) for day in sorted(found)}


def is_workout(row) -> bool:
    fact = shape_store.MODELS[shapes.DAY]
    return isinstance(row, tuple(RECORDS.values())) or isinstance(row, fact) and (row.name, row.word) == (TRAINING, TRAINED)


def unsure(trained: Mapping[date, Collection[str]]) -> set[date]:
    return {day for day, kinds in trained.items() if not kinds}


def without(left: Mapping[date, str]) -> str:
    whole = sum(why != day_rules.NOT_OVER for why in left.values())
    parts = [f"{formatting.show(whole, 'count')} {'day' if whole == 1 else 'days'} that may not be whole"] if whole else []
    return " and ".join([*parts, *(["today, which is not over yet"] if len(left) > whole else [])])


def only(left: Mapping[date, str]) -> str:
    return "Only today has food so far" if [*left.values()] == [day_rules.NOT_OVER] else f"Food only on {without(left)}"
