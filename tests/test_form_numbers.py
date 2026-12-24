"""Saving a form sends only what the person changed: a number is compared with the text the form drew, not with the
stored one, so an entry logged in another unit, or finer than the form's step, keeps its value and its unit."""

import pytest

from app import db, services, users, web
from app.models import User
from tests.test_pieces_exits import form_of
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import DAY, ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import post, seam, web_client  # noqa: F401 - fixtures

LOGGED = {  # kind: log's kind, its details in units and steps no form draws exactly
    "bodyweight, lb": ("bodyweight", "bodyweight", {"lb": 177}),
    "bodyweight, lb, a half": ("bodyweight", "bodyweight", {"lb": 176.5}),
    "bodyweight, kg": ("bodyweight", "bodyweight", {"kg": 80}),
    "waist": ("measurement", "measurement", {"kind": "waist", "value": 84.123}),
    "sleep": ("measurement", "measurement", {"kind": "sleep_hours", "value": 7.1667}),
    "food": ("food_entry", "food", {"entries": [{"description": "Dal", "kcal": 180, "protein_g": 10.1234,
                                                 "carbs_g": 20.5678, "fat_g": 3.3333}]}),
    "cardio, mi": ("cardio_entry", "cardio", {"exercise": "Outdoor Run", "minutes": 29.3333, "distance_mi": 3.1,
                                              "avg_hr": 150}),
    "cardio, mph": ("cardio_entry", "cardio", {"exercise": "Treadmill Run", "minutes": 30.125, "speed_mph": 6.2,
                                               "incline_pct": 1.55}),
}
MOVES = {"notes", "revision", "updated_at"}


def entry_of(uid, kind, entry_id):
    return services.get_entry(uid, kind, entry_id)["entry"]


@pytest.mark.parametrize("weight, distance", [("kg", "km"), ("lb", "mi")])
@pytest.mark.parametrize("logged", LOGGED)
def test_only_the_note_is_written_when_only_the_note_was_changed(site, logged, weight, distance):
    client, token, uid, _ = site
    kind, function, details = LOGGED[logged]
    ok(services.update_settings(uid, {"weight_unit": weight, "distance_unit": distance}, "web"))
    out = call(client, token, "log", kind=function, details=details)
    entry_id = out.get("id") or out["ids"][0]
    before = entry_of(uid, kind, entry_id)
    path = f"/entries/{kind}/{entry_id}/edit"
    drawn = form_of(client.get(path).text, path)
    sent = web.edit_changes(kind, before, {**drawn, "notes": "morning"}, users.units_for(_user(uid)))
    assert sent == {"notes": "morning"}
    r = post(client, path, **{**drawn, "notes": "morning"})
    assert r.status_code == 303, r.text[-300:]
    after = entry_of(uid, kind, entry_id)
    assert after["notes"] == "morning"
    assert {k: v for k, v in after.items() if k not in MOVES} == {k: v for k, v in before.items() if k not in MOVES}
    assert web.edit_changes(kind, before, drawn, users.units_for(_user(uid))) == {}  # an untouched form sends nothing


def _user(uid):
    with db.new_session() as s:
        return s.get(User, uid)


def test_a_changed_number_is_sent_and_the_others_are_not(site):
    client, token, uid, _ = site
    out = call(client, token, "log", kind="cardio", details={"exercise": "Outdoor Run", "minutes": 30, "distance_mi": 3.1})
    held = entry_of(uid, "cardio_entry", out["id"])
    drawn = {**web.edit_values("cardio_entry", held), "minutes": "31"}
    assert web.edit_changes("cardio_entry", held, drawn) == {"minutes": "31"}
    weighed = call(client, token, "log", kind="bodyweight", details={"lb": 177})
    held = entry_of(uid, "bodyweight", weighed["id"])
    drawn = web.edit_values("bodyweight", held)
    assert drawn["kg"] == "80.29"
    # drawn in kg, then the person chose lb: the old page is still read against what it drew
    lb = users.formatting.Units("lb", "mi")
    assert web.edit_changes("bodyweight", held, {**drawn, "kg": "80.29", "notes": "x"}, lb) == {"notes": "x"}
    assert web.edit_changes("bodyweight", held, {**drawn, "kg": "80.3", "notes": ""}, lb) == {"kg": "80.3"}
    assert web.edit_changes("bodyweight", held, {**drawn, "kg": "", "notes": ""}, lb) == {"kg": ""}
    assert web.edit_changes("bodyweight", held, {**drawn, "kg": "80.290", "notes": ""}) == {}


def test_a_saved_foods_edit_keeps_the_numbers_left_alone(site):
    client, token, uid, _ = site
    food = {"name": "Oats", "serving_label": "1 bowl", "kcal_per_serving": 151.256, "grams_per_serving": 40.1267}
    edited = web.food_edited(food, {**web.food_values(food), "serving_label": "1 big bowl"})
    assert edited == {"name": "Oats", "serving_label": "1 big bowl", "kcal_per_serving": 151.256,
                      "grams_per_serving": 40.1267}
    assert web.food_edited(food, {**web.food_values(food), "grams_per_serving": ""})["grams_per_serving"] == ""
    assert web.food_edited(food, {**web.food_values(food), "kcal_per_serving": "150"})["kcal_per_serving"] == "150"


def test_a_target_left_alone_is_not_sent(site):
    _, _, uid, _ = site
    user = _user(uid)
    user.target_cardio_minutes_per_week, user.protein_target_g = 150, 120.12345
    drawn = web.target_values(user)
    assert web.targets_from_form(drawn, user) == {}
    assert web.targets_from_form({**drawn, "protein_target_g": "121"}, user) == {"protein_target_g": "121"}
