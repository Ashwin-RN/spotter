from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import and_, case, func, select

from app import db
from app.context_examples import Climb, FoodLog, climbing_progress, repeat_food
from app.fitness_store import ActivityClimb, FoodLog as FoodEntry, FoodSaved as SavedFood
from app.models import User
from app.services import common, consent, weight

_MAX_ROWS = 1000
CLIMB_FIELDS = ("date", "scale", "grade", "attempts", "completed", "details")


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
    if type(on) is not date or len(scale) > 32 or len(grade) > 24 or attempts > 1000:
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
        row = ActivityClimb(user_id=user_id, logged_by="web", notes="", date=on, **values,
                            dedupe_key=common.dedupe_key(on, scale, grade, attempts, completed))
        s.add(row)
        s.flush()
        return {"status": "recorded", "id": row.id}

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
