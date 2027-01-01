"""Measurement commands: body measurements, sleep, resting heart rate, water and steps.

record   one event. mode: total (the default, and what a call with no mode means) or increment (water and steps
         only). A kind outside ADDING keeps one live value a day. take_place true, a form's: another value that day
         replaces it, and the old one is named under replaced and can be restored. False, an assistant's log: another is
         refused, with the one there. Water and steps keep every event: the day's value is
         measure_store.fold over them. unit "in" is taken for the lengths and kept as sent beside the value in cm.
judged   a day as it will stand after a change, by what goes and what comes of it: the one place that says whether a
         day may hold it. An edit (fits), a delete (removable), a restore, the undo of an edit and of an import, and an
         import's preview and its write ask it.
changed_value, note_sent, fits and told are what an event has of its own in the one edit and the one undo that every kind
         goes through (entries.EDITS): its value's check, what was sent, a day as it will stand, and the day in the answer.
removable and restore are entries.delete_entry's and restore_entry's halves for an event.

Every change keeps the prior version (common.move_on, in measurement_revision) and runs inside the caller's locked
transaction. The reply carries day {date, value, events}: the day's value as every reader will give it."""
from datetime import timedelta, timezone
from decimal import Decimal
from typing import NamedTuple
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select

from app import db, formatting, links, measure_store, metrics, rules, users
from app.measure_store import ADDING, Event
from app.models import User
from app.services import common, measurements, weight

KIND = "measurement"
LENGTHS = tuple(kind for kind, (unit, *_) in rules.MEASUREMENTS.items() if unit == "cm")
INCH = Decimal(str(rules.UNITS["length_unit"]["in"]))
DATES_AT_ONCE = 500  # the most days one read of live events names
MODE_FIX = "Use mode increment for an amount to add (water and steps only), or total for the day's figure."


def _value(kind, data):
    """(value in the kind's unit, what was sent as text, the unit it was sent in, error). A refusal of a size sent in
    inches is said in inches (rules.call_unit), as an import says it."""
    unit = rules.MEASUREMENTS[kind][0]
    sent_in = data.get("unit")
    if sent_in in (None, "", unit):
        value, error = rules.measurement_value(kind, data.get("value"))
        return value, _as_text(data.get("value"), value), unit, error
    if sent_in != "in" or kind not in LENGTHS:
        return None, None, None, rules.error("invalid_field", f"{kind} is not measured in '{rules.quote(sent_in)}'.",
                                             f"Give {kind} in {unit}" + (" or in." if kind in LENGTHS else "."))
    number = rules.to_float(data.get("value"))
    cm = data.get("value") if number is None else float(Decimal(str(number)) * INCH)
    value, error = rules.measurement_value(kind, cm)
    if error:
        return None, None, None, rules.call_unit(error, kind, data.get("value"), float(INCH),
                                                 rules.MEASUREMENTS[kind][1:3], "cm")
    return value, _as_text(data.get("value"), number), "in", None


def _as_text(sent, value):
    raw = str(sent).strip() if sent is not None else ""
    return raw if 0 < len(raw) <= 48 else str(value)


def _mode(kind, data):
    mode = data.get("mode") or "total"
    if mode not in measure_store.MODES:
        return None, rules.error("invalid_field", f"mode '{rules.quote(mode)}' is not a mode.", MODE_FIX)
    if mode == "increment" and kind not in ADDING:
        word = measurements.kind_word(kind).lower()
        return None, rules.error("invalid_field", f"{kind} takes no increment: the {word} is one value a day.",
                                 "Send the value with no mode.")
    return mode, None


def key(on, kind, value, mode, instant=None):
    """What makes two events the same. A total has a key of its day, kind and value alone, as an import writes it. An
    amount added at a stated time is the same only at that time: the moment itself, whatever offset it was sent in."""
    if mode == "total":
        return measurements.measurement_key(on, kind, value)
    if instant is not None:
        return common.dedupe_key(on, kind, float(value), mode, instant.astimezone(timezone.utc).isoformat())
    return common.dedupe_key(on, kind, float(value), mode)


def _same_day(s, user_id, kind, on):
    """The live events dated this day: what a log of a kind with one value a day meets."""
    return measure_store.live(s, user_id, kinds=(kind,), start=on, end=on)


def _today(s, user_id):
    """The person's today, which a day's value goes by (measure_store.days)."""
    return users.today_for(s.get(User, user_id))


def standing(s, user_id, days, today) -> dict:
    """{(kind, day): the live events that count on it, oldest id first}, for each of these days. A day is the day an
    event counts on, as every reader has it: today's hold any dated after it, written before the person's time zone
    changed."""
    out = {day: [] for day in days}
    dates = sorted({on for _, on in out})
    for start in range(0, len(dates), DATES_AT_ONCE):
        some = dates[start:start + DATES_AT_ONCE]
        dated = Event.date.in_(some) if today not in some else or_(Event.date.in_(some), Event.date > today)
        for event in s.scalars(select(Event).where(
                Event.user_id == user_id, Event.deleted_at.is_(None), Event.kind.in_({kind for kind, _ in out}), dated)
                .order_by(Event.id)):
            held = out.get((event.kind, metrics.on_or_before(event.date, today)))
            if held is not None:
                held.append(event)
    return out


def counted(s, user_id, kind, on, together=None) -> list:
    """The live events of one kind that count on the day a date counts on (standing). together: the first and the last of the
    days a whole answer goes over, this one among them, which are then asked for as one."""
    today = _today(s, user_id)
    day, (first, last) = metrics.on_or_before(on, today), together or (on, on)
    days = {day, *(first + timedelta(days=n) for n in range((last - first).days + 1))}
    return standing(s, user_id, [(kind, each) for each in days if each <= today], today)[kind, day]


def _repeat(s, user_id, on, dedupe, event, existing):
    """The live event of the last common.DUPLICATE_MINUTES that this one repeats, or None. existing: the day's live
    events of the kind. The same content is a repeat only while the day still holds it. A total is held while saying
    it again would leave the day's value as it is: 5,000, then 7,500, then 5,000 is a correction. An amount added is
    held until a later total takes its place."""
    same = [e for e in common.logged_under(s, Event, user_id, on, dedupe) if common.holds(e, dedupe)]
    if not same:
        return None
    if measure_store.fold([*existing, *_after(existing, [event])]) != measure_store.fold(existing):
        totals = [measure_store.order(e) for e in existing if e.mode == "total"]
        same = [e for e in same if event.mode == "increment" and all(t < measure_store.order(e) for t in totals)]
    return max(same, key=measure_store.order, default=None)


# ---------------------------------------------------------------- a day as it will stand

class Stand(NamedTuple):
    """An event as it will stand after a change. id: None for one that is not written yet."""
    id: int | None
    kind: str
    date: object
    value: float
    mode: str
    occurred_at: object = None


def _after(there, new) -> list:
    """The new events of a day in its order: one with no id yet comes after every one that is there, in the order given."""
    top = max((e.id for e in there), default=0)
    return [e if e.id is not None else Stand(top + n, e.kind, e.date, e.value, e.mode, e.occurred_at)
            for n, e in enumerate(new, start=1)]


def _fault(kind, before, stays, comes, arrives, then) -> dict | None:
    """What is wrong with one day as it will stand, or None: its value out of the kind's range, or a second live value of
    a kind that has one. before: the day as it is; stays and comes: what it will hold; arrives: those of comes that were
    not on this date. A change that leaves the day's value as it is, or brings nothing onto it, is never the fault."""
    after = [*stays, *_after(before, comes)]
    if kind not in ADDING:
        if not arrives or len(after) < 2:
            return None
        taken, word = after[0], measurements.kind_word(kind).lower()
        return rules.error("day_taken", f"{arrives[0].date.isoformat()} already has a {word} measurement (id {taken.id}).",
                           f"Edit or delete {taken.id} first, {then}. Nothing was changed.", entry_id=taken.id)
    high, value = rules.MEASUREMENTS[kind][2], measure_store.fold(after)
    if value is None or value <= high or value == measure_store.fold(before):
        return None
    return rules.error("invalid_field", f"That takes the day's {measurements.kind_word(kind).lower()} to "
                       f"{measurements.shown(kind, value)}, past {measurements.shown(kind, high)}.",
                       "Check the amount, or correct an earlier entry of that day first.")


def judged(s, user_id, goes=(), comes=(), then="then send it again") -> dict:
    """{(kind, day): the refusal} of each day that could not hold what it would after a change, {} when every one can.
    goes: the live events that leave (their id, kind and date are read), comes: those that will stand (an Event or a
    Stand). One that moves or changes is in both. Everything is judged together, so what one of them does in between is
    never a fault. The days that something comes to are first, in the order given. then: what a fix says after "first"."""
    today, coming = _today(s, user_id), {}
    for event in comes:
        coming.setdefault((event.kind, metrics.on_or_before(event.date, today)), []).append(event)
    days = [*coming, *((e.kind, metrics.on_or_before(e.date, today)) for e in goes)]
    if not days:
        return {}
    there, gone, dated = standing(s, user_id, days, today), {e.id for e in goes}, {(e.id, e.date) for e in goes}
    out = {}
    for day, before in there.items():
        new = coming.get(day, [])
        fault = _fault(day[0], before, [e for e in before if e.id not in gone], new,
                       [e for e in new if (e.id, e.date) not in dated], then)
        if fault:
            out[day] = fault
    return out


def _refusal(faults: dict) -> dict | None:
    """The one refusal of a change of one event: of the day it comes to, else of the one it leaves."""
    return next(iter(faults.values()), None)


def day_of(s, user_id, kind, on):
    found, today = counted(s, user_id, kind, on), _today(s, user_id)
    return {"date": metrics.on_or_before(on, today).isoformat(), "value": measure_store.fold(found), "events": len(found)}


def record(s, user, data, by, take_place=True):
    if not weight._allowed(s, user, by):
        return weight._refused()
    if not isinstance(users.zone_for(user.time_zone), ZoneInfo):
        return rules.error("time_zone_not_set", "A local time zone is needed.", "Set it with update_settings.")
    today = users.today_for(user)
    errors = []
    kind, error = rules.match_kind(data.get("kind"))
    value = sent = sent_in = mode = None
    if error:
        from app import agent_text
        errors.append({**error, "fix": f"{agent_text.NO_SUCH_KIND} {error['fix']}"})
    else:
        value, sent, sent_in, error = _value(kind, data)
        if error:
            errors.append(error)
        mode, error = _mode(kind, data)
        if error:
            errors.append(error)
        elif mode == "increment" and value is not None and value <= 0:
            errors.append(rules.error("invalid_field", "An amount to add must be more than 0.", MODE_FIX))
    on, error = rules.entry_date(data.get("date"), today, "measurements")
    if error:
        errors.append(error)
    notes, error = common.entry_notes(data)
    if error:
        errors.append(error)
    if errors:
        return rules.combine(errors)
    instant, error = common.stated_time(user, data.get("occurred_at"), on)
    if error:
        return error
    unit = rules.MEASUREMENTS[kind][0]
    dedupe = key(on, kind, value, mode, instant)
    now = db.utcnow()
    new = Event(id=None, user_id=user.id, date=on, kind=kind, mode=mode, value=value, unit=unit,
                original_value=sent, original_unit=sent_in, occurred_at=instant,
                original_time=instant.isoformat() if instant else None, zone=user.time_zone, logged_by=by,
                dedupe_key=dedupe, notes=notes, revision=1, created_at=now, updated_at=now)
    existing = (counted if kind in ADDING else _same_day)(s, user.id, kind, on)
    first = None if common.truthy(data.get("allow_repeat")) else _repeat(s, user.id, on, dedupe, new, existing)
    before = measure_store.fold(existing)
    replaced = note = None
    if first is not None:
        row, note = first, common.duplicate_note("measurement")
    else:
        row = new
        if kind in ADDING:
            error = _fault(kind, existing, existing, [row], [row], "")
            if error:
                return error
        elif existing and not take_place:
            return common.already_there(existing[0].id, common.row_dict(existing[0]), f"{on.isoformat()} already has a "
                                        f"{measurements.kind_word(kind).lower()} measurement (id {existing[0].id}).")
        else:
            for prior in existing:  # one live value a day: the old one is set aside, and can be restored
                common.move_on(s, prior, by, "replace")
                prior.deleted_at = now
                replaced = common.row_dict(prior)
            s.flush()
            if replaced:
                note = (f"Replaced the {formatting.day(on, today)} {measurements.kind_word(kind).lower()} of "
                        f"{measurements.shown_pair(kind, replaced['value'], value)[0]}: one a day. restore_entry with "
                        "the id under replaced swaps them back.")
        row.id = measure_store.allocate(s)
        s.add(row)
        s.flush()
    day = day_of(s, user.id, kind, on)
    left_out = "" if first is None else common.note_left_out([(dedupe, notes)], [(dedupe, row.notes)])
    out = dict(kind=KIND, id=row.id, duplicate=first is not None, measurement=common.row_dict(row), replaced=replaced,
               recent=recent(s, user.id, kind), day=day,
               summary=_summary(row, day, before, first is not None, replaced, today) + left_out,
               links={"day": links.page("day", date=on)})
    if note:
        out["note"] = note
    return out


def recent(s, user_id, kind):
    found = measure_store.days(s, user_id, kinds=(kind,), today=_today(s, user_id))
    return [{"date": d.date.isoformat(), "value": d.value} for d in reversed(found[-measurements.RECENT:])]


def _summary(row, day, before, duplicate, replaced, today):
    word, when = measurements.kind_word(row.kind), formatting.day(row.date, today)
    amount = measurements.shown(row.kind, row.value)
    if duplicate:
        return f"Already logged: {word} {amount} on {when}."
    if row.kind not in ADDING:
        if replaced:
            was, now = measurements.shown_pair(row.kind, replaced["value"], row.value)
            return f"{word} {now} on {when}. Replaced {was}."
        return f"{word} {amount} on {when}."
    total = measurements.shown(row.kind, day["value"])
    if row.mode == "increment":
        return f"{word} {amount} added on {when}. The day's total is {total}."
    if before is None:
        return f"{word} {amount} on {when}."
    return f"{word} {amount} on {when}: the day's total was {measurements.shown(row.kind, before)} and is now {total}."


def changed_value(row, sent: dict):
    """(an edit's new value, error), by the checks a log makes, in the unit sent beside it."""
    value, _, _, error = _value(row.kind, sent)
    if not error and row.mode == "increment" and value <= 0:
        error = rules.error("invalid_field", "An amount to add must be more than 0.", MODE_FIX)
    return value, error


def note_sent(e) -> None:
    """A changed value is kept beside the number and the unit it was said in (entries.Own.settle)."""
    if "value" in e.changed:
        _, e.row.original_value, e.row.original_unit, _ = _value(e.row.kind, e.sent)


def fits(s, row, on, values: dict, then: str) -> dict | None:
    """An error when a day could not hold the event on this day and as these values have it (judged): the day it comes
    to, or the one it leaves. What moves neither the day nor its value asks nothing."""
    value = values.get("value", row.value)
    if (on, value) == (row.date, row.value):
        return None
    after = Stand(row.id, row.kind, on, value, row.mode, values.get("occurred_at", row.occurred_at))
    return _refusal(judged(s, row.user_id, [row], [after], then))


def told(s, row) -> dict:
    """What every answer about an event gives beside it: its day's value, as every reader will give it."""
    return {"day": day_of(s, row.user_id, row.kind, row.date)}


def once(row) -> tuple:
    """What picks the events of this one's kind and day, for a kind that keeps one a day; nothing for water and steps."""
    return () if row.kind in ADDING else (Event.kind == row.kind, Event.date == row.date)


def removable(s, row):
    """An error when the day's value without this event would leave the kind's range: a total that held later
    amounts back, taken away."""
    return _refusal(judged(s, row.user_id, [row]))


def restore(s, row, by, *, take_place=True):
    """A deleted event comes back to its own place. For a one-a-day kind the web's restore never replaces another
    entry; an assistant's swaps them, as before, but with take_place false (a restore that is one item of several)."""
    swaps = row.kind not in ADDING and by != "web" and take_place
    others, replaced = counted(s, row.user_id, row.kind, row.date) if swaps else [], []
    error = _refusal(judged(s, row.user_id, others, [row], "then restore this one again"))
    if error:
        return error
    for other in others:
        common.move_on(s, other, by, "replace")
        other.deleted_at = db.utcnow()
        replaced.append(common.row_dict(other))
    common.move_on(s, row, by, "restore")
    row.deleted_at = None
    s.flush()
    out = dict(kind=KIND, id=row.id, restored=True, entry=common.row_dict(row), replaced=replaced, **told(s, row))
    if replaced:
        out["note"] = ("Restored. It took the place of the live entry for the same day, which is now deleted: "
                       "restore_entry with that id swaps them back.")
    return out
