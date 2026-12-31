"""A new note only adds: an assistant's save takes the place of no other, and an old one is ended by edit_entry. Over /mcp, in process."""
import json

import pytest
from sqlalchemy import select

from app import db, memory_store
from tests.test_first_chat import KIDS, SURF, chat, kept  # noqa: F401 - fixture
from tests.test_rebirth_memory import choose, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def states(uid) -> dict:
    with db.new_session() as s:
        return {note.id: (note.state, note.revision, note.superseded_by) for note in s.scalars(
            select(memory_store.MemoryNote).where(memory_store.MemoryNote.user_id == uid))}


def replacing(old) -> dict:
    return {**SURF, "details": {**SURF["details"], "text": "Ride a green wave", "supersedes": old}}


@pytest.mark.parametrize("whole", [True, False])
def test_a_note_sent_to_replace_another_is_refused_and_both_ways_write_nothing(chat, whole):  # noqa: F811
    ask, uid = chat
    old, = kept(ask, SURF)
    before = states(uid)
    out = ask("log", **({"items": [KIDS, replacing(old)]} if whole else replacing(old)))
    assert out["error"] == "invalid_field" and "supersedes" in json.dumps(out) and "edit_entry" in json.dumps(out)
    assert states(uid) == before


def test_the_new_one_is_saved_and_the_old_one_ended_by_an_edit(chat):  # noqa: F811
    ask, uid = chat
    old, = kept(ask, SURF)
    new, = kept(ask, {**SURF, "details": {**SURF["details"], "text": "Ride a green wave"}})
    ok(ask("edit_entry", kind="context", entry_id=old, revision=1, state="done"))
    assert {id: state for id, (state, _, _) in states(uid).items()} == {old: "done", new: "active"}


def test_with_sharing_off_the_refusal_is_the_same_bytes_whether_the_id_is_there_or_not(chat):  # noqa: F811
    ask, uid = chat
    old, = kept(ask, SURF)
    choose(uid, True, False)
    assert json.dumps(ask("log", **replacing(old))) == json.dumps(ask("log", **replacing(999999)))
