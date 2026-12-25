"""Measurement commands on the switched store: body measurements, sleep, resting heart rate, water and steps.

record   one event. mode: total (the default, and what a call with no mode means) or increment (water and steps
         only). A kind outside ADDING keeps one live value a day: another value that day replaces it, and the old one
         is named under replaced and can be restored. Water and steps keep every event: the day's value is
         measure_store.fold over them. unit "in" is taken for the lengths and kept as sent beside the value in cm.
changed_value, note_sent, fits and told are what an event has of its own in the one edit and the one undo that every kind
         goes through (entries.EDITS): its value's check, what was sent, a day's range, and the day in the answer.
removable and restore are entries.delete_entry's and restore_entry's halves for an event.

Every change keeps the prior version (common.move_on, in measurement_revision) and runs inside the caller's locked
transaction. The reply carries day {date, value, events}: the day's value as every reader will give it."""
from datetime import timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from app import db, formatting, import_store, links, measure_store, metrics, rules, users
from app.measure_store import ADDING, Event
from app.models import User
from app.services import common, measurements, weight

KIND = "measurement"
LENGTHS = tuple(kind for kind, (unit, *_) in rules.MEASUREMENTS.items() if unit == "cm")
INCH = Decimal(str(rules.UNITS["length_unit"]["in"]))
MODE_FIX = "Use mode increment for an amount to add (water and steps only), or total for the day's figure."


def _value(kind, data):
    """(value in the kind's unit, what was sent as text, the unit it was sent in, error)."""
    unit = rules.MEASUREMENTS[kind][0]
    sent_in = data.get("unit")
    if sent_in in (None, "", unit):
        value, error = rules.measurement_value(kind, data.get("value"))
        return value, _as_text(data.get("value"), value), unit, error
    if sent_in != "in" or kind not in LENGTHS:
        return None, None, None, rules.error("invalid_field", f"{kind} is not measured in '{rules.quote(sent_in)}'.",
                                             f"Give {kind} in {unit}" + (" or in." if kind in LENGTHS else "."))
    number = rules.to_float(data.get("value"))
    if number is None:
        value, error = rules.measurement_value(kind, data.get("value"))
        return None, None, None, error
    value, error = rules.measurement_value(kind, float(Decimal(str(number)) * INCH))
    return value, _as_text(data.get("value"), number), "in", error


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
    """What makes two events the same. A total keeps the old table's key, so an import's re-run still finds it. An
    amount added at a stated time is the same only at that time: the moment itself, whatever offset it was sent in."""
    if mode == "total":
        return measurements.measurement_key(on, kind, value)
    if instant is not None:
        return common.dedupe_key(on, kind, float(value), mode, instant.astimezone(timezone.utc).isoformat())
    return common.dedupe_key(on, kind, float(value), mode)


def _same_day(s, user_id, kind, on, apart=None):
    """The live events dated this day: what a kind with one value a day has one of."""
    return [e for e in measure_store.live(s, user_id, kinds=(kind,), start=on, end=on) if e is not apart]


def _today(s, user_id):
    """The person's today, for a day's value once every store has switched (measure_store.days, today), else None."""
    return users.today_for(s.get(User, user_id)) if import_store.folded() else None


def _counted(s, user_id, kind, on, apart=None):
    """The live events a day's value is made of, as every reader counts them: today's hold any dated after it, written
    before the person's time zone changed."""
    today = _today(s, user_id)
    if today is None or on < today:
        return _same_day(s, user_id, kind, on, apart)
    return [e for e in measure_store.live(s, user_id, kinds=(kind,), start=today) if e is not apart]


def _repeat(s, user_id, on, dedupe, event, existing):
    """The live event of the last common.DUPLICATE_MINUTES that this one repeats, or None. existing: the day's live
    events of the kind. The same content is a repeat only while the day still holds it. A total is held while saying
    it again would leave the day's value as it is: 5,000, then 7,500, then 5,000 is a correction. An amount added is
    held until a later total takes its place."""
    same = [e for e in common.logged_under(s, Event, user_id, on, dedupe) if common.holds(e, dedupe)]
    if not same:
        return None
    if measure_store.fold([*existing, _Placed(event, existing)]) != measure_store.fold(existing):
        totals = [measure_store.order(e) for e in existing if e.mode == "total"]
        same = [e for e in same if event.mode == "increment" and all(t < measure_store.order(e) for t in totals)]
    return max(same, key=measure_store.order, default=None)


def _past_range(kind, day_events):
    """An error when the day's value would leave the kind's range."""
    _, low, high, _ = rules.MEASUREMENTS[kind]
    total = measure_store.fold(day_events)
    if total is not None and total > high:
        limit = measurements.shown(kind, high)
        return rules.error("invalid_field", f"That takes the day's {measurements.kind_word(kind).lower()} to "
                           f"{measurements.shown(kind, total)}, past {limit}.",
                           "Check the amount, or correct an earlier entry of that day first.")


def day_of(s, user_id, kind, on):
    found, today = _counted(s, user_id, kind, on), _today(s, user_id)
    on = on if today is None else metrics.on_or_before(on, today)
    return {"date": on.isoformat(), "value": measure_store.fold(found), "events": len(found)}


def record(s, user, data, by):
    if not weight._allowed(s, user, by):
        return weight._refused()
    if not isinstance(users.zone_for(user.time_zone), ZoneInfo):
        return rules.error("time_zone_not_set", "A local time zone is needed.", "Set it with update_settings.")
    today = users.today_for(user)
    errors = []
    kind, error = rules.match_kind(data.get("kind"))
    value = sent = sent_in = mode = None
    if error:
        errors.append(error)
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
    notes = ""
    if common.takes_notes(KIND):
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
    existing = (_counted if kind in ADDING else _same_day)(s, user.id, kind, on)
    first = None if common.truthy(data.get("allow_repeat")) else _repeat(s, user.id, on, dedupe, new, existing)
    before = measure_store.fold(existing)
    replaced = note = None
    if first is not None:
        row, note = first, common.duplicate_note("measurement")
    else:
        row = new
        if kind in ADDING:
            error = _past_range(kind, [*existing, _Placed(row, existing)])
            if error:
                return error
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


class _Placed:
    """A new event standing where it will stand in the day's order, before it has its id."""
    def __init__(self, row, existing):
        self.value, self.mode, self.occurred_at = row.value, row.mode, row.occurred_at
        self.id = max((e.id for e in existing), default=0) + 1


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
    if not error and getattr(row, "mode", None) == "increment" and value <= 0:
        error = rules.error("invalid_field", "An amount to add must be more than 0.", MODE_FIX)
    return value, error


def note_sent(e) -> None:
    """A changed value is kept beside the number and the unit it was said in (entries.Own.settle)."""
    if "value" in e.changed:
        _, e.row.original_value, e.row.original_unit, _ = _value(e.row.kind, e.sent)


class _Stand:
    """An event as it will stand after a change, for the range check."""
    def __init__(self, row, value, occurred_at):
        self.id, self.mode, self.value, self.occurred_at = row.id, row.mode, value, occurred_at


def fits(s, row, on, values: dict):
    """An error when the event, on this day and as these values have it, would take a day's value out of the kind's
    range: the day it comes to, or the one it leaves. What moves neither the day nor its value asks nothing."""
    value, at = values.get("value", row.value), values.get("occurred_at", row.occurred_at)
    if row.kind not in ADDING or (on, value) == (row.date, row.value):
        return None
    there = _counted(s, row.user_id, row.kind, on, apart=row)
    return _past_range(row.kind, [*there, _Stand(row, value, at)]) or (removable(s, row) if on != row.date else None)


def told(s, row) -> dict:
    """What every answer about an event gives beside it: its day's value, as every reader will give it."""
    return {"day": day_of(s, row.user_id, row.kind, row.date)}


def undo(s, row, by):
    """import_undo's: restore_entry's own undo of a measurement's last edit."""
    from app.services import entries
    return entries._undo_edit(s, Event, KIND, s.get(User, row.user_id), row.id, by)


def removable(s, row):
    """An error when the day's value without this event would leave the kind's range: a total that held later
    amounts back, taken away."""
    if row.kind in ADDING:
        return _past_range(row.kind, _counted(s, row.user_id, row.kind, row.date, apart=row))


def restore(s, row, by, *, take_place=True):
    """A deleted event comes back to its own place. For a one-a-day kind the web's restore never replaces another
    entry; an assistant's swaps them, as before, but with take_place false (a restore that is one item of several)."""
    from app.services import entries
    others = (_counted if row.kind in ADDING else _same_day)(s, row.user_id, row.kind, row.date, apart=row)
    replaced = []
    if row.kind in ADDING:
        error = _past_range(row.kind, [*others, row])
    else:
        error = None if by != "web" and take_place else entries.day_taken(s, row, row.date, "then restore this one again")
    if error:
        return error
    if row.kind not in ADDING:
        now = db.utcnow()
        for other in others:
            common.move_on(s, other, by, "replace")
            other.deleted_at = now
            replaced.append(common.row_dict(other))
    common.move_on(s, row, by, "restore")
    row.deleted_at = None
    s.flush()
    out = dict(kind=KIND, id=row.id, restored=True, entry=common.row_dict(row), replaced=replaced, **told(s, row))
    if replaced:
        out["note"] = ("Restored. It took the place of the live entry for the same day, which is now deleted: "
                       "restore_entry with that id swaps them back.")
    return out
