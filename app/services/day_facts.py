"""What kind of day it was, as the person said it (contract figures-phase-1, 1a): all, part or none of a day's food
logged, and rest, a missed workout or one with no details. app/shapes.py lists the kinds and their words, and nothing
here names one. Kept once every store has switched (shape_store.active).

log_day   one answer for a day and a kind. The same answer again is a repeat and writes nothing. Another takes its place:
          the old one is set aside, is under replaced, and restore_entry swaps the two back.
edit      the date, the state or the notes of one, with its revision. Undo, delete and restore are entries.py's, as for
          every entry whose versions are in fitness_revision.
said      {kind: {day: state}} of the live rows between two days: the one seam for whatever works figures out by kind of
          day. A day nobody spoke of is not in it, and is never guessed.
of_days   the live rows of some days as an answer or a page shows them, each with its clash: what the record of that day
          says otherwise. The entry is kept as said, and the record wins: a workout logged on a day said to be rest is
          still a workout. all with no food logged is kept and its calories are not known, never 0.
holds     which of some days hold something of a part of the record.
Both go by the day an entry counts on, by the answer's one today: its own, or today when it is later
(metrics.on_or_before), as every figure does (services/days.py). A row keeps the date it was said for."""
from datetime import date as calendar_day
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select

from app import db, fitness_store, formatting, links, metrics, rules, shape_store, shapes, users
from app.models import User
from app.services import common, weight

KIND = shapes.DAY
Said = shape_store.MODELS[KIND]
NOUN = "days"
FIELDS = ("about", "state")  # what details holds, beside the date and the notes every kind takes
CAN_CHANGE = ("date", "state", "notes")
# The part of the record a kind of day speaks of (shapes.Kind.record): the models whose live rows are in it.
RECORDS = {"food": (fitness_store.FoodLog,),
           "training": (fitness_store.ActivitySession, fitness_store.ActivityCardio, fitness_store.ActivityClimb)}
LOGGED = {"food": "food", "lifts": "training", "cardio": "training"}  # log's kinds, by the part each writes


def said(s, user_id: int, first: calendar_day | None = None, last: calendar_day | None = None) -> dict[str, dict]:
    """{kind: {day: state}} of the live rows between two days, both included, a kind with none there as {}."""
    out = {kind.name: {} for kind in shapes.of(KIND)}
    if shape_store.active():
        for row in shape_store.live(s, user_id, KIND, first, last):
            out.setdefault(row.name, {})[row.on_date] = row.word
    return out


def view(row) -> dict:
    """One row as every answer gives it: what the person said and how it is said, never the store's empty columns."""
    return {"id": row.id, "date": row.on_date.isoformat(), "about": row.name, "state": row.word,
            "shown": shapes.shown(row.name, row.word), **({"notes": row.notes} if row.notes else {}),
            "logged_by": row.logged_by, "zone": row.zone, "revision": row.revision,
            **{at: value.isoformat() if value else None for at, value in (
                ("created_at", row.created_at), ("updated_at", row.updated_at), ("deleted_at", row.deleted_at))}}


def holds(s, user_id: int, part: str, days: set, today: calendar_day) -> set:
    """Those of these days that hold something of a part of the record (RECORDS)."""
    return {metrics.on_or_before(day, today) for model in RECORDS[part] for day in s.scalars(select(model.date).where(
        model.user_id == user_id, model.deleted_at.is_(None),
        or_(model.date.in_(days), *([model.date > today] if today in days else []))).distinct())}


def _clash(row, day: calendar_day, logged: dict[str, set]) -> str | None:
    """The sentence for a row that the record of the day it counts on speaks against, or None."""
    kind = shapes.named(row.name)
    state = shapes.state(kind, row.word) if kind else None
    if state is None or state.logged is None or kind.record is None:
        return None
    return state.clash if state.logged != (day in logged[kind.record]) else None


def of_days(s, user_id: int, first: calendar_day, last: calendar_day | None = None,
            today: calendar_day | None = None) -> list[tuple]:
    """(the row, its clash or None) for each live row that counts on a day from first to last, by day and then in
    shapes.py's order. last: left out, today. today: left out, theirs now."""
    if not shape_store.active():
        return []
    today = today or users.today_for(s.get(User, user_id))
    on = {row: day for row in shape_store.live(s, user_id, KIND, first)
          if (day := metrics.on_or_before(row.on_date, today)) <= (last or today)}
    wanted = {kind.record for row in on if (kind := shapes.named(row.name)) and kind.record}
    logged = {part: holds(s, user_id, part, set(on.values()), today) for part in wanted}
    order = {kind.name: n for n, kind in enumerate(shapes.of(KIND))}
    return [(row, _clash(row, on[row], logged))
            for row in sorted(on, key=lambda r: (r.on_date, order.get(r.name, len(order)), r.id))]


def _clash_of(s, user_id: int, row, today: calendar_day) -> str | None:
    """The clash of one live row."""
    day = metrics.on_or_before(row.on_date, today)
    return next(clash for one, clash in of_days(s, user_id, day, day, today) if one is row)


def against(user_id: int, kind: str, on) -> str:
    """What the person said of a day that its record, an entry just logged included, says otherwise, in a sentence each:
    'Thu 17 Dec was marked rest day. Training is logged that day, so ...'. "" for none, and for a day never spoken of.
    kind and on: the entry's, as log took them; no date is today. A kind of no part of the record, such as a weigh-in,
    says nothing."""
    part = LOGGED.get(kind)
    if part is None or not shape_store.active():
        return ""
    with db.session_scope() as s:
        user = s.get(User, user_id)
        if user is None:
            return ""
        today = users.today_for(user)
        return " ".join(clashes(s, user_id, rules.to_date(on) if common.sent(on) else today, part, today))


def part_of(entry) -> str | None:
    """The part of the record a row is in, or that a row of what was said speaks of, or None."""
    if isinstance(entry, Said):
        return getattr(shapes.named(entry.name), "record", None)
    return next((part for part, models in RECORDS.items() if isinstance(entry, models)), None)


def clashes(s, user_id: int, on: calendar_day, part: str | None, today: calendar_day) -> list[str]:
    """A sentence for each thing said of this part of a day that the day's record speaks against."""
    day = metrics.on_or_before(on, today)
    return [f"{formatting.day(day, today)} was marked {shapes.shown(row.name, row.word)}. {clash}"
            for row, clash in of_days(s, user_id, day, day, today) if clash and part_of(row) == part]


def shown_of(row, clash: str | None) -> dict:
    """A row in a day of get_log and on the day page: view, with note when the day's record says otherwise."""
    return {**view(row), **({"note": clash} if clash else {})}


def sentence(row, clash: str | None = None) -> str:
    """'Rest day.', with what the record says otherwise after it."""
    text = shapes.shown(row.name, row.word)
    return " ".join(filter(None, (f"{text[:1].upper()}{text[1:]}.", clash)))


# ---------------------------------------------------------------- logging one

def _takes() -> str:
    """What about and state take, for a refusal: every kind with its words."""
    return " ".join(f"about {kind.name} takes state {shapes.takes(kind)}." for kind in shapes.of(KIND))


def _answer(data: dict) -> tuple:
    """(kind, state, error) of details.about and details.state. A state that can only be said of one kind needs no
    about: rest is the training's. One that fits several, or a kind it is no word of, is asked for, never guessed."""
    sent, word = data.get("about"), data.get("state")
    if not common.sent(word):
        return None, None, rules.error("missing_field", "state is missing: what was said of the day.",
                                       f"Send details.state. {_takes()}", field="state")
    kind = shapes.named(sent) if common.sent(sent) else shapes.about(word)
    if kind is None and common.sent(sent):
        return None, None, rules.error("invalid_field", f"about '{rules.quote(sent)}' is not a kind of day Spotter keeps.",
                                       _takes(), field="about")
    if kind is None:
        return None, None, rules.error("missing_field", f"about is missing: state '{rules.quote(word)}' does not say "
                                       "which kind of day it is.", _takes(), field="about")
    state, err = _state(kind, word)
    return kind, state, err


def _state(kind: shapes.Kind, word) -> tuple:
    state = shapes.state(kind, word)
    if state is None:
        return None, rules.error("invalid_field", f"state '{rules.quote(word)}' is not one that {kind.name} takes.",
                                 f"about {kind.name} takes state {shapes.takes(kind)}.", field="state")
    return state, None


def _key(on, name: str, word: str) -> str:
    return common.dedupe_key(on, name, word)


def _held(s, user_id: int, name: str, on, apart=None):
    """The live answer a day already has for a kind, or None."""
    return s.scalar(select(Said).where(
        Said.user_id == user_id, Said.name == name, Said.on_date == on, Said.deleted_at.is_(None),
        *([] if apart is None else [Said.id != apart.id])).limit(1))


def log_day(user_id: int, data: dict | None, by: str) -> dict:
    """Returns {kind, id, duplicate, entry, replaced, summary, links[, note]} or {error, message, fix}. data: about, state,
    date and notes."""
    data, err = common.check_data(data)
    err = err or common.check_by(by)
    if err:
        return err
    with db.session_scope() as s:
        user = common.lock_user(s, user_id)
        if user is None:
            return common.no_account()
        limited = common.check_write_limit(s, user.id)
        return limited or _record(s, user, data, by)


def _answers(s, user_id: int, name: str) -> None:
    """What is said of a day answers the last question about it, asked or not (services/asks.py)."""
    from app.services import asks  # here: it reads this module
    asks.said(s, user_id, name)


def _record(s, user: User, data: dict, by: str) -> dict:
    if not weight._allowed(s, user, by):
        return weight._refused()
    if not isinstance(users.zone_for(user.time_zone), ZoneInfo):
        return rules.error("time_zone_not_set", "A local time zone is needed.", "Set it with update_settings.")
    today = users.today_for(user)
    kind, state, wrong = _answer(data)
    on, late = rules.entry_date(data.get("date"), today, NOUN)
    notes, long = common.entry_notes(data)
    errors = [err for err in (wrong, late, long) if err]
    if errors:
        return rules.combine(errors)
    _answers(s, user.id, kind.name)
    row = _held(s, user.id, kind.name, on)
    duplicate, prior = row is not None and row.word == state.word, None
    if not duplicate:
        prior, now = row, db.utcnow()
        if prior is not None:  # one answer a day and kind: the old one is set aside, and can be restored
            fitness_store.turn(prior)
            prior.deleted_at = now
            s.flush()
        row = Said(user_id=user.id, name=kind.name, on_date=on, word=state.word, notes=notes, logged_by=by,
                   dedupe_key=_key(on, kind.name, state.word), zone=user.time_zone, created_at=now, updated_at=now)
        s.add(row)
        s.flush()
    clash = _clash_of(s, user.id, row, today)
    when = formatting.day(on, today)
    summary = (f"Already logged: {when}: {state.shown}." if duplicate else f"{when}: {state.shown}."
               + (f" It was {shapes.shown(prior.name, prior.word)} before." if prior is not None else ""))
    left_out = common.note_left_out([(row.dedupe_key, notes)], [(row.dedupe_key, row.notes)]) if duplicate else ""
    out = {"kind": KIND, "id": row.id, "duplicate": duplicate, "entry": view(row),
           "replaced": None if prior is None else view(prior),
           "summary": " ".join(filter(None, (summary, clash))) + left_out, "links": {"day": links.page("day", date=on)}}
    note = ("The day already had that answer, so nothing was written." if duplicate else
            "One answer a day for each kind. restore_entry with the id under replaced swaps the two back."
            if prior is not None else None)
    return {**out, "note": note} if note else out


# ---------------------------------------------------------------- changing one

def day_taken(s, row, on, then: str) -> dict | None:
    """The refusal when another live answer of the same kind sits on a day, or None. then: what to do after it."""
    if row.shape != KIND:  # events and numbers share a day
        return None
    taken = _held(s, row.user_id, row.name, on, apart=row)
    if taken is None:
        return None
    return rules.error("day_taken", f"{on.isoformat()} is already marked: {shapes.shown(taken.name, taken.word)} "
                       f"(id {taken.id}).", f"Edit or delete {taken.id} first, {then}. Nothing was changed.",
                       entry_id=taken.id)


def edit(s, user: User, entry_id, changes: dict, by: str, *, drawn_at=None) -> dict:
    """edit_entry's half: in the caller's locked transaction, after its write limit."""
    if not weight._allowed(s, user, by):
        return weight._refused()
    row = common.owned(s, Said, user.id, entry_id)
    if row is None:
        return common.not_found(KIND)
    conflict = fitness_store.stale(row, changes.get("revision")) or common.entry_changed(row, drawn_at)
    if conflict:
        return conflict
    fields = {k: v for k, v in changes.items() if k != "revision"}
    if not fields or set(fields) - set(CAN_CHANGE):
        return rules.error("invalid_field", f"A kind of day can change: {', '.join(CAN_CHANGE)}.",
                           "Send one or more of those. For another kind of day, delete this one and log that.")
    today = users.today_for(user)
    new, errors = {"on_date": row.on_date, "word": row.word, "notes": row.notes}, []
    if "date" in fields:
        new["on_date"], err = rules.changed_date(fields["date"], today, NOUN)
        errors += [err] if err else []
    if "state" in fields:
        state, err = _state(shapes.named(row.name), fields["state"])
        errors += [err] if err else []
        new["word"] = state.word if state else None
    if "notes" in fields:  # null or blank clears it
        new["notes"], err = common.entry_notes(fields)
        errors += [err] if err else []
    if errors:
        return rules.combine(errors)
    if new["on_date"] != row.on_date and (taken := day_taken(s, row, new["on_date"], "or choose another date")):
        return taken
    before = view(row)
    moved = [name for name, value in new.items() if getattr(row, name) != value]
    if moved:
        if "word" in moved:
            _answers(s, user.id, row.name)
        common.keep_version(s, row, by)
        if "on_date" in moved:
            row.zone = user.time_zone
        for name in moved:
            setattr(row, name, new[name])
        row.dedupe_key, row.updated_at = _key(row.on_date, row.name, row.word), db.utcnow()
        s.flush()
    after = view(row)
    said_now = {"on_date": f"date {before['date']} to {after['date']}", "word": f"{before['shown']} to {after['shown']}",
                "notes": "notes changed"}
    summary = ". ".join(said_now[name] for name in moved)
    clash = _clash_of(s, user.id, row, today)
    called = {"on_date": "date", "word": "state"}
    return {"kind": KIND, "id": row.id, "changed": [called.get(name, name) for name in moved], "before": before,
            "after": after, "links": {"day": links.page("day", date=row.on_date)},
            "summary": " ".join(filter(None, (f"Kind of day changed: {summary}." if moved else
                                              "Kind of day: nothing changed.", clash if moved else None)))}
