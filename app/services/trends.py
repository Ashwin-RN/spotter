"""Trends: "how am I doing?" in numbers worked out from the person's own logs.

get_trends(user_id)
    A read. Five parts, each from app.metrics:
      bodyweight   now (the 7-day average, else the latest weigh-in; the latest weigh-in, once weight has
                   switched: now_is_latest), the smoothed weight at the latest
                   weigh-in (metrics.ewma, alpha 0.1, over every weigh-in in the one order), its rate a
                   week (metrics.trend_rate: the latest weigh-in in the last 7 days against the last one
                   14 to 42 days ago), and the last 28 days' weigh-ins with their smoothed values.
                   Null with no weigh-in at all. Without the rate's two ends the rate is null and the
                   note says which end is missing.
      calories     the average a logged day over the last 7 and the last 28 days, whole kcal; a logged
                   day is a day with at least one live food entry. The share of the 28 days' kcal that
                   is Claude's estimates. Null when no food is logged in the last 28 days. With everything
                   switched, the days are those days.food counts, as maintenance's are: a day of nothing eaten is
                   one of 0, and null is no day that counts. The summary says what is left out.
      sessions     live lift sessions in the 7 days ending today, the weekly target, and the last 28
                   days / 4, 1 dp: a rolling week, as cardio's (decision 16). With everything switched, both are
                   over those of the 4 weeks they are known for (_weeks), 0.0 with none, and a day said to be trained
                   with nothing logged is a workout in them. How many are such days is said beside each count, over its
                   own days: no_details of the 7, no_details_4w of the 28, each absent with none.
      cardio       minutes in the 7 days ending today (cardio.week_minutes's rule), the target, and the
                   last 28 days / 4, 1 dp.
      not_known    the names of the numbers above that nobody can speak for, "sessions.per_week_4w": each is 0 since a
                   number has to be there, and is no figure. Absent with none.
      maintenance  metrics.maintenance over the 21 days ending today, or null with maintenance_note
                   saying what it still needs. It never sets the calorie target.
    The summary also says the Monday-to-Sunday weeks with a workout (contract workout-streak.md): the run
    and the share of metrics.workout_weeks over every day of training, of any age (workout_dates). No result field
    carries them (decision 10). Nothing is said with no workout at all.
    An entry dated after today counts as today's (metrics.on_or_before). When there is no weekly rate,
    the note says why.
    bodyweight.now, smoothed and each series point's smoothed come back at 1 dp (formatting.rounded),
    after the rate is worked out from the unrounded line. A weigh-in's own kg stays as entered.
    The summary is in the person's units (contract units.md), from the unrounded figures; the numbers stay kg.

get_days(user_id)
    A read, for the web only: the 28 days ending today, from the same rows get_trends reads. Per day:
    lift sessions, cardio entries and minutes, food entries and kcal (null with no food, 0 on a day of nothing
    eaten), whether a weigh-in was logged, and whether it was trained with no details. Then four weeks, each the 7
    days ending on its `to`, the last ending today; the latest, highest and lowest weigh-in of the 28
    days (a tie for high or low goes to the latest in the one order); and the 28 days' counts. Live rows
    only. An entry dated after today counts as today's. cardio_minutes come back at 1 dp, as get_trends
    rounds its own.

workout_dates(s, user_id, today=None), week_had_workout(s, user_id, today), first_workout_line(s, user_id, on, today)
    The one home of the streak's reads (contract workout-streak.md), for get_trends and for the lift and cardio
    logs. A workout is what days.trained gives a day for: food, weigh-ins and measurements never count.
    A log whose row is dated in the current week checks week_had_workout before it writes, and only when the week
    held none does first_workout_line read every date for the run. A log dated in an earlier week reads neither.

spoken_for(trained, told, first, last), week_blocks(trained, told, first, last), known(trained, told, first, last)
    Whether what was trained on some days is known, and the weeks of a period by it. The one count of weeks for every
    figure a week: get_trends', so the pages', and page_reads' (get_figures and /view). unknown_weeks: why the others are
    not.
"""

from collections import Counter
from collections.abc import Collection, Mapping
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import exists, or_, select

from app import fitness_store
from app import weight_store as store
from app import day_rules, db, formatting, import_store, links, metrics, users
from app.models import CardioEntry, FoodEntry, LiftSession, User
from app.services import body, days, targets
from app.services.common import no_account

WINDOW_DAYS = 28
WEEK_DAYS = 7
WEEKS = WINDOW_DAYS // WEEK_DAYS
CARDIO_WEEK = "cardio.minutes_this_week"  # a name of not_known, as the two of the 4 weeks are
SESSIONS_4W, CARDIO_4W = "sessions.per_week_4w", "cardio.minutes_per_week_4w"



def _how(now: str = "the latest weigh-in", over: str = "each daily mean", a_week: str = "the last 28 days divided by 4",
         workout: str = "a lift session or a cardio entry", rate: str = "") -> str:
    """get_trends' how, with what differs by the stores that have switched. now: what bodyweight.now is. over: what the
    smoothed line runs over. a_week: what the per-week figures are. workout: what one is. rate: one more sentence on the
    weight's rate."""
    return (
        f"bodyweight.now is {now}. smoothed is an exponentially weighted moving "
        f"average over {over} in date order (alpha {metrics.EWMA_ALPHA}: each step moves a tenth of the way "
        f"to the new weigh-in), at the latest one. rate_per_week is the smoothed weight's change between the latest "
        f"weigh-in, which must be in the last {metrics.RATE_LATEST_DAYS} days, and the last weigh-in "
        f"{metrics.RATE_REFERENCE_DAYS[0]} to {metrics.RATE_REFERENCE_DAYS[1]} days ago, scaled to 7 days; "
        f"rate_window names them. {rate}Calories are averages over logged days (a day with at least one food entry) in the "
        "last 7 and 28 days, whole kcal. Sessions and cardio count the 7 days ending today; the per-week figures are "
        f"{a_week}. maintenance is the average intake over the logged days of the last "
        f"{metrics.MAINTENANCE_DAYS} (at least {metrics.MAINTENANCE_MIN_LOGGED} needed), less the change in the 7-day "
        f"average weight over those {metrics.MAINTENANCE_DAYS} days x {formatting.show(metrics.KCAL_PER_KG, 'kcal')} per "
        "kg / "
        f"{metrics.MAINTENANCE_DAYS}; it is an estimate for the person to weigh up and never changes their calorie "
        f"target. A workout is {workout}, never food, a weigh-in or a measurement, and weeks "
        "run Monday to Sunday: the run counts the weeks in a row with a workout, where a single empty week neither counts nor "
        f"ends it, {metrics.STREAK_GRACE_WEEKS + 1} empty weeks in a row end it, and the current week is left out while it has "
        "none. Beside it, the "
        f"weeks with a workout of the last {metrics.STREAK_SHARE_WEEKS}. Quote these numbers; do not work out your own.")


TRENDS_HOW = _how("the 7-day average, else the latest weigh-in", "every weigh-in")
SWITCHED_HOW = _how()  # with weight switched: now is the latest weigh-in as it was logged, and the line is over daily means
# And with everything switched, where a week that nobody spoke for is in no average, and every day of training counts.
SPOKEN_HOW = _how(
    a_week="averages over the last 4 stretches of 7 days, without a stretch that has no training logged and a day the person "
           "said nothing of. A day said to be trained with nothing logged is a workout in sessions, and cardio is not known for "
           "a stretch that holds one and no cardio",
    workout="a lift session, a cardio entry, a climb or a day said to be trained",
    rate="The rate gives no day ahead: when a weight may be reached comes from get_figures, with show weight to 78 kg, or from "
         "get_goals when it is a goal. ")


def spoken_for(trained: Collection[date], told: Collection[date], first: date, last: date, own: Collection[date] = (),
               unsure: Collection[date] = ()) -> bool:
    """Whether what was trained from first to last is known: some training is logged in it, or the person said of each day
    what it was. trained: the days with any training, a day said to be trained too. told: the days said to be anything.
    For what is narrower than a workout, own: the days it was done; unsure: those of training of no known kind (days.unsure),
    on which it may have been. With none of it logged, a stretch that holds one of these is not known."""
    span = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    return any(day in own for day in span) or not any(day in unsure for day in span) and (
        any(day in trained for day in span) or all(day in told for day in span))


def cardio_unsaid(sessions: Mapping) -> str:
    """Why the cardio of the last 7 days is not known (spoken_for), from the result's own sessions: get_trends' summary and
    the pages say the same."""
    return ("as a workout has no details" if sessions.get("no_details") else
            "as no training is logged, or said for all 7 days")


def _cut(first: date, last: date, size: int = WEEK_DAYS) -> list[tuple[date, date]]:
    """The first and last day of each stretch of size days from first to last. The last can be shorter."""
    return [(at, min(at + timedelta(days=size - 1), last))
            for at in (first + timedelta(days=n) for n in range(0, (last - first).days + 1, size))]


def known(trained: Collection[date], told: Collection[date], first: date, last: date, size: int = WEEK_DAYS,
          own: Collection[date] = (), unsure: Collection[date] = ()) -> list[tuple[date, date]]:
    """The first and last day of each week from first to last that somebody spoke for (spoken_for). A week is 7 days from
    first; the last can be shorter. size: another number of days to cut them in."""
    return [(a, b) for a, b in _cut(first, last, size) if spoken_for(trained, told, a, b, own, unsure)]


def week_blocks(trained: Collection[date], told: Collection[date], first: date, last: date, own: Collection[date] = (),
                unsure: Collection[date] = ()) -> tuple[int, int, int]:
    """(weeks from first to last, those spoken for, the days in these), of known. A figure a week is its total by the days
    spoken for: a week nobody spoke for is not a week of nothing."""
    held = known(trained, told, first, last, own=own, unsure=unsure)
    return -(-((last - first).days + 1) // WEEK_DAYS), len(held), sum((b - a).days + 1 for a, b in held)


def unknown_weeks(weeks: int, spoken: int, known: int) -> list[tuple[int, str]]:
    """(how many, what they hold) of the weeks a thing is not known for. weeks: all of them. spoken: those training is known
    for. known: those the thing is."""
    return [(n, what) for n, what in ((weeks - spoken, "nothing logged or said of training"),
                                      (spoken - known, "training said with no details")) if n]


def now_is_latest() -> bool:
    """Whether bodyweight.now is the latest weigh-in as logged, not the 7-day average a goal reads (body.current):
    so once weight has switched (docs/can-and-cant-switched.md). The one home of that choice: the figure, how and the
    pages' label (web.weight_now_label) all ask here, so none can name another figure."""
    return store.active()


def workout_dates(s, user_id: int, today: date | None = None) -> list:
    """Every day of training of the person, of any age (days.trained, which has today)."""
    return list(days.trained(s, user_id, today=today))


def week_had_workout(s, user_id: int, today) -> bool:
    """Whether the current Monday-to-Sunday week holds a workout, logged or said. No upper bound: a row dated after today
    counts as today's (metrics.on_or_before). One statement for those logged, the dates of none read."""
    monday = metrics.week_start(today)
    logged = bool(s.scalar(select(or_(*(exists().where(model.user_id == user_id, model.deleted_at.is_(None),
                                                       model.date >= monday) for model in days.records().values())))))
    return logged or days.TRAINED in days.said(s, user_id, monday, today, today).get(days.TRAINING, {}).values()


def first_workout_line(s, user_id: int, on, today) -> str:
    """For a log whose week held no workout before it (week_had_workout, read before the write): the sentence a
    log's summary ends with when its row, dated on, is the current week's first workout, with a space before it.
    "" when on is in an earlier week."""
    if metrics.week_start(metrics.on_or_before(on, today)) != metrics.week_start(today):
        return ""
    run = metrics.workout_weeks(workout_dates(s, user_id, today), today)["run"]
    if run >= 2:
        return f" First workout since Monday: {formatting.show(run, 'count')} weeks in a row with a workout."
    return " First workout since Monday."


def _weeks_text(weeks: dict, today) -> str | None:
    """The summary's sentence on the Monday-to-Sunday weeks with a workout, or None with no workout at all. A run
    of 0 or 1 says the share alone (S8)."""
    if not weeks["of"]:
        return None
    count = lambda n: formatting.show(n, "count")  # noqa: E731
    run = (f"{count(weeks['run'])} in a row since {formatting.day(weeks['since'], today)}, "
           if weeks["run"] >= 2 else "")
    if weeks["of"] == metrics.STREAK_SHARE_WEEKS:
        share = f"{count(weeks['trained'])} of the last {count(weeks['of'])}"
    else:
        share = (f"{count(weeks['trained'])} of {count(weeks['of'])} week{'' if weeks['of'] == 1 else 's'} "
                 "since the first workout")
    return f"Weeks with a workout, Monday to Sunday: {run}{share}."


def _plural(n, word: str) -> str:
    return f"{formatting.show(n, 'count')} {word}" + ("" if n == 1 else "s")


def _derived(value):
    """A smoothed or averaged body weight at 1 dp, for the result (D4)."""
    return None if value is None else formatting.rounded(value, "bodyweight_derived")


def _bodyweight(weighed: list, today, start) -> tuple[dict | None, str | None, dict | None]:
    """(the bodyweight part, the rate's note, the unrounded now and smoothed the summary says)."""
    pts = [(b.date, b.kg) for b in weighed]  # already in the one order
    if not pts:
        return None, None, None
    raw_points = pts
    pts = body.series(pts, today)
    smoothed = metrics.ewma(pts, today)
    rate = metrics.trend_rate(smoothed, today)
    series = [{"date": d.isoformat(), "kg": kg, "smoothed": _derived(sm)}
              for (d, kg), (_, sm) in zip(metrics.in_order(pts, today), smoothed)
              if metrics.on_or_before(d, today) >= start]
    current = raw_points[-1][1] if now_is_latest() else body.current(raw_points, today)
    out = {"now": _derived(current), "smoothed": _derived(smoothed[-1][1]),
           "rate_per_week": rate["per_week"] if rate else None,
           "rate_window": {k: rate[k] for k in ("from", "to", "days")} if rate else None,
           "weigh_ins_28d": sum(metrics.on_or_before(d, today) >= start for d, _ in raw_points), "series": series}
    exact_kg = [p["kg"] for p in series]
    if store.active():  # the switched store's exact kg, and a day's mean, given at a weigh-in's step (body.sent_kg)
        for p in series:
            p["kg"] = body.sent_kg(p["kg"])
    raw = {"now": current, "smoothed": smoothed[-1][1], "kg": exact_kg,
           "rate_per_week": _unrounded_rate(smoothed, today, rate),
           "series": [sm for (d, _), (_, sm) in zip(metrics.in_order(pts, today), smoothed)
                      if metrics.on_or_before(d, today) >= start]}
    return out, None if rate else metrics.trend_rate_gap(smoothed, today), raw


def _left_out(weeks: int, cardio: int) -> str | None:
    """What the weekly averages rest on, when not on all 4 weeks. weeks: those training is known for. cardio: those of them
    that cardio is."""
    says = []
    if not weeks:
        says.append("No weekly average for training: nothing is logged or said of it for any whole week of the last 4.")
    elif weeks < WEEKS:
        says.append(f"The weekly averages of training leave out {_plural(WEEKS - weeks, 'week')} of the last 4, with nothing "
                    "logged or said for the whole of it.")
    if cardio < weeks:
        says.append(f"The weekly average of cardio leaves out {_plural(weeks - cardio, 'week')}"
                    f"{' more' if weeks < WEEKS else ' of the last 4'}, with training said with no details and no cardio "
                    "logged." if cardio else "No weekly average for cardio: training is said with no details in each week "
                    "that is known, and no cardio is logged.")
    return " ".join(says) or None


@dataclass(frozen=True)
class _Weeks:
    """The 4 weeks of 7 days ending today, the oldest first: sessions, whether the count of workouts is known for each, and
    cardio, whether its minutes are."""
    sessions: tuple[bool, ...] = (True,) * WEEKS
    cardio: tuple[bool, ...] = (True,) * WEEKS

    @property
    def note(self) -> str | None:
        return _left_out(sum(self.sessions), sum(self.cardio))


def _weeks(s, user_id: int, trained: Mapping[date, Collection[str]], start: date, today: date) -> _Weeks:
    """trained: days.trained's answer for them. Before every store has switched, every week counts."""
    if not import_store.folded():
        return _Weeks()
    told = days.said(s, user_id, start, today, today).get(days.TRAINING, {})
    moved, unsure = {day for day, kinds in trained.items() if "cardio" in kinds}, days.unsure(trained)
    cut = _cut(start, today)
    return _Weeks(tuple(spoken_for(trained, told, a, b) for a, b in cut),
                  tuple(spoken_for(trained, told, a, b, moved, unsure) for a, b in cut))


def training_weeks(user_id: int, today: date) -> dict | None:
    """What a page's weekly averages of training rest on, for the pages: {weeks, note, no_details}. weeks: (workouts,
    cardio), whether each is known for a week of the last 4, the oldest first; note: get_trends' summary's sentences, None
    when all are; no_details: how many workouts of these weeks were said with none. None off the folded surface, where every
    week counts."""
    if not import_store.folded():
        return None
    start = today - timedelta(days=WINDOW_DAYS - 1)
    with db.new_session() as s:
        trained = days.trained(s, user_id, start, today, today)
        weeks = _weeks(s, user_id, trained, start, today)
    return {"weeks": list(zip(weeks.sessions, weeks.cardio)), "note": weeks.note, "no_details": len(days.unsure(trained))}


def _unrounded(weight: dict | None, raw: dict | None) -> dict | None:
    """The bodyweight part with now, smoothed, the rate and each point's kg and smoothed as the lb summary takes them,
    unrounded, for get_trends' exact."""
    if weight is None:
        return None
    return {**weight, "now": raw["now"], "smoothed": raw["smoothed"], "rate_per_week": raw["rate_per_week"],
            "series": [{**p, "kg": kg, "smoothed": sm}
                       for p, kg, sm in zip(weight["series"], raw["kg"], raw["series"])]}


def _unrounded_rate(smoothed: list, today, rate: dict | None) -> float | None:
    """trend_rate's per_week before its 2 dp, from the same two ends and days, so a lb rate is converted once."""
    if rate is None:
        return None
    latest, reference = metrics._rate_ends(smoothed, today)
    return (latest[1] - reference[1]) / rate["days"] * 7


def _calories(user, eaten: list, today, food: days.Counted) -> tuple[dict | None, dict, dict]:
    """The calories part; {date: kcal} of the days it and the maintenance estimate count; and of those left out that have
    food. food: days.food's answer for the days of eaten."""
    logged: dict = {}
    estimated = 0
    for f in eaten:
        d = metrics.on_or_before(f.date, today)
        logged[d] = logged.get(d, 0) + int(f.kcal)
        estimated += int(f.kcal) if f.source == "claude_estimate" and d not in food.left else 0
    totals, left = food.split(logged)
    if not totals:
        return None, totals, left
    week = [kcal for d, kcal in totals.items() if d >= today - timedelta(days=WEEK_DAYS - 1)]
    whole = sum(totals.values())
    return {"avg_7d": int(round(sum(week) / len(week))) if week else None, "days_logged_7d": len(week),
            "avg_28d": int(round(whole / len(totals))), "days_logged_28d": len(totals),
            "estimated_share_pct_28d": round(100 * estimated / whole) if whole else 0,
            "target_kcal": user.calorie_target_kcal}, totals, left


# What how adds, here and in get_progress, when today has food and is left out, as it is not over (day_rules.not_over).
TODAY_HOW = (" Today is not over yet: its food is in no average until it is, or until the person says it is all they ate.")
# And for a person who said how much of a day's food they logged.
SAID_HOW = (" Every average of food, maintenance too, counts the days whose food is whole: never one said to be only part, "
            "nor one said to be of nothing eaten with food logged, and in a week with "
            f"{day_rules.WHOLE_DAYS} or more days said to be whole, only those. A day of nothing eaten counts as 0.")


def food_how(left: Mapping[date, str], told: bool = False) -> str:
    """What how adds on the days of food an average leaves out. left: {day: why} of those. told: whether the person said how
    much of any day's food they logged."""
    whys = set(left.values())
    return (SAID_HOW if told or whys - {day_rules.NOT_OVER} else "") + (TODAY_HOW if day_rules.NOT_OVER in whys else "")


def _why_left(food: days.Counted, first: date) -> dict[str, list[date]]:
    """{why: the days from first on that food leaves out for it}, in the order they come in."""
    left: dict[str, list] = {}
    for day, why in food.left.items():
        if day >= first:
            left.setdefault(why, []).append(day)
    return left


def _left_out_text(left: dict, today) -> str:
    """'Left out: Sat 5 Dec and Sun 6 Dec, only part logged; today, not over yet.', "" with none left out."""
    if not left:
        return ""
    whole = [f"{_and(['today' if day == today else formatting.day(day, today) for day in held])}, {why}"
             for why, held in left.items()]
    return f"Left out: {'; '.join(whole)}."


def _and(names: list[str]) -> str:
    return " and ".join(filter(None, (", ".join(names[:-1]), names[-1])))


def _summary(weight, calories, sessions, moved, maintenance, maintenance_note, raw=None, units=None,
             weeks_text=None, left_out="", told=False, uncounted=None, not_known=()) -> str:
    """raw: the unrounded now, smoothed and rate, so a lb figure is converted once from them; units: the person's.
    A kg rate is the result's own 2 dp figure. weeks_text: _weeks_text's sentence, after the cardio one. left_out:
    _left_out_text's. told: whether the person said how much of a day's food they logged. uncounted: {day: (kcal, why)} of
    the days with food that are in no average. not_known: the result's own."""
    uncounted = uncounted or {}
    without = days.without({day: why for day, (_, why) in uncounted.items()})
    parts = []
    if weight is None:
        parts.append("No weigh-ins yet.")
    else:
        raw = raw or weight
        text = (f"Body weight {formatting.show(raw['now'], 'bodyweight_derived', units=units)} now, smoothed "
                f"{formatting.show(raw['smoothed'], 'bodyweight_derived', units=units)}")
        if weight["rate_per_week"] is not None:
            per_week = weight["rate_per_week"]
            if units is not None and units.weight == "lb":
                per_week = raw.get("rate_per_week", per_week)
            text += (f", {formatting.show(per_week, 'weight_rate', units=units)} "
                     f"{formatting.unit_word('weight', units)} a week")
        parts.append(text + ".")
    if calories is None and [why for _, why in uncounted.values()] == [day_rules.NOT_OVER]:
        [(so_far, _)] = uncounted.values()
        parts.append(f"Food: {formatting.show(so_far, 'kcal')} today so far, the one day logged in the last 28. There is no "
                     "average until the day is over.")
    elif calories is None and uncounted:
        parts.append(f"Food: logged on {_plural(len(uncounted), 'day')} of the last 28, and no average of it, since that "
                     f"leaves out {without}.")
    elif calories is None:
        parts.append("No food logged in the last 28 days.")
    else:
        kcal = lambda n: formatting.show(n, "kcal", unit=False)  # noqa: E731
        count = lambda n: formatting.show(n, "count")  # noqa: E731
        text = "Calories "
        if calories["avg_7d"] is not None:
            counted = _plural(calories["days_logged_7d"], "logged day")
            text += f"{kcal(calories['avg_7d'])} a day over {counted} of the last 7, "
        parts.append(text + f"{kcal(calories['avg_28d'])} over {count(calories['days_logged_28d'])} of the last 28"
                     + (f", without {without}" if without else "") + ".")
    target, unsure = sessions["target_per_week"], sessions.get("no_details", 0)
    done = sessions["this_week"] - unsure
    held = [_plural(done, "lift session")] if done or not unsure else []
    held += [f"{_plural(unsure, 'workout')} with no details"] if unsure else []
    parts.append(f"{' and '.join(held)} in the last 7 days"
                 + (f", target {formatting.show(target, 'count')}" if target is not None else "") + ".")
    target = moved["target_minutes"]
    minutes = lambda n: formatting.show(n, "week_minutes", unit=False)  # noqa: E731
    parts.append((f"Cardio minutes of the last 7 days not known, {cardio_unsaid(sessions)}" if CARDIO_WEEK in not_known else
                  f"{minutes(moved['minutes_this_week'])} cardio minutes in the last 7 days")
                 + (f", target {minutes(target)}" if target is not None else "") + ".")
    if weeks_text:
        parts.append(weeks_text)
    if maintenance is not None:
        parts.append(f"Maintenance about {formatting.show(maintenance['kcal'], 'maintenance')} a day, from "
                     f"{formatting.show(maintenance['days_logged'], 'count')} "
                     f"{'days of food that count' if told else 'logged days'} of the last "
                     f"{formatting.show(maintenance['window_days'], 'count')}." + (f" {left_out}" if left_out else ""))
    else:
        parts.append(f"Maintenance: {maintenance_note[0].lower()}{maintenance_note[1:]}")
    return " ".join(parts)


def get_trends(user_id: int, *, exact: bool = False, today: date | None = None, session=None) -> dict:
    """How the person is doing, from their own logs. See the module notes.

    exact: bodyweight's now, smoothed, rate_per_week and each point's smoothed unrounded, the figures the summary
    says in lb. For the pages of a person who keeps weights in lb, so a page never reads a step off the summary
    (contract units.md, the U2 review's note). No MCP function passes it; the summary is the same either way.
    today and session: an answer's own one day and one open session, when several sources make it. Left out, each is
    this read's own.

    Returns {today, bodyweight {now, smoothed, rate_per_week, rate_window {from, to, days} | null,
    weigh_ins_28d, series [{date, kg, smoothed}]} | null, calories {avg_7d, days_logged_7d, avg_28d,
    days_logged_28d, estimated_share_pct_28d, target_kcal} | null, sessions {this_week, target_per_week,
    per_week_4w[, no_details][, no_details_4w]}, cardio {minutes_this_week, target_minutes, minutes_per_week_4w}, maintenance {kcal,
    intake_avg_kcal, weight_change_kg, days_logged, window_days, from, to} | null, maintenance_note[, not_known],
    how, summary, links {progress, goals, settings}[, note][, import_note]} or {error, message, fix}. import_note:
    on the folded surface, while an import is still being written (import_history.span_note).
    A read: no lock, no write limit."""
    _, FoodEntry = fitness_store.foods()
    LiftSession, _ = fitness_store.lifts()
    CardioEntry = fitness_store.cardio_model()
    with (db.new_session() if session is None else nullcontext(session)) as s:
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        today = today or users.today_for(user)
        start = today - timedelta(days=WINDOW_DAYS - 1)
        week = today - timedelta(days=WEEK_DAYS - 1)
        weighed = body.weigh_ins(s, user.id, today)
        eaten = list(s.scalars(select(FoodEntry).where(
            FoodEntry.user_id == user.id, FoodEntry.deleted_at.is_(None), FoodEntry.date >= start)))
        trained = list(s.scalars(select(LiftSession).where(
            LiftSession.user_id == user.id, LiftSession.deleted_at.is_(None), LiftSession.date >= start)))
        moved = list(s.scalars(select(CardioEntry).where(
            CardioEntry.user_id == user.id, CardioEntry.deleted_at.is_(None), CardioEntry.date >= start)))

        # Which of these days each figure rests on (services/days.py).
        said_food = days.said(s, user.id, start, today, today).get(days.FOOD, {})
        food, held = days.food(s, user.id, start, today, today), days.trained(s, user.id, start, today, today)
        weeks, unsure = _weeks(s, user.id, held, start, today), days.unsure(held)
        lifted = [*(metrics.on_or_before(t.date, today) for t in trained), *unsure]
        weight, rate_note, raw = _bodyweight(weighed, today, start)
        calories, counted, uncounted = _calories(user, eaten, today, food)
        a_week = lambda total, known: round(total / sum(known), 1) if any(known) else 0.0  # noqa: E731
        sessions = {"this_week": sum(1 for day in lifted if day >= week),
                    "target_per_week": user.target_sessions_per_week,
                    "per_week_4w": a_week(len(lifted), weeks.sessions)}
        sessions |= {name: n for name, first in (("no_details", week), ("no_details_4w", start))
                     if (n := sum(day >= first for day in unsure))}
        minutes_week = sum(c.minutes for c in moved if metrics.on_or_before(c.date, today) >= week)
        cardio = {"minutes_this_week": round(minutes_week, 1), "target_minutes": user.target_cardio_minutes_per_week,
                  "minutes_per_week_4w": a_week(sum(c.minutes for c in moved), weeks.cardio)}
        not_known = [name for name, known in (
            (SESSIONS_4W, any(weeks.sessions)), (CARDIO_4W, any(weeks.cardio)),
            (CARDIO_WEEK, weeks.cardio[-1])) if not known]
        points = body.series([(b.date, b.kg) for b in weighed], today)
        so_far, intake = day_rules.NOT_OVER in {food.left[day] for day in uncounted}, sorted(counted.items())
        left = _why_left(food, today - timedelta(days=metrics.MAINTENANCE_DAYS - 1))
        left_out = _left_out_text(left, today)
        maintenance = metrics.maintenance(intake, points, today)
        maintenance_note = None if maintenance else metrics.maintenance_gap(
            intake, points, today, left_out if said_food else None, so_far)
        if maintenance and left:
            maintenance["left_out"] = [{"why": why, "days": [day.isoformat() for day in of]} for why, of in left.items()]
        out = {"today": today.isoformat(), "bodyweight": _unrounded(weight, raw) if exact else weight,
               "calories": calories, "sessions": sessions,
               "cardio": cardio, "maintenance": maintenance, "maintenance_note": maintenance_note,
               **({"not_known": not_known} if not_known else {}),
               "how": (SPOKEN_HOW if import_store.folded() else SWITCHED_HOW if now_is_latest() else TRENDS_HOW)
                      + food_how({day: food.left[day] for day in uncounted}, bool(said_food)),
               "summary": _summary(weight, calories, sessions, cardio, maintenance, maintenance_note, raw,
                                   users.units_for(user),
                                   " ".join(filter(None, (
                                       _weeks_text(metrics.workout_weeks(workout_dates(s, user.id, today), today), today),
                                       weeks.note))) or None,
                                   left_out, bool(said_food),
                                   {day: (kcal, food.left[day]) for day, kcal in uncounted.items()}, not_known),
               "links": {"progress": links.page("progress"), "goals": links.page("goals"),
                         "settings": links.page("settings")}}
        if rate_note:
            out["note"] = rate_note
        # P6: an import still being written for any day (its trend and weeks read every weigh-in and workout)
        from app.services import import_history  # here, not above: at load time it would import imports, a writer
        noted = import_history.span_note(s, user.id, today)
        if noted:
            out["import_note"] = noted
        return out


# ---------------------------------------------------------------- the 28-day grid

def _weight(weighed: list) -> dict | None:
    """{latest, high, low}, each {date, kg}, over weigh-ins given in the one order; a tie for high or low
    goes to the latest in that order. None with none."""
    if not weighed:
        return None
    high = low = weighed[0]
    for b in weighed[1:]:
        high = b if b.kg >= high.kg else high
        low = b if b.kg <= low.kg else low
    point = lambda b: {"date": b.date.isoformat(), "kg": b.kg}  # noqa: E731
    return {"latest": point(weighed[-1]), "high": point(high), "low": point(low)}


def get_days(user_id: int) -> dict:
    """The 28-day grid. See the module notes.

    Returns {today, from, to, food_not_over (true, only when today has food and is in no average of get_trends, as it is not
    over), food_without ({days: what an average of the last 7, 21 or 28 leaves out, in days.without's words}) and food_only
    (the same for those with no day to average, in days.only's), each only when one leaves a day with food out, days [{date,
    lift_sessions, cardio_entries, cardio_minutes, food_entries, kcal | null, weighed, climbs only on a day that holds one,
    once activities have switched, no_details, true, only on a day said to be trained with nothing logged, target_kcal |
    null, the calorie target the day had, only when it changed in these days}] (28, oldest first), weeks [{to, lift_sessions,
    cardio_minutes[, no_details], how many such days}] (4, oldest first), weight {latest, high, low} | null (each {date, kg}),
    weight_breaks, only when there is one [the last day before each break in all the weigh-ins there are (day_rules.breaks),
    for the line of these days], lift_sessions_28d, lift_days_28d, cardio_days_28d[, no_details_28d]} or {error, message,
    fix}. Web only: no MCP function returns it. A read: no lock, no write limit."""
    _, FoodEntry = fitness_store.foods()
    LiftSession, _ = fitness_store.lifts()
    CardioEntry = fitness_store.cardio_model()
    with db.new_session() as s:
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        today = users.today_for(user)
        start = today - timedelta(days=WINDOW_DAYS - 1)
        on = lambda row: metrics.on_or_before(row.date, today)  # noqa: E731
        weigh_ins = body.weigh_ins(s, user.id, today)
        weighed = [b for b in weigh_ins if on(b) >= start]
        eaten = list(s.scalars(select(FoodEntry).where(
            FoodEntry.user_id == user.id, FoodEntry.deleted_at.is_(None), FoodEntry.date >= start)))
        trained = list(s.scalars(select(LiftSession).where(
            LiftSession.user_id == user.id, LiftSession.deleted_at.is_(None), LiftSession.date >= start)))
        moved = list(s.scalars(select(CardioEntry).where(
            CardioEntry.user_id == user.id, CardioEntry.deleted_at.is_(None), CardioEntry.date >= start)))
        climbed = Counter()  # climbs a day: a day page shows them from the switched store alone, as get_log does
        if fitness_store.active("activity"):
            Climb = fitness_store.climb_model()
            climbed.update(on(c) for c in s.scalars(select(Climb).where(
                Climb.user_id == user.id, Climb.deleted_at.is_(None), Climb.date >= start)))

        counts, unsure = days.food(s, user.id, start, today, today), days.unsure(days.trained(s, user.id, start, today, today))
        grid = []
        for n in range(WINDOW_DAYS):
            d = start + timedelta(days=n)
            food = [f for f in eaten if on(f) == d]
            lifted = [t for t in trained if on(t) == d]
            cardio = [c for c in moved if on(c) == d]
            weigh = [b for b in weighed if on(b) == d]
            grid.append({"date": d.isoformat(), "lift_sessions": len(lifted), "cardio_entries": len(cardio),
                         "cardio_minutes": round(sum((c.minutes for c in cardio), 0.0), 1), "food_entries": len(food),
                         "kcal": sum(int(f.kcal) for f in food) if food or d in counts.nothing else None,
                         "weighed": bool(weigh), **({"climbs": climbed[d]} if climbed[d] else {}),
                         **({"no_details": True} if d in unsure else {})})
        held = targets.held(s, user, today)
        if any("calorie_target_kcal" in values for _, _, values in held.earlier(start, today)):
            for day in grid:  # each by the target it had, once one of them had another than today's
                day["target_kcal"] = held.on(date.fromisoformat(day["date"]))["calorie_target_kcal"]
        whole, left = counts.split({date.fromisoformat(day["date"]): day["kcal"] for day in grid if day["kcal"] is not None})
        without, only = {}, {}
        for n in (WEEK_DAYS, metrics.MAINTENANCE_DAYS, WINDOW_DAYS):
            if out := {day: counts.left[day] for day in left if day > today - timedelta(days=n)}:
                without[n] = days.without(out)
                only |= {} if any(day > today - timedelta(days=n) for day in whole) else {n: days.only(out)}
        weeks = []
        for n in range(WEEKS):
            to = today - timedelta(days=WEEK_DAYS * (WEEKS - 1 - n))
            first = to - timedelta(days=WEEK_DAYS - 1)
            inside = lambda row: first <= on(row) <= to  # noqa: E731
            said = sum(first <= day <= to for day in unsure)
            weeks.append({"to": to.isoformat(), "lift_sessions": sum(1 for t in trained if inside(t)),
                          "cardio_minutes": round(sum((c.minutes for c in moved if inside(c)), 0.0), 1),
                          **({"no_details": said} if said else {})})
        broken = [d.isoformat() for d in day_rules.breaks(map(on, weigh_ins))]
        return {"today": today.isoformat(), "from": start.isoformat(), "to": today.isoformat(), "days": grid,
                **({"food_not_over": True} if day_rules.NOT_OVER in {counts.left[day] for day in left} else {}),
                **({"food_without": without} if without else {}), **({"food_only": only} if only else {}),
                "weeks": weeks, "weight": _weight(weighed), **({"weight_breaks": broken} if broken else {}),
                "lift_sessions_28d": len(trained),
                "lift_days_28d": len({on(t) for t in trained}), "cardio_days_28d": len({on(c) for c in moved}),
                **({"no_details_28d": len(unsure)} if unsure else {})}
