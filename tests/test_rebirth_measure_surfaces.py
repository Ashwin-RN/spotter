"""Stage 3 on the surfaces: water and steps as ordered events through MCP log, edit_entry, delete_entry,
restore_entry, get_log and guide, and through the day page, its edit and delete pages and the delete-account counts.

Only with the measurement store switched on. With the flag off, and with weight alone switched, the published tool
list carries none of the switched words. Synthetic data only; no network; in-process clients only.
"""

import json
import re

from alembic import command
import pytest
from sqlalchemy import func, select

from app import config, db, exercises, formatting, measure_store, services, weight_store
from tests.conftest import alembic_config, claims, rpc, settings, sign
from tests.test_rebirth_measures import DAY, FLOOR, drink, live, measure, person, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, post, seam, session_of, sign_in, web_client  # noqa: F401 - fixtures

KEY = re.compile(r'<input type="hidden" name="key" value="([^"]*)">')
REVISION = re.compile(r'<input type="hidden" name="revision" value="(\d+)">')
# Words only the switched measurement surfaces publish.
SWITCHED_WORDS = ("details.mode increment", "increment", "revision of the weigh-in or measurement",
                  "Water and steps keep each event")


@pytest.fixture
def site(switched, web_client):
    """A signed-in page client on the switched store, the account's MCP token, and its id. One account: the page and
    MCP read the same record."""
    options, _ = switched
    client = web_client(**options)
    sign_in(client)
    user = only_user()
    assert "error" not in services.update_settings(user.id, {"time_zone": "UTC"}, "web")
    return client, sign(claims(sub=user.subject), seed=False), user.id


def call(client, token, name, **arguments):
    """One MCP tool call through the app's own endpoint: its structured answer, after checking the text answer is the
    same JSON."""
    r = rpc(client, "tools/call", {"name": name, "arguments": arguments}, token=token)
    assert r.status_code == 200, r.text[-400:]
    result = r.json()["result"]
    structured = result["structuredContent"]
    assert json.loads(result["content"][0]["text"]) == structured
    return structured


def tools(client, token) -> str:
    r = rpc(client, "tools/list", {}, token=token)
    assert r.status_code == 200
    return json.dumps(r.json()["result"]["tools"])


def log_line(client, token, kind):
    """The day's one line for the kind in MCP get_log."""
    log = call(client, token, "get_log", date=DAY)
    assert "error" not in log, log
    found = [m for d in log["days"] for m in d["measurements"] if m["kind"] == kind]
    assert len(found) == 1, found
    return found[0]


def shown(value, kind):
    return formatting.show(value, "ml" if kind == "water_ml" else "steps", page=True)


def day_page(client):
    r = client.get(f"/day/{DAY}")
    assert r.status_code == 200
    return r.text


def page_post(client, kind, value, **extra):
    return post(client, f"/day/{DAY}/measurement", kind=kind, value=str(value), **extra)


def edit_links(html):
    return set(map(int, re.findall(r'href="/entries/measurement/(\d+)/edit"', html)))


# ---------------------------------------------------------------- the plan's two cases, on both surfaces

def assert_agree(client, token, uid, kind, value, events):
    line = log_line(client, token, kind)
    assert line["value"] == value and len(line["events"]) == len(events)
    assert [(e["mode"], e["value"]) for e in line["events"]] == events
    assert all(e["revision"] == 1 and e["id"] > FLOOR for e in line["events"])
    assert line["revision"] == line["events"][-1]["revision"]
    assert services.get_log(uid, date=DAY)["days"][0]["measurements"][0]["value"] == value
    html = day_page(client)
    assert shown(value, kind) in html  # the day's total, as get_log gives it
    assert edit_links(html) == {e["id"] for e in line["events"]}  # each event with its own edit
    for e in line["events"]:
        assert f'action="/entries/measurement/{e["id"]}/delete"' in html


def test_water_through_mcp(site):
    client, token, uid = site
    steps = [(500, "increment", 500), (250, "increment", 750), (900, "total", 900), (100, "increment", 1000)]
    for amount, mode, total in steps:
        out = call(client, token, "log", kind="water", details={"value": amount, "mode": mode})
        assert "error" not in out, out
        assert out["day"] == {"date": DAY, "value": total, "events": steps.index((amount, mode, total)) + 1}
        event = out["measurement"]
        assert (event["mode"], event["revision"], event["original_value"], event["original_unit"]) == (
            mode, 1, str(amount), "ml")
    assert "1,000" in out["summary"]
    assert_agree(client, token, uid, "water_ml", 1000, [(m, a) for a, m, _ in steps])


def test_steps_through_mcp(site):
    client, token, uid = site
    assert call(client, token, "log", kind="steps", details={"value": 4000})["measurement"]["mode"] == "total"
    assert call(client, token, "log", kind="measurement", details={"kind": "steps", "value": 9000})["day"]["value"] == 9000
    last = call(client, token, "log", kind="steps", details={"value": 500, "mode": "increment"})
    assert last["day"] == {"date": DAY, "value": 9500, "events": 3}
    assert_agree(client, token, uid, "steps", 9500, [("total", 4000), ("total", 9000), ("increment", 500)])


def test_water_through_the_page(site):
    client, token, uid = site
    for value, mode in ((500, ""), (250, ""), (900, "total"), (100, "")):  # water's own choice adds
        r = page_post(client, "water_ml", value, mode=mode)
        assert r.status_code == 303, r.text[-600:]
    assert_agree(client, token, uid, "water_ml", 1000,
                 [("increment", 500), ("increment", 250), ("total", 900), ("increment", 100)])


def test_steps_through_the_page(site):
    client, token, uid = site
    for value, mode in ((4000, ""), (9000, ""), (500, "increment")):  # steps' own choice sets the total
        assert page_post(client, "steps", value, mode=mode).status_code == 303
    assert_agree(client, token, uid, "steps", 9500, [("total", 4000), ("total", 9000), ("increment", 500)])


def test_the_day_form_offers_the_choice_with_one_form_and_its_key_last(site):
    client, _, _ = site
    html = day_page(client)
    form = re.search(r'<form method="post" action="/day/[0-9-]+/measurement#add-measurement">.*?</form>', html, re.S)
    assert form, html[-800:]
    form = form.group(0)
    assert 'name="mode"' in form and "Add to the day" in form and "Set the day&#39;s total" in form
    assert re.search(r'<input type="hidden" name="key" value="[^"]+">\s*</form>$', form)
    assert form.index('name="csrf_token"') < form.index('name="mode"')


# ---------------------------------------------------------------- old clients, retries, revisions

def test_an_old_schema_call_with_no_mode_stays_a_total(site):
    client, token, uid = site
    call(client, token, "log", kind="water", details={"value": 500, "mode": "increment"})
    call(client, token, "log", kind="water", details={"value": 250, "mode": "increment"})
    out = call(client, token, "log", kind="measurement", details={"kind": "water_ml", "value": 600})
    assert out["measurement"]["mode"] == "total" and out["day"]["value"] == 600 and out["replaced"] is None
    assert len(live(uid, "water_ml")) == 3


def test_a_keyed_retry_of_a_drink_returns_the_same_answer_and_writes_once(site):
    client, token, uid = site
    sent = dict(kind="water", details={"value": 250, "mode": "increment"}, key="drink-key-0001")
    first = call(client, token, "log", **sent)
    assert "error" not in first
    assert call(client, token, "log", **sent) == first
    assert live(uid) == [("water_ml", "increment", 250)]
    other = call(client, token, "log", **{**sent, "details": {"value": 300, "mode": "increment"}})
    assert other["error"] == "key_reused" and len(live(uid)) == 1


def test_edit_with_a_stale_revision_is_refused_and_changes_nothing(site):
    client, token, uid = site
    call(client, token, "log", kind="water", details={"value": 500, "mode": "increment"})
    total = call(client, token, "log", kind="water", details={"value": 900, "mode": "total"})["id"]
    call(client, token, "log", kind="water", details={"value": 100, "mode": "increment"})
    edit = call(client, token, "edit_entry", kind="measurement", entry_id=total, value=800, revision=1)
    assert edit["after"]["revision"] == 2 and edit["day"] == {"date": DAY, "value": 900, "events": 3}
    stale = call(client, token, "edit_entry", kind="measurement", entry_id=total, value=700, revision=1)
    assert stale["error"] == "stale_revision"
    assert log_line(client, token, "water_ml")["value"] == 900


def test_delete_and_restore_through_mcp(site):
    client, token, uid = site
    assert "error" not in services.set_delete_in_chat(uid, True)
    for value, mode in ((500, "increment"), (250, "increment"), (900, "total"), (100, "increment")):
        out = call(client, token, "log", kind="water", details={"value": value, "mode": mode})
        if mode == "total":
            total = out["id"]
    preview = call(client, token, "delete_entry", kind="measurement", entry_id=total, revision=1)
    assert preview["deleted"] is False and preview["entry"]["revision"] == 1 and preview["confirm"]
    stale = call(client, token, "delete_entry", kind="measurement", entry_id=total, revision=2,
                 confirm=preview["confirm"])
    assert stale["error"] == "stale_revision"
    gone = call(client, token, "delete_entry", kind="measurement", entry_id=total, revision=1,
                confirm=preview["confirm"])
    assert gone["deleted"] is True
    assert log_line(client, token, "water_ml")["value"] == 850  # 500 + 250 + 100
    back = call(client, token, "restore_entry", kind="measurement", entry_id=total,
                revision=gone["entry"]["revision"])
    assert back["restored"] is True and back["day"] == {"date": DAY, "value": 1000, "events": 4}
    assert log_line(client, token, "water_ml")["value"] == 1000


def test_the_other_branches_validate_through_mcp(site):
    """Each answer the switched store gives on MCP holds to its published schema: a replacement and its swap back, a
    duplicate and a repeat, inches and a time, and a delete confirmed on a page."""
    client, token, uid = site
    old = call(client, token, "log", kind="waist", details={"value": 84})
    new = call(client, token, "log", kind="waist", details={"value": 83.5})
    assert new["replaced"]["id"] == old["id"] and new["replaced"]["mode"] == "total" and new["note"]
    back = call(client, token, "restore_entry", kind="measurement", entry_id=old["id"])
    assert back["restored"] and [r["id"] for r in back["replaced"]] == [new["id"]]
    assert back["day"] == {"date": DAY, "value": 84, "events": 1}
    first = call(client, token, "log", kind="water", details={"value": 250, "mode": "increment"})
    again = call(client, token, "log", kind="water", details={"value": 250, "mode": "increment"})
    assert again["duplicate"] is True and again["id"] == first["id"] and again["note"]
    repeat = call(client, token, "log", kind="water", details={"value": 250, "mode": "increment"}, allow_repeat=True)
    assert repeat["duplicate"] is False and repeat["day"]["value"] == 500
    inches = call(client, token, "log", kind="thigh", details={"value": 22, "unit": "in",
                                                               "occurred_at": DAY + "T07:30:00+00:00"})
    event = inches["measurement"]
    assert (event["value"], event["original_value"], event["original_unit"]) == (55.88, "22", "in")
    assert event["occurred_at"].startswith(DAY + "T07:30")
    preview = call(client, token, "delete_entry", kind="measurement", entry_id=repeat["id"])
    assert preview["deleted"] is False and preview["links"]["delete"] and preview["entry"]["revision"] == 1
    assert len(live(uid, "water_ml")) == 2


def test_undo_through_mcp_carries_the_day(site):
    client, token, uid = site
    item = call(client, token, "log", kind="steps", details={"value": 4000})["id"]
    call(client, token, "edit_entry", kind="measurement", entry_id=item, value=5000, revision=1)
    undone = call(client, token, "restore_entry", kind="measurement", entry_id=item, undo_edit=True, revision=2)
    assert undone["undone"] is True and undone["day"]["value"] == 4000


def test_guide_says_the_modes(site):
    client, token, _ = site
    answer = call(client, token, "guide", topic="measurement")
    assert {"mode", "unit", "occurred_at"} <= set(answer["details"]["properties"])
    assert "increment" in answer["how"] and "total" in answer["how"]
    water = call(client, token, "guide", topic="water")
    assert water == answer
    overview = call(client, token, "guide", topic="log")
    (line,) = [k for k in overview["kinds"] if k["kind"] == "measurement"]
    assert "mode" in line["details"]


def test_the_switched_schemas_publish_the_new_fields(site):
    client, token, _ = site
    listed = {t["name"]: t for t in json.loads(tools(client, token))}
    assert "details.mode increment" in listed["log"]["description"]
    assert "Water and steps keep each event" in listed["edit_entry"]["description"]
    assert "revision of the weigh-in or measurement" in json.dumps(listed["edit_entry"]["inputSchema"])
    for name in ("edit_entry", "delete_entry", "restore_entry"):
        assert "revision" in listed[name]["inputSchema"]["properties"]
    text = json.dumps(listed["get_log"]["outputSchema"])
    assert '"events"' in text and '"revision"' in text
    assert '"day"' in json.dumps(listed["edit_entry"]["outputSchema"])
    assert '"day"' in json.dumps(listed["restore_entry"]["outputSchema"])


# ---------------------------------------------------------------- the page's form contract

def test_a_post_without_the_csrf_token_is_refused_and_writes_nothing(site):
    client, _, uid = site
    r = client.post(f"/day/{DAY}/measurement", data={"kind": "water_ml", "value": "500", "mode": ""})
    assert r.status_code == 403 and live(uid) == []


def test_a_form_sent_twice_with_one_key_writes_once(site):
    client, _, uid = site
    key = KEY.search(day_page(client)).group(1)
    first = page_post(client, "water_ml", 500, mode="", key=key)
    second = page_post(client, "water_ml", 500, mode="", key=key)
    assert first.status_code == 303 and second.status_code == 303
    # The first answer again, marked saved: not a second write caught as a duplicate, which is marked unchanged.
    assert second.headers["location"] == first.headers["location"] and "unchanged" not in first.headers["location"]
    assert live(uid) == [("water_ml", "increment", 500)]


def test_a_stale_form_with_no_mode_posts_a_total(site):
    client, _, uid = site
    page_post(client, "water_ml", 500, mode="")
    assert page_post(client, "water_ml", 300).status_code == 303
    assert live(uid) == [("water_ml", "increment", 500), ("water_ml", "total", 300)]


@pytest.mark.parametrize("kind, value, mode, words", [
    ("water_ml", "500", "sip", "Choose Add to the day or Set the day&#39;s total"),
    ("water_ml", "abc", "", "That value was not saved"),
    ("waist", "84", "increment", "Choose Add to the day or Set the day&#39;s total"),
    ("steps", "12.5", "total", "That value was not saved"),
    ("water_ml", "0", "", "An amount to add must be more than 0."),
    ("water_ml", "20001", "total", "That value was not saved")])
def test_a_refused_post_says_why_and_writes_nothing(site, kind, value, mode, words):
    client, _, uid = site
    r = page_post(client, kind, value, mode=mode)
    assert r.status_code == 400, r.text[-400:]
    assert live(uid) == [] and words in r.text


def test_a_drink_past_the_day_s_range_says_so_and_writes_nothing(site):
    client, _, uid = site
    assert page_post(client, "water_ml", 19900, mode="total").status_code == 303
    r = page_post(client, "water_ml", 200, mode="")
    assert r.status_code == 400 and "That takes the day&#39;s water to 20,100" in r.text
    assert live(uid) == [("water_ml", "total", 19900)]


def test_the_edit_page_edits_one_event_and_a_stale_revision_changes_nothing(site):
    client, token, uid = site
    first = drink(uid, 500)["id"]
    drink(uid, 250)
    page = client.get(f"/entries/measurement/{first}/edit")
    assert page.status_code == 200 and REVISION.search(page.text).group(1) == "1"
    assert "adds to the day" in page.text
    updated = re.search(r'name="updated_at" value="([^"]+)"', page.text).group(1)
    form = dict(value="600", date=DAY, revision="1", updated_at=updated, key=KEY.search(page.text).group(1))
    assert post(client, f"/entries/measurement/{first}/edit", **form).status_code == 303
    assert log_line(client, token, "water_ml")["value"] == 850
    again = post(client, f"/entries/measurement/{first}/edit", **{**form, "value": "700", "key": "another-key-01"})
    assert again.status_code == 409 and "changed since this page was drawn" in again.text
    assert log_line(client, token, "water_ml")["value"] == 850


def test_the_day_page_delete_sends_the_event_s_revision(site):
    client, token, uid = site
    first = drink(uid, 500)["id"]
    drink(uid, 250)
    html = day_page(client)
    form = re.search(rf'<form method="post" action="/entries/measurement/{first}/delete".*?</form>', html, re.S)
    assert REVISION.search(form.group(0)).group(1) == "1"
    assert post(client, f"/entries/measurement/{first}/delete", revision="2").status_code == 409  # stale
    assert post(client, f"/entries/measurement/{first}/delete").status_code == 409  # a form with none
    assert len(live(uid)) == 2
    r = post(client, f"/entries/measurement/{first}/delete", revision="1")
    assert r.status_code == 303 and live(uid) == [("water_ml", "increment", 250)]
    delete_page = client.get(f"/entries/measurement/{live_id(uid)}/delete")
    assert delete_page.status_code == 200 and REVISION.search(delete_page.text).group(1) == "1"


def live_id(uid):
    events = measure_store.Event
    with db.session_scope() as s:
        return s.scalar(select(events.id).where(events.user_id == uid, events.deleted_at.is_(None)))


def test_another_account_s_event_is_not_found_on_the_edit_and_delete_pages(site, make_user):
    client, _, uid = site
    other = make_user(time_zone="UTC").id
    item = drink(other, 500)["id"]
    assert client.get(f"/entries/measurement/{item}/edit").status_code == 404
    edit = post(client, f"/entries/measurement/{item}/edit", value="900", date=DAY, revision="1")
    assert edit.status_code == 404
    assert client.get(f"/entries/measurement/{item}/delete").status_code == 404
    for sent in ({"revision": "1"}, {}):
        assert post(client, f"/entries/measurement/{item}/delete", **sent).status_code == 404
    assert live(other) == [("water_ml", "increment", 500)] and live(uid) == []
    with db.session_scope() as s:
        event = s.get(measure_store.Event, item)
        assert (event.value, event.revision, event.deleted_at) == (500, 1, None)


def test_the_delete_account_page_counts_the_new_store(site):
    client, _, uid = site
    item = drink(uid, 500)["id"]
    drink(uid, 250)
    services.edit_entry(uid, "measurement", item, {"value": 600, "revision": 1}, "web")
    r = client.get("/settings/delete")
    assert r.status_code == 200
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", r.text))
    assert re.search(r"Measurements 2\b", text), text[:2000]
    assert re.search(r"Measurement revisions 1\b", text)
    assert "measurement_event" not in r.text


# ---------------------------------------------------------------- the flag off, and weight alone

@pytest.fixture
def weight_only(tmp_path):
    previous = config.get_settings()
    url = "sqlite:///" + (tmp_path / "weight-only.db").as_posix()
    command.upgrade(alembic_config(url), "head")
    engine = db.make_engine(url)
    weight_store.activate(engine, writer="candidate", historical_max=500)
    engine.dispose()
    options = dict(database_url=url, rebuild_enabled=True, weight_writer="candidate")
    config.use_settings(settings(**options))
    with db.session_scope() as s:
        exercises.sync(s)
    try:
        yield options
    finally:
        db.dispose()
        config.use_settings(previous)


def unswitched(client):
    sign_in(client)
    user = only_user()
    services.update_settings(user.id, {"time_zone": "UTC"}, "web")
    return sign(claims(sub=user.subject), seed=False), user.id


def test_with_the_flag_off_the_published_list_carries_none_of_the_switched_words(web_client):
    client = web_client()
    token, _ = unswitched(client)
    listed = tools(client, token)
    assert not measure_store.active()
    for words in SWITCHED_WORDS:
        assert words not in listed, words
    assert '"revision"' not in listed and '"events"' not in listed


def test_with_weight_alone_the_published_list_carries_none_of_the_measure_words(weight_only, web_client):
    client = web_client(**weight_only)
    token, uid = unswitched(client)
    listed = tools(client, token)
    assert weight_store.active() and not measure_store.active()
    for words in SWITCHED_WORDS:
        assert words not in listed, words
    assert "Current revision of the weigh-in." in listed
    out = call(client, token, "log", kind="water", details={"value": 500})
    assert "day" not in out and "mode" not in out["measurement"]
    refused = call(client, token, "log", kind="water", details={"value": 500, "mode": "increment"})
    assert refused["error"] == "invalid_field"
    html = client.get("/today", follow_redirects=True).text
    assert 'name="mode" value="reading"' in html and "Add to the day" not in html
    with db.session_scope() as s:
        assert s.scalar(select(func.count()).select_from(measure_store.events)) == 0


def test_with_the_flag_off_the_day_form_has_no_choice_and_a_post_is_a_total(web_client):
    client = web_client()
    _, uid = unswitched(client)
    html = client.get("/today", follow_redirects=True).text
    assert "Add to the day" not in html and 'name="mode"' not in html
    today = re.search(r'action="/day/([0-9-]+)/measurement', html).group(1)
    r = post(client, f"/day/{today}/measurement", kind="water_ml", value="500", mode="increment")
    assert r.status_code == 303
    assert services.get_log(uid, date=today)["days"][0]["measurements"][0]["value"] == 500
