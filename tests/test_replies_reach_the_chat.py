"""What the replies work out reaches the assistant: what a log means, a corrected amount of food, the daily target beside a goal of
body weight, and a question about what they work towards that was passed over. Each is asked for through the connector, since the
services under it are held by tests of their own. Synthetic data only; no network."""
from sqlalchemy import select

from app import db, services
from app.services import meaning, target_offer
from app.want_store import PersonWant
from tests.test_first_chat_gaps import call, lifts, ok, site, switched  # noqa: F401 - fixtures

from .test_web import seam, web_client  # noqa: F401 - fixtures


def test_a_log_says_what_it_means_for_a_call_of_one_and_for_several(site):
    client, token, uid, _ = site
    ok(call(client, token, "log", **lifts("Bench Press", kg=60, date="yesterday")))
    one = ok(call(client, token, "log", **lifts("Bench Press", kg=70)))
    assert one[meaning.WORTH_SAYING] and "Bench Press" in " ".join(one[meaning.WORTH_SAYING]), one
    several = ok(call(client, token, "log", items=[lifts("Back Squat", kg=100, date="yesterday"), lifts("Back Squat", kg=120)]))
    assert several[meaning.WORTH_SAYING], several


def test_an_amount_of_a_saved_food_is_corrected_by_its_servings_or_grams_alone(site):
    client, token, uid, _ = site
    food = ok(services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120, "grams_per_serving": 40},
                                 "claude"))
    held = ok(call(client, token, "log", kind="food", details={"entries": [{"saved_food_id": food["id"], "servings": 2}]}))
    entry = held["entries"][0]
    out = ok(call(client, token, "edit_entry", kind="food", entry_id=entry["id"], revision=entry["revision"], servings=3))
    assert out["after"]["kcal"] == 360
    ok(call(client, token, "edit_entry", items=[
        {"kind": "food", "entry_id": entry["id"], "revision": out["after"]["revision"], "grams": 40}]))
    [day] = ok(call(client, token, "get_log"))["days"]
    assert day["food"]["meals"] and day["food"]["total_kcal"] == 120, day["food"]


def test_a_goal_of_body_weight_brings_the_offer_of_a_daily_target(site, monkeypatch):
    client, token, uid, _ = site
    ok(call(client, token, "log", kind="bodyweight", details={"kg": 82}))
    seen = []
    monkeypatch.setattr(target_offer, "at_goal", lambda s, user, today: seen.append(user.id) or "The offer.")
    out = ok(call(client, token, "set_goal", kind="bodyweight", target_value=76, target_date="2027-06-30"))
    assert seen == [uid] and out["offer"] == "The offer."


def test_the_question_passed_over_is_kept_as_passed_over(site):
    client, token, uid, _ = site
    ok(call(client, token, "update_settings", towards=None))
    with db.new_session() as s:
        assert [(row.name, row.answer) for row in s.scalars(select(PersonWant).where(PersonWant.user_id == uid))] == [("towards", None)]


def test_an_answer_makes_one_offer_by_where_the_goal_stands(site):
    """At the figure already: a goal further on, and no daily target, though another goal is on its way. Still on the way: the
    daily target that leads there. A goal of which the words alone change brings none."""
    client, token, uid, _ = site
    ok(call(client, token, "log", kind="bodyweight", details={"kg": 82}))
    goal = {"kind": "bodyweight"}
    ahead = ok(call(client, token, "set_goal", **goal, target_value=76))
    assert "as your daily target?" in ahead["offer"] and "further on" not in ahead["offer"]
    there = ok(call(client, token, "set_goal", **goal, target_value=80, direction="up"))
    assert there["progress"]["status"] == "reached"
    assert "further on" in there["offer"] and "daily target" not in there["offer"]
    sent = {"goal_id": ahead["id"], "revision": ahead["goal"]["revision"]}
    renamed = ok(call(client, token, "set_goal", **sent, text="for the summer"))
    assert "offer" not in renamed
    nearer = ok(call(client, token, "set_goal", **{**sent, "revision": renamed["goal"]["revision"]}, target_value=78))
    assert "as your daily target?" in nearer["offer"]
    sent = {"goal_id": there["id"], "revision": there["goal"]["revision"]}
    further = ok(call(client, token, "set_goal", **sent, target_value=85))
    assert further["progress"]["status"] != "reached" and "as your daily target?" in further["offer"]


def test_what_is_whole_is_written_and_what_lacks_something_waits_for_it(site):
    """A walk with no minutes and an estimate with no portion hold up nothing else, and are sent alone once they are said. An item
    that is wrong still refuses the call, and so do several with none that can be written."""
    client, token, uid, _ = site
    walk = {"kind": "cardio", "parts": [{"movement": "walk"}]}
    rice = {"kind": "food", "details": {"entries": [{"description": "rice", "kcal": 200, "estimated": True}]}}
    out = ok(call(client, token, "log", items=[lifts("Back Squat", kg=100), walk, rice]))
    squat, walked, eaten = out["results"]
    assert squat["id"] and [row["waiting"] for row in (walked, eaten)] == [True, True] and "id" not in walked
    assert "minutes is missing" in walked["summary"] and "portion is missing" in eaten["summary"]
    assert "then send this item alone" in walked["note"] and "Nothing was" not in eaten["note"]
    assert "Not logged yet: Walk: minutes is missing." in out["summary"], out["summary"]
    walk["parts"][0]["minutes"] = 30
    assert ok(call(client, token, "log", items=[walk]))["results"][0]["id"]
    [day] = ok(call(client, token, "get_log"))["days"]
    assert len(day["sessions"]) == len(day["cardio"]) == 1 and not any(day["food"]["meals"].values())
    del walk["parts"][0]["minutes"]
    assert call(client, token, "log", items=[walk, rice])["error"] == "missing_field"
    wrong = call(client, token, "log", items=[{"kind": "bodyweight", "details": {"kg": 9000}}, lifts("Bench Press"), walk])
    assert [e["item"] for e in wrong["errors"]] == [0, 2], wrong  # each fault at once, what was left out too
    assert len(ok(call(client, token, "get_log"))["days"][0]["sessions"]) == 1


def test_a_correction_is_said_in_everyday_words(site):
    client, token, uid, _ = site
    eaten = ok(call(client, token, "log", kind="food", details={"entries": [
        {"description": "dal", "portion": "a bowl", "kcal": 300, "estimated": True, "protein_g": 48}]}))["entries"][0]
    ran = ok(call(client, token, "log", kind="cardio", parts=[{"movement": "run", "minutes": 30, "distance_km": 5}]))
    food = ok(call(client, token, "edit_entry", kind="food", entry_id=eaten["id"], revision=eaten["revision"], protein_g=36))
    assert "protein from 48 g to 36 g" in food["summary"], food["summary"]
    run = ok(call(client, token, "edit_entry", kind="cardio", entry_id=ran["id"], revision=1, avg_hr=140, distance_km=6))
    assert "distance from 5 km to 6 km" in run["summary"] and "heart rate set to 140 bpm" in run["summary"], run["summary"]
    assert "_" not in food["summary"] + run["summary"]
