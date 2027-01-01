"""Every drop-down of a signed-in form offers the person's own exercises beside Spotter's, and a form that shows an entry offers and marks
what the entry has, whatever became of it since. Every name is made up. No network; in-process clients only."""
import pytest
from sqlalchemy import select

from app import db, web
from app.fitness_store import ActivityCardio, PlanGoal
from app.models import Exercise
from app.services import exercises_own
from tests.test_cards import ago, chat, run  # noqa: F401 - chat is a fixture
from tests.test_pages_text import parse
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_review_findings import sent_by_a_browser
from tests.test_taken import every
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

MINE = {"Zorbo Paddle": ("cardio", None), "Zorbo Press": ("lift", "reps"), "Zorbo Carry": ("lift", "distance and time"),
        "Zorbo Hidden": ("cardio", None)}


@pytest.fixture
def mine(chat):  # noqa: F811
    for name, (kind, records) in MINE.items():
        ok(exercises_own.create(chat.uid, name, kind=kind, **({"records": records} if records else {})))
    chat.send(**run(5, 30, name="Zorbo Hidden"))  # one with nothing logged would be deleted
    ok(exercises_own.hide(chat.uid, "Zorbo Hidden"))
    return chat


def offers(chat, address: str, field: str) -> list[str]:  # noqa: F811
    return [o.attrs["value"] for one in parse(chat.client.get(address).text).find_all("select") if one.attrs["id"] == field
            for o in one.find_all("option") if o.attrs["value"]]


@pytest.mark.parametrize("address, field, own", [
    ("/day/{today}", "cardio-exercise", ["Zorbo Paddle"]), ("/goals?kind=cardio_best", "goal-exercise", ["Zorbo Paddle"]),
    ("/goals?kind=distance", "goal-exercise", ["Zorbo Paddle"]), ("/goals?kind=lift", "goal-exercise", ["Zorbo Press"]),
    ("/goals?kind=reps", "goal-exercise", ["Zorbo Press"]), ("/goals?kind=times_weight", "goal-exercise", ["Zorbo Press"])])
def test_a_form_offers_their_own_that_it_can_take_after_spotter_s(mine, address, field, own):
    names = offers(mine, address.format(today=ago(0)), field)
    assert names[-len(own):] == own and [n for n in names if n in MINE] == own and len(names) > len(own)


def test_a_goal_of_their_own_activity_is_set_from_the_form(mine):
    assert "Zorbo Paddle" in offers(mine, "/goals?kind=distance", "goal-exercise")
    page = parse(mine.client.get("/goals?kind=distance").text)
    form = next(f for f in page.find_all("form") if "goal-form" in (f.attrs.get("class") or ""))
    sent = {i.attrs["name"]: i.attrs.get("value", "") for i in form.find_all("input") if i.attrs.get("name")}
    posted = mine.client.post("/goals", data=sent | {"exercise": "Zorbo Paddle", "distance_km": "9"}, follow_redirects=False)
    assert posted.status_code == 303, posted.text[-2000:]
    with db.new_session() as s:
        assert s.scalars(select(PlanGoal).where(PlanGoal.user_id == mine.uid)).one().exercise.name == "Zorbo Paddle"


@pytest.mark.parametrize("gone", ["hidden", "off the list"])
def test_an_entry_keeps_an_activity_that_was_taken_off_the_list_since(chat, gone):  # noqa: F811
    name = "Zorbo Paddle" if gone == "hidden" else "Outdoor Run"
    if gone == "hidden":
        ok(exercises_own.create(chat.uid, name, kind="cardio"))
    chat.send(**run(5, 30, name=name))
    [row] = every(ActivityCardio, chat.uid)
    if gone == "hidden":
        ok(exercises_own.hide(chat.uid, name))
    else:
        with db.session_scope() as s:
            s.scalar(select(Exercise).where(Exercise.name == name)).retired = True
    address = f"/entries/cardio_entry/{row.id}/edit"
    drawn = sent_by_a_browser(chat.client.get(address).text)
    assert drawn["exercise"] == name
    refused = chat.client.post(address, data=drawn | {"exercise": "Treadmill Run", "minutes": "none"})
    assert refused.status_code == 400 and f'value="{name}"' in refused.text  # still there to go back to
    assert chat.client.post(address, data=drawn | {"minutes": "45"}, follow_redirects=False).status_code == 303
    with db.new_session() as s:
        now = s.get(ActivityCardio, row.id)
        assert (now.exercise.name, now.minutes) == (name, 45)


def test_what_an_entry_has_is_offered_once():
    assert web.offered(["A", "B"], "B") == web.offered(["A", "B"]) == [("A", "A"), ("B", "B")]
    assert web.offered(["A"], "C") == [("A", "A"), ("C", "C")]
