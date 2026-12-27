"""The forms of the private notes page, the climbing page and a weigh-in that waits for a yes, held to the contract of
every form (tests/test_idempotency.py, tests/test_inputs.py): with no CSRF token nothing is written, one key sent twice
writes once, and a bad value is refused with nothing written. A note's form with no revision, or an old one, is refused by the
service, so the call log has its row. Synthetic data only; no network; in-process clients only."""

import io
import re
import zipfile

import pytest
from sqlalchemy import select

from app import context_web, db, services
from app.models import CallLog
from app.services import memory
from tests.test_inputs import FORM_NUMBER, FORM_TEXT
from tests.test_mcp import every_table
from tests.test_notes_entries import climb
from tests.test_rebirth_memory import DAY, choose, ok, save, site, switched  # noqa: F401 - fixtures
from tests.test_web import post, seam, web_client  # noqa: F401 - fixtures

NOTES, CLIMBS, WEIGH_IN = "/settings/context", "/settings/climbing", "/settings/weigh-in-confirm"
CLIMB = {"date": DAY.isoformat(), "scale": "V", "grade": "V3", "attempts": "2"}


def a_note(uid, deleted=False) -> dict:
    choose(uid, True, True)
    note = ok(save(uid))["id"]
    if deleted:
        ok(memory.delete(uid, note, "web", revision=1))
    return {"id": str(note), "revision": "2" if deleted else "1"}


def notes_kept(uid) -> dict:
    choose(uid, True, True)
    return {}


def a_climb(uid) -> dict:
    return {"id": str(climb(uid)), "revision": "1"}


def a_held_weigh_in(uid) -> dict:
    ok(services.log_bodyweight(uid, {"kg": 80, "mode": "reading"}, "web"))
    return {"proposal": services.log_bodyweight(uid, {"kg": 90, "mode": "reading"}, "web")["proposal"]}


# a form: its page, and what it sends once the record is ready for it
FORMS = {
    "the choices": (NOTES, lambda uid: {"action": "choices", "keep": "yes", "revision": "0"}),
    "a new note": (NOTES, lambda uid: {**notes_kept(uid), "action": "add", "text": "Right knee is sore",
                                    "about": "knee", "lasts": "until changed"}),
    "a note's edit": (NOTES, lambda uid: {**a_note(uid), "action": "edit", "text": "Both knees are sore"}),
    "a note's end": (NOTES, lambda uid: {**a_note(uid), "action": "resolved"}),
    "a note's delete": (NOTES, lambda uid: {**a_note(uid), "action": "delete"}),
    "every note's erasing": (NOTES, lambda uid: {**a_note(uid), "action": "erase"}),
    "a note's restore": (NOTES, lambda uid: {**a_note(uid, deleted=True), "action": "restore"}),
    "a new climb": (CLIMBS, lambda uid: {**CLIMB, "confirmed": "yes"}),
    "a climb's edit": (CLIMBS, lambda uid: {**a_climb(uid), **CLIMB, "attempts": "5", "action": "edit"}),
    "a climb's delete": (CLIMBS, lambda uid: {**a_climb(uid), "action": "delete"}),
    "a weigh-in's yes": (WEIGH_IN, lambda uid: {**a_held_weigh_in(uid), "action": "confirm"}),
    "a weigh-in's no": (WEIGH_IN, lambda uid: {**a_held_weigh_in(uid), "action": "cancel"}),
}
CHANGES = [label for label in FORMS if label.startswith("a note's")] + ["the choices"]
every_form = pytest.mark.parametrize("label", FORMS)


def ready(label, uid) -> tuple[str, dict]:
    page, sent = FORMS[label]
    return page, sent(uid)


@every_form
def test_without_the_csrf_token_nothing_is_written(site, label):
    client, _, uid, _ = site
    page, sent = ready(label, uid)
    before = every_table()
    assert client.post(page, data=sent).status_code == 403
    assert every_table() == before


@every_form
def test_one_key_sent_twice_writes_once(site, label):
    client, _, uid, _ = site
    page, sent = ready(label, uid)
    before = every_table()
    assert post(client, page, **sent, key="one-form-key-0001").status_code == 303
    after = every_table()
    assert after != before
    # A note's edit is read against the note as it now stands, so its second send is told that the note has changed.
    assert post(client, page, **sent, key="one-form-key-0001").status_code == (409 if label == "a note's edit" else 303)
    assert every_table() == after


BAD = [(label, field, value) for label, fields in {
    "a new note": {"text": FORM_TEXT}, "a note's edit": {"text": FORM_TEXT, "id": FORM_NUMBER},
    "a new climb": {"scale": FORM_TEXT, "grade": FORM_TEXT, "attempts": FORM_NUMBER},
    "a climb's edit": {"scale": FORM_TEXT, "grade": FORM_TEXT, "attempts": FORM_NUMBER, "id": FORM_NUMBER},
}.items() for field, values in fields.items() for value in values]


@pytest.mark.parametrize("label", sorted({label for label, _, _ in BAD}))
def test_a_bad_value_is_refused_and_nothing_is_written(site, label):
    client, _, uid, _ = site
    page, sent = ready(label, uid)
    before = every_table()
    for field, value in [(field, value) for named, field, value in BAD if named == label]:
        r = post(client, page, **{**sent, field: value})
        assert r.status_code in (400, 404), (field, value, r.status_code)
        assert every_table() == before, (field, value)


@pytest.mark.parametrize("revision", [None, "", "x", "-1", "9"])
@pytest.mark.parametrize("label", CHANGES)
def test_a_note_form_with_no_revision_or_an_old_one_is_refused_and_logged(site, label, revision):
    client, _, uid, _ = site
    page, sent = ready(label, uid)
    if label == "the choices":
        choose(uid, True, False)  # from here on the choices have a revision of their own
    sent.pop("revision")
    before = every_table()
    r = post(client, page, **sent, **({} if revision is None else {"revision": revision}))
    assert r.status_code == 409 and "changed" in r.text
    assert every_table() == before
    with db.session_scope() as s:
        assert s.scalars(select(CallLog.error_code).order_by(CallLog.id.desc()).limit(1)).one() == "stale_revision"


@pytest.mark.parametrize("value", ["a\x00b", "a b", "é" * 8, "x" * 65, "", None, 7, "../x", "a;b"])
def test_a_token_no_service_makes_reaches_no_query(value):
    assert context_web.reference(value) == ""


@pytest.mark.parametrize("value", ["0123456789abcdef0123456789abcdef", "AbC-_9", "x" * 64])
def test_a_token_as_the_services_make_them_is_kept(value):
    assert context_web.reference(value) == value


def test_the_export_form_gives_the_one_export_whatever_an_old_form_sends(site):
    """An old Settings page has a second button, which sent legacy=weight."""
    client, _, uid, _ = site
    page = client.get("/settings").text
    [form] = re.findall(r'<form[^>]*action="/settings/export"[^>]*>.*?</form>', page, re.S)
    assert form.count("<button") == 1 and "legacy" not in page
    plain, old = (post(client, "/settings/export", **sent) for sent in ({}, {"legacy": "weight"}))
    assert plain.status_code == old.status_code == 200
    assert plain.headers["content-disposition"] == old.headers["content-disposition"]
    assert sorted(names(plain)) == sorted(names(old)) and "weight_metadata.csv" in names(old)


def names(response) -> list[str]:
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        return archive.namelist()
