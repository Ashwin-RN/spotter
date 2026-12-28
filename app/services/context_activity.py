from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import and_, case, func, select

from app import db, details, formatting, links, rules, users
from app.context_examples import Climb, FoodLog, climbing_progress, repeat_food
from app.fitness_store import ActivityClimb, FoodLog as FoodEntry, FoodSaved as SavedFood
from app.models import User
from app.services import common, consent, labels, trends, weight

_MAX_ROWS = 1000
CLIMB_FIELDS = ("date", "scale", "grade", "attempts", "completed", "details")
CLIMB_TEXT = {"scale": 32, "grade": 24}  # the most characters of each, as the page's maxlength says
ATTEMPTS = (1, 1000)


def _attempts(value) -> tuple:
    """None where nobody said how many, or where an edit takes the number off."""
    if value is None:
        return None, None
    if type(value) is int and ATTEMPTS[0] <= value <= ATTEMPTS[1]:
        return value, None
    return None, rules.error("invalid_field", f"attempts '{rules.quote(value)}' is not a whole number from 1 to 1,000.",
                             "Give attempts as a whole number from 1 to 1,000.", field="attempts")


def _completed(value) -> tuple:
    return (value, None) if type(value) is bool else (
        None, rules.error("invalid_field", f"completed '{rules.quote(value)}' is not true or false.",
                          "Give completed as true or false.", field="completed"))


# What each number and word of a climb is held to, in a log and in an edit: value -> (as kept, error).
CLIMB_CHECKS = {**{name: lambda value, name=name, most=most: rules.required_text(value, name, limit=most)
                   for name, most in CLIMB_TEXT.items()}, "attempts": _attempts, "completed": _completed}
# What a climb must have, and what to ask the person for one that was not said. None is ever filled in. The tries are not
# among them: a climb with none said has none, is no first try, and nobody is asked.
ASK_FOR = {"scale": "Send the grading system, such as V, Font, YDS or French. Ask once when the grade does not say which.",
           "grade": "Ask the person which grade it was. Climbing with no grade is logged as cardio, by its minutes.",
           "completed": "Ask the person whether they got to the top: true or false."}


def climb_key(row) -> str:
    return common.dedupe_key(row.date, row.scale, row.grade, row.attempts, row.completed)


def climb_words(entry: dict, today) -> str:
    """A climb in one line, wherever it is said: in an answer, on its delete page and on the climbing page."""
    return (f"{entry['grade']} ({entry['scale']}), {', '.join([*tries_words(entry['attempts']), done_words(entry)])}, "
            f"on {formatting.day(entry['date'], today)}.")


def tries_words(attempts: int | None) -> list[str]:
    """How many tries a climb took, as one part of its line: none where nobody said."""
    return [] if attempts is None else [f"{formatting.show(attempts, 'count')} {'attempt' if attempts == 1 else 'attempts'}"]


def done_words(entry: dict) -> str:
    return "completed" if entry.get("completed") else "not completed"


def _new(s, user_id: int, by: str, **values) -> ActivityClimb:
    row = ActivityClimb(user_id=user_id, logged_by=by, **values)
    row.dedupe_key = climb_key(row)
    s.add(row)
    s.flush()
    return row


def log_climb(user_id: int, data: dict | None, by: str) -> dict:
    """Returns {kind, id, duplicate, entry, summary, links[, note]} or {error, message, fix}. data: date, scale, grade,
    attempts, completed, details (the names of shapes.DETAILS for a climb), notes and allow_repeat. The same climb again in
    the last minutes writes nothing: one with another name or style is another climb."""
    data, err = common.check_data(data)
    err = err or common.check_by(by)
    if err:
        return err
    with db.session_scope() as s:
        user = common.lock_user(s, user_id)
        if user is None:
            return common.no_account()
        limited = common.check_write_limit(s, user.id)
        if limited:
            return limited
        if not weight._allowed(s, user, by):
            return weight._refused()
        today = users.today_for(user)
        on, err = rules.entry_date(data.get("date"), today, "climbs")
        values, errors = {}, [err] if err else []
        for name, check in CLIMB_CHECKS.items():
            values[name], err = check(data[name]) if common.sent(data.get(name)) else (None, rules.error(
                "missing_field", f"{name} is missing: it was not said.", ASK_FOR[name], field=name) if name in ASK_FOR else None)
            errors += [err] if err else []
        said, errs = common.details_sent("climb", data.get("details"))
        notes, err = common.entry_notes(data)
        errors += [*errs, *([err] if err else [])]
        if errors:
            return rules.combine(errors)
        key = common.dedupe_key(on, *values.values())
        first = None if common.truthy(data.get("allow_repeat")) else next((
            row for row in common.logged_under(s, ActivityClimb, user.id, on, key)
            if common.holds(row, key) and details.load(row.details) == said), None)
        week = new = ""
        row = first
        if first is None:
            first_of_week = trends.starts_the_week(s, user, on, today)
            new = labels.new_words(s, user.id, [said])
            row = _new(s, user.id, by, date=on, notes=notes, details=details.dump(said), **values)
            week = trends.first_workout_line(s, user.id, on, today) if first_of_week else ""
        line = common.said_after(climb_words(common.row_dict(row), today), details.load(row.details), users.units_for(user))
        out = {"kind": "climb", "id": row.id, "duplicate": first is not None,
               "entry": common.with_details(common.row_dict(row), row.details), "summary": line + week,
               "links": {"day": links.page("day", date=on)}}
        if first is not None:
            out |= {"summary": f"Already logged: {line}{common.note_left_out([(key, notes)], [(key, row.notes)])}",
                    "note": common.duplicate_note("climb")}
        return labels.told(out, new)


def _window(start, end):
    if type(start) is not date or type(end) is not date or not 0 <= (end - start).days < 366:
        raise ValueError("Choose a date range of up to 366 days.")


def _permitted(s, user, *, for_assistant):
    return (user is not None and user.status == "active" and user.delete_started_at is None
            and (consent.can_share(user, s) if for_assistant else consent.can_log(user, s)))


def _rows(s, statement):
    rows = s.execute(statement.limit(_MAX_ROWS + 1)).all()
    if len(rows) > _MAX_ROWS:
        raise ValueError("Choose a shorter date range.")
    return rows


def record_climb(user_id, *, on, scale, grade, attempts, completed, key, approved=False):
    """A climb the person approved, through the one write transaction: the key is a receipt there, a repeat with the
    same climb returns the first answer, and one with another climb is a conflict."""
    if approved is not True:
        return {"status": "confirmation_required"}
    entry = Climb(on, scale, grade, attempts, completed)
    if type(on) is not date or _attempts(attempts)[1] is not None or any(
            len(text) > most for text, most in zip((scale, grade), CLIMB_TEXT.values())):
        raise ValueError("Invalid climbing record.")
    if not isinstance(key, str) or not key.strip() or len(key) > 64:
        raise ValueError("A valid request key is required.")
    values = dict(scale=scale, grade=grade, attempts=attempts, completed=completed)

    def work():
        s = db.transaction.get()
        common.lock_user(s, user_id)
        limited = common.check_write_limit(s, user_id)
        if limited:
            return limited
        # The page writes no call-log row for a new climb, so the climbs made in the window are counted here.
        since = db.utcnow() - timedelta(minutes=common.WRITE_WINDOW_MINUTES)
        recent = s.scalar(select(func.count()).select_from(ActivityClimb).where(ActivityClimb.user_id == user_id,
                                                                                ActivityClimb.created_at > since))
        if recent >= common.WRITE_LIMIT:
            return common.too_many_writes(recent + 1, common.WRITE_WINDOW_MINUTES)
        return {"status": "recorded", "id": _new(s, user_id, "web", notes="", date=on, **values).id}

    result = weight.atomic(user_id, "record_climb", key, dict(date=on.isoformat(), **values), work, by="web")
    if result.get("error") == "key_reused":
        return {"status": "key_conflict"}
    if result.get("error") in ("consent_required", "not_allowed"):
        return {"status": "not_allowed"}
    if result.get("error") == "already_done":
        return {"status": "recorded"}
    if "error" in result or "errors" in result:
        raise ValueError("Invalid climbing record.")
    return result


def climb_history(user_id, *, start, end, scale=None, for_assistant=True):
    _window(start, end)
    with db.new_session() as s:
        if not _permitted(s, s.get(User, user_id), for_assistant=for_assistant):
            return {"status": "not_allowed"}
        climbs = ActivityClimb
        query = select(climbs.date, climbs.scale, climbs.grade, climbs.attempts, climbs.completed).where(
            climbs.user_id == user_id, climbs.date.between(start, end), climbs.deleted_at.is_(None))
        if scale is not None:
            query = query.where(climbs.scale == scale)
        entries = [Climb(r.date, r.scale, r.grade, r.attempts, r.completed) for r in _rows(s, query)]
    return climbing_progress(entries, start=start, end=end, scale=scale)


def climbs_over_time(s, user_id, first, last, scale=None) -> list[tuple]:
    """Every climb from first to last, either end None for open, counted in the query: (date, scale, grade, climbs,
    completed) for each scale and grade of each day, oldest first. So no limit on days or rows is needed. scale: that
    scale alone, by the person's own text. Grades have no order Spotter knows. The caller has checked who reads."""
    c = ActivityClimb
    query = select(c.date, c.scale, c.grade, func.count(), func.sum(case((c.completed.is_(True), 1), else_=0))).where(
        c.user_id == user_id, c.deleted_at.is_(None))
    if first is not None:
        query = query.where(c.date >= first)
    if last is not None:
        query = query.where(c.date <= last)
    if scale is not None:
        query = query.where(c.scale == scale)
    return [tuple(row) for row in s.execute(query.group_by(c.date, c.scale, c.grade).order_by(c.date, c.scale, c.grade))]


def repeat_food_history(user_id, *, name, start, end, confirmed_food_id=None, amount=None,
                        unit=None, for_assistant=True):
    _window(start, end)
    if not isinstance(name, str) or not name.strip() or len(name) > 128:
        raise ValueError("Supply the exact saved-food name.")
    with db.new_session() as s:
        if not _permitted(s, s.get(User, user_id), for_assistant=for_assistant):
            return {"status": "not_allowed"}
        query = select(
            FoodEntry.date, FoodEntry.saved_food_id, SavedFood.name, FoodEntry.servings,
            FoodEntry.kcal, FoodEntry.source, FoodEntry.estimated
        ).join(SavedFood, and_(
            SavedFood.id == FoodEntry.saved_food_id, SavedFood.user_id == FoodEntry.user_id,
        )).where(
            FoodEntry.user_id == user_id, FoodEntry.date.between(start, end),
            FoodEntry.deleted_at.is_(None), SavedFood.deleted_at.is_(None),
            SavedFood.name_key == " ".join(name.split()).casefold(), FoodEntry.servings > 0,
        )
        entries = [
            FoodLog(r.date, str(r.saved_food_id), r.name, None, Decimal(str(r.servings)),
                    "servings", Decimal(str(r.kcal)), r.source, r.estimated)
            for r in _rows(s, query)
        ]
    return repeat_food(entries, name=name, confirmed_food_id=None if confirmed_food_id is None
                       else str(confirmed_food_id), amount=amount, unit=unit)
