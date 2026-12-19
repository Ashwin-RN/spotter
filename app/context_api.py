from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from app import db, users
from app.context_pilot import ContextRecord, plateau
from app.models import User
from app.services import athlete_context, consent, context_activity, context_plan, context_queries, context_timeline
from app.services import memory


def _date(value):
    return date.fromisoformat(value)


def _confirmed(value):
    return datetime.fromisoformat(value).date() if value else None


def _plateau_with_notes(user_id, exercise, recovery_gap, version):
    """The plateau review once notes have switched: the notes come whole from memory.relevant, on the same snapshot,
    in place of the pilot's cut list; with sharing off, none. version may carry guide's sha256: prefix."""
    if isinstance(version, str) and version.startswith("sha256:"):
        version = version[len("sha256:"):]
    with db.new_session() as snapshot:
        context_queries._snapshot(snapshot)
        found = memory.relevant(user_id, exercise=exercise, session=snapshot)
        notes = found if "error" not in found else None
        evidence = plateau(user_id, exercise, gap=recovery_gap, expected_version=version, session=snapshot)
        if "error" not in evidence:
            user = snapshot.get(User, user_id)
            evidence["evidence"]["plan"] = context_plan.compare_plan(
                snapshot, user, evidence["exercise"], users.today_for(user))
            evidence["context"] = notes["relevant"] if notes else []
            evidence["context_complete"] = notes["complete"] if notes else True
    with db.new_session() as fresh:
        if context_queries._may_share(fresh, user_id) is None:
            return {"error": "not_allowed", "message": "Sharing is no longer allowed."}
        if notes and notes["relevant"] and not memory.choices(fresh, user_id)["share"]:
            return {"error": "not_allowed", "message": "Context sharing was turned off. Retry without notes."}
    if "error" in evidence:
        return evidence
    return {"job": "plateau", "evidence": evidence}


def review(user_id, *, job, exercise=None, start=None, end=None, scale=None, food=None,
           food_id=None, servings=None, recovery_gap=None, version=None, kinds=(), limit=100, before=None):
    try:
        if job == "plateau":
            if not exercise:
                return {"error": "exercise_required", "message": "Name the lift to review."}
            if memory.active():
                return _plateau_with_notes(user_id, exercise, recovery_gap, version)
            with db.new_session() as snapshot:
                context_queries._snapshot(snapshot)
                rows = athlete_context.records_for_read(user_id, exercise, session=snapshot)
                mapping = {"body": "constraint", "device": "source", "intent": "intention", "priority": "aim"}
                context = tuple(
                    ContextRecord(user_id, mapping.get(row["kind"], row["kind"]),
                                  exercise if row.get("scope") not in (None, "*") else "all", row["text"],
                                  _confirmed(row.get("confirmed_at")), source_domain=row.get("source_domain"))
                    for row in rows
                )
                evidence = plateau(user_id, exercise, records=context, gap=recovery_gap,
                                   expected_version=version, session=snapshot)
                if "error" not in evidence:
                    user = snapshot.get(User, user_id)
                    evidence["evidence"]["plan"] = context_plan.compare_plan(
                        snapshot, user, evidence["exercise"], users.today_for(user))
            with db.new_session() as fresh:
                if context_queries._may_share(fresh, user_id) is None:
                    return {"error": "not_allowed", "message": "Sharing is no longer allowed."}
                if context and not memory.choices(fresh, user_id)["share"]:  # the pilot's table, read as it reads it
                    return {"error": "not_allowed", "message": "Context sharing was turned off. Retry without notes."}
        elif job == "climbing":
            evidence = context_activity.climb_history(user_id, start=_date(start), end=_date(end), scale=scale)
        elif job == "repeat_food":
            amount = Decimal(servings) if servings is not None else None
            evidence = context_activity.repeat_food_history(user_id, name=food, start=_date(start), end=_date(end),
                                                            confirmed_food_id=food_id, amount=amount,
                                                            unit="servings" if amount is not None else None)
        elif job == "timeline":
            evidence = context_timeline.read_timeline(user_id, start=_date(start), end=_date(end),
                                                      kinds=tuple(kinds), limit=limit, before=before)
        else:
            return {"error": "unknown_job", "message": "Choose a supported read job."}
    except athlete_context.ContextError:
        return {"error": "not_allowed", "message": "Your account does not allow this read."}
    except (ValueError, TypeError, InvalidOperation, OverflowError):
        return {"error": "invalid_context_query", "message": "Check the dates, activity, and requested fields."}
    if evidence.get("status") == "not_allowed":
        return {"error": "not_allowed", "message": "Your account does not allow this read."}
    if "error" in evidence:
        return evidence
    return {"job": job, "evidence": evidence}
