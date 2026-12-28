"""The answers on weeks, climbs, labels and habits (contract figures-phase-2, 2h), over the sums of app/lifting.py: training a
week by effort x minutes, climbs by grade, climbs tried and never done, a thing by the words said of its entries, the first and
the last time, the days since each lift and muscle, and the weeks a thing was kept up.

Each is a reader as page_reads has them: reader(m, want) -> [Read]. want.by names the answer:

    load          workouts~load
    grade         climbs~grade
    never_done    climbs~never-done
    by_label      activity:run~gear, cardio~match, climbs~style; activity:run~gear:cardio-812, the words of that entry alone
    first_last    lift:bench-press~first-last, lift:bench-press~first-last:from-100kg
    since         workouts~days-since, muscles~days-since
    weeks_kept    activity:run~weeks-kept

named(s, user_id, text, today) -> [side]
    For a finder: "gear:blue shoes" as the side of the latest entry that has that word, gear:cardio-812. Nothing for a word
    nobody said.

The rows are read as columns, and only those of the thing and the period asked about: _sets, _cardio, _climbs and _workouts.
"Now" is the last day of the period, so one that ended is read as it stood then. What nobody said is counted beside each
figure that rests on it. A day nobody spoke for is one with no training logged and none said, or, for what is narrower than a
workout, one with training said and no details: it is named, and is never a day without. What stands first in an answer, and
what is its rest, is page_reads' rule: how many are not known stands first, and which days they are in the rest."""
from bisect import bisect_right
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from types import SimpleNamespace
from typing import NamedTuple

from sqlalchemy import select

from app import details, exercises, formatting, grades, lifting, metrics, pieces, rules, shapes
from app.fitness_store import ActivityCardio, ActivityClimb, ActivitySession, ActivitySet
from app.models import Exercise
from app.pieces import Read, Want
from app.services import areas, compare, days, lifts, page_reads, reads_around, trends

LOAD_LEAST = Fraction(15, 100)  # the least change of effort x minutes that matters, a part of the usual. Spotter's own
STRETCHES = 6                   # stretches of days or weeks named by their dates, the latest of them; the others are counted
ONE_OF = {"tries": "try", "matches": "match", "entries": "entry"}  # of the nouns here that do not only drop their s
NO_ENTRY = 0                    # the entry of a workout that was only said to be one
WEEK = timedelta(weeks=1)
_DAY = timedelta(days=1)


# ================================================================ the record, as columns

class _Set(NamedTuple):
    day: date
    entry: int
    exercise: str
    weight_kg: float | None
    reps: int | None
    time_s: int | None
    distance_m: float | None
    details: dict


class _Cardio(NamedTuple):
    day: date
    entry: int
    minutes: float
    km: float | None
    details: dict


class _Climb(NamedTuple):
    day: date
    entry: int
    scale: str
    grade: str
    attempts: int | None
    completed: bool
    details: dict


class _Workout(NamedTuple):
    day: date
    entry: int
    details: dict


def _held(m, model, columns: Iterable, first: date | None, last: date, *joined) -> Iterable[tuple]:
    """The live rows of one kind of entry from first to last, by day and then as they were logged: the effective day, the id,
    the columns. joined: (a table, on what, a condition) for each beside it."""
    until = areas.until(last, m.today)
    query = select(model.date, model.id, *columns)
    for table, on, only in joined:
        query = query.join(table, on)
        query = query if only is None else query.where(only)
    query = query.where(model.user_id == m.user.id, model.deleted_at.is_(None))
    query = query if first is None else query.where(model.date >= first)
    query = query if until is None else query.where(model.date <= until)
    for on, *rest in m.s.execute(query.order_by(model.date, model.id)):
        yield metrics.on_or_before(on, m.today), *rest


def _of(m, name: str) -> list[str] | None:
    """The exercises a thing is of: one lift, one activity or each of a kind of activity. None for a thing that is of all."""
    return sorted(compare.names(name.partition(":")[2])) if ":" in name else None


def _named_in(names: list[str] | None):
    return None if names is None else Exercise.name.in_(names)


def _sets(m, name: str, first: date | None, last: date) -> list[_Set]:
    x = ActivitySet
    rows = _held(m, ActivitySession, (x.id, Exercise.name, x.weight_kg, x.reps, x.time_s, x.distance_m, x.details), first, last,
                 (x, x.session_id == ActivitySession.id, None),
                 (Exercise, Exercise.id == x.exercise_id, _named_in(_of(m, name))))
    held = [_Set(day, entry, *row, details.load(said)) for day, entry, _, *row, said in sorted(rows, key=lambda row: row[:3])]
    return [_with_parts(*parts) for parts in lifting.whole(held, lambda x: (x.entry, x.exercise))]


def _with_parts(x: _Set, *then: _Set) -> _Set:
    """A set with the words said of its drops too: they are of one set."""
    labels = {row.name: list(dict.fromkeys(word for part in (x, *then) for word in part.details.get(row.name) or ()))
              for row in shapes.details_of("set") if row.kept == shapes.LABEL}
    return x._replace(details={**x.details, **{name: words for name, words in labels.items() if words}}) if then else x


def _cardio(m, name: str, first: date | None, last: date) -> list[_Cardio]:
    c = ActivityCardio
    rows = _held(m, c, (c.minutes, c.distance_km, c.details), first, last,
                 (Exercise, Exercise.id == c.exercise_id, _named_in(_of(m, name))))
    return [_Cardio(*row[:-1], details.load(row[-1])) for row in rows]


def _climbs(m, name: str, first: date | None, last: date) -> list[_Climb]:
    """Those of the scale the page is asked for, when it is. A scale's names are one scale, as grades reads them."""
    c = ActivityClimb
    rows = [_Climb(*row[:-1], details.load(row[-1])) for row in _held(
        m, c, (c.scale, c.grade, c.attempts, c.completed, c.details), first, last)]
    return rows if m.ask.scale is None else [x for x in rows if _scale(x.scale) == _scale(m.ask.scale)]


def _workouts(m, name: str, first: date | None, last: date) -> list[_Workout]:
    """Those logged, and one with no entry for each day said to be trained with nothing logged (days.unsure)."""
    said = [_Workout(day, NO_ENTRY, {}) for day in days.unsure(m.trained) if (first is None or day >= first) and day <= last]
    return sorted((*(_Workout(*row[:-1], details.load(row[-1])) for row in _held(
        m, ActivitySession, (ActivitySession.details,), first, last)), *said), key=lambda x: (x.day, x.entry))


ROWS: dict[str, Callable] = {"set": _sets, "lift_session": _workouts, "cardio_entry": _cardio, "climb": _climbs}


def _lifted(m, name: str | None = None) -> list[tuple[date, str]]:
    """Each day a lift was done up to now, once for each lift: of one, or of all."""
    until, x = areas.until(m.last, m.today), ActivitySession
    query = select(x.date, Exercise.name).distinct().join(ActivitySet, ActivitySet.session_id == x.id).join(
        Exercise, Exercise.id == ActivitySet.exercise_id).where(x.user_id == m.user.id, x.deleted_at.is_(None))
    query = query if name is None else query.where(_named_in(_of(m, name)))
    query = query if until is None else query.where(x.date <= until)
    return sorted((metrics.on_or_before(on, m.today), lift) for on, lift in m.s.execute(query))


# ================================================================ what every one of them says

def _thing(want: Want) -> str:
    return pieces.link_name(replace(want, by=None))


def _name(want: Want) -> str:
    return f"{_thing(want)}~{want.by}"


def _read(m, want: Want, title: str, says: Iterable[str], rest: Iterable[str] = (), *, groups=None, **more) -> list[Read]:
    """says: in the order they are needed (page_reads._told)."""
    return [page_reads._read(m, _name(want), says, said=title, groups=groups, rest=rest, **more)]


def _never(m, want: Want, title: str) -> list[Read]:
    return [page_reads._empty(m, _name(want), said=title)]


def _title(m, want: Want) -> str:
    return pieces.answer(want.name, want.by).words.format(m.said(_thing(want)))


def _n(value) -> str:
    """How many there are: a whole number, or with a half, as sets of one side can come to."""
    return formatting.show(float(value), "count_avg")


def _many(value, noun: str) -> str:
    text, last = _n(value), noun.split(" ")[-1]
    return f"{text} {formatting.counted(text, noun, {last: ONE_OF[last]})}" if last in ONE_OF else page_reads._noun(text, noun)


def _span(m, first: date, last: date) -> str:
    return m.on(first) if first == last else formatting.days(first, last, m.today)


def _named_stretches(m, stretches: list[tuple[date, date]], noun: str, size: int = 1) -> str:
    """Stretches of days by their dates, the latest of them, and how many days, or weeks of size days, the others are."""
    said, others = stretches[-STRETCHES:], stretches[:-STRETCHES]
    more = sum(((b - a).days + 1) // size for a, b in others)
    parts = [_span(m, a, b) for a, b in said] + ([f"{page_reads._count(more, noun)} before those"] if more else [])
    return page_reads._list(parts)


def _stretches(held: Iterable[date], size: int = 1) -> list[tuple[date, date]]:
    """Days, or the first days of stretches of size days, joined where one follows the other."""
    out: list[tuple[date, date]] = []
    for day in sorted(held):
        last = day + (size - 1) * _DAY
        if out and out[-1][1] == day - _DAY:
            out[-1] = (out[-1][0], last)
        else:
            out.append((day, last))
    return out


def _capped(rows: list[dict], noun: str) -> tuple[list[dict], str]:
    """The first of some rows, and a sentence that counts the others."""
    most = page_reads.GROUPS_MOST
    more = len(rows) - most
    return rows[:most], f"{page_reads._count(more, noun)} not listed." if more > 0 else ""


def _row(key: str, said: str, value, words: str, text: str) -> dict:
    """A bar of the picture. value: what it is as long as, None for none. days is None, since text says what it rests on."""
    return {"key": key, "said": said, "value": value, "words": words, "days": None, "share": None, "text": text}


def _silent(m, name: str, first: date, last: date, own: Iterable[date] = ()) -> list[date]:
    """The days from first to last on which nobody can say whether a thing was done: none of it, no other training logged with
    its kind, and nothing said that there was none (services/days). Today is none of them: it is not over."""
    told, trained, held = reads_around._all_told(m), m.trained, set(own)
    unsure = compare.unsure(name, trained, m.s, m.user, today=m.today)
    return [day for day in (first + n * _DAY for n in range((last - first).days + 1)) if day != m.today and day not in held and (
        day in unsure or day not in trained and told.get(day) not in (days.REST, days.MISSED))]


# ================================================================ training a week, all kinds

def _is_open(m, monday: date) -> bool:
    """Whether a week can still get more, or was cut by the last day asked for."""
    sunday = monday + 6 * _DAY
    return sunday > m.last or sunday == m.today


def load(m, want: Want) -> list[Read]:
    """Effort x minutes of every workout and cardio entry, added up by the week, Monday to Sunday. It is set beside nothing: not
    against an injury, and no week is divided by the ones before it."""
    title = "Training a week, effort x minutes"
    first = m.first and metrics.week_start(m.first)
    lifted, ran = _workouts(m, "workouts", first, m.last), _cardio(m, "cardio", first, m.last)
    said = [(x.day, x.details.get("effort"), minutes) for x, minutes in (
        *((x, x.details.get("minutes")) for x in lifted), *((x, x.minutes) for x in ran))]
    if not said:
        if not any(kinds != {"climb"} for kinds in m.trained.values()):
            return _never(m, want, title)
        return _read(m, want, title, (f"{title}: no workout and no cardio {m.within}.",))
    start = first or metrics.week_start(min(day for day, _, _ in said))
    whole, enough = lifting.training_weeks(e for e in said if not _is_open(m, metrics.week_start(e[0])))
    now, _ = lifting.training_weeks(e for e in said if _is_open(m, metrics.week_start(e[0])))
    known = {week.monday: week.load for week in whole if week.load is not None}
    held, mondays = {week.monday for week in whole}, []
    for n in range((metrics.week_start(m.last) - start).days // 7 + 1):
        monday = start + n * WEEK
        if _is_open(m, monday):
            continue
        mondays.append(monday)
        if monday not in held and not _silent(m, "cardio", monday, monday + 6 * _DAY) and not any(
                monday <= day < monday + WEEK for day in m.trained):
            known[monday] = Fraction(0)  # rest was said of each of its days
    both, of = (sum(week.said[n] for week in (*whole, *now)) for n in (0, 1))
    counts = [f"Both were said for {_n(both)} of {_n(of)}, counting workouts and cardio entries."]
    if vague := sum(x.entry == NO_ENTRY for x in lifted):
        counts.append(f"{_n(vague)} of the workouts {'was' if vague == 1 else 'were'} said with no details.")
    lack = [monday for monday in mondays if monday not in known]
    lacks = f"Not known: {_named_stretches(m, _stretches(lack, 7), 'weeks', 7)}." if lack else ""
    climbed = sum("climb" in kinds and start <= day <= m.last for day, kinds in m.trained.items())
    climbs = f"Climbs on {page_reads._count(climbed, 'days')} are not in it, since they have no effort." if climbed else ""
    if not enough:
        have = sum(week.load is not None for week in whole)
        return _read(m, want, title, (
            f"{title}: no figure yet. It takes {lifting.WEEKS_SAID} whole weeks with an effort and a length for 3 of 4 workouts "
            f"and cardio entries, and there {'is' if have == 1 else 'are'} {_n(have)}.", *counts), (lacks, climbs))
    average = sum(known.values()) / len(known)
    show = lambda value: formatting.show(float(value), "count")  # noqa: E731
    answer = [f"{title}: {show(average)} on average over {page_reads._count(len(known), 'weeks')}, from "
              f"{show(min(known.values()))} to {show(max(known.values()))}, {_span(m, mondays[0], mondays[-1] + 6 * _DAY)}.", *counts]
    latest = max(known)
    rest = [f"The latest whole week it is known for, {_span(m, latest, latest + 6 * _DAY)}, had {show(known[latest])}."]
    rest += [f"{_span(m, week.monday, min(week.monday + 6 * _DAY, m.last))} is not a whole week yet: {show(week.load)} so far."
             for week in now if week.load is not None]
    rest += ["An effort of 7 for 60 min is 420.", lacks, climbs]
    return _read(m, want, title, answer, rest, series=(("", _load_marks(mondays, known, show)),), small=float(LOAD_LEAST * average))


def load_by_day(s, user, first: date | None, last: date, today: date) -> dict[date, Decimal]:
    """Effort x minutes of each day of which both were said for every workout and cardio entry, for whatever goes by a figure
    a day (compare.daily). Any other day has none, and is never 0."""
    m = SimpleNamespace(s=s, user=user, today=today, trained=days.trained(s, user.id, first, last, today))
    by_day: dict[date, list] = {}
    for x, minutes in (*((x, x.details.get("minutes")) for x in _workouts(m, "workouts", first, last)),
                       *((x, x.minutes) for x in _cardio(m, "cardio", first, last))):
        by_day.setdefault(x.day, []).append((x.details.get("effort"), minutes))
    return {day: sum(Decimal(str(effort)) * Decimal(str(minutes)) for effort, minutes in held) for day, held in by_day.items()
            if all(None not in one for one in held)}


def _load_marks(mondays: list[date], known: Mapping[date, Fraction], show: Callable) -> tuple:
    """A mark a week, or one for as many weeks as keep a line within its marks: the average of those that are known."""
    size = -(-len(mondays) // pieces.MARKS)
    out = []
    for at in range(0, len(mondays), size):
        some = [known[monday] for monday in mondays[at:at + size] if monday in known]
        value = sum(some) / len(some) if some else None
        out.append((mondays[at], None, pieces.NOT_KNOWN) if value is None else (
            mondays[at], int(formatting.rounded(float(value), "count")), show(value) + (" a week" if size > 1 else "")))
    return page_reads._trimmed(out)


# ================================================================ climbs

def _scale(text: str) -> str:
    """One name for the names of one scale: Spotter's own, or the person's where it is none that Spotter reads."""
    return grades.place(text, "").scale or text


def _place(scale: str, grade: str):
    """Where a grade stands in its scale, None for one that can not be read (lifting.by_grade)."""
    found = grades.place(scale, grade)
    return None if found.step is None else found


def _percent(part: Fraction) -> str:
    return formatting.show(float(part * 100), "percent")


def _tries(m, row: lifting.Grade) -> list[str]:
    """What is said of the tries at a grade: nothing where none were given, and for how many climbs when not for all."""
    if row.tries is None:
        return []
    first = f"{_n(row.first_try)} at the first try" + (
        f", {_percent(row.first_share)}" if row.first_share is not None else "")
    added = _many(row.tries, "tries") if row.tries_each is None else (
        f"{_many(row.tries_each, 'tries')} for each done" + ("" if m.page else f", {_n(row.tries)} in all"))
    return [*([first] if row.done else []), added,
            *([f"tries given for {_n(row.given)} of {_n(row.climbed)}"] if row.given < row.climbed else [])]


def grade(m, want: Want) -> list[Read]:
    title = _title(m, want)
    held = _climbs(m, "climbs", m.first, m.last)
    if not held:
        return _never(m, want, title) if not m.every("climbs") else _read(m, want, title, (f"{title}: none {m.within}.",))
    found = lifting.by_grade([x._replace(scale=_scale(x.scale)) for x in held], _place)
    several = len({row.scale for row in found}) > 1
    rows = []
    for row in found:
        name = f"{row.grade} ({row.scale})" if several else row.grade
        done = f"{_n(row.done)} of {_n(row.climbed)} done"
        if row.done_share is not None:
            done += f", {_percent(row.done_share)}"
        words = ", ".join([done, *_tries(m, row)])
        rows.append(_row(f"{row.scale} {row.grade}", name, row.done, words, f"{name}: {words}"))
    rows, more = _capped(rows, "more grades")
    unread = [row.grade for row in found if _place(row.scale, row.grade) is None]
    given = sum(row.given for row in found)
    first = [f"{_n(sum(row.first_try for row in found))} at the first try" + (
        f" of the {_n(given)} with their tries given" if given < len(held) else "")] if given else []
    says = [", ".join([f"{title}: {_n(sum(row.done for row in found))} done of {_n(len(held))} climbed", *first, m.dates]) + "."]
    rest = ["The hardest grade is first in each scale." if several else "The hardest grade is first."]
    if any(row.climbed < lifting.GRADE for row in found):
        rest.append(f"A grade gets a share from {lifting.GRADE} climbs.")
    if unread:
        others = [f"{_n(len(unread) - STRETCHES)} more"] if len(unread) > STRETCHES else []
        rest.append(f"In no order Spotter knows, so last: {page_reads._list([*unread[:STRETCHES], *others])}.")
    return _read(m, want, title, says, (*rest, more), groups=rows)


def never_done(m, want: Want) -> list[Read]:
    """Those tried in the period. Whether one was ever done goes by all there is up to its last day."""
    title = _title(m, want)
    held = _climbs(m, "climbs", None, m.last)
    if not held:
        return _never(m, want, title)
    found, said = lifting.never_done((x.day, x) for x in held)
    counts = f"A name was said for {_n(said.given)} of {_many(said.of, 'climbs')}."
    if not said.given:
        return _read(m, want, title, (f"{title}: none with a name.", counts))
    found = [row for row in found if row.last >= m.start]
    if not found:
        return _read(m, want, title, (f"{title}: none {m.within}.", counts))
    rows = []
    for row in found:
        within = _many(row.entries, "entries") if row.given in (0, row.entries) else f"{_n(row.given)} of {_many(row.entries, 'entries')}"
        words = ("" if row.tries is None else f"{_many(row.tries, 'tries')} in ") + f"{within}, {_span(m, row.first, row.last)}"
        rows.append(_row(row.name, row.name, row.tries, words, f"{row.name}: {words}"))
    rows, more = _capped(rows, "more climbs")
    says = f"{title}: {_many(len(found), 'climbs')} with a name, the latest first."
    return _read(m, want, title, (says, counts), (more,), groups=rows)


# ================================================================ by the words said of an entry

class _Sum(NamedTuple):
    """One thing that is added up of the entries with a word. of: an entry's part, None for one that has none. say: the sum in
    words."""
    of: Callable
    say: Callable


def _result(word: str) -> Callable:
    return lambda x: int(word in (x.details.get("result") or ()))


def _sums(m, level: str, label: str, rows: list) -> list[_Sum]:
    """What is added up for each word. A set counts by its share. Kilometres come first where any entry has some."""
    if level == "set":
        return [_Sum(lifting.share, lambda n: _many(n, "sets"))]
    if level == "lift_session":
        return [_Sum(lambda x: 1, lambda n: _many(n, "workouts"))]
    if level == "climb":
        return [_Sum(lambda x: 1, lambda n: _many(n, "climbs")), _Sum(lambda x: int(x.completed), lambda n: f"{_n(n)} done")]
    if _is_match(label):
        ends = [one.word for one in _detail("result").states] if label != "result" else []
        return [_Sum(lambda x: 1, lambda n: _many(n, "matches")), *(
            _Sum(_result(word), lambda n, word=word: f"{_n(n)} {word}" if n else "") for word in ends)]
    far = [_Sum(lambda x: x.km, lambda n: m.number(n, "km"))] if any(x.km for x in rows) else []
    return [*far, _Sum(lambda x: x.minutes, lambda n: m.number(n, "week_minutes"))]


def _detail(name: str) -> shapes.Detail:
    return next(row for row in shapes.DETAILS if row.name == name)


def _is_match(label: str) -> bool:
    """A match is a cardio entry with a match or a result said, and no other entry is one."""
    return label in ("match", "result")


NOUNS = {"set": "sets", "lift_session": "workouts", "cardio_entry": "entries", "climb": "climbs"}


def by_label(m, want: Want) -> list[Read]:
    """What the entries with each word come to, with the first and the last day of it, and those with none in a row of their
    own. Asked by one entry's words, those rows alone."""
    level, (label, _, ref) = pieces.entry_of(want.name), want.by.partition(":")
    detail, title, thing = _detail(label), _title(m, replace(want, by=label)), _thing(want)
    every = ROWS[level](m, thing, m.first, m.last)
    match, noun = level == "cardio_entry" and _is_match(label), NOUNS[level]
    rows = [x for x in every if any(x.details.get(name) for name in ("match", "result"))] if match else every
    left = 0
    if level == "set":
        rows, left = [x for x in rows if lifting.share(x)], lifting.warm_ups(rows)
    if match:
        noun = "matches"
    if not rows:
        if not every and not (m.first and ROWS[level](m, thing, None, m.last)):
            return _never(m, want, title)
        return _read(m, want, title, (f"{title}: none said {m.within}." if match else f"{title}: none {m.within}.",))
    wanted = None
    if ref:
        entry = int(ref.rpartition("-")[2])
        wanted = next(({details.label_key(word) for word in x.details.get(label) or ()} for x in ROWS[level](
            m, thing, None, m.today) if x.entry == entry), set())  # its word is the same whatever days are asked about
        if not wanted:
            return _read(m, want, title, (reads_around.GONE,), state="empty")

    def words(x) -> list[str]:
        return x.details.get(label) or []
    given = [x for x in rows if words(x)]
    many = (lambda some: sum(map(lifting.share, some), Fraction(0))) if level == "set" else len
    counts, warm = f"said for {_n(many(given))} of {_many(many(rows), noun)}", (
        f"{page_reads._count(left, 'warm-ups')} left out." if left else "")
    if not given:
        return _read(m, want, title, (f"{title}: none said yet, for {_many(many(rows), noun)}, {m.dates}.",), (warm,))
    sums = _sums(m, level, label, rows)
    ranked, *others = [lifting.by_label((x.day, _number(one.of(x)), words(x)) for x in rows) for one in sums]
    beside = [{row.word: row for row in some} for some in others]
    out = []
    for row in ranked:
        if wanted is not None and (row.word is None or details.label_key(row.word) not in wanted):
            continue
        name = page_reads._upper(detail.missing) if row.word is None else row.word
        totals = [row.total, *(some[row.word].total for some in beside)]
        text = [*filter(None, (one.say(total) for one, total in zip(sums, totals) if total is not None))]
        if level == "cardio_entry" and not match:
            text.append(_many(row.entries, noun))
            text += [f"{_n(row.entries - row.measured)} of them with no distance"] if row.measured < row.entries else []
        if match and label != "result" and (silent := row.entries - sum(int(total or 0) for total in totals[1:])):
            text.append(f"{_n(silent)} with no result said")
        line = f"{', '.join(text)}, {_span(m, row.first, row.last)}"
        length = totals[0]
        shown = None if length is None else m.plotted(length, "km") if (
            level == "cardio_entry" and not match and len(sums) > 1) else float(length)
        out.append(_row(name, name, shown, line, f"{name}: {line}"))
    none = out[-1:] if out and ranked[-1].word is None and wanted is None else []  # the row of none is never one left out
    out, more = _capped(out[:len(out) - len(none)], "more words")
    says = f"{title}, {counts}, {m.dates}."
    return _read(m, want, title, (says, "" if out else f"None of them has that {pieces.label_word(detail)}."), (warm, more),
                 groups=[*out, *none])


def _number(value) -> float | None:
    return None if value is None else float(value)


def named(s, user_id: int, text: str, today: date) -> list[str]:
    """For page_reads.finder: "gear:blue shoes" as [gear:cardio-812], the latest cardio entry of the person's own that has the
    word, and the latest of each other kind that can. "gear": of those that have any word of it."""
    label, colon, word = text.partition(":")
    detail = next((row for row in shapes.DETAILS if row.name == label and row.kept == shapes.LABEL), None)
    key = details.label_key(word)
    if detail is None or colon and not key:
        return []
    out = []
    for level, model in (("cardio_entry", ActivityCardio), ("climb", ActivityClimb), ("lift_session", ActivitySession)):
        if level in detail.of and (found := max((
                (metrics.on_or_before(on, today), entry) for on, entry, kept in s.execute(
                    select(model.date, model.id, model.details).where(
                        model.user_id == user_id, model.deleted_at.is_(None), model.details.is_not(None)))
                if (words := {details.label_key(one) for one in details.load(kept).get(label) or ()}) and (
                    not key or key in words)), default=None)):
            out.append(f"{label}:{pieces.label_ref(level)}-{found[1]}")
    return out


# ================================================================ the first and the last time

class _Figure(NamedTuple):
    """A figure a thing is asked by. of: an entry's, in the unit it is kept in. times: how many of that one of the unit asked
    in is."""
    of: Callable
    quantity: str
    times: float = 1


FIGURES: dict[str, dict[str, _Figure]] = {
    "set": {"kg": _Figure(lambda x: x.weight_kg, "weight_kg"), "reps": _Figure(lambda x: x.reps, "reps")},
    "cardio_entry": {"km": _Figure(lambda x: x.km, "km"), "min": _Figure(lambda x: x.minutes, "week_minutes"),
                     "h": _Figure(lambda x: x.minutes, "week_minutes", 60)}}


def _entry_words(m, level: str, x, thing: str) -> str:
    if level == "set":  # with its lift where the thing is the sets of any
        text = lifts.sets_text([(x.exercise, x.weight_kg, x.reps, x.time_s, x.distance_m)], m.units).removeprefix(
            f"{x.exercise} ")
        return text if ":" in thing else f"{m.called(x.exercise)} {text}"
    if level == "cardio_entry":
        return " in ".join(filter(None, (m.number(x.km, "km") if x.km else None, m.number(x.minutes, "week_minutes"))))
    if level == "climb":
        return f"{x.grade} ({x.scale})"
    return ""


class _Day(NamedTuple):
    """A thing's own figure of a day, for one that is asked about by the day. whole: whether it can be no more than that: a day
    of food that may not be whole can be shown to be over a limit, and never to be under one."""
    day: date
    value: Fraction
    whole: bool


def first_last(m, want: Want) -> list[Read]:
    """The first entry and the last with a number, or of all there are. A number is met by an entry that says the same in the
    person's unit."""
    thing, level, cut = _thing(want), pieces.entry_of(want.name), pieces.first_limit(want.by)
    title = f"{m.said(thing)}, first and last time"

    def rows(first: date | None) -> list:
        if level:
            return ROWS[level](m, thing, first, m.last)
        both = m._amount(thing, first or rules.EARLIEST, m.last)
        return sorted(_Day(day, Fraction(value), whole) for some, whole in zip(both, (True, False))
                      for day, value in some.items())
    held, at = rows(m.first), ""
    if not held:
        if not (m.first and rows(None)):
            return _never(m, want, title)
        return _read(m, want, title, (f"{title}: none {m.within}.",))
    kind = FIGURES[level][cut[2]] if cut and level in FIGURES else _Figure(
        lambda x: x.value, compare.quantity(thing)) if not level else None

    def seen(value):
        return compare.hours(value) if kind.quantity == "hours" else formatting.shown_number(
            float(value), kind.quantity, units=m.units)

    def words(x) -> str:
        return _entry_words(m, level, x, thing) if level else m.shown(thing, x.value) + m.so_far(thing, x.day)
    holds: Callable = lambda x: True  # noqa: E731
    if cut:
        way, number, _ = cut
        line = float(number) * kind.times
        at = f" {page_reads._sides(way, m.number(line, kind.quantity), 'at')[0]}"
        title = f"{m.said(thing)}{at}, first and last time"
        keeps, limit, more = compare.WITHIN[way], seen(line), way in ("over", "from")
        holds = lambda x: kind.of(x) is not None and keeps(seen(kind.of(x)), limit) and (  # noqa: E731
            level is not None or more or x.whole)
    found = lifting.first_last(held, holds)
    if found is None:
        have = [x for x in held if kind.of(x) is not None]
        most, end = (max, "most") if cut[0] in ("over", "from") else (min, "least")
        near = most(have, key=kind.of, default=None)
        return _read(m, want, title, (f"{m.said(thing)}{at}: none {m.within}.", near and (
            f"The {end} is {words(near)} on {m.on(near.day)}.")))
    first, last, _ = found
    ago = (m.last - last.day).days
    on = len({x.day for x in held if holds(x)})

    def when(x) -> str:
        said = words(x) if cut or level == "cardio_entry" or level is None else ""
        return f"{m.on(x.day)}{f', {said}' if said else ''}"
    now = "today" if m.last == m.today else m.on(m.last)
    since = f"on {now}" if m.past and not ago else now if not ago else (
        f"{page_reads._count(ago, 'days')} {'before ' + now if m.past else 'ago'}")
    says = [f"{m.said(thing)}{at}: the first time on {when(first)}, the last on {when(last)}, {since}. It was on "
            f"{page_reads._count(on, 'days')} in all." if on > 1 else f"{m.said(thing)}{at}: on one day, {when(last)}, {since}."]
    rest = []
    if pieces.done_on_a_day(thing) or level == "set":
        silent = _silent(m, thing, last.day + _DAY, m.last)
        if silent:
            says.append(f"Nobody said what was done on {page_reads._count(len(silent), 'days')} of the {_n(ago)} since.")
            rest.append(f"Nobody spoke for {_named_stretches(m, _stretches(silent), 'days')}.")
    return _read(m, want, title, says, rest)


# ================================================================ the days since each

def _since(m, want: Want, done: list[tuple[date, str]], noun: str) -> list[Read]:
    title = f"Days since each {noun}"
    if not done:
        return _never(m, want, title)
    found = lifting.days_since(done, m.last)
    few = len({name for _, name in done}) - len(found)
    listed = (f"{_many(few, noun + 's')} done on fewer than {lifting.TIMES} days {'is' if few == 1 else 'are'} not listed."
              if few else "")
    if not found:
        return _read(m, want, title, (f"{title}: none was done on {lifting.TIMES} days yet.",), (listed,))
    silent = _silent(m, "lift", min(row.last for row in found) + _DAY, m.last)
    rows = []
    for row in found:
        quiet = len(silent) - bisect_right(silent, row.last)
        name = m.called(row.name) if noun == "lift" else page_reads._upper(row.name)
        words = f"{page_reads._count(row.days, 'days')}, last on {m.on(row.last)}" + (
            f", {_n(quiet)} of them not known" if quiet else "")
        rows.append(_row(row.name, name, row.days, words, f"{name}: {words}"))
    rows, more = _capped(rows, f"more {noun}s")
    says = [f"{title}{f', as of {m.on(m.last)}' if m.past else ''}, the longest ago first, of those done on {lifting.TIMES} days "
            "or more."]
    rest = [listed, more]
    if silent:
        rest.append(f"Not known is a day nobody spoke for, on which it may have been done: "
                    f"{_named_stretches(m, _stretches(silent), 'days')}.")
    return _read(m, want, title, says, rest, groups=rows)


def worked(lifted: Iterable[tuple[date, str]]) -> list[tuple[date, str]]:
    """Each day a muscle was worked, once for each lift that works it. lifted: _lifted's."""
    return [(day, muscle) for day, lift in lifted for muscle in exercises.MUSCLES.get(rules.linked_lift(lift), ())]


def since(m, want: Want) -> list[Read]:
    """Each lift, and with it each muscle, the longest ago first. A muscle is worked by a lift as the sets by muscle have it."""
    lifted = _lifted(m)
    of_muscles = worked(lifted)
    muscles = _since(m, Want("muscles", None, want.by, None, False), of_muscles, "muscle")
    return muscles if want.name == "muscles" else [*_since(m, want, lifted, "lift"), *(muscles if of_muscles else ())]


# ================================================================ the weeks a thing was kept up

def weeks_kept(m, want: Want) -> list[Read]:
    """Of the last 12 weeks and of the first 12, those with it, Monday to Sunday. A week without is one of which every day is
    known, by the one rule of a figure a week (trends.known): one with other training in it, or with something said of each
    day. The days nobody spoke for are named beside both."""
    thing, title = _thing(want), _title(m, want)
    lift = m.exercise(thing) if want.name == "lift" else None
    done = {day for day, _ in _lifted(m, thing)} if lift else compare.days_of(m.s, m.user, thing, None, m.last, today=m.today)
    if not done:
        return _never(m, want, title)
    start, now = metrics.week_start(min(done)), m.last + _DAY if m.past else m.today
    held = {metrics.week_start(day) for day in done}
    silent = [day for day in _silent(m, thing, start, m.last) if metrics.week_start(day) not in held]
    known = {a for a, _ in trends.known(m.trained, reads_around._all_told(m), start, m.last, own=done,
                                        unsure=compare.unsure(thing, m.trained, m.s, m.user, today=m.today))}
    first, last = lifting.weeks_kept(done, known, now)
    enough, says, rest, rows = first is not None, [], [], []

    def of(some, which: str) -> str:
        span = _span(m, some.monday, some.monday + some.of * WEEK - _DAY)
        weeks_ = "the one week there is" if some.of == 1 else f"the {which} {page_reads._count(some.of, 'weeks')}"
        rows.append(_row(which, page_reads._upper(weeks_), some.held, f"{_n(some.held)} of {_n(some.of)}",
                         f"{_n(some.held) if some.held else 'none'} of {weeks_}, {span}"))
        inside = [day for day in silent if some.monday <= day < some.monday + some.of * WEEK]
        without = some.of - some.held - some.unknown
        if some.unknown:
            says.append(f"Of the {which} {_n(some.of)}, {_n(without) if without else 'none'} without it and {_n(some.unknown)} not "
                        "known.")
        for days, weeks, what in (([day for day in inside if metrics.week_start(day) in known], without, "without it"), (
                [day for day in inside if metrics.week_start(day) not in known], some.unknown, "not known")):
            if days:
                rest.append(f"Of the {which} {_n(some.of)}, nobody spoke for {page_reads._count(len(days), 'days')} of the "
                            f"{'week' if weeks == 1 else 'weeks'} {what}: {_named_stretches(m, _stretches(days), 'days')}.")
        return rows[-1]["text"]
    texts = [of(last, "last")] + ([of(first, "first")] if enough and first.monday != last.monday else [])
    if not enough:
        says.append(f"That is all there is: the first {lifting.KEPT} weeks are set beside the last from {lifting.KEPT} weeks on.")
    in_a_row = (m.inside(thing), "the first") if thing != "workouts" else ()  # and of workouts as a review says it
    says.append(trends._weeks_text(metrics.workout_weeks(sorted(done), m.last), m.last, *in_a_row))
    return _read(m, want, title, (f"{title}: {', and '.join(texts)}.", *says), rest, groups=rows)


# By the names of pieces.ANSWERS.
READERS = {"load": load, "grade": grade, "never-done": never_done, "by-label": by_label, "first-last": first_last,
           "days-since": since, "weeks-kept": weeks_kept}
