from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import and_, case, func, insert, select

from app import db, fitness_store
from app.context_examples import Climb, FoodLog, climbing_progress, repeat_food
from app.context_models import climbs
from app.models import FoodEntry, SavedFood, User
from app.services import consent
from app.services.common import lock_user

_MAX_ROWS = 1000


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
    if approved is not True:
        return {"status": "confirmation_required"}
    entry = Climb(on, scale, grade, attempts, completed)
    if type(on) is not date or len(scale) > 32 or len(grade) > 24 or attempts > 1000:
        raise ValueError("Invalid climbing record.")
    if not isinstance(key, str) or not key.strip() or len(key) > 64:
        raise ValueError("A valid request key is required.")
    if fitness_store.active("activity"):
        return _record_switched(user_id, entry, key)
    with db.session_scope() as s:
        if not _permitted(s, lock_user(s, user_id), for_assistant=False):
            return {"status": "not_allowed"}
        prior = s.execute(
            select(climbs).where(climbs.c.user_id == user_id, climbs.c.request_key == key)
        ).one_or_none()
        if prior is not None:
            if Climb(prior.on_date, prior.scale, prior.grade, prior.attempts, prior.completed) != entry:
                return {"status": "key_conflict"}
            return {"status": "recorded", "id": prior.id}
        result = s.execute(insert(climbs).values(
            user_id=user_id, on_date=on, scale=scale, grade=grade, attempts=attempts,
            completed=completed, request_key=key,
        ))
        return {"status": "recorded", "id": result.inserted_primary_key[0]}


CLIMB_FIELDS = ("date", "scale", "grade", "attempts", "completed")


def _record_switched(user_id, entry, key):
    """A climb on the switched store, through the one write transaction: the key is a receipt there, a repeat with
    the same climb returns the first answer, and one with another climb is a conflict."""
    from app.services import common, weight
    sent = dict(date=entry.date.isoformat(), scale=entry.scale, grade=entry.grade, attempts=entry.attempts,
                completed=entry.completed)

    def work():
        s = db.transaction.get()
        user = lock_user(s, user_id)
        limited = common.check_write_limit(s, user_id)
        if limited:
            return limited
        # The page writes no call-log row for a new climb, so the climbs made in the window are counted here.
        made = fitness_store.climbs
        since = db.utcnow() - timedelta(minutes=common.WRITE_WINDOW_MINUTES)
        recent = s.scalar(select(func.count()).select_from(made).where(made.c.user_id == user_id,
                                                                       made.c.created_at > since))
        if recent >= common.WRITE_LIMIT:
            return common.too_many_writes(recent + 1, common.WRITE_WINDOW_MINUTES)
        row = fitness_store.ActivityClimb(user_id=user_id, logged_by="web", notes="", dedupe_key=common.dedupe_key(
            entry.date, entry.scale, entry.grade, entry.attempts, entry.completed), **{**sent, "date": entry.date})
        s.add(row)
        s.flush()
        return {"status": "recorded", "id": row.id}

    result = weight.atomic(user_id, "record_climb", key, sent, work, by="web")
    if result.get("error") == "key_reused":
        return {"status": "key_conflict"}
    if result.get("error") in ("consent_required", "not_allowed"):
        return {"status": "not_allowed"}
    if result.get("error") == "already_done":
        return {"status": "recorded"}
    if "error" in result or "errors" in result:
        raise ValueError("Invalid climbing record.")
    return result


def edit_climb(s, user, entry_id, changes, by, *, drawn_at=None):
    """edit_entry's half for a climb on the switched store: any of its five fields, checked as recording checks
    them, and its notes where a climb takes them, with the caller's revision when it has one."""
    from app import rules, users
    from app.services import common, weight
    if not weight._allowed(s, user, by):
        return weight._refused()
    row = common.owned(s, fitness_store.ActivityClimb, user.id, entry_id)
    if row is None:
        return common.not_found("climb")
    conflict = fitness_store.stale(row, changes.get("revision")) or common.entry_changed(row, drawn_at)
    if conflict:
        return conflict
    fields = {k: v for k, v in changes.items() if k != "revision"}
    can_change = (*CLIMB_FIELDS, "notes") if common.takes_notes("climb") else CLIMB_FIELDS
    if not fields or set(fields) - set(can_change):
        return rules.error("invalid_field", "A climb can change: " + ", ".join(can_change) + ".",
                           "Send one or more of those fields.")
    new = {f: getattr(row, f) for f in can_change}
    if "date" in fields:
        new["date"], problem = rules.changed_date(fields["date"], users.today_for(user), "climbs")
        if problem:
            return problem
    for field in ("scale", "grade"):
        if field in fields:
            new[field], problem = rules.required_text(fields[field], field, limit={"scale": 32, "grade": 24}[field])
            if problem:
                return problem
    for field in ("attempts", "completed"):
        if field in fields:
            new[field] = fields[field]
    if "notes" in fields:  # null or blank clears it
        new["notes"], problem = common.entry_notes(fields)
        if problem:
            return problem
    try:
        Climb(new["date"], new["scale"], new["grade"], new["attempts"], new["completed"])
        if len(new["scale"]) > 32 or len(new["grade"]) > 24 or new["attempts"] > 1000:
            raise ValueError
    except (ValueError, TypeError):
        return rules.error("invalid_field", "That is not a climb Spotter can keep.",
                           "Give a scale, a grade, 1 to 1,000 attempts and whether it was completed.")
    before = common.row_dict(row)
    changed = [f for f in can_change if getattr(row, f) != new[f]]
    if changed:
        common.keep_version(s, row, by)
        for field in changed:
            setattr(row, field, new[field])
        row.updated_at = db.utcnow()
        s.flush()
    from app import links
    return dict(kind="climb", id=row.id, changed=changed, before=before, after=common.row_dict(row),
                links={"day": links.page("day", date=row.date)},
                summary=("Climb: nothing changed." if not changed else "Climb changed: notes changed."
                         if "notes" in changed else "Climb changed."))


def climb_history(user_id, *, start, end, scale=None, for_assistant=True):
    _window(start, end)
    with db.new_session() as s:
        if not _permitted(s, s.get(User, user_id), for_assistant=for_assistant):
            return {"status": "not_allowed"}
        if fitness_store.active("activity"):
            new = fitness_store.climbs
            query = select(new.c.date.label("on_date"), new.c.scale, new.c.grade, new.c.attempts, new.c.completed
                           ).where(new.c.user_id == user_id, new.c.date.between(start, end),
                                   new.c.deleted_at.is_(None))
            if scale is not None:
                query = query.where(new.c.scale == scale)
        else:
            query = select(climbs).where(climbs.c.user_id == user_id, climbs.c.on_date.between(start, end))
            if scale is not None:
                query = query.where(climbs.c.scale == scale)
        entries = [Climb(r.on_date, r.scale, r.grade, r.attempts, r.completed) for r in _rows(s, query)]
    return climbing_progress(entries, start=start, end=end, scale=scale)


def climbs_over_time(s, user_id, first, last, scale=None) -> list[tuple]:
    """Every climb from first to last, either end None for open, counted in the query: (date, scale, grade, climbs,
    completed) for each scale and grade of each day, oldest first. So no limit on days or rows is needed. scale: that
    scale alone, by the person's own text. Grades have no order Spotter knows. The switched store alone; the caller has
    checked who reads."""
    c = fitness_store.climbs.c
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
    SavedFood, FoodEntry = fitness_store.foods()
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
