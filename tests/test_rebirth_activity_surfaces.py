"""Stages 4 and 5 on the surfaces: lift sessions, cardio, climbs, food entries and saved foods on the switched stores,
through MCP log, get_log, edit_entry, delete_entry, restore_entry, save_food, find_food and record_precision, and
through the day page, the edit and delete pages, Foods, the climbing page and the delete-account counts.

Only with the activity and food stores switched. With every writer unset, and with weight alone switched, the
published tool list carries none of the switched words. Synthetic data only; no network; in-process clients only.
"""

import json
import re
from datetime import date

import jsonschema
import pytest
from sqlalchemy import func, select

from app import config, db, exercises, fitness_store, guide as guides, services
from app.services import context_activity
from tests.conftest import claims, rpc, settings, sign
from tests.test_rebirth_food import DAY, FLOORS, WRITERS, YESTERDAY, _migrated, _switch, switched  # noqa: F401
from tests.test_rebirth_measure_surfaces import weight_only  # noqa: F401 - fixtures
from tests.test_web import only_user, post, seam, sign_in, web_client  # noqa: F401 - fixtures

KEY = re.compile(r'<input type="hidden" name="key" value="([^"]*)">')
REVISION = re.compile(r'<input type="hidden" name="revision" value="(\d+)">')
CHANGED = "changed since this page was drawn"
# Words only the switched activity and food surfaces publish.
SWITCHED_WORDS = ("carry a revision too", "Or climb.", "a set sent again is written once",
                  "Cardio takes details.occurred_at", "send that with the next change", "A climb's grade",
                  "NumberedPartIn", "ActivityLogSession", "CardioEntryOut", "RevisedSavedFood")


@pytest.fixture
def site(switched, web_client):
    """A signed-in page client on the switched stores, the account's MCP token, its id and the options, to open a
    second client on the same record."""
    options, _ = switched
    client = web_client(**options)
    sign_in(client)
    user = only_user()
    assert "error" not in services.update_settings(user.id, {"time_zone": "UTC"}, "web")
    return client, sign(claims(sub=user.subject), seed=False), user.id, options


def listed(client, token) -> dict:
    r = rpc(client, "tools/list", {}, token=token)
    assert r.status_code == 200
    return {t["name"]: t for t in r.json()["result"]["tools"]}


def call(client, token, function, **arguments):
    """One MCP tool call through the app's own endpoint: its structured answer, after checking the text answer is the
    same JSON and an answer that is not a refusal fits the function's published result schema."""
    r = rpc(client, "tools/call", {"name": function, "arguments": arguments}, token=token)
    assert r.status_code == 200, r.text[-400:]
    result = r.json()["result"]
    structured = result["structuredContent"]
    assert json.loads(result["content"][0]["text"]) == structured
    assert bool(result.get("isError")) == ("error" in structured), result
    schema = listed(client, token)[function].get("outputSchema")
    if schema is not None and "error" not in structured:
        jsonschema.validate(structured, schema)
    return structured


def lifted(*sets):
    return [{"movement": name, "weight_kg": kg, "reps": reps} for name, kg, reps in sets]


def count(model, uid):
    with db.session_scope() as s:
        return s.scalar(select(func.count()).select_from(model).where(model.user_id == uid))


def page_of(client, path):
    r = client.get(path)
    assert r.status_code == 200, (path, r.status_code)
    return r.text


# ---------------------------------------------------------------- the published shapes

def test_switched_shapes_publish_revisions_numbered_sets_and_a_cardio_time(site):
    client, token, _, _ = site
    tools = listed(client, token)
    assert "set_number" in tools["log"]["inputSchema"]["$defs"]["NumberedPartIn"]["properties"]
    defs = tools["get_log"]["outputSchema"]["$defs"]
    assert {"revision", "zone", "occurred_at", "original_time"} <= set(defs["ActivityLogSession"]["properties"])
    assert "revision" in defs["CardioEntryOut"]["required"]
    assert "revision" in defs["RevisedLogFoodEntry"]["required"]
    assert "revision" in tools["save_food"]["outputSchema"]["$defs"]["RevisedSavedFood"]["required"]
    assert "revision" in tools["find_food"]["outputSchema"]["$defs"]["RevisedSavedFoodHit"]["required"]
    for name in ("edit_entry", "delete_entry", "restore_entry"):
        assert "revision" in tools[name]["inputSchema"]["properties"]
        assert "carry a revision too" in tools[name]["description"]
        assert "Or climb." in tools[name]["inputSchema"]["properties"]["kind"]["description"]
    assert {"scale", "grade", "attempts", "completed"} <= set(tools["edit_entry"]["inputSchema"]["properties"])
    for words in SWITCHED_WORDS[:6]:
        assert words in json.dumps(tools), words
    lifts = call(client, token, "guide", topic="lifts")
    assert "session_id" in lifts["details"]["properties"] and "set_number" in lifts["parts"]["fields"]
    assert "occurred_at" in call(client, token, "guide", topic="cardio")["details"]["properties"]
    assert "session_id" in guides.answer({"topic": "lifts"}, True, activities=True)["details"]["properties"]


@pytest.mark.old_side
def test_with_every_writer_unset_the_list_carries_none_of_the_switched_words(web_client):
    client = web_client()
    sign_in(client)
    token = sign(claims(sub=only_user().subject), seed=False)
    text = json.dumps(list(listed(client, token).values()))
    for words in SWITCHED_WORDS:
        assert words not in text, words
    assert '"revision"' not in text and '"grade"' not in text
    assert "session_id" not in call(client, token, "guide", topic="lifts")["details"]["properties"]
    assert "occurred_at" not in call(client, token, "guide", topic="cardio")["details"]["properties"]


def test_with_weight_alone_the_list_carries_none_of_the_switched_words(weight_only, web_client):
    client = web_client(**weight_only)
    sign_in(client)
    token = sign(claims(sub=only_user().subject), seed=False)
    text = json.dumps(list(listed(client, token).values()))
    for words in SWITCHED_WORDS:
        assert words not in text, words
    assert "Current revision of the weigh-in." in text
    numbered = [{**lifted(("Deadlift", 100, 5))[0], "set_number": 1}]
    assert call(client, token, "log", kind="lifts", parts=numbered)["error"] == "invalid_field"
    timed = call(client, token, "log", kind="cardio", parts=[{"movement": "Outdoor Run", "minutes": 30}],
                 details={"occurred_at": f"{DAY}T07:10:00Z"})
    assert timed["error"] == "invalid_field"
    first = call(client, token, "log", kind="lifts", parts=lifted(("Deadlift", 100, 5)))
    joined = call(client, token, "log", kind="lifts", parts=lifted(("Deadlift", 105, 5)),
                  details={"session_id": first["id"]})
    assert joined["error"] == "invalid_field" and "session_id" in joined["message"]


@pytest.fixture
def activities_only(tmp_path, web_client, monkeypatch):
    """Activities switched and food not: a signed-in client and its token."""
    previous = config.get_settings()
    url = _migrated(tmp_path, "activity-only.db")
    _switch(url, food=False)
    options = dict(database_url=url, rebuild_enabled=True, **{**WRITERS, "food_writer": None})
    config.use_settings(settings(**options))
    with db.session_scope() as s:
        exercises.sync(s)
    try:
        client = web_client(**options)
        sign_in(client)
        user = only_user()
        services.update_settings(user.id, {"time_zone": "UTC"}, "web")
        yield client, sign(claims(sub=user.subject), seed=False)
    finally:
        db.dispose()
        config.use_settings(previous)


def test_activities_switch_on_their_own_and_food_keeps_its_shapes(activities_only):
    client, token = activities_only
    assert fitness_store.active("activity") and not fitness_store.active("food")
    text = json.dumps(list(listed(client, token).values()))
    assert "ActivityLogSession" in text and "Lift sessions, cardio and climbs carry a revision too" in text
    assert "RevisedSavedFood" not in text and "RevisedLogFoodEntry" not in text
    food = call(client, token, "save_food", name="Roti", serving_label="1 roti", kcal_per_serving=120)["food"]
    assert "revision" not in food
    listing = page_of(client, "/foods")
    assert REVISION.search(listing) is None
    assert post(client, f"/foods/{food['id']}/delete").status_code == 303


# ---------------------------------------------------------------- lift sessions

def test_a_session_continued_by_a_second_client_with_a_numbered_set(site, web_client):
    client, token, uid, options = site
    first = call(client, token, "log", kind="lifts", parts=lifted(("Deadlift", 100, 5)))
    assert "error" not in first, first
    session = first["session"]
    assert first["id"] > 900 and session["revision"] == 1 and session["zone"] == "UTC"
    other = web_client(**options)  # another chat, on another connection
    numbered = dict(kind="lifts", details={"session_id": first["id"]},
                    parts=[{**lifted(("Deadlift", 105, 5))[0], "set_number": 2}])
    second = call(other, token, "log", **numbered)
    assert second["id"] == first["id"] and second["duplicate"] is False
    again = call(other, token, "log", **numbered)  # the reply was lost: the same set, sent again
    assert again["duplicate"] is True
    conflict = call(other, token, "log", **{**numbered, "parts": [{**numbered["parts"][0], "weight_kg": 120}]})
    assert conflict["error"] == "set_reference_conflict"
    sets = call(client, token, "get_log", date=DAY)["days"][0]["sessions"][0]["sets"]
    assert [(s["set_number"], s["weight_kg"]) for s in sets] == [(1, 100), (2, 105)]
    assert count(fitness_store.ActivitySet, uid) == 2


def test_record_precision_reaches_the_same_service_as_log(site):
    client, token, uid, _ = site
    first = call(client, token, "log", kind="lifts", parts=lifted(("Deadlift", 100, 5)))
    by_log = call(client, token, "log", kind="lifts", details={"session_id": first["id"]},
                  parts=[{**lifted(("Deadlift", 105, 5))[0], "set_number": 2}])
    sent = dict(kind="set", on=DAY, exercise="Deadlift", session_id=first["id"], set_number=2, reps=5, kg=105)
    by_precision = call(client, token, "record_precision", key="precision-retry-01", **sent)
    assert by_precision["id"] == by_log["id"] and by_precision["duplicate"] is True
    assert by_precision["session"]["sets"] == by_log["session"]["sets"]
    third = dict(sent, set_number=3, kg=110)
    once = call(client, token, "record_precision", key="precision-retry-02", **third)
    retried = call(client, token, "record_precision", key="precision-retry-02", **third)  # a keyed retry
    assert once["duplicate"] is False and retried["id"] == once["id"]
    assert count(fitness_store.ActivitySet, uid) == 3


def test_a_keyed_log_retry_writes_one_set(site):
    client, token, uid, _ = site
    sent = dict(kind="lifts", key="lift-retry-key-01", parts=lifted(("Bench Press", 60, 8)))
    once = call(client, token, "log", **sent)
    assert "error" not in once, once
    assert call(client, token, "log", **sent) == once
    assert count(fitness_store.ActivitySet, uid) == 1


def test_a_whole_session_edit_with_its_revision_a_stale_one_and_undo(site):
    client, token, uid, _ = site
    item = call(client, token, "log", kind="lifts", parts=lifted(("Deadlift", 100, 5), ("Deadlift", 110, 3)))["id"]
    edit = call(client, token, "edit_entry", kind="lift_session", entry_id=item, revision=1,
                sets=[{"exercise": "Deadlift", "weight_kg": 140, "reps": 1}])
    assert edit["after"]["revision"] == 2 and len(edit["after"]["sets"]) == 1
    stale = call(client, token, "edit_entry", kind="lift_session", entry_id=item, revision=1, notes="late")
    assert stale["error"] == "stale_revision"
    undone = call(client, token, "restore_entry", kind="lift_session", entry_id=item, undo_edit=True, revision=2)
    assert undone["entry"]["revision"] == 3 and len(undone["entry"]["sets"]) == 2
    html = page_of(client, f"/day/{DAY}")
    assert f'action="/entries/lift_session/{item}/delete"' in html
    assert '<input type="hidden" name="revision" value="3">' in html
    old = post(client, f"/entries/lift_session/{item}/delete", revision="2")
    assert old.status_code == 409 and CHANGED in old.text
    assert post(client, f"/entries/lift_session/{item}/delete", revision="3").status_code == 303
    assert call(client, token, "get_log", date=DAY)["days"][0]["sessions"] == []
    assert post(client, f"/entries/lift_session/{item}/restore", revision="4").status_code == 303  # the Undo strip
    assert call(client, token, "get_log", date=DAY)["days"][0]["sessions"][0]["revision"] == 5


def test_the_session_edit_page_sends_its_revision(site):
    client, token, uid, _ = site
    item = call(client, token, "log", kind="lifts", parts=lifted(("Deadlift", 100, 5)))["id"]
    form = page_of(client, f"/entries/lift_session/{item}/edit")
    assert REVISION.search(form).group(1) == "1"
    missing = post(client, f"/entries/lift_session/{item}/edit", date=DAY, notes="heavy")
    assert missing.status_code == 409 and CHANGED in missing.text
    assert post(client, f"/entries/lift_session/{item}/edit", date=DAY, notes="heavy", revision="1").status_code == 303
    stale = post(client, f"/entries/lift_session/{item}/edit", date=DAY, notes="heavier", revision="1")
    assert stale.status_code == 409 and CHANGED in stale.text
    session = call(client, token, "get_log", date=DAY)["days"][0]["sessions"][0]
    assert session["notes"] == "heavy" and session["revision"] == 2


# ---------------------------------------------------------------- cardio

def test_cardio_with_its_time_on_the_page_and_in_get_log(site):
    client, token, uid, _ = site
    run = call(client, token, "log", kind="cardio", parts=[{"movement": "Outdoor Run", "minutes": 30,
                                                            "distance_km": 5}],
               details={"occurred_at": f"{DAY}T07:10:00Z"})
    assert "error" not in run, run
    entry = run["entry"]
    assert entry["occurred_at"] is not None and entry["revision"] == 1 and entry["id"] > 800
    day = call(client, token, "get_log", date=DAY)["days"][0]
    assert [(c["id"], c["revision"], c["occurred_at"]) for c in day["cardio"]] == [
        (entry["id"], 1, entry["occurred_at"])]
    wrong = call(client, token, "log", kind="cardio", parts=[{"movement": "Outdoor Run", "minutes": 20}],
                 details={"occurred_at": f"{YESTERDAY}T07:10:00Z"})
    assert wrong["error"] == "invalid_date"
    html = page_of(client, f"/day/{DAY}")
    assert f'action="/entries/cardio_entry/{entry["id"]}/delete"' in html
    assert REVISION.search(page_of(client, f"/entries/cardio_entry/{entry['id']}/edit")).group(1) == "1"
    edit = post(client, f"/entries/cardio_entry/{entry['id']}/edit", exercise="Outdoor Run", minutes="32",
                date=DAY, revision="1")
    assert edit.status_code == 303
    stale = call(client, token, "edit_entry", kind="cardio_entry", entry_id=entry["id"], minutes=33, revision=1)
    assert stale["error"] == "stale_revision"
    assert call(client, token, "get_log", date=DAY)["days"][0]["cardio"][0]["minutes"] == 32


# ---------------------------------------------------------------- food

def test_food_by_a_saved_food_then_edited_with_its_revision(site):
    client, token, uid, _ = site
    food = call(client, token, "save_food", name="Roti", serving_label="1 roti", kcal_per_serving=120)["food"]
    assert food["id"] > FLOORS["saved_food"] and food["revision"] == 1
    found = call(client, token, "find_food", query="roti")
    assert [(f["id"], f["revision"]) for f in found["saved"]] == [(food["id"], 1)]
    eaten = call(client, token, "log", kind="food", details={"entries": [{"saved_food_id": food["id"], "servings": 2}]})
    assert "error" not in eaten, eaten
    entry = eaten["entries"][0]
    assert entry["kcal"] == 240 and entry["revision"] == 1 and entry["id"] > FLOORS["food_entry"]
    day = call(client, token, "get_log", date=DAY)["days"][0]
    assert [(e["id"], e["revision"]) for rows in day["food"]["meals"].values() for e in rows] == [(entry["id"], 1)]
    assert f'action="/entries/food_entry/{entry["id"]}/delete"' in page_of(client, f"/day/{DAY}")
    edit = call(client, token, "edit_entry", kind="food_entry", entry_id=entry["id"], kcal=250, revision=1)
    assert edit["after"]["revision"] == 2 and edit["after"]["kcal"] == 250
    stale = call(client, token, "edit_entry", kind="food_entry", entry_id=entry["id"], meal="dinner", revision=1)
    assert stale["error"] == "stale_revision"
    old = post(client, f"/entries/food_entry/{entry['id']}/delete", revision="1")
    assert old.status_code == 409 and CHANGED in old.text
    assert post(client, f"/entries/food_entry/{entry['id']}/delete", revision="2").status_code == 303


def test_foods_page_sends_the_saved_foods_revision(site):
    client, token, uid, _ = site
    food = call(client, token, "save_food", name="Roti", serving_label="1 roti", kcal_per_serving=120)["food"]
    listing = page_of(client, "/foods")
    assert f'action="/foods/{food["id"]}/delete"' in listing and REVISION.search(listing).group(1) == "1"
    form = page_of(client, f"/foods/{food['id']}/edit")
    drawn = re.search(r'name="updated_at" value="([^"]*)"', form).group(1)
    assert REVISION.search(form).group(1) == "1"
    fields = dict(name="Roti", serving_label="1 roti", kcal_per_serving="130", updated_at=drawn)
    assert post(client, f"/foods/{food['id']}/edit", revision="1", **fields).status_code == 303
    again = post(client, f"/foods/{food['id']}/edit", revision="1", **{**fields, "kcal_per_serving": "140"})
    assert again.status_code == 409 and CHANGED in again.text
    stale = post(client, f"/foods/{food['id']}/delete", revision="1")
    assert stale.status_code == 409 and CHANGED in stale.text
    now = call(client, token, "find_food", query="roti")["saved"][0]
    assert now["kcal_per_serving"] == 130 and now["revision"] == 2
    assert post(client, f"/foods/{food['id']}/delete", revision="2").status_code == 303


# ---------------------------------------------------------------- climbs

def climb(uid, grade, *, key, attempts=3, on=date(2026, 12, 17)):
    made = context_activity.record_climb(uid, on=on, scale="V", grade=grade, attempts=attempts, completed=True,
                                         key=key, approved=True)
    assert made["status"] == "recorded", made
    return made["id"]


def climb_forms(html):
    return re.findall(r'<form method="post" action="/settings/climbing" class="stack climb">(.*?)</form>', html,
                      re.S)


def edit_fields(form_html, **changes):
    fields = dict(action="edit", id=re.search(r'name="id" value="(\d+)"', form_html).group(1),
                  revision=REVISION.search(form_html).group(1), date=DAY, scale="V", grade="V4", attempts="3",
                  completed="yes", key=KEY.search(form_html).group(1))
    return {**fields, **changes}


def test_the_climbing_page_lists_recent_climbs_with_an_edit_and_a_delete(site):
    client, token, uid, _ = site
    older = climb(uid, "V3", key="climb-key-a1", on=date(2026, 12, 16))
    newer = climb(uid, "V4", key="climb-key-a2")
    html = page_of(client, "/settings/climbing")
    assert html.index('action="/settings/climbing" class="card stack"') < html.index("Recent climbs")
    forms = climb_forms(html)
    assert [re.search(r'name="id" value="(\d+)"', f).group(1) for f in forms] == [str(newer), str(older)]
    for form in forms:
        assert form.index('name="csrf_token"') < form.index('name="id"')
        assert form.rstrip().endswith(KEY.search(form).group(0))  # the write key, last
        assert 'value="edit"' in form and 'value="delete"' in form
    assert "V4 (V), 3 attempts, completed" in html


def test_a_climb_edit_posted_twice_writes_once_and_a_stale_one_saves_nothing(site):
    client, token, uid, _ = site
    item = climb(uid, "V4", key="climb-key-b1")
    fields = edit_fields(climb_forms(page_of(client, "/settings/climbing"))[0], attempts="5")
    assert post(client, "/settings/climbing", **fields).status_code == 303
    assert post(client, "/settings/climbing", **fields).status_code == 303  # the same form, sent twice
    with db.session_scope() as s:
        row = s.get(fitness_store.ActivityClimb, item)
        assert (row.attempts, row.revision) == (5, 2)
    stale = post(client, "/settings/climbing", **{**fields, "attempts": "6", "key": "another-key-b2"})
    assert stale.status_code == 409 and CHANGED in stale.text
    with db.session_scope() as s:
        assert s.get(fitness_store.ActivityClimb, item).attempts == 5


def test_a_climbs_grade_and_scale_are_edited_from_the_page(site):
    client, token, uid, _ = site
    item = climb(uid, "V4", key="climb-key-b3")
    fields = edit_fields(climb_forms(page_of(client, "/settings/climbing"))[0], scale="Font", grade="6b")
    assert post(client, "/settings/climbing", **fields).status_code == 303
    with db.session_scope() as s:
        row = s.get(fitness_store.ActivityClimb, item)
        assert (row.scale, row.grade, row.revision) == ("Font", "6b", 2)


def test_a_bad_climb_edit_is_refused_and_writes_nothing(site):
    client, token, uid, _ = site
    item = climb(uid, "V4", key="climb-key-c1")
    form = climb_forms(page_of(client, "/settings/climbing"))[0]
    for n, bad in enumerate((dict(attempts="0"), dict(attempts="1_0"), dict(grade=""), dict(date="2027-01-01"))):
        r = post(client, "/settings/climbing", **edit_fields(form, key=f"bad-climb-{n}", **bad))
        assert r.status_code == 400 and "Check the date, grade and number of attempts" in r.text, bad
    with db.session_scope() as s:
        row = s.get(fitness_store.ActivityClimb, item)
        assert (row.attempts, row.grade, row.revision) == (3, "V4", 1)


def test_a_climb_post_without_its_csrf_token_is_refused(site):
    client, token, uid, _ = site
    item = climb(uid, "V4", key="climb-key-d1")
    form = climb_forms(page_of(client, "/settings/climbing"))[0]
    r = client.post("/settings/climbing", data=edit_fields(form, action="delete"))
    assert r.status_code == 403
    with db.session_scope() as s:
        assert s.get(fitness_store.ActivityClimb, item).deleted_at is None


def test_a_climb_is_deleted_from_the_page_and_restored_through_mcp(site):
    client, token, uid, _ = site
    item = climb(uid, "V4", key="climb-key-e1")
    fields = edit_fields(climb_forms(page_of(client, "/settings/climbing"))[0], action="delete")
    gone = post(client, "/settings/climbing", **fields)
    assert gone.status_code == 303 and gone.headers["location"].endswith("deleted=1")
    assert post(client, "/settings/climbing", **fields).status_code == 303  # the same form, sent twice
    html = page_of(client, "/settings/climbing?deleted=1")
    assert "Climb deleted." in html and climb_forms(html) == []
    back = call(client, token, "restore_entry", kind="climb", entry_id=item, revision=2)
    assert back["entry"]["revision"] == 3
    assert len(climb_forms(page_of(client, "/settings/climbing"))) == 1


def test_another_accounts_climb_is_not_found(site, make_user):
    client, token, uid, _ = site
    theirs = climb(make_user(time_zone="UTC").id, "V9", key="climb-key-f1")
    climb(uid, "V4", key="climb-key-f2")
    form = climb_forms(page_of(client, "/settings/climbing"))[0]
    for action in ("edit", "delete"):
        r = post(client, "/settings/climbing", **edit_fields(form, action=action, id=str(theirs), revision="1",
                                                             key=f"stranger-{action}"))
        assert r.status_code == 404, action
    assert 'name="grade" value="V9"' not in page_of(client, "/settings/climbing")  # the grade's own field
    assert client.get(f"/entries/climb/{theirs}/delete").status_code == 404
    with db.session_scope() as s:
        row = s.get(fitness_store.ActivityClimb, theirs)
        assert (row.deleted_at, row.revision, row.grade) == (None, 1, "V9")


def test_a_climb_delete_through_mcp_and_its_link_page(site):
    client, token, uid, _ = site
    item = climb(uid, "V4", key="climb-key-g1")
    preview = call(client, token, "delete_entry", kind="climb", entry_id=item, revision=1)
    assert "error" not in preview, preview
    path = f"/entries/climb/{item}/delete"
    assert preview["links"]["delete"].endswith(path)
    page = page_of(client, path)
    assert "V4 (V), 3 attempts, completed" in page and REVISION.search(page).group(1) == "1"
    assert "Your assistant can bring it back." in page and "Undo on the next page" not in page
    done = post(client, path, revision="1")
    assert done.status_code == 303 and done.headers["location"].startswith("/settings/climbing")
    with db.session_scope() as s:
        assert s.get(fitness_store.ActivityClimb, item).deleted_at is not None


def test_a_climb_edit_through_mcp(site):
    client, token, uid, _ = site
    item = climb(uid, "V4", key="climb-key-h1")
    edit = call(client, token, "edit_entry", kind="climb", entry_id=item, attempts=4, revision=1)
    assert edit["after"]["attempts"] == 4 and edit["after"]["revision"] == 2
    stale = call(client, token, "edit_entry", kind="climb", entry_id=item, grade="V5", revision=1)
    assert stale["error"] == "stale_revision"


# ---------------------------------------------------------------- the delete-account page

def test_the_delete_account_page_counts_the_switched_rows(site):
    client, token, uid, _ = site
    call(client, token, "log", kind="lifts", parts=lifted(("Deadlift", 100, 5), ("Deadlift", 105, 5)))
    call(client, token, "log", kind="cardio", parts=[{"movement": "Outdoor Run", "minutes": 30}])
    food = call(client, token, "save_food", name="Roti", serving_label="1 roti", kcal_per_serving=120)["food"]
    call(client, token, "log", kind="food", details={"entries": [{"saved_food_id": food["id"], "servings": 1}]})
    climb(uid, "V4", key="climb-key-i1")
    html = page_of(client, "/settings/delete")
    counts = dict(re.findall(r'<li class="entry-line"><span>([^<]+)</span><strong>([^<]+)</strong></li>', html))
    for label in ("Lift sessions", "Cardio sessions", "Food entries", "Saved foods", "Climbs"):
        assert counts.get(label) == "1", (label, counts)
