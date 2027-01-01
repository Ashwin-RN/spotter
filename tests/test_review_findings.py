"""What a review of b37f4b83 says goes wrong, one test a finding, by doing it as a person or an assistant would. Each says what is
right, so it is red while its finding is true. Every name and figure is made up. No network; in-process clients only."""
import re
from html import unescape

import pytest

from app import db, services
from app.fitness_store import ActivityCardio, ActivitySession, PlanGoal
from app.services import exercises_own
from app.thing_store import Thing
from tests.test_cards import chat, run  # noqa: F401 - chat is a fixture
from tests.test_food_holds import food_of, held
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_saved_food_holds import eat, save  # noqa: F401 - fixtures
from tests.test_taken import every, holds, send, take, total  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def goal(send, name="Zorbium", **sent) -> dict:  # noqa: F811
    return send("set_goal", amount_of=name, **sent)


def goals(uid) -> dict:
    """{id: (value, status, revision)} of the targets."""
    return {g.id: (g.target_value, g.status, g.revision) for g in every(PlanGoal, uid)}


def thing(uid, name) -> Thing:
    return next(one for one in every(Thing, uid) if one.name == name and one.deleted_at is None)


def amounts_now(send, at) -> list:  # noqa: F811
    return [value for value, *_ in held(send, at)]


def test_6_2_servings_for_1_double_the_iron_though_the_food_has_a_new_label(send, save, eat):  # noqa: F811
    at = ok(eat(save(holds=holds(4))["id"]))["ids"][0]
    save(holds=holds(7))
    out = ok(send("edit_entry", kind="food", entry_id=at, revision=food_of(send, at).revision, servings=2))
    assert amounts_now(send, at) == [8]


def test_9_a_target_of_a_deleted_thing_stays_ended(send):  # noqa: F811
    at = ok(goal(send, low="400 mg"))["id"]
    ok(goal(send, status="dropped"))
    gone = thing(send.uid, "Zorbium")
    ok(services.delete_entry(send.uid, "thing", gone.id, None, revision=gone.revision))  # as its delete page does
    assert every(Thing, send.uid)[0].deleted_at is not None
    out = send("set_goal", goal_id=at, revision=goals(send.uid)[at][2], status="open")
    assert goals(send.uid)[at][1] == "dropped"


def test_6b_each_amount_goes_by_itself_and_only_what_was_stated_of_the_whole_stays(send, save, eat):  # noqa: F811
    """The label's own goes by the count though the calories are another number by now, and what they stated of it all stays."""
    at = ok(eat(save(holds=holds(4))["id"], holds=holds(9, name="Quell", source="said")))["ids"][0]
    save(kcal_per_serving=500, holds=holds(4))
    out = ok(send("edit_entry", kind="food", entry_id=at, revision=food_of(send, at).revision, servings=2))
    assert sorted(amounts_now(send, at)) == [8, 9] and "Quell stayed as the person stated" in out["note"]


def sent_by_a_browser(html: str) -> dict:
    """What a browser posts of the edit form with nothing touched: a list with no choice marked sends its first."""
    form = re.search(r'<form class="stack" method="post" action="/entries.*?</form>', html, re.S)[0]
    tags = [dict(re.findall(r'([\w-]+)="([^"]*)"', tag)) for tag in re.findall(r"<input[^>]*>", form)]
    out = {tag["name"]: unescape(tag.get("value", "")) for tag in tags if "name" in tag}
    out |= {name: unescape(text) for name, text in re.findall(r'<textarea[^>]*name="([^"]+)"[^>]*>(.*?)</textarea>', form, re.S)}
    for name, options in re.findall(r'<select[^>]*name="([^"]+)"[^>]*>(.*?)</select>', form, re.S):
        marked = re.search(r'<option value="([^"]*)" selected', options) or re.search(r'<option value="([^"]*)"', options)
        out[name] = unescape(marked[1])
    return out


def test_n13b_saving_the_form_with_nothing_touched_changes_nothing(chat):  # noqa: F811
    ok(exercises_own.create(chat.uid, "Zorbo Paddle", kind="cardio"))
    chat.send(**run(5, 30, name="Zorbo Paddle"))
    [row] = every(ActivityCardio, chat.uid)
    address = f"/entries/cardio_entry/{row.id}/edit"
    chat.client.post(address, data=sent_by_a_browser(chat.client.get(address).text), follow_redirects=False)
    with db.new_session() as s:
        now = s.get(ActivityCardio, row.id)
        assert (now.exercise.name, now.revision) == ("Zorbo Paddle", row.revision)


@pytest.mark.parametrize("kind, name", [("cardio", "Zorbo Paddle"), ("lift", "Zorbo Carry"), ("cardio", "Outdoor Run")])
def test_n13_an_entry_keeps_their_own_exercise_when_something_else_is_edited_on_the_site(chat, kind, name):  # noqa: F811
    if name != "Outdoor Run":
        ok(exercises_own.create(chat.uid, name, kind=kind))
    chat.send(**(run(5, 30, name=name) if kind == "cardio" else chat.lifts(name, 50)))
    [row] = every(ActivityCardio if kind == "cardio" else ActivitySession, chat.uid)
    address = f"/entries/{'cardio_entry' if kind == 'cardio' else 'lift_session'}/{row.id}/edit"
    form = sent_by_a_browser(chat.client.get(address).text)
    form |= {"minutes": "45"} if kind == "cardio" else {"notes": "zorb"}
    posted = chat.client.post(address, data=form, follow_redirects=False)
    with db.new_session() as s:
        now = s.get(type(row), row.id)
        held_now = (now.exercise.name, now.minutes) if kind == "cardio" else (now.sets[0].exercise.name, now.notes)
    assert posted.status_code == 303 and held_now == (name, 45 if kind == "cardio" else "zorb")


def test_1_200_mg_of_a_200_mg_tablet_is_200_mg(send, take):  # noqa: F811
    ok(take("Zorbium", 1, form="tablet", holds=holds(200)))
    out = ok(take("Zorbium", 200, form="mg", more={"date": "yesterday"}))
    assert total(send.uid, out["id"])[0][0] == 200


def test_2_ending_a_target_by_its_id_leaves_every_other_one(send):  # noqa: F811
    a = ok(goal(send, "Zorbium", low="400 mg"))
    b = ok(goal(send, "Quell", low="30 mg"))
    ok(goal(send, "Zorbium", status="dropped"))
    ok(send("edit_entry", kind="thing", entry_id=thing(send.uid, "Zorbium").id, revision=thing(send.uid, "Zorbium").revision,
            details={"same_as": "Quell"}))
    before = goals(send.uid)
    out = send("set_goal", goal_id=a["id"], revision=before[a["id"]][2], status="dropped")
    assert goals(send.uid)[b["id"]] == before[b["id"]]


def test_4a_a_late_undo_does_not_take_the_place_of_a_newer_target(send):  # noqa: F811
    ok(goal(send, low="400 mg"))
    undo = ok(goal(send, low="500 mg"))["amount"]["undo"]
    at = ok(goal(send, low="600 mg"))["id"]
    out = send("set_goal", **undo)
    assert goals(send.uid)[at][0] == 600


def test_4b_an_undo_gives_back_the_exact_number(send):  # noqa: F811
    at = ok(goal(send, low="12.34 mg"))["id"]
    undo = ok(goal(send, low="20 mg"))["amount"]["undo"]
    ok(send("set_goal", **undo))
    assert goals(send.uid)[at][0] == 12.34
