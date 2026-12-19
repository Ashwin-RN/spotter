from datetime import date, timedelta

from sqlalchemy import select

from app import fitness_store, users
from app.models import Exercise, LiftSession, LiftSet, Routine
from app.services import programs, routines


def compare_plan(s, user, exercise: str, today: date):
    Goal, Routine, Program = fitness_store.plans()
    LiftSession, LiftSet = fitness_store.lifts()
    program = programs.live_program(s, user.id)
    if program is None:
        return None
    zone = users.zone_for(user.time_zone)
    start = max(today - timedelta(days=83), program.start_on, program.updated_at.astimezone(zone).date())
    blocks = programs._stored(program)
    catalog = {row.name.casefold(): row for row in s.scalars(
        select(Routine).where(Routine.user_id == user.id, Routine.deleted_at.is_(None))
    )}
    eligible = {}
    for name, row in catalog.items():
        items = routines._stored(row)
        if any(item.get("exercise", "").casefold() == exercise.casefold() for item in items):
            eligible[name] = row.saved_on
    observed = []
    for offset in range(max(0, (today - start).days + 1)):
        day = start + timedelta(days=offset)
        name = programs._routine_on(blocks, program.start_on, day)
        if name is not None and name.casefold() in eligible and day >= eligible[name.casefold()]:
            observed.append(day)
    if not observed:
        return None
    done = set(s.scalars(select(LiftSession.date).join(LiftSet, LiftSet.session_id == LiftSession.id)
                         .join(Exercise, Exercise.id == LiftSet.exercise_id)
                         .where(LiftSession.user_id == user.id, LiftSession.deleted_at.is_(None),
                                LiftSession.date.in_(observed), Exercise.name == exercise).distinct()))
    return {"start": observed[0].isoformat(), "end": observed[-1].isoformat(),
            "planned": len(observed), "days_with_lift": len(done),
            "basis": "Current program only. A day counts if the named lift was logged, not all planned sets."}
