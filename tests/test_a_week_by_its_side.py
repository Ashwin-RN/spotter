"""A weekly target that changed its side since last week: each week goes by the side it had, and no number is to go where this week has met
it. Every name and figure is made up. No network; in-process clients only."""
from datetime import timedelta
from decimal import Decimal

import pytest

from app import db, users
from app.models import User
from app.services import review
from tests.test_a_pill_on_a_card import taken
from tests.test_cards import chat  # noqa: F401 - a fixture
from tests.test_rebirth_memory import person, site, switched  # noqa: F401 - fixtures
from tests.test_target_side import goal, held, later  # noqa: F401 - later is a fixture
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

# The side and the number last week, those of this one, what each week came to, and what is said of both.
TURNED = [("high", 1, "low", 1, 3, 2, "3 of 1", ""), ("high", 1, "low", 3, 3, 1, "3 of 1", "1 so far, 2 to go by Sunday"),
          ("low", 3, "high", 3, 1, 1, "1 of 3", "1 so far, 2 left")]


def said(chat, name, by_days) -> tuple[str, str]:  # noqa: F811
    with db.new_session() as s:
        user = s.get(User, chat.uid)
        miss = review._last_week(s, user, users.today_for(user), by_days, held(chat), name)
    return miss.line, miss.left


@pytest.mark.parametrize("was, one, now, other, last, this, logged, left", TURNED)
def test_a_target_of_the_app(chat, later, was, one, now, other, last, this, logged, left):  # noqa: F811
    goal(chat, "workouts", **{was: one})
    later(14)
    goal(chat, "workouts", **{now: other})
    with db.new_session() as s:
        today = users.today_for(s.get(User, chat.uid))
    monday = today - timedelta(days=today.weekday())
    done = {monday - timedelta(days=n + 1): Decimal(1) for n in range(last)} | {monday + timedelta(days=n): Decimal(1) for n in range(this)}
    line, more = said(chat, "workouts", {"workouts": done})
    assert line == f"Workouts last week: {logged} logged." and more == (f"This week: {left}." if left else "")


@pytest.mark.parametrize("was, one, now, other, last, this, logged, left", TURNED)
def test_a_target_of_a_thing_of_their_own(chat, later, was, one, now, other, last, this, logged, left):  # noqa: F811
    goal(chat, "Quell", **{was: f"{one} times a week"})
    later(14)
    goal(chat, "Quell", **{now: f"{other} times a week"})
    with db.new_session() as s:
        today = users.today_for(s.get(User, chat.uid))
    for count, n in ((last, 7), (this, 0)):
        chat.send(**taken("Quell", count, None, date=(today - timedelta(days=n)).isoformat()))
    name = next(name for name, target in held(chat).every.items() if target.thing)
    line, more = said(chat, name, {})
    assert logged.split(" ")[0] in line and " last week: " in line
    assert more.startswith(f"This week: {this}") and left.split(", ")[1] in more if left else more == ""
