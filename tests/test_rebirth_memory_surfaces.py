"""Stage 7 on the surfaces (the second half): private notes on the switched memory store through the person's own
notes page (/settings/context) and the delete page a note's links.delete names, the export and its box, the health
purge, the account delete and the delete page's counts, the 90-day sweep, and the field list.

The stage's scope note lists the contract's cases: case 4's export part, 9 (purge and delete), 10 (export) and
the page parts are here; the rest are in tests/test_rebirth_memory.py, whose set-up this file reuses. Three open ends
of the first half are settled here too: the gate on the over-the-limit path, the default export with notes present,
and a page's delete or restore of a note sent with no revision.

The person's own page needs keep only, never share. Every form carries the note's or the choices' revision and the
hidden key. With the memory switch off, every page is as it was: a before-and-after capture showed it.
Synthetic data only; no network; in-process clients only."""

import csv
import io
import json
import re
import zipfile
from datetime import timedelta
from urllib.parse import urlsplit

from sqlalchemy import func, select

from app import calllog, db, memory_store, services, web
from app.services import account, common, export, fields, memory
from tests import signed_in
from tests.test_rebirth_activity_surfaces import call, page_of
from tests.test_rebirth_memory import (  # noqa: F401 - fixtures
    DETAILS, NOW, PLANTED, SHOULDER, choose, count, notes, ok, person, raw, save, site, switched,
    versions,
)
from tests.test_web import post, seam, web_client  # noqa: F401 - fixtures

PAGE = "/settings/context"
REVISION = re.compile(r'<input type="hidden" name="revision" value="(\d+)">')
KEY_LAST = re.compile(r'<input type="hidden" name="key" value="[^"]{22}">\s*</form>$')
CHANGED = "changed since this page was drawn"
MEMORY_TABLES = ("memory_note", "memory_revision", "memory_choice")
HOME = "Trains at home, dumbbells only."
GYM = "Joined a gym with a full rack."


# ---------------------------------------------------------------- helpers

def forms(page: str) -> list[str]:
    return re.findall(rf'<form method="post" action="{PAGE}"[^>]*>.*?</form>', page, re.S)


def note_form(page: str, note_id: int) -> str:
    [form] = [f for f in forms(page) if f'<input type="hidden" name="id" value="{note_id}">' in f]
    return form


def choices_form(page: str) -> str:
    [form] = [f for f in forms(page) if '<input type="hidden" name="action" value="choices">' in f]
    return form


def drawn(form: str) -> int:
    return int(REVISION.search(form).group(1))


def choices_now(uid) -> dict:
    with db.new_session() as s:
        return memory.choices(s, uid)


def note_row(uid, note_id):
    with db.session_scope() as s:
        return s.execute(select(memory_store.notes).where(memory_store.notes.c.user_id == uid,
                                                          memory_store.notes.c.id == note_id)).one()


def location(response) -> str:
    assert response.status_code == 303, (response.status_code, response.text[-400:])
    parts = urlsplit(response.headers["location"])
    return parts.path + ("?" + parts.query if parts.query else "")


def every_byte(files: dict) -> bytes:
    return b"".join(name.encode() + (text if isinstance(text, bytes) else text.encode("utf-8"))
                    for name, text in files.items())


def rows_of(text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))


def held(uid) -> dict:
    with db.session_scope() as s:
        out = {}
        for name in MEMORY_TABLES:
            table = memory_store.notes.metadata.tables[name]
            out[name] = s.scalar(select(func.count()).select_from(table).where(table.c.user_id == uid))
        return out


def fill(uid):
    """Both choices on, an active constraint, a fact superseded (two notes and a version), an edited note (a
    version), a deleted note: rows in each memory table. The constraint's id."""
    choose(uid, True, True)
    shoulder = ok(save(uid, body_region="shoulders"))["id"]
    home = ok(save(uid, HOME, kind="fact", subject="training"))["id"]
    ok(save(uid, GYM, kind="fact", subject="training", supersedes=home))
    edited = ok(save(uid, "Likes morning sessions.", kind="preference", subject="training"))["id"]
    ok(memory.edit(uid, edited, {"text": "Likes evening sessions.", "revision": 1}, "claude"))
    gone = ok(save(uid, PLANTED, kind="fact", subject="life"))["id"]
    ok(memory.delete(uid, gone, "web", revision=1))
    return shoulder


TEXTS = (SHOULDER, HOME, GYM, "Likes morning sessions.", "Likes evening sessions.", PLANTED)


# ---------------------------------------------------------------- 1. the notes page

def test_with_keep_off_the_page_offers_the_choices_with_the_warning_and_shows_the_notes_with_no_form(site):
    client, _, uid, _ = site
    never = choices_form(page_of(client, PAGE))  # a person who never chose: on, by the boxes ticked at the sign-up
    assert drawn(never) == 0 and never.count("checked") == 2
    choose(uid, False, False)
    page = page_of(client, PAGE)
    assert len(forms(page)) == 1  # the choices alone: no note form while keep is off
    form = choices_form(page)
    assert drawn(form) == 1 and KEY_LAST.search(form)
    assert 'name="keep"' in form and 'name="share"' in form and "checked" not in form
    warning = "With this off, no new note is saved and your AI gets none. The notes you have stay here"
    assert warning in page
    choose(uid, True, True)
    ok(save(uid))
    choose(uid, False, False)
    page = page_of(client, PAGE)
    assert SHOULDER in page and warning in page and 'href="/settings/context?view=markdown"' in page
    [shown] = [f for f in forms(page) if f != choices_form(page)]
    assert not re.search(r'<button|<textarea|<select|<input type="(?!hidden)', shown)  # nothing of the note can be changed


def test_the_choices_form_sends_its_revision_and_a_stale_one_changes_nothing(site):
    client, _, uid, _ = site
    never = post(client, PAGE, action="choices", keep="yes", share="yes")  # no revision, by a person who never chose
    assert never.status_code != 303 and choices_now(uid)["revision"] == 0
    first = choices_form(page_of(client, PAGE))
    assert location(post(client, PAGE, action="choices", keep="yes", revision=str(drawn(first)))) == \
        PAGE + "?saved=choices"
    assert choices_now(uid) == {"keep": True, "share": False, "revision": 1}
    stale = post(client, PAGE, action="choices", keep="yes", share="yes", revision=str(drawn(first)))
    assert stale.status_code == 409 and CHANGED in stale.text
    bare = post(client, PAGE, action="choices", keep="yes", share="yes")
    assert bare.status_code == 409 and CHANGED in bare.text
    assert choices_now(uid) == {"keep": True, "share": False, "revision": 1}  # nothing changed
    now = choices_form(page_of(client, PAGE))
    assert drawn(now) == 1 and 'name="keep" value="yes" checked' in now
    assert 'name="share" value="yes" checked' not in now
    ok(save(uid, by="web"))
    assert location(post(client, PAGE, action="choices", revision="1")) == PAGE + "?saved=choices"
    assert choices_now(uid) == {"keep": False, "share": False, "revision": 2} and notes(uid) == 1  # keep off erases nothing
    again = post(client, PAGE, action="choices", revision="1")  # the same form sent again later: refused
    assert again.status_code == 409 and choices_now(uid)["revision"] == 2
    assert location(post(client, PAGE, action="erase")) == PAGE + "?saved=erased" and notes(uid) == 0


def test_share_alone_is_kept_off_and_keep_needs_the_health_boxes(site):
    client, _, uid, _ = site
    assert location(post(client, PAGE, action="choices", share="yes", revision="0")) == PAGE + "?saved=choices"
    assert choices_now(uid) == {"keep": False, "share": False, "revision": 1}


def test_the_page_lists_every_note_active_first_then_history_then_deleted_with_every_field(site):
    client, _, uid, _ = site
    fill(uid)
    choose(uid, True, False)  # the person's own page needs keep only
    page = page_of(client, PAGE)
    active, history, deleted = (page.index(f'id="{part}"') for part in ("notes", "history", "deleted"))
    assert active < history < deleted
    places = {text: page.index(text) for text in (SHOULDER, GYM, "Likes evening sessions.", HOME, PLANTED)}
    assert active < places[SHOULDER] < history and active < places[GYM] < history
    assert active < places["Likes evening sessions."] < history
    assert history < places[HOME] < deleted < places[PLANTED]
    assert "Likes morning sessions." not in page  # an earlier version is not a note
    for label in ("Kind", "About", "Since", "For the day", "Lasts", "Last day", "State", "Ended on", "Replaced by",
                  "Saved by"):
        assert f"<dt>{label}</dt>" in page, label
    assert "<dd>body, shoulders</dd>" in page and "<dd>Until I change it</dd>" in page and "<dd>superseded</dd>" in page
    assert 'href="/settings/context?view=markdown"' in page
    for form in forms(page):
        assert KEY_LAST.search(form) and form.count('name="csrf_token"') == 1, form[:120]
        if 'name="id"' in form:
            assert REVISION.search(form), form[:120]


def test_a_note_is_added_edited_ended_reopened_deleted_and_restored_from_the_page(site):
    client, _, uid, _ = site
    choose(uid, True, False)
    added = post(client, PAGE, action="add", text=SHOULDER, kind="limit", about="body, shoulders",
                 lasts="until changed", date="", for_date="", until="")
    assert location(added) == PAGE + "?saved=note"
    with db.session_scope() as s:
        note_id, source = s.execute(select(memory_store.notes.c.id, memory_store.notes.c.source)
                                    .where(memory_store.notes.c.user_id == uid)).one()
    assert source == "web"
    form = note_form(page_of(client, PAGE), note_id)
    assert drawn(form) == 1
    edited = post(client, PAGE, action="edit", id=str(note_id), revision="1", text="Left shoulder sore.", until="")
    assert location(edited) == PAGE + "?saved=edited"
    assert note_row(uid, note_id).text == "Left shoulder sore." and versions(uid) == 1
    ended = post(client, PAGE, action="resolved", id=str(note_id), revision="2")
    assert location(ended) == PAGE + "?saved=ended"
    assert (note_row(uid, note_id).state, note_row(uid, note_id).ended_on.isoformat()) == ("resolved", "2026-12-17")
    reopened = post(client, PAGE, action="reopen", id=str(note_id), revision="3")
    assert location(reopened) == PAGE + "?saved=reopened" and note_row(uid, note_id).state == "active"
    deleted = post(client, PAGE, action="delete", id=str(note_id), revision="4")
    assert location(deleted) == PAGE + "?deleted=1" and note_row(uid, note_id).deleted_at is not None
    assert "Note deleted." in page_of(client, PAGE + "?deleted=1")
    restored = post(client, PAGE, action="restore", id=str(note_id), revision="5")
    assert location(restored) == PAGE + "?saved=restored" and note_row(uid, note_id).deleted_at is None
    assert note_row(uid, note_id).revision == 6


def test_an_intention_ends_as_done_or_cancelled(site):
    client, _, uid, _ = site
    choose(uid, True, True)
    first = ok(save(uid, "Deload this week.", kind="intention", subject="training"))["id"]
    second = ok(save(uid, "Try the rowing machine.", kind="intention", subject="training"))["id"]
    form = note_form(page_of(client, PAGE), first)
    assert 'value="done"' in form and 'value="cancelled"' in form and 'value="resolved"' not in form
    assert location(post(client, PAGE, action="done", id=str(first), revision="1")) == PAGE + "?saved=ended"
    assert location(post(client, PAGE, action="cancelled", id=str(second), revision="1")) == PAGE + "?saved=ended"
    assert (note_row(uid, first).state, note_row(uid, second).state) == ("done", "cancelled")
    refused = post(client, PAGE, action="resolved", id=str(first), revision="2")  # not an intention's end
    assert refused.status_code == 400 and note_row(uid, first).state == "done"


def test_a_stale_note_form_changes_nothing(site):
    client, _, uid, _ = site
    choose(uid, True, True)
    note = ok(save(uid))["id"]
    ok(memory.edit(uid, note, {"text": "Changed elsewhere.", "revision": 1}, "claude"))
    for action, extra in (("edit", {"text": "Mine.", "until": ""}), ("resolved", {}), ("delete", {})):
        refused = post(client, PAGE, action=action, id=str(note), revision="1", **extra)
        assert refused.status_code == 409 and CHANGED in refused.text, action
    row = note_row(uid, note)
    assert (row.text, row.state, row.deleted_at, row.revision) == ("Changed elsewhere.", "active", None, 2)


def test_a_note_form_with_no_revision_writes_nothing_and_another_persons_note_is_not_found(site, make_user):
    """An open end of the first half: a page's delete or restore of a note with no revision."""
    client, _, uid, _ = site
    choose(uid, True, True)
    mine = ok(save(uid))["id"]
    gone = ok(save(uid, HOME, kind="fact", subject="training"))["id"]
    ok(memory.delete(uid, gone, "web", revision=1))
    for action, note in (("delete", mine), ("restore", gone), ("edit", mine), ("resolved", mine)):
        refused = post(client, PAGE, action=action, id=str(note), text="x")
        assert refused.status_code == 409 and CHANGED in refused.text, action
    bare = post(client, f"/entries/context/{mine}/delete")
    assert bare.status_code == 409 and CHANGED in bare.text
    assert note_row(uid, mine).deleted_at is None and note_row(uid, gone).deleted_at is not None
    assert (note_row(uid, mine).revision, note_row(uid, gone).revision) == (1, 2)
    other = make_user(time_zone="UTC").id
    choose(other, True, True)
    theirs = ok(save(other))["id"]
    for action in ("delete", "restore", "edit", "resolved"):
        for sent in ({}, {"revision": "1"}):
            assert post(client, PAGE, action=action, id=str(theirs), text="x", **sent).status_code == 404, action
    for sent in ({}, {"revision": "1"}):
        assert post(client, f"/entries/context/{theirs}/delete", **sent).status_code == 404
    assert client.get(f"/entries/context/{theirs}/delete").status_code == 404
    assert note_row(other, theirs).revision == 1 and note_row(other, theirs).deleted_at is None


def test_a_bad_note_from_the_page_is_refused_in_the_pages_words_and_nothing_is_written(site):
    client, _, uid, _ = site
    choose(uid, True, False)
    good = {"text": "Fine.", "kind": "fact", "about": "body", "lasts": "until changed"}
    for wrong in ({"text": ""}, {"text": "x" * 1025}, {"about": ""}, {"about": "x" * 65}, {"kind": "nowhere"},
                  {"lasts": "nowhere"}, {"date": "2027-01-01"}):
        refused = post(client, PAGE, action="add", **{**good, **wrong})
        assert refused.status_code == 400 and "That note was not saved." in refused.text, wrong
    assert notes(uid) == 0
    assert location(post(client, PAGE, action="add", **good)) == PAGE + "?saved=note"  # each was refused for its own fault
    assert post(client, PAGE, action="nonsense").status_code == 400


def test_with_keep_off_no_note_action_writes(site):
    client, _, uid, _ = site
    choose(uid, False, False)
    refused = post(client, PAGE, action="add", text=SHOULDER, kind="limit", about="body", lasts="until changed")
    assert refused.status_code == 400 and notes(uid) == 0


def test_the_markdown_download_is_built_for_each_request_from_the_notes(site):
    client, _, uid, _ = site
    shoulder = fill(uid)
    ok(save(uid, "A first pull-up.", kind="aim"))
    choose(uid, True, False)  # keep only
    first = client.get(PAGE + "?view=markdown")
    assert first.status_code == 200 and first.headers["content-type"].startswith("text/markdown")
    assert first.headers["content-disposition"] == 'attachment; filename="spotter-notes.md"'
    text = first.text
    assert text.startswith("# Notes\n") and SHOULDER in text and GYM in text and HOME in text
    assert PLANTED not in text  # a deleted note is not in the view
    assert text.index("## Limits") < text.index("## Aims") < text.index("## Facts")
    assert "## Constraints" not in text and "## Preferences" not in text
    assert text.count("## Facts") == 1 and "superseded" in text
    ok(memory.edit(uid, shoulder, {"text": "Shoulder fine now.", "revision": 1}, "web"))
    second = client.get(PAGE + "?view=markdown").text
    assert "Shoulder fine now." in second and SHOULDER not in second  # built again, never stored
    choose(uid, False, False)
    assert client.get(PAGE + "?view=markdown").text == second  # still the person's own to take
    ok(memory.erase_all(uid))
    assert client.get(PAGE + "?view=markdown").text == "# Notes\n"


def test_the_settings_page_links_the_notes_page_and_offers_the_export_box(site):
    client, _, _, _ = site
    page = page_of(client, "/settings")
    assert signed_in.row(signed_in.panel(page, "Your record"), "Private notes").attrs["href"] == "/settings/context"
    [form] = signed_in.row(signed_in.panel(page, "Import and export"), "Export my data").find_all("form")
    assert (form.attrs["method"], form.attrs["action"]) == ("post", "/settings/export")
    [box] = [i.attrs for i in form.find_all("input") if i.attrs.get("type") == "checkbox"]
    assert box == {"type": "checkbox", "name": "include_notes", "value": "yes"}  # not ticked
    assert [signed_in.text(one) for one in form.find_all("label")] == ["Include my private notes"]


# ---------------------------------------------------------------- the delete page a note's link names

def test_a_note_is_dropped_by_the_one_call_and_its_delete_page_sends_the_revision(site):
    client, token, uid, _ = site
    choose(uid, True, True)
    note = ok(save(uid, body_region="shoulders"))["id"]
    said = ok(save(uid, HOME))["id"]
    for revision in ({}, {"revision": 9}):  # never without the revision it stands at
        assert "error" in call(client, token, "delete_entry", kind="context", entry_id=said, **revision)
        assert note_row(uid, said).deleted_at is None
    dropped = call(client, token, "delete_entry", kind="context", entry_id=said, revision=1)
    assert dropped["deleted"] is True and "links" not in dropped and "confirm" not in dropped
    assert note_row(uid, said).deleted_at is not None and note_row(uid, note).deleted_at is None
    ok(call(client, token, "restore_entry", kind="context", entry_id=said, revision=2))
    assert note_row(uid, said).deleted_at is None
    path = f"/entries/context/{note}/delete"
    page = page_of(client, path)
    assert "Delete this note?" in page and SHOULDER in page
    [form] = re.findall(rf'<form method="post" action="{path}">.*?</form>', page, re.S)
    assert drawn(form) == 1 and KEY_LAST.search(form)
    assert 'href="/settings/context"' in page
    stale = post(client, path, revision="9")
    assert stale.status_code == 409 and CHANGED in stale.text and note_row(uid, note).deleted_at is None
    assert location(post(client, path, revision="1")) == PAGE + "?deleted=1"
    assert note_row(uid, note).deleted_at is not None and note_row(uid, note).revision == 2
    assert client.get(path).status_code == 404  # a deleted note has no delete page
    choose(uid, True, False)  # the page needs keep only
    ok(memory.restore(uid, note, "web", revision=2))
    assert client.get(path).status_code == 200
    choose(uid, False, False)
    assert client.get(path).status_code == 404


# ---------------------------------------------------------------- 2. export

def test_the_default_export_carries_nothing_of_notes_in_any_file(switched, make_user):
    """Case 4's export part and an open end of the first half: notes, their versions and choices are all there, and the
    default export, the service's and the page's, holds none of them."""
    one = make_user(time_zone="UTC").id
    fill(one)
    choose(one, True, False)
    files = services.export_data(one)["files"]
    everything = every_byte(files)
    for text in TEXTS:
        assert text.encode() not in everything, text
    assert not {"context.json", "context_notes.csv", "context_versions.csv", "context_permissions.csv",
                "context_actions.csv"} & set(files)
    assert "context.json" not in files["README.txt"] and "private notes" not in files["README.txt"]
    assert files["README.txt"] == export.export_data(one, notes=False)["files"]["README.txt"]


def test_the_ticked_box_adds_context_json_with_the_choices_notes_revisions_and_states(site, make_user):
    client, _, uid, _ = site
    shoulder = fill(uid)
    choose(uid, True, False)  # available with share off
    other = make_user(time_zone="UTC").id
    choose(other, True, True)
    ok(save(other, "Another person's note."))
    response = post(client, "/settings/export", include_notes="yes")
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    assert "context.json" in files and b"Another person's note." not in every_byte(files)
    held_json = json.loads(files["context.json"])
    assert held_json["choices"] == {"keep": True, "share": False, "revision": 2,
                                    "updated_at": NOW.isoformat()}
    by_text = {n["text"]: n for n in held_json["notes"]}
    assert set(by_text) == {SHOULDER, HOME, GYM, "Likes evening sessions.", PLANTED}
    assert by_text[HOME]["state"] == "superseded" and by_text[HOME]["superseded_by"] == by_text[GYM]["id"]
    assert by_text[PLANTED]["deleted_at"] is not None and by_text[SHOULDER]["id"] == shoulder
    assert by_text["Likes evening sessions."]["revision"] == 2 and by_text[SHOULDER]["source"] == "chat"
    kept = {(r["note_id"], r["revision"], r["action"]) for r in held_json["revisions"]}
    assert kept == {(by_text[HOME]["id"], 1, "supersede"), (by_text["Likes evening sessions."]["id"], 1, "edit")}
    assert any(r["snapshot"]["text"] == "Likes morning sessions." for r in held_json["revisions"])
    assert "context.json" in files["README.txt"].decode("utf-8-sig")
    plain = post(client, "/settings/export")
    with zipfile.ZipFile(io.BytesIO(plain.content)) as archive:
        assert "context.json" not in archive.namelist()
        assert not any(t.encode() in archive.read(n) for n in archive.namelist() for t in TEXTS)


def test_with_keep_off_a_ticked_export_carries_the_choices_alone(site):
    client, _, uid, _ = site
    choose(uid, False, False)
    files = services.export_data(uid, notes=True)["files"]
    choices = {"keep": False, "share": False, "revision": 1, "updated_at": "2026-12-17T12:00:00+00:00"}
    assert json.loads(files["context.json"]) == {"choices": choices, "notes": [], "revisions": [], "order": []}


def test_the_export_registry_names_the_three_tables_and_never_writes_them_by_default():
    exported = {model.__tablename__ for model, _ in export.TABLES.values()}
    assert set(MEMORY_TABLES) <= exported
    written = {export.TABLES[name][0].__tablename__ for name in export.ORDER if name in export.TABLES}
    assert not set(MEMORY_TABLES) & written


# ---------------------------------------------------------------- 3. erasure

def test_the_purge_takes_every_note_version_and_choice_and_leaves_another_account(switched, make_user):
    one = make_user(time_zone="UTC").id
    other = make_user(time_zone="UTC").id
    for uid in (one, other):
        fill(uid)
    mine, theirs = held(one), held(other)
    assert all(mine.values()) and all(theirs.values())
    revision = choices_now(one)["revision"]
    done = account.purge(one)
    assert done["purged"] and {t: done["rows"][t] for t in MEMORY_TABLES} == mine
    # The choices' row is turned off and kept, its revision moved on: a form drawn before the purge is stale.
    assert held(one) == {**dict.fromkeys(MEMORY_TABLES, 0), "memory_choice": 1} and held(other) == theirs
    assert choices_now(one) == {"keep": False, "share": False, "revision": revision + 1}


def test_deleting_the_account_takes_every_memory_row_and_the_page_counts_them(switched, make_user):
    one = make_user(time_zone="UTC").id
    other = make_user(time_zone="UTC").id
    for uid in (one, other):
        fill(uid)
    mine, theirs = held(one), held(other)
    counts = dict(web._delete_counts(one))
    assert counts["Saved notes"] == mine["memory_note"]
    assert counts["Earlier versions of notes"] == mine["memory_revision"]
    assert counts["Your choices about notes"] == mine["memory_choice"]
    assert not set(MEMORY_TABLES) & set(counts)
    done = account.delete_account(one)
    assert done["deleted"] and {t: done["rows"][t] for t in MEMORY_TABLES} == mine
    assert held(one) == dict.fromkeys(MEMORY_TABLES, 0) and held(other) == theirs


def test_the_registries_name_the_three_tables():
    erased = [m.__table__.name for m in account.ERASED]
    assert set(MEMORY_TABLES) <= set(erased) and set(MEMORY_TABLES) <= {m.__table__.name for m in account.ADDED}
    assert erased.index("memory_revision") < erased.index("memory_note")  # a version before its note
    assert {m.__tablename__ for m in account.NOT_HEALTH} & set(MEMORY_TABLES) == {"memory_choice"}
    assert set(MEMORY_TABLES) <= set(fields.OTHER_TABLES)
    assert {web.EXTRA_DELETE_LABELS[t] for t in MEMORY_TABLES} == {"Saved notes", "Earlier versions of notes", "Your choices about notes"}


def test_a_choice_alone_is_no_health_data_and_a_note_is(person):
    assert web.holds_health_data(person) is False
    choose(person, True, False)
    assert web.holds_health_data(person) is False
    ok(save(person, by="web"))
    assert web.holds_health_data(person) is True


# ---------------------------------------------------------------- 4. the sweep

def test_the_sweep_takes_note_versions_past_90_days_and_never_a_note(switched, make_user, monkeypatch):
    _, clock = switched
    uid = make_user(time_zone="UTC").id
    choose(uid, True, True)
    note = ok(save(uid))["id"]
    ok(memory.edit(uid, note, {"text": "Changed.", "revision": 1}, "claude"))
    assert versions(uid) == 1
    clock[0] = NOW + timedelta(days=calllog.VERSION_DAYS - 1)
    later = ok(save(uid, HOME, kind="fact", subject="training"))["id"]
    ok(memory.edit(uid, later, {"text": "Trains at home.", "revision": 1}, "claude"))
    clock[0] = NOW + timedelta(days=calllog.VERSION_DAYS + 1)
    monkeypatch.setattr(calllog, "_swept_keys", None)
    monkeypatch.setattr(calllog, "_retry_keys", None)
    calllog.sweep()
    assert calllog._retry_keys is None
    assert versions(uid) == 1 and notes(uid) == 2  # the older version went; every note stays


# ---------------------------------------------------------------- 5. the field list

def test_the_field_list_names_the_three_tables_and_no_area_reads_them():
    read = {t for area in fields.AREAS.values() for t in area.tables}
    assert not set(MEMORY_TABLES) & read
    assert all(fields.OTHER_TABLES[t] for t in MEMORY_TABLES)


# ---------------------------------------------------------------- open ends of the first half

def test_over_the_write_limit_a_keyed_note_call_with_keep_off_gets_the_fixed_refusal(site, monkeypatch):
    """mcp_server._kept_over: the note gate runs before the kept answer is looked up, so an old key never answers
    already_done once keep is off; a share-off retry gets its own fixed bytes."""
    client, token, uid, _ = site
    choose(uid, True, False)
    saved = raw(client, token, "log", kind="context", details=DETAILS, key="note-key-0101")
    assert json.loads(saved) == memory.saved_privately()
    monkeypatch.setattr(common, "WRITE_LIMIT", 1)  # the window holds that write: every write from here is over
    # Over the limit a private save's key answers the limit's refusal whatever its text: the text never tells,
    # and nothing unwritten is called saved (the re-check of the review, 19 December).
    again = json.loads(raw(client, token, "log", kind="context", details=DETAILS, key="note-key-0101"))
    assert again["error"] == "too_many_writes"
    fresh = json.loads(raw(client, token, "log", kind="context", details=DETAILS, key="note-key-0102"))
    assert fresh["error"] == "too_many_writes"
    choose(uid, False, False)
    refusal = json.dumps(memory.not_allowed(), separators=(",", ":"), ensure_ascii=False)
    assert raw(client, token, "log", kind="context", details=DETAILS, key="note-key-0101") == refusal
    assert raw(client, token, "log", kind="context", details=DETAILS, key="note-key-0104") == refusal
    assert notes(uid) == 1  # the first one alone, which keep off leaves
