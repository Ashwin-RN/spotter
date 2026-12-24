"""Measurement commands on the switched store: body measurements, sleep, resting heart rate, water and steps.

record   one event. mode: total (the default, and what a call with no mode means) or increment (water and steps
         only). A kind outside ADDING keeps one live value a day: another value that day replaces it, and the old one
         is named under replaced and can be restored. Water and steps keep every event: the day's value is
         measure_store.fold over them. unit "in" is taken for the lengths and kept as sent beside the value in cm.
edit     value, date or both, with the current revision when the caller has it, and its note once every store has
         switched. undo puts the last edit back.
remove and restore are entries.delete_entry's and restore_entry's halves for an event.

Every change keeps the prior version (weight.keep, in measurement_revision) and runs inside the caller's locked
transaction. The reply carries day {date, value, events}: the day's value as every reader will give it."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
import json

from sqlalchemy import select

from app import db, fitness_store, formatting, import_store, links, measure_store, metrics, rules, users
from app.measure_store import ADDING, Event, history
from app.models import User
from app.services import common, measurements, weight

KIND = "measurement"
LENGTHS = tuple(kind for kind, (unit, *_) in rules.MEASUREMENTS.items() if unit == "cm")
INCH = Decimal(str(rules.UNITS["length_unit"]["in"]))
MODE_FIX = "Use mode increment for an amount to add (water and steps only), or total for the day's figure."


def keep(s, row, by, action):
    weight.keep(s, row, by, action, table=history)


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
                keep(s, prior, by, "replace")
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


def edit(s, user, entry_id, changes, by, *, drawn_at=None):
    from app.services import entries
    if not weight._allowed(s, user, by):
        return weight._refused()
    row = common.owned(s, Event, user.id, entry_id)
    if row is None:
        return common.not_found(KIND)
    error = fitness_store.stale(row, changes.get("revision")) or entries.entry_changed(row, drawn_at)
    if error:
        return error
    noted = common.takes_notes(KIND)
    fields = {"value", "date"} | ({"notes"} if noted else set())
    if set(changes) - fields - {"unit", "revision"} or not fields.intersection(changes):
        if noted:
            return rules.error("invalid_field", "A measurement edit needs a date, a value or notes.",
                               "A measurement can change: date, value, notes.")
        return rules.error("invalid_field", "A measurement edit needs a date or a value.",
                           "A measurement can change: date, value.")
    today = users.today_for(user)
    on = row.date
    if "date" in changes and changes["date"] != on.isoformat():
        on, error = rules.changed_date(changes["date"], today, "measurements")
        if error:
            return error
    value, sent, sent_in = row.value, row.original_value, row.original_unit
    if "value" in changes:
        value, sent, sent_in, error = _value(row.kind, changes)
        if error:
            return error
        if row.mode == "increment" and value <= 0:
            return rules.error("invalid_field", "An amount to add must be more than 0.", MODE_FIX)
    notes = row.notes
    if "notes" in changes:  # null or blank clears it
        notes, error = common.entry_notes(changes)
        if error:
            return error
    before = common.row_dict(row)
    changed = [name for name, new in (("date", on), ("value", value), ("notes", notes)) if getattr(row, name) != new]
    if changed == ["notes"]:  # no day and no value moves: neither the day's one place nor its range is asked about
        keep(s, row, by, "edit")
        row.notes = notes
        s.flush()
    elif changed:
        others = (_counted if row.kind in ADDING else _same_day)(s, user.id, row.kind, on, apart=row)
        if row.kind not in ADDING and others:
            what = f"a {measurements.kind_word(row.kind).lower()} measurement"
            return rules.error("day_taken", f"{on.isoformat()} already has {what} (id {others[0].id}).",
                               f"Edit or delete {others[0].id} first, or choose another date. Nothing was changed.",
                               entry_id=others[0].id)
        moved = "date" in changed
        placed = _Stand(row, value, None if moved else row.occurred_at)
        error = _past_range(row.kind, [*others, placed]) if row.kind in ADDING else None
        if not error and moved:
            error = removable(s, row)  # the day it leaves: a total that held later amounts back
        if error:
            return error
        keep(s, row, by, "edit")
        if moved:
            row.zone = user.time_zone
            row.original_time = row.occurred_at = None
        row.date, row.value, row.original_value, row.original_unit = on, value, sent, sent_in
        row.notes = notes
        if row.logged_by != "import":
            row.dedupe_key = key(on, row.kind, value, row.mode, row.occurred_at)
        s.flush()
    out = dict(kind=KIND, id=row.id, changed=changed, before=before, after=common.row_dict(row),
               day=day_of(s, user.id, row.kind, row.date),
               summary=_edit_summary(row, before, changed, today), links={"day": links.page("day", date=row.date)})
    return out


class _Stand:
    """An event as it will stand after a change, for the range check."""
    def __init__(self, row, value, occurred_at):
        self.id, self.mode, self.value, self.occurred_at = row.id, row.mode, value, occurred_at


def _edit_summary(row, before, changed, today):
    if not changed:
        return "Measurement: nothing changed."
    parts = []
    if "value" in changed:
        was, now = measurements.shown_pair(row.kind, before["value"], row.value)
        parts.append(f"{measurements.kind_word(row.kind).lower()} {was} to {now}")
    if "date" in changed:
        parts.append(f"date {before['date']} to {row.date.isoformat()}")
    if "notes" in changed:
        parts.append("notes changed")
    return f"Measurement changed: {'. '.join(parts)}."


def undo(s, row, by):
    item = s.execute(select(history).where(history.c.user_id == row.user_id, history.c.entry_id == row.id,
        history.c.at >= db.utcnow() - timedelta(days=common.VERSION_DAYS)).order_by(history.c.revision.desc())
        .limit(1)).first()
    if not item or item.action not in ("edit", "undo"):
        return rules.error("nothing_to_undo", "There is no recent edit to undo.", "Read the current entry.")
    before = common.row_dict(row)
    if item.action == "edit":
        prior = json.loads(item.snapshot)
        from datetime import date
        on = date.fromisoformat(prior["date"])
        others = (_counted if row.kind in ADDING else _same_day)(s, row.user_id, row.kind, on, apart=row)
        if row.kind not in ADDING and others:
            return rules.error("day_taken", f"{on.isoformat()} already has a measurement of this kind "
                               f"(id {others[0].id}).",
                               f"Edit or delete {others[0].id} first, then send the same call again. Nothing was "
                               "changed.", entry_id=others[0].id)
        when = datetime.fromisoformat(prior["occurred_at"]) if prior["occurred_at"] else None
        error = _past_range(row.kind, [*others, _Stand(row, prior["value"], when)]) if row.kind in ADDING else None
        if not error and on != row.date:
            error = removable(s, row)  # the day it leaves
        if error:
            return error
        keep(s, row, by, "undo")
        row.date, row.zone, row.original_time, row.occurred_at = on, prior["zone"], prior["original_time"], when
        row.value, row.original_value, row.original_unit = prior["value"], prior["original_value"], prior["original_unit"]
        row.notes = prior.get("notes", "")  # a version leaves out a note that was not there
        if row.logged_by != "import":
            row.dedupe_key = key(row.date, row.kind, row.value, row.mode, row.occurred_at)
        s.flush()
    return dict(kind=KIND, id=row.id, restored=True, entry=common.row_dict(row), before=before, replaced=[],
                duplicate=item.action == "undo", undone=item.action == "edit",
                day=day_of(s, row.user_id, row.kind, row.date), summary="Measurement: the edit was undone.")


def removable(s, row):
    """An error when the day's value without this event would leave the kind's range: a total that held later
    amounts back, taken away."""
    if row.kind in ADDING:
        return _past_range(row.kind, _counted(s, row.user_id, row.kind, row.date, apart=row))


def restore(s, row, by, *, take_place=True):
    """A deleted event comes back to its own place. For a one-a-day kind the web's restore never replaces another
    entry; an assistant's swaps them, as before, but with take_place false (a restore that is one item of several)."""
    if row.deleted_at is None:
        return rules.error("not_deleted", "This measurement is already live.", "Read it on its day.")
    others = (_counted if row.kind in ADDING else _same_day)(s, row.user_id, row.kind, row.date, apart=row)
    replaced = []
    if row.kind in ADDING:
        error = _past_range(row.kind, [*others, row])
        if error:
            return error
    elif others and (by == "web" or not take_place):
        return rules.error("day_taken", f"{row.date.isoformat()} already has a measurement of this kind "
                           f"(id {others[0].id}).",
                           f"Edit or delete {others[0].id} first, then restore this one again. Nothing was changed.",
                           entry_id=others[0].id)
    else:
        now = db.utcnow()
        for other in others:
            keep(s, other, by, "replace")
            other.deleted_at = now
            replaced.append(common.row_dict(other))
    keep(s, row, by, "restore")
    row.deleted_at = None
    s.flush()
    out = dict(kind=KIND, id=row.id, restored=True, entry=common.row_dict(row), replaced=replaced,
               day=day_of(s, row.user_id, row.kind, row.date))
    if replaced:
        out["note"] = ("Restored. It took the place of the live entry for the same day, which is now deleted: "
                       "restore_entry with that id swaps them back.")
    return out
