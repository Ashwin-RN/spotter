"""The pilot's 8 forms held to the house form contract (tests/test_idempotency.py decision 11, tests/test_inputs.py's
sweep): athlete_context.html has 4, athlete_climbing.html 1, athlete_import.html 2, athlete_weight_confirm.html 1.

Each form carries its CSRF token and one hidden key as its last field, a post without the token is refused, a form
sent twice with one key writes once, and the sweep's bad values are refused with nothing written. The pages exist only
with the rebuild switched on, so every test here draws them from such an app. Synthetic data only; no network.
"""

from __future__ import annotations

import re
from datetime import timedelta
from itertools import count

import pytest

from app import context_precision, context_web, services
from app.services import athlete_context, common, context_import, usda

from .conftest import claims, rpc, sign
from .test_idempotency import FORM, TEMPLATES
from .test_inputs import FORM_NUMBER, FORM_TEXT, NOT_DATA, _no_network, drawn_forms, form_kind, form_values
from .test_mcp import every_table
from .test_rebirth_weight import DAY, switched  # noqa: F401 - a fixture
from .test_web import only_user, seam, session_of, sign_in, today_of, web_client  # noqa: F401 - fixtures

PILOT = ("athlete_context.html", "athlete_climbing.html", "athlete_import.html", "athlete_weight_confirm.html")
ADDRESSES = ("/settings/context", "/settings/climbing", "/settings/import", "/settings/weigh-in-confirm")
KEY_FIELD = '<input type="hidden" name="key" value="{{ form_key() }}">'
DRAWN_KEY = re.compile(r'<input type="hidden" name="key" value="([^"]*)">\s*</form>$')
# A checkbox sends its value when ticked and nothing when not: any other value reads as not ticked, as the house
# sweep's FORM_TAKEN row says. "confirmed" is not one of these: anything but yes is refused.
CHECKBOXES = ("retain", "share", "completed")
SEEDS = count(1)

pytestmark = pytest.mark.old_side  # the pilot's pages, with nothing switched


@pytest.fixture(autouse=True)
def nothing_waiting():
    """The weigh-in proposals and import previews are held in memory, per process: none carried between tests."""
    def clear():
        with context_precision._lock:
            context_precision._pending.clear()
        with context_import._CACHE_LOCK:
            context_import._DRAFTS.clear()

    clear()
    yield
    clear()


@pytest.fixture
def pilot(web_client, monkeypatch):
    monkeypatch.setattr(usda, "urlopen", _no_network)
    client = web_client(rebuild_enabled=True)
    sign_in(client)
    uid = only_user().id
    assert "error" not in services.update_settings(uid, {"time_zone": "UTC"}, "web")
    return client, uid, today_of(only_user())


def a_note(uid: int) -> dict:
    assert athlete_context.set_permissions(uid, retain=True, share=True) == {"retain": True, "share": True}
    return athlete_context.create(uid, key=f"seed-note-{next(SEEDS):04d}", confirmed=True, kind="constraint",
                                  scope="", text="Left knee is sore", source_domain="", expires_at="")


def a_proposal(uid: int, today) -> str:
    """A weigh-in 3% off the last one, held for the person to confirm on the page."""
    assert "error" not in services.log_bodyweight(uid, {"kg": 80, "date": (today - timedelta(days=1)).isoformat()},
                                                  "claude")
    held = context_precision.record(uid, kind="bodyweight", on=today.isoformat(), kg=90)
    assert held["error"] == "ask_first", held
    return context_precision.pending(uid)["key"]


def a_csv(today) -> dict:
    row = f"date,kind,weight\n{(today - timedelta(days=1)).isoformat()},bodyweight,80\n".encode()
    return {"csv": ("weights.csv", row, "text/csv")}


def pilot_forms(html: str) -> list[tuple[str, str, list[dict]]]:
    """(the form as drawn, its action, its fields) of each pilot form on a page."""
    return [(raw, action, fields) for raw, (action, fields) in zip(FORM.findall(html), drawn_forms(html))
            if action.startswith(ADDRESSES)]


def the_form(html: str, holding: str) -> tuple[str, str, list[dict]]:
    """The first pilot form on the page holding this text (a note's two forms are drawn once a note)."""
    found = [f for f in pilot_forms(html) if holding in f[0]]
    assert found, holding
    return found[0]


def drawn_values(fields: list[dict]) -> dict:
    """What the page drew, as a browser sends it: a file field goes as a file, not as text."""
    return {f["name"]: f["value"] for f in fields
            if f["value"] is not None and f["name"] not in ("csrf_token", "key") and f["type"] != "file"}


def send(client, address: str, data: dict, files: dict | None = None, csrf: bool = True):
    sent = {**data, **({"csrf_token": session_of(client)["csrf"]} if csrf else {})}
    return client.post(address, data=sent, files=files)


# Each form, and the two other buttons two of them carry: label -> how to draw it and a valid post of it. ready gives
# (the page's html, text only that form holds, the post's data beyond the drawn fields, files, the status a valid
# post answers). An import's preview and confirm answer with a page, not a redirect.
def ready_permissions(client, uid, today):
    a_note(uid)
    return client.get("/settings/context").text, 'value="permissions"', {"confirmed": "yes", "share": None}, None, 303


def ready_create(client, uid, today):
    a_note(uid)
    return client.get("/settings/context").text, 'value="create"', {
        "kind": "constraint", "text": "Right knee is sore", "confirmed": "yes"}, None, 303


def ready_edit(client, uid, today):
    a_note(uid)
    return client.get("/settings/context").text, 'value="edit"', {
        "action": "edit", "text": "Both knees are sore", "confirmed": "yes"}, None, 303


def ready_restore(client, uid, today):
    a_note(uid)
    return client.get("/settings/context").text, 'name="restore_revision"', {
        "action": "restore", "restore_revision": "1", "confirmed": "yes"}, None, 303


def ready_erase(client, uid, today):
    a_note(uid)
    return client.get("/settings/context").text, 'name="restore_revision"', {
        "action": "erase", "restore_revision": None, "confirmed": "yes"}, None, 303


def ready_climb(client, uid, today):
    return client.get("/settings/climbing").text, 'action="/settings/climbing"', {
        "scale": "V", "grade": "V3", "attempts": "2", "completed": "yes", "confirmed": "yes"}, None, 303


def ready_preview(client, uid, today):
    return client.get("/settings/import").text, 'name="csv"', {
        "weight_unit": "kg", "action": "preview"}, a_csv(today), 200


def previewed(client, today) -> str:
    r = send(client, "/settings/import", {"source": "generic", "weight_unit": "kg", "action": "preview"}, a_csv(today))
    assert r.status_code == 200 and 'name="token"' in r.text, r.text[-600:]
    return r.text


def ready_import(client, uid, today):
    return previewed(client, today), 'name="token"', {"action": "confirm"}, None, 200


def ready_cancel(client, uid, today):
    return previewed(client, today), 'name="token"', {"action": "cancel"}, None, 303


def ready_weigh_in(client, uid, today):
    a_proposal(uid, today)
    return client.get("/settings/weigh-in-confirm").text, 'name="proposal"', {}, None, 303


FORMS = {"keeping and sharing": ready_permissions, "a new note": ready_create, "a note's edit": ready_edit,
         "a note's restore": ready_restore, "a climb": ready_climb, "an import's preview": ready_preview,
         "an import's confirm": ready_import, "a weigh-in's confirm": ready_weigh_in}
BUTTONS = {"a note's erase": ready_erase, "an import's cancel": ready_cancel}
NO_ROW = ("an import's preview", "an import's cancel")  # held in memory, one a person: no table row


def prepared(label: str, client, uid, today) -> tuple[str, str, dict, dict | None, int]:
    """(the form as drawn, the address it posts to, a valid post of it without its key, files, the status)."""
    html, holding, extra, files, ok = {**FORMS, **BUTTONS}[label](client, uid, today)
    raw, action, fields = the_form(html, holding)
    base = {**drawn_values(fields), **extra}
    return raw, action.partition("#")[0], {k: v for k, v in base.items() if v is not None}, files, ok


# ---------------------------------------------------------------- the templates and the drawn forms

def test_the_pilot_templates_hold_9_forms_each_posting_to_its_own_address_with_csrf_and_its_key_last():
    forms = [form for name in PILOT for form in FORM.findall((TEMPLATES / name).read_text("utf-8"))]
    assert len(forms) == 9  # 2026-12-19: the climbing page's form on each listed climb
    for form in forms:
        assert re.match(r'<form method="post" action="/settings/[a-z-]+"', form), form[:80]
        assert form.count(KEY_FIELD) == 1 and form.count('name="key"') == 1, form[:80]
        assert form.count('name="csrf_token"') == 1, form[:80]
        assert re.search(re.escape(KEY_FIELD) + r"\s*</form>$", form), form[:80]


@pytest.mark.parametrize("label", sorted(FORMS))
def test_each_drawn_form_carries_its_csrf_token_and_a_new_key_as_its_last_field(pilot, label):
    client, uid, today = pilot
    raw, _, _, _, _ = prepared(label, client, uid, today)
    [token] = re.findall(r'<input type="hidden" name="csrf_token" value="([^"]*)">', raw)
    assert token == session_of(client)["csrf"]
    key = DRAWN_KEY.search(raw)
    assert key and common.is_key(key.group(1)) and len(key.group(1)) == 22, raw[-200:]
    if label not in ("an import's confirm", "a weigh-in's confirm"):  # drawn again: a new key
        again, _, _, _, _ = prepared(label, client, uid, today)
        assert DRAWN_KEY.search(again).group(1) != key.group(1)


# ---------------------------------------------------------------- CSRF

@pytest.mark.parametrize("label", sorted({**FORMS, **BUTTONS}))
def test_a_post_without_the_csrf_token_is_refused_and_writes_nothing(pilot, label):
    client, uid, today = pilot
    raw, address, base, files, _ = prepared(label, client, uid, today)
    before = every_table()
    r = send(client, address, {**base, "key": DRAWN_KEY.search(raw).group(1)}, files, csrf=False)
    assert r.status_code == 403 and every_table() == before


# ---------------------------------------------------------------- a form sent twice

@pytest.mark.parametrize("label", sorted({**FORMS, **BUTTONS}))
def test_a_form_sent_twice_with_one_key_writes_once(pilot, label):
    client, uid, today = pilot
    raw, address, base, files, ok = prepared(label, client, uid, today)
    sent = {**base, "key": DRAWN_KEY.search(raw).group(1)}
    before = every_table()
    first = send(client, address, sent, files)
    after = every_table()
    second = send(client, address, sent, files)
    assert first.status_code == ok, first.text[-600:]
    if label in NO_ROW:
        assert after == before and len(context_import._DRAFTS) == (label == "an import's preview")
    else:
        assert after != before
    assert second.status_code < 500 and every_table() == after


@pytest.mark.parametrize("label", ["a new note", "a climb"])
def test_with_no_key_or_a_malformed_one_the_write_runs_unkeyed_as_the_house_forms_do(pilot, label):
    client, uid, today = pilot
    _, address, base, _, ok = prepared(label, client, uid, today)
    for key in (None, "short", "has a space"):
        before = every_table()
        r = send(client, address, base if key is None else {**base, "key": key})
        assert r.status_code == ok and every_table() != before, (key, r.text[-400:])


def test_one_key_sent_again_with_a_field_changed_is_refused_and_writes_nothing(pilot):
    """The pilot's own receipts: a key kept for one change is not taken for another (it is not the house's derived
    key, where the changed form is a new write)."""
    client, uid, today = pilot
    raw, address, base, _, _ = prepared("a new note", client, uid, today)
    key = DRAWN_KEY.search(raw).group(1)
    assert send(client, address, {**base, "key": key}).status_code == 303
    before = every_table()
    r = send(client, address, {**base, "text": "Another note", "key": key})
    assert r.status_code == 400 and every_table() == before
    assert "This form was already used for a different change. Reload the page." in r.text


# ---------------------------------------------------------------- the sweep

def over_long(raw: str, name: str) -> list[str]:
    """One character over the field's limit, read from the drawn field's own maxlength."""
    found = re.search(rf'name="{name}"[^>]*\bmaxlength="(\d+)"', raw)
    return ["x" * (int(found.group(1)) + 1)] if found else []


@pytest.mark.parametrize("label", sorted(FORMS))
def test_the_sweep_through_each_pilot_form(pilot, label):
    client, uid, today = pilot
    raw, address, base, files, ok = prepared(label, client, uid, today)
    _, _, fields = the_form(raw, "")
    findings, posts = [], 0
    for field in fields:
        name = field["name"]
        if name in NOT_DATA:
            continue
        values = [*form_values(form_kind(field), name, today), *over_long(raw, name)]
        if name == "attempts":
            values += ["0", "2.5", "1001"]
        for value in values:
            before = every_table()
            # Each post with a new key, as each drawing of the form has: no post is answered from an earlier one.
            sent = {**base, name: value, "key": f"sweep-key-{posts:04d}"}
            r = send(client, address, sent, None if name == "csv" else files)
            posts += 1
            where = f"{address} {name}={value[:40]!r}"
            if r.status_code >= 500:
                findings.append(f"{where}: {r.status_code}")
            elif r.status_code in (400, 404, 409):
                if every_table() != before:
                    findings.append(f"{where}: refused, but wrote")
            elif name not in CHECKBOXES:
                findings.append(f"{where}: taken ({r.status_code} {r.headers.get('location', '')})")
    assert not findings, "\n".join(findings)
    assert posts >= 1
    # And the base post itself is valid: the sweep's refusals were the values', not the base's.
    r = send(client, address, {**base, "key": "sweep-key-base"}, files)
    assert r.status_code == ok, r.text[-600:]


def test_the_sweep_s_values_are_the_house_sweep_s_own():
    assert "a\u0000b" in FORM_TEXT and "1_0" in FORM_NUMBER and "٨٠" in FORM_NUMBER


# ---------------------------------------------------------------- the switch, off and on

def test_without_the_rebuild_the_pilot_pages_are_not_there(web_client):
    client = web_client()
    sign_in(client)
    for address in ADDRESSES:
        assert client.get(address).status_code == 404, address


def test_with_the_weight_store_on_a_weigh_in_s_confirm_sent_twice_with_one_key_writes_once(switched, web_client):
    """The page's other branch: with the new weight store a weigh-in 3% off the last one, sent on the day's page, draws
    this form in the answer (web.show_weight_change), and its post goes through web.write, keyed by the form's key."""
    options, _ = switched
    client = web_client(**options)
    sign_in(client)
    user = only_user()
    assert "error" not in services.update_settings(user.id, {"time_zone": "UTC"}, "web")
    token = sign(claims(sub=user.subject), seed=False)

    def readings():
        r = rpc(client, "tools/call", {"name": "get_log", "arguments": {}}, token=token)
        assert r.status_code == 200
        return r.json()["result"]["structuredContent"]["days"][0]["readings"]

    assert send(client, f"/day/{DAY}/weigh-in", {"kg": "80", "mode": "reading"}).status_code == 303
    held = send(client, f"/day/{DAY}/weigh-in", {"kg": "90", "mode": "reading"})
    raw, address, fields = the_form(held.text, 'name="proposal"')
    key = DRAWN_KEY.search(raw)
    assert held.status_code == 200 and key and common.is_key(key.group(1)), raw[-300:]
    sent = {**drawn_values(fields), "action": "confirm", "key": key.group(1)}
    before = readings()
    first = send(client, address, sent)
    after = readings()
    second = send(client, address, sent)
    alerts = re.findall(r'role="alert">([^<]*)', first.text + second.text)
    assert (first.status_code, second.status_code) == (303, 303), alerts
    assert second.headers["location"] == first.headers["location"]
    assert len(before) == 1 and len(after) == 2 and readings() == after


# ---------------------------------------------------------------- the review of 2026-12-19

def _choice(client, key: str, **boxes) -> int:
    return send(client, "/settings/context", {"action": "permissions", "confirmed": "yes", "key": key,
                                              **boxes}).status_code


def test_a_keeping_form_sent_again_later_does_not_erase_the_notes_saved_since(pilot):
    client, uid, _ = pilot
    assert _choice(client, "keep-off-0001") == 303  # keeping off
    assert _choice(client, "keep-on-00001", retain="yes") == 303
    note = {"action": "create", "confirmed": "yes", "key": "note-key-0001", "kind": "training", "scope": "",
            "text": "Home gym, dumbbells only.", "source_domain": "", "expires_at": ""}
    assert send(client, "/settings/context", note).status_code == 303
    assert [r["text"] for r in athlete_context.list_records(uid)] == ["Home gym, dumbbells only."]
    assert _choice(client, "keep-off-0001") == 303  # the first form again: its key is spent
    assert athlete_context.permissions(uid) == {"retain": True, "share": False}
    assert [r["text"] for r in athlete_context.list_records(uid)] == ["Home gym, dumbbells only."]
    assert _choice(client, "keep-off-0002") == 303  # a new form does turn it off
    assert athlete_context.permissions(uid)["retain"] is False and athlete_context.list_records(uid) == []


def test_a_note_of_only_invisible_characters_is_refused(pilot):
    client, uid, _ = pilot
    assert _choice(client, "keep-on-00001", retain="yes") == 303
    for text in ("\u200b", "\u200b\u2060 ", " "):
        r = send(client, "/settings/context", {"action": "create", "confirmed": "yes", "key": "note-key-0002",
                                               "kind": "training", "scope": "", "text": text, "source_domain": "",
                                               "expires_at": ""})
        assert r.status_code == 400, text
    assert athlete_context.list_records(uid) == []


@pytest.mark.parametrize("value", ["a\x00b", "a b", "é" * 8, "x" * 65, "", None, 7, "../x", "a;b"])
def test_a_posted_id_or_token_the_services_never_make_reaches_no_query(value):
    assert context_web.reference(value) == ""


@pytest.mark.parametrize("value", ["0123456789abcdef0123456789abcdef", "AbC-_9", "x" * 64])
def test_an_id_or_token_as_the_services_make_them_is_kept(value):
    assert context_web.reference(value) == value


def test_a_note_id_with_a_character_the_database_cannot_compare_is_a_plain_refusal(pilot):
    client, uid, _ = pilot
    assert _choice(client, "keep-on-00001", retain="yes") == 303
    for action in ("edit", "erase", "restore"):
        r = send(client, "/settings/context", {"action": action, "confirmed": "yes", "key": f"bad-id-{action}00",
                                               "id": "a\x00b", "revision": "1", "restore_revision": "1",
                                               "kind": "training", "scope": "", "text": "x", "source_domain": "",
                                               "expires_at": ""})
        assert r.status_code == 400, action
