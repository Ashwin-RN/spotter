"""A target on a thing of the person's own, such as a mineral, a drink or a sauna: set by set_goal, and read wherever a target is
(app/services/targets.py). Every name and figure is made up. No network; in-process clients only."""
import json
from datetime import timedelta

import pytest

from app import db
from app.fitness_store import PlanGoal
from app.models import User
from app.services import targets, things
from app.thing_store import Thing
from tests.test_rebirth_activity_surfaces import page_of
from tests.test_rebirth_memory import DAY, raw, site, switched  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures

PAGES = (f"/day/{DAY}", "/progress", "/goals", "/routines", "/foods", "/settings", "/view", "/view?show=goals", "/view?show=trends")
READS = (("whoami", {}), ("read_log", {}), ("read_log", {"days": 7}), ("what_is_logged", {}), ("get_goals", {}), ("get_trends", {}),
         ("get_data", {"area": "food"}), ("get_figures", {"question": "how am I doing"}), ("get_figures", {"show": "goals"}))


@pytest.fixture
def send(site):  # noqa: F811
    http, token, uid, _ = site

    def sent(function: str, **arguments) -> dict:
        return json.loads(raw(http, token, function, **arguments))
    sent.uid, sent.page = uid, lambda path: page_of(http, path)
    return sent


def kept(uid: int, name: str, value: float, *, unit: str | None = "mg", direction: str = "up", days: int = 1, ago: int = 0) -> str:
    """A target put straight in the table, and its thing: its name in targets.every."""
    with db.session_scope() as s:
        thing, err = things.make(s, uid, name, things.SUBSTANCE if unit else things.OWN, unit)
        assert err is None, err
        thing.followed = things.IN_FOOD_TOO
        s.add(PlanGoal(user_id=uid, kind="amount", unit="own", thing_id=thing.id, start_value=0, start_date=DAY - timedelta(days=ago),
                       target_value=value, direction=direction, status="open", text="", details=json.dumps({"days": days}) if days > 1 else None))
        return things.id_of(thing)


def test_no_reader_asks_the_fixed_9_for_a_target_that_is_kept(send):
    named = kept(send.uid, "Zorbium", 400), kept(send.uid, "Sauna", 3, unit=None, days=7), kept(send.uid, "Yorbine", 14, direction="down")
    for path in PAGES:
        assert send.page(path), path
    for function, asked in READS:
        assert "error" not in send(function, **asked), (function, asked)
    assert send("whoami")["amounts"] == {"Zorbium": "400 mg of Zorbium a day or more", "Sauna": "3 × Sauna a week or more",
                                         "Yorbine": "14 mg of Yorbine a day or less"}
    with db.session_scope() as s:
        user = s.get(User, send.uid)
        assert set(named) <= set(targets.every(s, user)) and set(targets.now(s, user)) == set(named)
        assert targets.held(s, user, DAY).on(DAY).side(named[2]) == "or less"


def test_2_things_of_one_name_are_2_targets_and_neither_hides_the_other(send):
    with db.session_scope() as s:
        user = s.get(User, send.uid)
        targets.put(s, user, "water", 2000, "web")
    kept(send.uid, "water", 3, unit=None)
    assert send("whoami")["amounts"] == {"water": "2,000 ml of water a day or more, and 3 × water a day or more"}
