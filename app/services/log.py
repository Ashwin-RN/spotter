"""The log: what a person did, day by day.

get_log(user_id, date=None, days=1, climbs=False)
    days: 1 to 14. date: the last day shown (YYYY-MM-DD); default the person's today; a date after
    today is date_in_future, and one before the oldest day the account can hold (oldest_day) is date_too_old,
    but with any_date, the day page's: it draws any day.
    Every day in the range is listed, newest first, empty days included.

    Each day: its sessions (with sets, and that session's new bests), its weigh-in or null, its
    measurements, its food (by meal, with the day's numbers from food.day_numbers, the same helper
    log_food uses) and its cardio (each entry with its activity, pace, estimate and machine number).
    A food entry logged from a saved food also carries saved_food_name and serving_label (null
    otherwise), so a page can show it as the name, the servings and the serving (decision 14). Each entry carries
    its protein_g, carbs_g, fat_g, macros_estimated and portion, null when not logged, and a day whose entries hold a
    macro carries food.macros, from the same helper (contract macros-and-asking.md).
    A session's new bests come from lifts.history, the one computation that also
    feeds get_progress, so the two never disagree; an estimated max and the one it beat are rounded
    together (lifts.rounded_best), as get_progress rounds them.

    With date left out, an entry dated after today (left there by a change of time zone) is not
    hidden: its day gets a block of its own above today (the one ordering rule, metrics.on_or_before).
    Within a day, entries are in the order they were logged.

    Each day's summary (contract units.md R14), in the person's units: the sets of each session as
    lifts.sets_text words them, then the weigh-in, then each cardio entry as cardio.summary words it; empty when
    the day has none. A new best's text is in the person's units too, from the unrounded best.

    What was taken or done stands under taken, on a day that has any, and in its summary, with what the things the person
    tracks come to that day (taken.tracked). An answer of several days says under tracked what each comes to a day and over
    how many days (taken.over), and has no such key with none.

    Each entry carries its revision, which a change of it names.

    What was said of a set, a workout, a cardio entry or a climb beside its numbers is in its details, a dict by the names of
    shapes.DETAILS, there only when there is any (common.with_details), and in the day's summary, in words after its numbers
    (lifts.sets_text, common.said_after).

    A note on an entry goes with it: a weigh-in's, a food entry's and a climb's on the row, a measurement's on its line,
    or on each event of a day of water or steps; no key when there is none.

    climbs true: a day with climbs carries climbs, each as its row, and says how many in its
    summary; the answer's summary counts them when there is any. A day with none, and totals, are as without it.

    A day the person spoke of carries kind_of_day, each thing they said of it (day_facts), and
    its summary says it. One said to have all its food logged with none there has no figure of it (food.day_numbers). A set
    of the day that waits for the person's yes is in the day's held (slips), with what to ask and to send, and nowhere
    else. A day is judged by the targets it had (targets.held), and today by the targets of now.

    While an import is still being written for a day the answer covers (import_history.span_note), it carries
    import_note, agent_text.IMPORT_SPAN_NOTE's words; otherwise there is no such key.

    Returns {from, to, days [{date, sessions, weigh_in, measurements, food, cardio, summary[, taken]}][, tracked], totals {sessions,
    weigh_ins, measurements, food_entries, cardio_entries}, summary, links {day: <to>,
    progress}[, import_note]} or {error, message, fix}. A read: no lock, no write limit.
"""

import base64
import hashlib
import hmac
import json
from contextlib import nullcontext
from datetime import date as calendar_day, timedelta

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app import day_rules, db, details as said_details, formatting, links, measure_store, metrics, rules, users
from app.fitness_store import (
    ActivityCardio as CardioEntry, ActivityClimb as Climb, ActivitySession, FoodLog as FoodEntry,
)
from app.models import MEALS, MEASUREMENT_KINDS, User
from app.services import (
    amounts, body, cardio, day_facts, food, goals, happened, lifts, slips, taken, targets, trends, weight,
)
from app.services import days as days_, wants as wants_kept
from app.services.common import no_account, row_dict, said_after, with_details
from app.thing_store import Tally
from app.weight_store import Weight

DAYS = (1, 14)
# The entries that carry a day: oldest_day reads the earliest live one of each, one row each through its (user_id, date)
# index. Not what is said of a day: that is never older than log takes.
LIVE_DATED = (Weight, measure_store.Event, ActivitySession, CardioEntry, Climb, FoodEntry)


def oldest_day(user: User, s=None):
    """The oldest day an entry of this account can be dated: its created_at date in UTC, less rules.OLDEST_DAYS, less
    one day for the time zone. get_log refuses an end date before it; a window may start before it. With s it is lowered
    to the oldest live entry of any kind, so a read reaches imported history."""
    floor = user.created_at.date() - timedelta(days=rules.OLDEST_DAYS + 1)
    if s is None:
        return floor
    firsts = [s.scalar(select(model.date).where(model.user_id == user.id, model.deleted_at.is_(None))
                       .order_by(model.date).limit(1)) for model in LIVE_DATED]
    return min([first for first in firsts if first is not None] + [floor])  # an import may carry any past date


def _day_summary(day_sessions: list, weigh_in, cardio_rows: list, today, units, climbed: int = 0) -> str:
    """A day's lift sessions, weigh-in, cardio and number of climbs in words (R14), in the person's units; "" for a
    day with none."""
    parts = [said_after(f"{lifts.stored_text(t, units)}.", said_details.load(t.details), units, lifts.OF_ALL)
             for t in day_sessions if t.sets]
    if weigh_in is not None:
        parts.append(f"Weigh-in {formatting.show(weigh_in.kg, 'weigh_in', units=units)}.")
    parts += [said_after(cardio.summary(c, today, units), said_details.load(c.details), units) for c in cardio_rows]
    if climbed:
        parts.append(f"{_plural(climbed, 'climb')}.")
    return " ".join(parts)



def _plural(n: int, word: str, many: str | None = None) -> str:
    return f"{formatting.show(n, 'count')} {word if n == 1 else many or word + 's'}"


def _days(value) -> tuple[int | None, dict | None]:
    lo, hi = DAYS
    fix = f"Give days as a whole number from {lo} to {hi}."
    if value is None:
        return 1, None
    number = rules.to_float(value)
    if number is not None and number == int(number) and not lo <= number <= hi:
        return None, rules.error("invalid_field", f"days {rules.as_sent(value)} is outside {lo} to {hi}.", fix)
    if number is None or number != int(number):
        return None, rules.error("invalid_field",
                                 f"days '{rules.quote(value)}' is not a whole number from {lo} to {hi}.", fix)
    return int(number), None


def get_log(user_id: int, date=None, days=1, any_date: bool = False, climbs: bool = False, *,
            today: calendar_day | None = None, session=None, one_today: bool = False) -> dict:
    """See the module notes. any_date: the day page's read, which shows any day it can draw (oldest_day is
    get_log's floor through MCP alone). climbs: the days' climbs too. today and
    session: an answer's own one day and one open session, when several sources make it. one_today: an entry dated after
    today is in today's block, with its totals worked out over all of them, as every figure of the page counts it
    (metrics.on_or_before); otherwise its day keeps a block of its own."""
    count, err = _days(days)
    if err:
        return err
    with (db.new_session() if session is None else nullcontext(session)) as s:
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        history_of = lifts.history if session is None else lifts.once
        today = today or users.today_for(user)
        units = users.units_for(user)
        if date is None or (isinstance(date, str) and not date.strip()):
            end, later_too = today, True
        else:
            end, later_too = rules.to_date(date), False
            if end is None:
                return rules.error("invalid_date", f"date '{rules.quote(date)}' is not a date.",
                                   "Give the date as YYYY-MM-DD, or leave it out for today.")
            if end > today:
                return rules.error("date_in_future", f"date {end.isoformat()} is after today ({today.isoformat()}).",
                                   f"Give today or an earlier date. {rules.TODAY_NOTE}")
            floor = oldest_day(user, s)
            if end < floor and not any_date:  # inputs.md decision 8: before any day an entry of this account can be dated
                return rules.error("date_too_old", f"date {end.isoformat()} is before {floor.isoformat()}, the oldest "
                                   "day this account can hold.",
                                   f"Give a date from {floor.isoformat()} to today, or leave it out for today.")
        start = end - timedelta(days=count - 1)

        def on(row):
            return metrics.on_or_before(row.date, today) if one_today else row.date

        def shown(d) -> bool:
            return start <= d <= end or (later_too and d > end)

        # Bounded in SQL (hardening D3): a date sent ends every read there, the lift history too when that day is before
        # today. Undated, a row dated after today keeps its own block, so there is no upper bound.
        bounded = not later_too and end < today
        history = history_of(s, user.id, today, last_day=end) if bounded else history_of(s, user.id, today)
        until = [] if later_too else [end]
        sessions = [t for t in history["sessions"] if shown(t.date)]
        there, bests = {t.id for t in sessions}, {}
        for per_lift in history["bests"].values():
            for b in per_lift:
                if b["session_id"] not in there:  # only a shown day's bests are put into words
                    continue
                raw = {k: b[k] for k in ("exercise", "kind", "value", "previous", *lifts.BEST_PLACES) if k in b}
                bests.setdefault(b["session_id"], []).append(lifts.shown_best(raw, units))  # where it stands too
        weigh_ins = [b for b in s.scalars(select(Weight).where(
            Weight.user_id == user.id, Weight.deleted_at.is_(None), Weight.date >= start,
            *(Weight.date <= d for d in until))
            .order_by(Weight.id)) if shown(b.date)]
        kinds = {k: n for n, k in enumerate(MEASUREMENT_KINDS)}
        # One line a kind a day: the day's value, with its events for water and steps
        found = measure_store.days(s, user.id, start=start, end=until[0] if until else None,
                                   today=today if one_today else None)
        measured = sorted((m for m in found if shown(m.date)), key=lambda m: (kinds.get(m.kind, len(kinds)), m.id))

        eaten = [f for f in s.scalars(select(FoodEntry).where(
            FoodEntry.user_id == user.id, FoodEntry.deleted_at.is_(None), FoodEntry.date >= start,
            *(FoodEntry.date <= d for d in until))
            .order_by(FoodEntry.id).options(selectinload(FoodEntry.saved_food))) if shown(f.date)]
        moved = [c for c in s.scalars(select(CardioEntry).where(
            CardioEntry.user_id == user.id, CardioEntry.deleted_at.is_(None), CardioEntry.date >= start,
            *(CardioEntry.date <= d for d in until))
            .order_by(CardioEntry.id).options(selectinload(CardioEntry.exercise))) if shown(c.date)]

        climbed = []
        if climbs:
            climbed = [c for c in s.scalars(select(Climb).where(
                Climb.user_id == user.id, Climb.deleted_at.is_(None), Climb.date >= start,
                *(Climb.date <= d for d in until)).order_by(Climb.id)) if shown(c.date)]

        took = [t for t in s.scalars(select(Tally).where(
            Tally.user_id == user.id, Tally.deleted_at.is_(None), Tally.date >= start,
            *(Tally.date <= d for d in until)).order_by(Tally.id)) if shown(t.date)]
        took_as, counted = taken.on_days(s, took), amounts.tracked(s, user, start, end, today)
        tracked = taken.tracked(counted, today)

        said = [(row, clash) for row, clash in day_facts.of_days(s, user.id, start, end, today) if shown(row.date)]
        own = happened.on_days(s, user.id, start, None if later_too else end, today, one_today=one_today)
        held = targets.held(s, user, today)  # each day is judged by the targets it had
        waits = [(metrics.on_or_before(day, today) if one_today else day, row) for day, row in slips.held(s, user) if shown(day)]
        dates = [end - timedelta(days=n) for n in range(count)]
        later = sorted({on(e) for e in (*sessions, *weigh_ins, *measured, *eaten, *moved, *climbed, *took, *(r for r, _ in said))
                        if on(e) > end} | {day for day, _ in waits if day > end}
                       | {day for some in own.values() for day in some if day > end}, reverse=True)
        out_days = []
        for day in later + dates:
            weighed = [b for b in weigh_ins if on(b) == day]
            weighed.sort(key=lambda row: body.reading_order(row, today))
            food_rows = [f for f in eaten if on(f) == day]
            cardio_rows = [c for c in moved if on(c) == day]
            meals = {meal: [{**food.entry_dict(f), **food.saved_parts(f)} for f in food_rows
                            if f.meal == meal] for meal in MEALS}
            day_sessions = [t for t in sessions if on(t) == day]
            day_climbs = [with_details(row_dict(c), c.details) for c in climbed if on(c) == day]
            day_took = [took_as[t.id] for t in took if on(t) == day]
            day_waits = [row for of, row in waits if of == day]
            day_said = [(row, clash) for row, clash in said if on(row) == day]
            words = {row.name: row.word for row in days_.in_turn(row for row, _ in day_said)}
            whole = day_rules.left_out([day] if food_rows else [], {day: words.get(days_.FOOD)}).get(day)
            eaten_that_day = food.day_numbers(user, food_rows, cardio_rows, held.on(day),
                                              known=whole != day_rules.NONE_LOGGED)
            out_days.append({
                "date": day.isoformat(),
                "sessions": [{**lifts.session_dict(t), "new_bests": bests.get(t.id, [])} for t in day_sessions],
                "readings": [row_dict(row) for row in weighed],
                "mean_kg": weight.daily([(day, row.kg) for row in weighed])[0][1] if weighed else None,
                "weigh_in": row_dict(weighed[-1]) if weighed else None,
                "measurements": [m.as_dict() for m in measured if on(m) == day],
                "food": {"meals": meals, **eaten_that_day},
                "cardio": [cardio.cardio_dict(c) for c in cardio_rows],
                **({"climbs": day_climbs} if day_climbs else {}),
                **({"taken": [view for view, _ in day_took]} if day_took else {}),
                **({"kind_of_day": [day_facts.shown_of(*pair) for pair in day_said]} if day_said else {}),
                **{noun: [happened.shown_of(row, today) for row in some] for shape, noun in happened.NOUNS.items()
                   if (some := own[shape].get(day))},
                **({"held": day_waits} if day_waits else {}),
                "summary": " ".join(filter(None, (
                    _day_summary(day_sessions, weighed[-1] if weighed else None, cardio_rows, today, units, len(day_climbs)),
                    food.total_text(eaten_that_day) if food_rows else "",
                    *(words for _, words in day_took), tracked.get(day, ""),
                    *(day_facts.sentence(*pair) for pair in day_said),
                    *(f"{happened.said(row)}{', ' + happened.dates(row, today) if shape == happened.EVENT else ''}."
                      for shape in happened.KINDS for row in own[shape].get(day, ())),
                    slips.said(day_waits).strip() if day_waits else ""))),
            })
        totals = {"sessions": len(sessions), "weigh_ins": len(weigh_ins), "measurements": sum(len(m.events) for m in measured),
                  "food_entries": len(eaten), "cardio_entries": len(moved)}
        summary = (f"{_plural(len(out_days), 'day')}, {_plural(totals['sessions'], 'session')}, "
                   f"{_plural(totals['weigh_ins'], 'weigh-in')}, {_plural(totals['measurements'], 'measurement')}, "
                   f"{_plural(totals['food_entries'], 'food entry', 'food entries')}, "
                   f"{_plural(totals['cardio_entries'], 'cardio session')}"
                   + (f", {_plural(len(climbed), 'climb')}" if climbed else "")
                   + (f", {_plural(len(took), 'thing')} taken or done." if took else "."))
        out = {"from": start.isoformat(), "to": end.isoformat(), "days": out_days, "totals": totals,
               "summary": summary,
               "links": {"day": links.page("day", date=end), "progress": links.page("progress")}}
        if count > 1 and (over := taken.over(counted, start, end)):
            out["tracked"] = over
        from app.services import import_history  # here, not above: at load time it would import imports, a writer
        note = import_history.span_note(s, user.id, today, start, None if later_too else end)
        if note:
            out["import_note"] = note
        return out


# ---------------------------------------------------------------- older pages (Stage 8)
# Each answer of get_log carries before, the cursor of the page of older days: the same days count, ending the day before this
# page's first. A page is still 1 to 14 days. The cursor holds that end day and binds the account and what it lets
# Claude see (weight._authority), so another account's cursor, a made-up one, or one from before a change of consent,
# rights or the note choices is refused as invalid_cursor, and no day is skipped or read twice.

def _cursor_digest(s, user: User, end) -> str:
    bound = [user.id, end.isoformat(), weight._authority(s, user, include_zone=False)]
    return hashlib.sha256(json.dumps(bound, sort_keys=True, default=str).encode()).hexdigest()


def _cursor(s, user: User, end) -> str:
    return base64.urlsafe_b64encode(f"{end.isoformat()}.{_cursor_digest(s, user, end)}".encode()).decode().rstrip("=")


def _cursor_end(s, user: User, cursor):
    """The end day a cursor holds when it is this account's, under what it lets Claude see now; else None."""
    try:
        text = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode("ascii")
        held, digest = text.split(".", 1)
        end = calendar_day.fromisoformat(held)
    except (TypeError, ValueError, AttributeError):  # a UnicodeDecodeError and a base64 error are ValueErrors
        return None
    return end if hmac.compare_digest(digest.encode(), _cursor_digest(s, user, end).encode()) else None


def invalid_cursor() -> dict:
    return rules.error("invalid_cursor", "That before is not from this account's last read_log answer, or what this "
                                         "account lets the assistant see changed since.",
                       "Call read_log again without before.", field="before")


def _amounts(s, user: User, today: calendar_day, wants: wants_kept.Wants, unsaid) -> list[str]:
    """Today against each amount of a day that no entry of the day is beside, such as steps: "10,000 steps a day or more: 7,200 steps so
    far, 2,800 steps to go." Food's is in the day's own lines. The amount is said with no figure where none is logged yet."""
    from app.services import compare, review  # here, not above: both read the record through this module
    units, out = users.units_for(user), []
    aims = targets.held(s, user, today).on(today)
    for name, aim in targets.now(s, user).items():
        target = aims.every[name]
        if name in unsaid:
            continue
        if target.thing:
            out += _own_amount(s, user, today, wants, target, aim, aims.side(name))
            continue
        if not target.measured:
            continue
        done = compare.daily(s, user, name, today, today, today=today).get(today)
        if done is None:
            out.append(f"{targets.said(name, aim, aims.side(name))}: nothing logged yet today.")
            continue
        met, done = targets.meets(aims.side(name), done, aim, compare.as_seen(name, units)), float(done)
        if review.tells(wants, not met):
            apart = formatting.show(abs(aim - done), target.quantity)
            left = ("met" if met else f"{apart} to go") if aims.least(name) else f"{apart} {'left' if met else 'over'}"
            out.append(f"{targets.said(name, aim, aims.side(name))}: {formatting.show(done, target.quantity)} so far, {left}.")
    return out


def _own_amount(s, user: User, today: calendar_day, wants: wants_kept.Wants, target: targets.Target, aim: float, side: str) -> list[str]:
    """A target of a thing of their own today, or in this week so far."""
    from app.services import review
    first, when = (metrics.week_start(today), "this week") if target.days == 7 else (today, "today")
    held = targets.stretches(s, user, target, first, today, today)[0].held
    says = target.said(aim, side)
    if held.value is None:
        return [f"{says}: not known {when}, as nothing logged {when} says how much." if held.of else f"{says}: nothing logged yet {when}."]
    met = targets.meets(side, held.value, aim, target.seen(None))
    if not review.tells(wants, not met):
        return []
    apart = target.show(abs(targets.apart(target, held.value, aim)))
    left = ("met" if met else targets.about(held, f"{apart} to go")) if side == "or more" else (
        targets.about(held, f"{apart} left") if met else f"{apart} over")
    return [f"{says}: {targets.so_far(target, held)}, {left}."]


def standing(s, user: User, today: calendar_day, wants: wants_kept.Wants) -> dict:
    """Where the person stands today, for the end of a day's log: {as_of, sessions, cardio[, not_known], trend, goals
    [{goal_id, label, plan_line, status}], nearest {goal_id, line} or None}. sessions, cardio and not_known are
    trends.get_trends' own, trend the sentences of this person's review without its goals, the goals get_goals' own, by id,
    and nearest goals.nearest's. amounts, there with one set, is _amounts', and note goals.how_said's. Every target and goal here is
    beside the day that was asked for (review.tells). None of the person's notes, no series. A read, in the caller's session."""
    from app.services import memory, review  # here, not above: review reads the record through data, which imports this module
    notes = memory.shared(s, user.id, today)
    unsaid = memory.unsaid_of(notes)
    held = review.build(s, user, today, wants, notes=notes, with_goals=False, unsaid=unsaid)
    amounts = _amounts(s, user, today, wants, unsaid)
    numbers = [kept for goal in held.numbers if (kept := review.beside(wants, goal, users.units_for(user))) is not None]
    return {"as_of": today.isoformat(),
            **{part: held.figures[part] for part in ("sessions", "cardio", "not_known") if part in held.figures},
            **({"amounts": amounts} if amounts else {}), "trend": held.summary,
            "goals": [{k: g[k] for k in ("goal_id", "label", "plan_line", "status")} for g in numbers],
            **({"note": how} if (how := goals.how_said(numbers)) else {}),
            "nearest": goals.nearest(numbers)}


def get_log_page(user_id: int, date=None, days=None, before=None, climbs: bool = False) -> dict:
    """get_log's answer with before: the cursor of the next older page, or None when no older day can hold an entry
    (oldest_day), and complete, true then. before sent: the page ending on the day its cursor holds, with days as
    sent. climbs as get_log's. A page that ends today carries standing too, and wishes says what the person wants of an
    answer, where they said. One today and one transaction for all of it."""
    from app.services.context_queries import _snapshot  # here, not above: it imports this module
    sent = {} if days is None else {"days": days}
    if before is not None and date is not None:
        return rules.error("invalid_field", "Send date or before, not both.",
                           "Send before alone, with days if you want them.", field="before")
    with db.new_session() as s:
        _snapshot(s)
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        today = users.today_for(user)
        if before is not None:
            end = _cursor_end(s, user, before) if isinstance(before, str) and len(before) <= 200 else None
            if end is None:
                return invalid_cursor()
            date = end.isoformat()
        out = get_log(user_id, date=date, climbs=climbs, **sent, today=today, session=s)
        if "error" in out:
            return out
        older = rules.to_date(out["from"]) - timedelta(days=1)
        out["before"] = None if older < oldest_day(user, s) else _cursor(s, user, older)
        out["complete"] = out["before"] is None  # the one answer shape: a read that pages says when it is done
        wants = wants_kept.of(s, user.id)
        if out["to"] == today.isoformat():
            out["standing"] = standing(s, user, today, wants)
        if wishes := wants_kept.wishes(wants):
            out["wishes"] = wishes
    return out
