"""The one small question for a person who logs and never said what they work towards: they skipped the set-up, or never saw it.

It is one of the questions of services/asks.py, so it shares the one question a day, the 2 skips and the off switch. Never on the
day of their first entry or of the set-up they skipped: that day has asked enough.

question(s, user, today) -> Offer | None
    None for a person who has said it, in any of these ways: an answer to any question of the set-up, an open goal, or an aim
    they work towards, a private one too, of which nothing is told.

A pass is one the assistant told of. It says that the question was put to the person by update_settings with towards null, the
same that a skip in the set-up sends, and account.py hands it to asks.told. What they answer is kept as in the set-up: a goal or an
aim, then towards with its id."""
from datetime import date, datetime, time, timezone
from typing import NamedTuple

from sqlalchemy import func, select

from app import fitness_store, shape_store, users
from app.models import User
from app.services import memory, wants
from app.want_store import PersonWant

NAME = "towards"
ASKS = "What are you working towards? A line is enough, and it is fine to skip it."
HOW = ("They never said it, so ask it now, once: first send update_settings with towards null, which tells Spotter that you ask, then "
       "end this reply with the question, word for word. Leave both out only if they asked for no questions, are upset, or were asked "
       "this today: it comes another day. If they answer, keep it in their words, with set_goal: "
       "its number and date if they gave them, else as text. Then send update_settings with towards, such as [\"goal:3\"] or [\"note:12\"]. If they pass over it, "
       "say nothing of it. If they say not to ask such things, send update_settings with suggest_questions false.")


class Offer(NamedTuple):
    question: str
    how: str


def _said(s, user: User, today: date) -> bool:
    goal = fitness_store.PlanGoal
    return (any(row.answer for row in s.scalars(select(PersonWant).where(PersonWant.user_id == user.id, PersonWant.name.in_(wants.ASKED))))
            or s.scalar(select(goal.id).where(*fitness_store.goals_of(user.id, open_only=True)).limit(1)) is not None
            or any(note.kind == "aim" for note in memory.live(s, user.id, today)))


def _since_an_earlier_day(s, user: User, today: date) -> bool:
    """Whether their first entry, and a skip of the set-up when there was one, are of an earlier day by their own clock."""
    from app.services import account
    midnight = datetime.combine(today, time(), users.zone_for(user.time_zone)).astimezone(timezone.utc)
    logged = any(s.scalar(select(m.id).where(m.user_id == user.id, m.created_at < midnight).limit(1)) is not None
                 for m in (*account.ENTRIES.values(), fitness_store.ActivityClimb, shape_store.DayFact))
    skipped = s.scalar(select(func.max(PersonWant.at)).where(PersonWant.user_id == user.id, PersonWant.name == wants.TOWARDS))
    return logged and (skipped is None or skipped < midnight)


def question(s, user: User, today: date) -> Offer | None:
    return None if _said(s, user, today) or not _since_an_earlier_day(s, user, today) else Offer(ASKS, HOW)
