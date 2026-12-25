"""The switch (contract switch): two settings, deleting on for every account, and a delete through an assistant that
takes two calls, the first of which deletes nothing.

Calls go through the real HTTP path (TestClient), as in tests/test_idempotency.py and tests/test_feedback.py, so the
wrapper, the call log and a write's key are the ones a real call has. A row's last change is moved by hand (older),
never by waiting: this machine's clock steps 1 to 2 ms.
"""

import hashlib
import importlib.util
import json
import re
import tempfile
from datetime import timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import event, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError

from app import agent_text, calllog, db, links, mcp_server, services, web
from app.config import ROOT
from app.db import make_engine
from app.models import CLAUDE_CAN, Base, CallLog, User
from tests.live import Bodyweight, LiftSession, Measurement, SavedFood, revision_of
from app.services import consent, entries

from . import text_rules as tr
from .conftest import TEST_DIR, alembic_config, lock_sql, sign
from .test_calllog import MARKER, rows
from .test_feedback import PUBLISHED, compact
from .test_inputs import without_inputs
from .test_idempotency import K, kept_as, keys, writer  # noqa: F401 - writer is a fixture
from .test_mcp import (
    CAN_AND_CANT, call, failed, model_texts, ok, one_user, registered_tools, set_switch, squat, tool_list,
)
from .test_trace import OWNER, sign_for
from .test_web import client, location, only_user, post, seam, sign_in, web_client  # noqa: F401
from .test_hardening_schema import before_0012

KINDS = ["lift_session", "bodyweight", "measurement", "food_entry", "cardio_entry", "saved_food", "routine",
         "program"]  # routines-and-programs.md decision 19: the program, as a routine
# a routine and the program keep no version, so no undo (routines.md 6, routines-and-programs.md R12)
UNDONE = [kind for kind in KINDS if kind not in ("routine", "program")]
PREVIEW_NOTE = ("Nothing was deleted. Show the person this entry and ask. Send the same kind and id with this confirm "
                "only when they say yes.")
MISMATCH_NOTE = ("That confirm does not match this entry as it stands, so nothing was deleted. Show the person the "
                 "entry and ask again.")
DELETED_NOTE = "Deleted. restore_entry with the same kind and id brings it back."
# 2026-12-15, the owner's yes (delete by link): RULE, DESCRIPTION and CONFIRM_WORDS name the link and the chat choice.
RULE = ("Delete only the entry the person named. When their words fit more than one, ask which first: never call "
        "delete_entry on a guess. The first delete_entry call deletes nothing: show the person the entry and its link, "
        "where they delete it. No link: ask, and delete only on a yes. After a delete, say what was deleted and that "
        "restore_entry brings it back. If the person did not want it deleted, restore it, and say they can turn "
        "deleting off on Settings.")
DESCRIPTION = (
    "Deletes one of the person's entries, saved foods, routines or their program. With no confirm, nothing is "
    "deleted: the answer is a preview, with dry_run true and the entry as it stands. By default it carries "
    "links.delete, a Spotter page where the person deletes the entry, and a confirm deletes nothing. When the person "
    "chose on Settings to confirm in the chat, the preview has a confirm code instead: send the same kind and id with "
    "that confirm to delete. A confirm that does not match the entry as it stands deletes nothing and returns the "
    "preview again. restore_entry brings a deleted entry back. " + RULE + " Allowed only when the person "
    "lets Claude delete; otherwise the answer is not_allowed.")
CONFIRM_WORDS = ("The confirm code from this entry's preview, when it gave one. Leave it out on the first call. Send it "
                 "only after the person has seen the entry and said yes.")
CLAUDE_CAN_WORDS = ("What the person allows Claude to do. log_delete (the default): everything, delete_entry too. log: "
                    "everything except delete_entry. Only the person can change it; Claude cannot.")


# ---------------------------------------------------------------- helpers

PROGRAM = {"name": "PPL", "blocks": [{"weeks": 8, "days": [{"weekday": "monday", "routine": "Push day"}]}]}  # routines-and-programs.md


def model_of(kind: str):
    return entries._deletable()[kind]


def make(account: int, kind: str) -> int:
    """One entry of this kind, through its own service."""
    made = {
        "lift_session": lambda: services.log_lifts(account, {"sets": squat(100)}, "claude"),
        "bodyweight": lambda: services.log_bodyweight(account, {"kg": 80}, "claude"),
        "measurement": lambda: services.log_measurement(account, {"kind": "waist", "value": 84}, "claude"),
        "food_entry": lambda: services.log_food(account, {"entries": [{"description": "Dal", "kcal": 180}]}, "claude"),
        "cardio_entry": lambda: services.log_cardio(account, {"exercise": "Treadmill Walk", "minutes": 30}, "claude"),
        "saved_food": lambda: services.save_food(account, {"name": "Roti", "serving_label": "1 roti",
                                                           "kcal_per_serving": 120}, "claude"),
        "routine": lambda: services.save_routine(account, {"name": "Push day", "lifts": [
            {"exercise": "Bench Press", "sets": 3, "reps": 8}]}, "claude"),
        "program": lambda: (services.save_routine(account, {"name": "Push day", "lifts": [  # the routine it names
            {"exercise": "Bench Press", "sets": 3, "reps": 8}]}, "web"),
                            services.save_program(account, PROGRAM, "claude"))[1],
    }[kind]()
    assert "error" not in made, made
    return made["ids"][0] if kind == "food_entry" else made["id"]


def edit(account: int, kind: str, entry_id: int) -> None:
    """One change of the entry, through the service that changes it: edit_entry, or save_food for a saved food."""
    if kind == "saved_food":
        done = services.save_food(account, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 130},
                                  "claude")
    elif kind == "program":  # the program likewise (routines-and-programs.md R9)
        done = services.save_program(account, {**PROGRAM, "blocks": [{"weeks": 4, "days": PROGRAM["blocks"][0][
            "days"]}]}, "claude")
    elif kind == "routine":  # a routine is changed by saving it again (routines.md decision 5)
        done = services.save_routine(account, {"name": "Push day", "lifts": [
            {"exercise": "Bench Press", "sets": 4, "reps": 8}]}, "claude")
    else:
        changes = {"lift_session": {"notes": "Edited"}, "bodyweight": {"kg": 81}, "measurement": {"value": 85},
                   "food_entry": {"kcal": 200}, "cardio_entry": {"minutes": 31}}[kind]
        done = services.edit_entry(account, kind, entry_id, changes, "claude")
    assert "error" not in done, done


def older(kind: str, entry_id: int, **back) -> None:
    """Move the row's last change back by hand, so the next change gives it another updated_at."""
    model = model_of(kind)
    with db.session_scope() as s:
        s.execute(update(model).where(model.id == entry_id).values(
            updated_at=db.utcnow() - timedelta(**(back or {"hours": 1}))))


def stored(kind: str, entry_id: int) -> dict:
    """Every stored column of the row, and a session's sets."""
    model = model_of(kind)
    with db.session_scope() as s:
        row = s.get(model, entry_id)
        out = {c.name: getattr(row, c.key) for c in model.__table__.columns}
        if isinstance(row, LiftSession):
            out["sets"] = [(x.id, x.exercise_id, x.set_number, x.weight_kg, x.reps) for x in row.sets]
        return out


def code_of(account: int, kind: str, entry_id: int) -> str:
    """The code a preview gives for the entry as it stands, from the service as an assistant calls it."""
    assert "error" not in services.set_delete_in_chat(account, "chat")  # 2026-12-15, delete by link: chat mode
    return services.delete_entry(account, kind, entry_id, "claude")["confirm"]


def named(kind: str, entry_id: int) -> dict:
    """An entry named as a change over chat names it: its kind, its id and its revision as it stands."""
    return {"kind": kind, "entry_id": entry_id, "revision": revision_of(kind, entry_id)}


def preview(http, token, kind: str, entry_id: int, **sent) -> dict:
    return ok(http, token, "delete_entry", {**named(kind, entry_id), **sent})


def ends(kind: str) -> list[str]:
    """What every answer of a write ends with (docs/rebirth.md, The switched surface): the entry's revision and a
    summary, which the kinds of SUMMED write themselves and the door adds to the others."""
    return ["summary", "revision"] if kind in SUMMED else ["revision", "summary"]


def live(kind: str, entry_id: int) -> bool:
    return stored(kind, entry_id)["deleted_at"] is None


# ---------------------------------------------------------------- decisions 7, 9 and 10: two calls, for each kind

@pytest.mark.parametrize("kind", KINDS)
def test_the_first_call_deletes_nothing_the_second_with_its_code_deletes_and_a_restore_brings_it_back(writer, kind):
    http, token, account = writer
    assert "error" not in services.set_delete_in_chat(account, "chat")  # 2026-12-15, delete by link: chat mode
    entry_id = make(account, kind)
    before = stored(kind, entry_id)
    first = preview(http, token, kind, entry_id)
    assert stored(kind, entry_id) == before  # not a column moved, updated_at least of all
    assert list(first) == ["kind", "id", "deleted", "dry_run", "entry", "confirm", "note", *ends(kind)]
    assert (first["kind"], first["id"], first["deleted"], first["dry_run"], first["note"]) == (
        kind, entry_id, False, True, PREVIEW_NOTE)
    assert re.fullmatch(r"[0-9a-f]{12}", first["confirm"]) and first["entry"]["deleted_at"] is None
    assert first["entry"] == services.get_entry(account, kind, entry_id)["entry"]  # the entry as it stands
    second = preview(http, token, kind, entry_id, confirm=first["confirm"])
    assert list(second) == ["kind", "id", "deleted", "entry", "note", "dry_run", *ends(kind)] and "confirm" not in second
    assert (first["revision"], second["revision"]) == (1, 2)  # a preview is no change, a delete is one
    assert (second["deleted"], second["dry_run"], second["note"]) == (True, False, DELETED_NOTE)
    assert not live(kind, entry_id) and second["entry"]["deleted_at"] is not None
    assert ok(http, token, "restore_entry", named(kind, entry_id))["restored"] is True
    assert live(kind, entry_id)


@pytest.mark.parametrize("kind", KINDS)
def test_a_preview_sets_nothing_and_writes_nothing_but_the_lock(writer, kind):
    """Through the service as an assistant calls it, every statement recorded: the only write is the lock, which on
    SQLite is an UPDATE that changes nothing. No version is kept, no row is flushed."""
    _, _, account = writer
    entry_id = make(account, kind)
    before = stored(kind, entry_id)
    statements: list[str] = []

    def record(_conn, _cursor, statement, *_):
        statements.append(" ".join(statement.split()))

    engine = db.get_engine()
    event.listen(engine, "before_cursor_execute", record)
    try:
        result = services.delete_entry(account, kind, entry_id, "claude")
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert result["dry_run"] is True and stored(kind, entry_id) == before
    writes = [s for s in statements if s.split()[0] in ("INSERT", "UPDATE", "DELETE")]
    lock = lock_sql(account)
    assert statements.count(lock) == 1 and [s for s in writes if s != lock] == []


@pytest.mark.parametrize("kind", KINDS)
def test_the_code_holds_for_the_entry_unchanged_and_moves_with_an_edit_and_with_a_delete_then_a_restore(writer, kind):
    _, _, account = writer
    entry_id = make(account, kind)
    older(kind, entry_id)
    first = code_of(account, kind, entry_id)
    assert code_of(account, kind, entry_id) == first  # the same entry, unchanged: the same code
    edit(account, kind, entry_id)
    edited = code_of(account, kind, entry_id)
    assert edited != first
    older(kind, entry_id, hours=2)
    before_delete = code_of(account, kind, entry_id)
    assert before_delete not in (first, edited)
    assert services.delete_entry(account, kind, entry_id)["deleted"] is True
    assert services.restore_entry(account, kind, entry_id)["restored"] is True
    assert code_of(account, kind, entry_id) not in (first, before_delete)


@pytest.mark.parametrize("kind", UNDONE)
def test_an_undo_of_an_edit_moves_the_code_too(make_user, kind):
    account = make_user().id
    entry_id = make(account, kind)
    edit(account, kind, entry_id)
    older(kind, entry_id)
    before = code_of(account, kind, entry_id)
    assert services.restore_entry(account, kind, entry_id, "claude", undo_edit=True)["undone"] is True
    assert code_of(account, kind, entry_id) != before


def test_every_other_write_that_changes_an_entry_moves_its_code(make_user):
    """A weigh-in or a measurement replaced by another on its day, the live one a restore sets aside, a food entry's
    estimate confirmed as the confirm page sends it, and a deleted saved food that save_food brings back."""
    account = make_user().id
    assert "error" not in services.update_settings(account, {"time_zone": "UTC"}, "web")
    weigh_in, waist = make(account, "bodyweight"), make(account, "measurement")
    older("bodyweight", weigh_in)
    older("measurement", waist)
    codes = {"bodyweight": code_of(account, "bodyweight", weigh_in), "measurement": code_of(account, "measurement",
                                                                                            waist)}
    assert services.log_bodyweight(account, {"kg": 82}, "claude")["replaced"]
    assert services.log_measurement(account, {"kind": "waist", "value": 86}, "claude")["replaced"]
    with db.session_scope() as s:
        assert entries.confirm_code(account, "bodyweight", s.get(Bodyweight, weigh_in)) != codes["bodyweight"]
        assert entries.confirm_code(account, "measurement", s.get(Measurement, waist)) != codes["measurement"]
    with db.session_scope() as s:
        live_one = s.scalar(select(Measurement.id).where(Measurement.deleted_at.is_(None)))
        weighed = s.scalar(select(Bodyweight.id).where(Bodyweight.deleted_at.is_(None)))
    older("measurement", live_one)
    before, beside = code_of(account, "measurement", live_one), code_of(account, "bodyweight", weighed)
    assert services.restore_entry(account, "measurement", waist)["replaced"][0]["id"] == live_one  # set aside
    with db.session_scope() as s:
        assert entries.confirm_code(account, "measurement", s.get(Measurement, live_one)) != before
    # Weigh-ins share a day (docs/contracts/stage-3.md): one brought back sets no other aside, and moves no other's code.
    assert services.restore_entry(account, "bodyweight", weigh_in)["replaced"] == []
    assert code_of(account, "bodyweight", weighed) == beside
    estimate = services.log_food(account, {"entries": [{"description": "Dal", "kcal": 180, "estimated": True, "portion": "1"}]},
                                 "claude")["ids"][0]
    older("food_entry", estimate)
    before = code_of(account, "food_entry", estimate)
    assert services.edit_entry(account, "food_entry", estimate, {"kcal": 180}, "web")["changed"] == ["kcal"]
    assert code_of(account, "food_entry", estimate) != before
    food = make(account, "saved_food")
    assert services.delete_entry(account, "saved_food", food)["deleted"] is True
    older("saved_food", food)
    with db.session_scope() as s:
        before = entries.confirm_code(account, "saved_food", s.get(SavedFood, food))
    make(account, "saved_food")  # the same name again: the deleted food comes back
    assert live("saved_food", food) and code_of(account, "saved_food", food) != before


@pytest.mark.old_side
def test_the_code_is_the_start_of_a_sha_256_of_the_account_the_kind_the_id_and_the_last_change(make_user):
    account = make_user().id
    entry_id = make(account, "bodyweight")
    at = stored("bodyweight", entry_id)["updated_at"]
    sha = hashlib.sha256(f"{account}|bodyweight|{entry_id}|{at.isoformat()}".encode()).hexdigest()
    assert code_of(account, "bodyweight", entry_id) == sha[:12]
    with db.session_scope() as s:
        row = s.get(model_of("bodyweight"), entry_id)
        assert entries.confirm_code(account + 1, "bodyweight", row) != sha[:12]  # another account: another code
        assert entries.confirm_code(account, "measurement", row) != sha[:12]  # another kind


def test_the_code_moves_with_the_last_change_the_revision_and_what_the_account_allows_each_alone(make_user):
    """On the stores the site uses the code rests on the revision and on what lets an assistant in as well, so a yes
    taken back and given again asks the person anew."""
    account = make_user().id
    entry_id = make(account, "bodyweight")
    with db.session_scope() as s:
        row = s.get(Bodyweight, entry_id)
        assert len({entries.confirm_code(a, kind, row) for a in (account, account + 1)
                    for kind in ("bodyweight", "measurement")}) == 4  # the account and the kind are in it
    codes = [code_of(account, "bodyweight", entry_id)]
    older("bodyweight", entry_id)
    codes.append(code_of(account, "bodyweight", entry_id))
    with db.session_scope() as s:
        s.execute(update(Bodyweight).values(revision=Bodyweight.revision + 1, updated_at=Bodyweight.updated_at))
    codes.append(code_of(account, "bodyweight", entry_id))
    consent.take_back(account, "assistant")
    consent.agree(account, ["assistant"])
    codes.append(code_of(account, "bodyweight", entry_id))
    assert len(set(codes)) == 4 and all(re.fullmatch(r"[0-9a-f]{12}", code) for code in codes)
    assert code_of(account, "bodyweight", entry_id) == codes[-1] and live("bodyweight", entry_id)


def other_codes(account: int, kind: str, entry_id: int, make_user) -> dict[str, str]:
    """Codes that are not this entry's as it stands: made up, another entry's, another person's for the same kind and
    id, and one from before an edit."""
    other = make(account, "bodyweight" if kind != "bodyweight" else "measurement")
    with db.session_scope() as s:
        theirs = entries.confirm_code(make_user().id, kind, s.get(model_of(kind), entry_id))
    older(kind, entry_id)
    stale = code_of(account, kind, entry_id)
    edit(account, kind, entry_id)
    return {"made up": "0123456789ab", "another entry's": code_of(account, "bodyweight" if kind != "bodyweight"
                                                                   else "measurement", other),
            "another person's": theirs, "from before an edit": stale, "empty": "", "a marker": MARKER}


@pytest.mark.parametrize("kind", KINDS)
def test_a_confirm_that_does_not_match_deletes_nothing_and_answers_the_preview_with_the_second_note(writer, make_user,
                                                                                                    kind):
    http, token, account = writer
    entry_id = make(account, kind)
    for what, code in other_codes(account, kind, entry_id, make_user).items():
        before = stored(kind, entry_id)
        again = preview(http, token, kind, entry_id, confirm=code)
        assert (again["deleted"], again["dry_run"], again["note"]) == (False, True, MISMATCH_NOTE), what
        assert again["confirm"] == code_of(account, kind, entry_id) != code, what  # the code that does match
        assert stored(kind, entry_id) == before and rows()[-1].outcome == "preview", what


def test_another_person_s_entry_is_not_found_on_both_calls(writer, make_user):
    http, token, _ = writer
    theirs = make(make_user().id, "bodyweight")
    for sent in ({}, {"confirm": "0123456789ab"}):
        assert failed(http, token, "delete_entry", {**named("bodyweight", theirs), **sent})["error"] == "not_found"
        assert (rows()[-1].outcome, rows()[-1].step) == ("refused", "check")
    assert live("bodyweight", theirs)


def test_an_unknown_kind_answers_as_before_on_both_calls(writer):
    http, token, account = writer
    for sent in ({}, {"confirm": "0123456789ab"}):
        assert failed(http, token, "delete_entry", {"kind": "goal", "entry_id": 1, **sent}) == \
            services.delete_entry(account, "goal", 1)


# ---------------------------------------------------------------- decision 12: the trace

def test_the_two_rows_read_preview_then_written_and_say_what_each_tried(writer):
    http, token, account = writer
    assert "error" not in services.set_delete_in_chat(account, "chat")  # 2026-12-15, delete by link: chat mode
    entry_id = make(account, "bodyweight")
    code = preview(http, token, "bodyweight", entry_id)["confirm"]
    preview(http, token, "bodyweight", entry_id, confirm=code)
    first, second = rows()[-2:]
    assert (first.function, first.outcome, first.ok, first.tried) == ("delete_entry", "preview", True,
                                                                      "entry_id kind=bodyweight revision")
    assert (second.function, second.outcome, second.ok, second.tried) == ("delete_entry", "written", True,
                                                                          "confirm entry_id kind=bodyweight revision")
    assert "confirm" in calllog.KNOWN_NAMES


def test_a_marker_sent_as_confirm_reaches_no_call_log_column_and_no_log_line(make_client, logs):
    client = make_client(auth_debug=True)
    token = sign()
    account = ok(client, token, "whoami")["account_id"]
    assert "error" not in services.set_delete_in_chat(account, "chat")  # 2026-12-15, delete by link: chat mode
    entry_id = make(account, "bodyweight")
    again = preview(client, token, "bodyweight", entry_id, confirm=MARKER)
    assert again["note"] == MISMATCH_NOTE and MARKER not in json.dumps(again)
    assert failed(client, token, "delete_entry", {"kind": "goal", "entry_id": 1, "confirm": MARKER})
    for row in rows():
        for column in CallLog.__table__.columns:
            assert MARKER not in str(getattr(row, column.key)), column.name
    assert "token verified" in logs.text  # debug logging was on
    assert MARKER not in logs.text and all(MARKER not in str(r.args) for r in logs.records)


# ---------------------------------------------------------------- decision 13: a write's key

def test_a_key_on_the_first_call_stays_free_and_the_second_sent_twice_deletes_once_with_repeat(writer):
    http, token, account = writer
    assert "error" not in services.set_delete_in_chat(account, "chat")  # 2026-12-15, delete by link: chat mode
    entry_id = make(account, "bodyweight")
    asked = {**named("bodyweight", entry_id), "key": K}
    first = call(http, token, "delete_entry", asked)
    assert first["structuredContent"]["dry_run"] is True and keys() == []  # a preview keeps no key
    assert call(http, token, "delete_entry", asked) == first
    assert [r.outcome for r in rows()[-2:]] == ["preview", "preview"]  # the same key, sent again, ran again
    sent = {**asked, "confirm": first["structuredContent"]["confirm"]}
    second = call(http, token, "delete_entry", sent)
    deleted_at = stored("bodyweight", entry_id)["deleted_at"]
    assert second["structuredContent"]["deleted"] is True and deleted_at is not None
    [kept] = keys()
    assert (kept.key, kept.operation, kept.answer) == (kept_as(K), "delete_entry", second["content"][0]["text"])
    assert call(http, token, "delete_entry", sent) == second  # the first answer, word for word
    assert stored("bodyweight", entry_id)["deleted_at"] == deleted_at  # deleted once
    assert [r.outcome for r in rows()[-2:]] == ["written", "repeat"]


# ---------------------------------------------------------------- decision 14: deleting turned off

def test_with_deleting_off_both_calls_are_not_allowed_before_the_service_and_the_entry_stays(writer, monkeypatch):
    http, token, account = writer
    entry_id = make(account, "bodyweight")
    sent = {**named("bodyweight", entry_id), "confirm": code_of(account, "bodyweight", entry_id), "key": K}
    kept = call(http, token, "delete_entry", sent)  # deleted, its key kept
    assert services.restore_entry(account, "bodyweight", entry_id)["restored"] is True
    set_switch(account, "log")
    monkeypatch.setattr(services, "delete_entry", lambda *a, **k: pytest.fail("the service ran"))
    for arguments in (named("bodyweight", entry_id), {**sent, "key": "other-key-01"}, sent):
        refused = failed(http, token, "delete_entry", arguments)
        assert refused == {"error": "not_allowed", "message": "This account lets Claude read and log, not delete.",
                           "fix": "The person can change what Claude may do on the Settings page.",
                           "links": {"settings": links.page("settings")}}
        assert (rows()[-1].outcome, rows()[-1].step) == ("refused", "permission")
    assert live("bodyweight", entry_id) and kept["structuredContent"]["deleted"] is True  # not the kept answer
    assert mcp_server.NOT_ALLOWED_MESSAGES == {"log": "This account lets Claude read and log, not delete."}


# ---------------------------------------------------------------- decision 11: a person's own click

@pytest.mark.parametrize("kind", ["bodyweight", "saved_food", "routine"])  # and Routines' (routines.md 11)
def test_both_web_deletes_delete_in_one_post_and_land_with_undo(client, kind):
    sign_in(client)
    account = only_user().id
    assert "error" not in services.update_settings(account, {"time_zone": "UTC"}, "web")
    entry_id = make(account, kind)
    path = {"saved_food": f"/foods/{entry_id}", "routine": f"/routines/{entry_id}"}.get(
        kind, f"/entries/{kind}/{entry_id}")
    landed = location(post(client, path + "/delete", revision=str(revision_of(kind, entry_id))))
    assert not live(kind, entry_id) and f"deleted={kind}:{entry_id}" in landed
    page = client.get(landed).text
    assert '<button class="link">Undo</button>' in page
    location(post(client, path + "/restore", revision=str(revision_of(kind, entry_id))))
    assert live(kind, entry_id)


# The kinds whose delete carries summary: the entry in one line (units.md R14).
SUMMED = {"lift_session", "bodyweight", "cardio_entry", "routine", "program"}  # the program: its line too


@pytest.mark.parametrize("kind", KINDS)
def test_the_service_called_as_the_routes_call_it_deletes_at_once_in_today_s_words(make_user, kind):
    account = make_user().id
    entry_id = make(account, kind)
    for by in (None, "web"):  # the routes send no by; anything but claude is the same
        result = services.delete_entry(account, kind, entry_id) if by is None else \
            services.delete_entry(account, kind, entry_id, by)
        assert list(result) == ["kind", "id", "deleted", "entry", "note", *(["summary"] if kind in SUMMED else [])]
        assert (result["kind"], result["id"], result["deleted"], result["note"]) == (kind, entry_id, True, DELETED_NOTE)
        assert not live(kind, entry_id)
        assert services.restore_entry(account, kind, entry_id)["restored"] is True


# ---------------------------------------------------------------- decisions 1, 2, 4, 5 and 6: the two settings

def test_a_function_missing_from_needs_is_refused_at_log_and_let_through_at_log_delete():
    """What not_allowed's words say. The guard at both settings is the start check: tests/test_mcp.py's
    test_a_function_without_a_level_stops_the_server_at_start."""
    assert "not_a_function" not in mcp_server.NEEDS
    assert mcp_server.not_allowed("not_a_function", "log") == {
        "error": "not_allowed", "message": mcp_server.NOT_ALLOWED_MESSAGES["log"], "fix": mcp_server.NOT_ALLOWED_FIX,
        "links": {"settings": links.page("settings")}}
    assert mcp_server.not_allowed("not_a_function", "log_delete") is None


def test_the_two_settings_are_the_default_first_and_the_needs_keep_their_three_words():
    assert CLAUDE_CAN == ("log_delete", "log") and mcp_server.LEVELS == ("read", "log", "log_delete")
    assert User.__table__.c.claude_can.default.arg == "log_delete"
    assert User.__table__.c.claude_can.server_default.arg.text == "'log'"  # decision 2: the database's stays
    assert {f for f in mcp_server.NEEDS if mcp_server.not_allowed(f, "log")} == {"delete_entry"}
    assert {f for f in mcp_server.NEEDS if mcp_server.not_allowed(f, "log_delete")} == set()
    assert mcp_server.not_allowed("not_a_function", "log")["error"] == "not_allowed"  # missing from NEEDS
    assert set(mcp_server.READ_FUNCTIONS) == {f for f, need in mcp_server.NEEDS.items() if need == "read"}


@pytest.mark.parametrize("stored_value", ["read", "admin", "", "LOG"])
def test_an_unknown_stored_value_is_refused_by_the_database_and_would_count_as_log(writer, stored_value):
    http, token, account = writer
    with pytest.raises(IntegrityError):  # ck_user_claude_can (hardening.md, decision 12)
        set_switch(account, stored_value)
    assert mcp_server.level_of(stored_value) == "log"
    assert mcp_server.not_allowed("delete_entry", stored_value)["error"] == "not_allowed"
    assert mcp_server.not_allowed("log", stored_value) is None
    assert ok(http, token, "log", {"kind": "bodyweight", "details": {"kg": 80}})["duplicate"] is False  # kept log_delete


def test_a_new_account_starts_at_log_delete_by_a_first_call_through_mcp(http):
    who = ok(http, sign(), "whoami")
    assert who["claude_can"] == "log_delete" == one_user().claude_can


def test_a_new_account_starts_at_log_delete_by_the_web_s_sign_in(client):
    sign_in(client)
    assert only_user().claude_can == "log_delete"
    page = client.get("/settings").text
    radios = re.findall(r'<input type="radio" name="claude_can" value="([a-z_]+)"( checked)?', page)
    assert radios == [("log_delete", " checked"), ("log", "")]  # two, the default first, the stored one checked


def test_set_claude_can_takes_the_two_values_and_refuses_read(make_user):
    account = make_user().id
    assert services.set_claude_can(account, "log") == {"claude_can": "log", "changed": True}
    assert services.set_claude_can(account, "log_delete") == {"claude_can": "log_delete", "changed": True}
    refused = services.set_claude_can(account, "read")
    assert (refused["error"], refused["message"], refused["fix"]) == (
        "invalid_field", "claude_can 'read' is not one of log_delete, log.", "Use one of: log_delete, log.")
    with db.session_scope() as s:
        assert s.get(User, account).claude_can == "log_delete"


def test_a_post_of_read_is_refused_in_the_page_s_words_and_nothing_is_stored(client):
    sign_in(client)
    before = only_user().updated_at
    r = post(client, "/settings/claude-can", claude_can="read")
    assert r.status_code == 400 and "Choose one of the two settings below." in r.text
    assert "claude_can &#39;read&#39;" not in r.text and "Use one of" not in r.text
    assert only_user().claude_can == "log_delete" and only_user().updated_at == before


# ---------------------------------------------------------------- decision 3: migration 0009

def test_0009_turns_every_account_to_log_delete_moves_no_updated_at_and_comes_down_changing_nothing():
    address = f"sqlite:///{(Path(tempfile.mkdtemp(dir=TEST_DIR)) / 'switch.db').as_posix()}"
    cfg = alembic_config(address)
    command.upgrade(cfg, "0008")
    engine = make_engine(address)
    held = {1: "read", 2: "log", 3: "log_delete", 4: "admin"}
    stamps = {user: f"2026-11-0{user} 08:00:00.00000{user}" for user in held}
    try:
        with engine.begin() as c:
            for user, value in held.items():
                c.exec_driver_sql("INSERT INTO user (id, provider, subject, claude_can, add_back_exercise_kcal, "
                                  "created_at, updated_at, last_seen_at) VALUES (?, 'workos', ?, ?, 0, ?, ?, ?)",
                                  (user, f"s{user}", value, stamps[user], stamps[user], stamps[user]))
        command.upgrade(cfg, "0009")
        read = "SELECT id, claude_can, updated_at, created_at, last_seen_at FROM user ORDER BY id"
        with engine.connect() as c:
            after = [tuple(r) for r in c.exec_driver_sql(read).all()]
            assert after == [(u, "log_delete", stamps[u], stamps[u], stamps[u]) for u in held]
            # The models match, but for the table 0010 adds (tests/test_routines.py holds it there).
            assert [(d[0], (d[3] if d[0] == "add_column" else d[1]).name) for d in before_0012(compare_metadata(MigrationContext.configure(c), Base.metadata))] == [
                ("add_table", "routine"), ("add_column", "weight_unit"), ("add_column", "distance_unit")]  # 0011's
            assert c.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() == "0009"
        command.downgrade(cfg, "0008")
        with engine.connect() as c:
            assert [tuple(r) for r in c.exec_driver_sql(read).all()] == after  # down changes no row
            assert c.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() == "0008"
    finally:
        engine.dispose()
    script = ScriptDirectory.from_config(cfg)
    assert script.get_revision("0009").down_revision == "0008" and "0009" in {r.revision for r in script.iterate_revisions(
        script.get_current_head(), "base")}  # one head, and 0009 on its line


def test_0009_s_statement_is_built_so_postgres_gets_user_quoted(monkeypatch):
    [path] = (ROOT / "migrations" / "versions").glob("0009_*.py")
    spec = importlib.util.spec_from_file_location("migration_0009", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sent = []
    monkeypatch.setattr(module, "op", type("Op", (), {"execute": staticmethod(sent.append)}))
    module.upgrade()
    [statement] = sent
    sql = str(statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    assert sql == "UPDATE \"user\" SET claude_can='log_delete' WHERE \"user\".claude_can != 'log_delete'"
    module.downgrade()
    assert sent == [statement]  # the downgrade sends nothing


# ---------------------------------------------------------------- decisions 15 to 18 and 20: the words a model reads

@pytest.mark.old_side
def test_the_rule_is_in_the_instructions_and_the_description_and_the_published_words_are_the_contract_s(http):
    assert mcp_server.DELETE_RULE == RULE and "Deleting: " + RULE + " " in mcp_server.INSTRUCTIONS
    tool = {t["name"]: t for t in tool_list(http, sign())}["delete_entry"]
    assert tool["description"] == DESCRIPTION
    assert tool["annotations"]["destructiveHint"] is True  # decision 20
    assert list(tool["inputSchema"]["properties"]) == ["kind", "entry_id", "confirm", "key"]
    assert tool["inputSchema"]["required"] == ["kind", "entry_id"]
    assert tool["inputSchema"]["properties"]["confirm"]["description"] == CONFIRM_WORDS
    # Ruling round 1: kind and entry_id name a saved food too, and since routines.md a routine. edit_entry keeps the
    # shared words.
    assert tool["inputSchema"]["properties"]["kind"]["description"] == (  # and log's five words (log-and-guide.md, 52)
        "lift_session or lifts, bodyweight, measurement, food_entry or food, cardio_entry or cardio. Or saved_food, "
        "routine or program.")
    assert tool["inputSchema"]["properties"]["entry_id"]["description"] == mcp_server.RESTORE_ID_DESCRIPTION == (
        mcp_server.ENTRY_ID_DESCRIPTION + " A saved food's id comes from save_food or find_food, a routine's from "
                                          "save_routine or get_routines, the program's from save_program or "
                                          "get_routines.")
    edit = {t["name"]: t for t in tool_list(http, sign())}["edit_entry"]["inputSchema"]["properties"]
    assert (edit["kind"]["description"], edit["entry_id"]["description"]) == (
        mcp_server.KIND_DESCRIPTION, mcp_server.ENTRY_ID_DESCRIPTION)
    for words in (tool["inputSchema"]["properties"]["kind"]["description"],
                  tool["inputSchema"]["properties"]["entry_id"]["description"]):
        assert tr.check(words, tr.CLAUDE) == [], words
    out = tool["outputSchema"]
    assert set(out["required"]) == {"kind", "id", "deleted", "dry_run", "entry"}
    words = {name: spec["description"] for name, spec in out["properties"].items()}
    assert words == {
        "kind": "The entry's kind.", "id": "The entry's id. restore_entry takes it, with the same kind.",
        "deleted": "True: the entry is deleted. False: a preview, and nothing was deleted. A deleted entry is hidden.",
        "dry_run": "True: a preview, and nothing was deleted. False: the entry was deleted.",
        "entry": "The entry as it stands, with the fields of its kind.",
        "confirm": "On a preview with no links.delete: the code to send back as confirm, with the same kind and id, "
                   "once the person has said yes.",  # 2026-12-15, delete by link
        "note": "What to do next on a preview, or how to undo a delete.",
        "summary": "The entry in one line, in the person's units, to show the person before they say yes. Null for a "
                   "measurement, a food entry or a saved food.",  # units.md R14
        "links": "On a preview for an account that confirms deletes on a page: the page where the person deletes the "
                 "entry. Put links last in a reply."}  # 2026-12-15, delete by link
    who = {t["name"]: t for t in tool_list(http, sign())}["whoami"]
    assert who["outputSchema"]["properties"]["claude_can"]["description"] == CLAUDE_CAN_WORDS


def test_the_rule_is_in_the_words_the_site_serves_and_delete_entry_asks_for_the_revision(http):
    """The words of the stores the site uses (app/agent_text.py): the same rule, the same two calls, and the entry's
    revision with each (docs/rebirth.md, The switched surface)."""
    assert "Deleting: " + RULE + " " in agent_text.INSTRUCTIONS
    tools = {t["name"]: t for t in tool_list(http, sign())}
    tool = tools["delete_entry"]
    said = tool["description"]
    assert RULE in said and tr.check(CONFIRM_WORDS, tr.CLAUDE) == []
    for words in ("With no confirm, nothing is deleted: the answer is a preview, with dry_run true and the entry as it "
                  "stands.", "By default it carries links.delete, a Spotter page where the person deletes the entry, "
                  "and a confirm deletes nothing.", "the preview has a confirm code instead: send the same kind and id "
                  "with that confirm to delete.", "restore_entry brings a deleted entry back.",
                  "Allowed only when the person lets Claude delete. Otherwise the answer is not_allowed."):
        assert words in said, words
    assert tool["annotations"]["destructiveHint"] is True  # decision 20
    assert list(tool["inputSchema"]["properties"]) == ["kind", "entry_id", "confirm", "revision", "key"]
    assert tool["inputSchema"]["required"] == ["kind", "entry_id"]
    assert tool["inputSchema"]["properties"]["confirm"]["description"] == CONFIRM_WORDS
    assert set(tool["outputSchema"]["required"]) >= {"kind", "id", "deleted", "dry_run", "entry"}
    assert tools["whoami"]["outputSchema"]["properties"]["claude_can"]["description"] == CLAUDE_CAN_WORDS


def test_the_instructions_are_4084_characters_under_the_cap_and_still_end_with_the_plan_line_sentence():
    text = mcp_server.INSTRUCTIONS
    # data-on-request.md: DATA_RULE joined; exercise-list.md C4c
    # 2026-11-20: the sleep routing sentence, the shorter Goals sentence, the meal sentence
    # log-and-guide.md L2: log's routing sentence in place of the sleep sentence
    assert len(text) == 4092 < 4096  # 2026-12-15, delete by link: 4,084 before
    for words in (text, agent_text.INSTRUCTIONS):  # and the words the site serves
        assert words.endswith("Where a goal carries plan_line, say it as written, and do not also quote latest, "
                              "should_be_today or ahead_by.")


def test_the_instructions_name_settings_for_three_acts_only():
    named = [s for s in re.split(r"(?<=[.:;])\s+", mcp_server.INSTRUCTIONS) if "Settings" in s]
    assert named == ["If the person did not want it deleted, restore it, and say they can turn deleting off on "
                     "Settings.",  # turning deleting off: the third act (decision 16)
                     "Exporting the person's data and deleting their account are the person's own clicks on Settings:",
                     "say they are on Settings."]
    served = [s for s in re.split(r"(?<=[.:;])\s+", agent_text.INSTRUCTIONS) if "Settings" in s]
    assert served == [named[0],  # the words the site serves: the same three, and turning notes on or off
                      "Exporting data and deleting the account are the person's own clicks on Settings:",
                      "Only they turn notes on or off, on Private notes under Settings."]


@pytest.mark.old_side
def test_only_whoami_and_delete_entry_differ_in_the_published_list_and_owner_feedback_does_not(make_client):
    client = make_client(owner_user_id=OWNER)
    tools = {name: hashlib.sha256(compact(t).encode()).hexdigest() for name, t in registered_tools(client).items()}
    moved = {name for name, sha in PUBLISHED.items() if tools[name] != sha}
    assert moved == set()  # PUBLISHED holds the two new hashes: tests/test_feedback.py


def test_every_new_text_keeps_the_text_rules():
    for text in (RULE, DESCRIPTION, CONFIRM_WORDS, CLAUDE_CAN_WORDS):
        assert tr.check(text, tr.CLAUDE) == [], text
    for text in (PREVIEW_NOTE, MISMATCH_NOTE):
        assert tr.check(text, tr.SUMMARY) == [], text
    for text in (*web.CLAUDE_CAN_LINES.values(), *web.CLAUDE_CAN_LABELS.values(), *web.SWITCH_ERROR_WORDS.values(),
                 web.SWITCH_ERROR_GENERAL):
        assert tr.check(text, tr.PAGE) == [], text
    assert entries.PREVIEW_NOTE == PREVIEW_NOTE and entries.MISMATCH_NOTE == MISMATCH_NOTE


# ---------------------------------------------------------------- decision 19: the pages and the docs

def test_read_only_is_a_label_on_no_page(client):
    sign_in(client)
    pages = {path: client.get(path).text for path in ("/", "/settings", "/privacy", "/hi")}
    for path, page in pages.items():
        assert "Read only" not in page and "read only" not in page, path
    words = " ".join(re.sub(r"<[^>]+>", "", pages["/"]).replace("&#34;", '"').split())
    assert 'A switch on Settings has two settings: "Read, log and delete" and "Read and log". It starts at ' \
           '"Read, log and delete".' in words


def test_no_text_says_three_settings_or_names_read_only_as_a_setting(http):
    sources = [ROOT / "README.md", CAN_AND_CANT, ROOT / "docs" / "evals.md", Path(web.HERE) / "web.py",
               ROOT / "evals" / "judge.py", *(Path(web.HERE) / "templates").glob("*.html")]
    texts = {str(p): p.read_text(encoding="utf-8") for p in sources}
    texts.update(model_texts(http, sign()))
    for where, text in texts.items():
        flat = " ".join(text.split())
        for words in ("three settings", "one of the three settings", "one of the three and", "Read only", "set it to read only", "set to read only",
                      "read: read only", "(read, log", "`read`, `log`"):
            assert words not in flat, (where, words)


def test_can_and_cant_and_the_readme_say_the_two_calls_and_the_two_settings():
    text = " ".join(CAN_AND_CANT.read_text(encoding="utf-8").split())
    # 2026-12-15, the owner's yes (delete by link): the link by default, the two calls in the chat.
    for said in ("`delete_entry` with no `confirm` deletes nothing: it answers with `dry_run` true and the entry as it "
                 "stands. By default it also gives `links.delete`, a Spotter page that shows the entry with a Delete "
                 "button.",
                 "Then a delete takes two calls: the first answers with a `confirm` code in place of the link,",
                 "When a person did not want an entry deleted, Claude restores it and says deleting can be turned off "
                 "there.",
                 "| `delete_entry` | Deletes an entry: a preview with a link to the page where the person deletes it, "
                 "or, if they chose the chat on Settings, a preview, then the delete once they say yes. |",
                 "| `log_delete` (the default) | Everything, `delete_entry` too. |",
                 "With `log`, `delete_entry` answers `not_allowed`, and nothing is deleted.",
                 "It is a write, allowed at both settings."):
        assert said in text, said
    readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    assert ("**You set the limit.** The assistant can read, log and delete. One switch on Settings turns deleting "
            "off. By default the assistant shows you the entry and a link, and you press Delete on that page. On "
            "Settings you can choose to say yes in the chat instead.") in readme  # 2026-12-15, delete by link
