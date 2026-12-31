"""An answer and a page ask the clock once: midnight may pass while they are made, and they are of the day they began on. No network;
in-process only."""
from datetime import timedelta

import pytest

from app import db, services, users, web
from app.models import User
from app.services import targets
from tests.test_pieces_areas import diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, ok, person  # noqa: F401 - fixtures


def words(uid) -> dict:
    with db.session_scope() as s:
        return targets.amounts(s, s.get(User, uid))


@pytest.mark.parametrize("read", [words, web._aims], ids=["the targets in an answer", "the targets of the Goals page"])
def test_midnight_between_two_looks_at_the_clock_changes_nothing(diary, monkeypatch, read):  # noqa: F811
    ok(services.update_settings(diary.uid, {"protein_target_g": 130}, "web"))
    still, real, asked = read(diary.uid), users.today_for, []
    assert still

    def moving(user, at=None):
        asked.append(1)
        return real(user, at) + timedelta(days=len(asked) > 1)
    monkeypatch.setattr(users, "today_for", moving)
    assert read(diary.uid) == still and len(asked) == 1
