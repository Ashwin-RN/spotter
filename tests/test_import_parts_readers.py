"""P6, package C, on the folded surface: the readers of an import written in parts and the words an assistant reads
about it. The import page's list and record carry a run's progress; a run batch's undo stops it through
import_parts.stop and answers the shape the page reads; the export gives a run's state in import_batches.csv and the
parts not written in import_unwritten.csv, only when there are any, and an account with no run exports byte for byte
as before; get_log, get_log_page, get_trends and the day page say an import is still being written where its days
meet theirs; import_entries' accepted answer has its words and its field.

The runs and parts are written by hand through app/import_store.py's models, as the runner leaves them; the readers
are package A's own (import_parts.progress, writing_span, unwritten and stop), each behind a spy that counts its calls
and calls it. never stands only where a test says a reader is not reached. Off the folded surface none of them is
called. Synthetic data only; no network; in-process clients only; the clock is frozen at NOW."""

import csv
import dataclasses
import hashlib
import io
import json
import zipfile
from datetime import date, timedelta

import pytest

from app import agent_text, db, import_store, mcp_schemas
from app.services import export, import_history, import_parts, import_undo, log, trends
from tests import text_rules as tr
from tests.test_rebirth_activity_surfaces import call, listed
from tests.test_rebirth_agent_surface import MIXED, mixed  # noqa: F401 - a fixture
from tests.test_rebirth_memory import NOW, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, sign_in, web_client  # noqa: F401 - fixtures

PAGE = "/settings/import"


# ---------------------------------------------------------------- rows written by hand

def a_batch(uid, status="published", *, namespace=None, ready=1, digest="a") -> int:
    with db.session_scope() as s:
        row = import_store.Batch(
            user_id=uid, namespace=namespace, source_digest=digest * 64, status=status, ready=ready, duplicate=0,
            changed=0, ambiguous=0, excluded=0, invalid=0, created_at=NOW,
            published_at=NOW if status in ("published", "undone") else None, expires_at=NOW + timedelta(hours=24))
        s.add(row)
        s.flush()
        return row.id


def an_item(uid, batch, kind, entry_id, outcome="written", part=0):
    with db.session_scope() as s:
        s.add(import_store.Item(user_id=uid, batch_id=batch, namespace=None, source_id=None, part=part, occurrence=1,
                                content="c" * 64, outcome=outcome, kind=kind, entry_id=entry_id,
                                revision=2 if outcome == "updated" else 1,
                                prior_revision=1 if outcome == "updated" else None))


def an_undo(uid, batch, reverted=1, kept=0):
    with db.session_scope() as s:
        s.add(import_store.Undo(user_id=uid, batch_id=batch, reverted=reverted, kept=kept, expired=0, gone=0,
                                created_at=NOW))


def a_run(uid, batch, state="writing", *, reason=None, entries=61_500, written=24_000, done_at=None, review=0):
    accepted = None if state in ("checking", "ready") else NOW
    with db.session_scope() as s:
        s.add(import_store.Run(user_id=uid, batch_id=batch, state=state, reason=reason, by="web", plan_version=1,
                               accepted_version=1 if accepted else None, created_at=NOW, updated_at=NOW,
                               accepted_at=accepted, done_at=done_at, entries_total=entries,
                               entries_written=written, parts_total=62, parts_done=24, review_parts=review))


def a_part(uid, batch, number, state="todo", *, start=date(2016, 1, 3), end=date(2026, 12, 10), reason=None,
           units=()):
    """A part as the runner's plan stores it: its days (start and end) and its units, each (kind, day, values)."""
    days = sorted({start, end} | {on for _, on, _ in units})
    payload = {"v": 1, "days": [{"d": d, "kind": "bodyweight", "date": on.isoformat(), "part": None, "seen": [],
                                 "keys": []} for d, on in enumerate(days)], "groups": [],
               "units": [{"k": k, "kind": kind, "d": days.index(on), "values": values}
                         for k, (kind, on, values) in enumerate(units, start=1)]}
    with db.session_scope() as s:
        s.add(import_store.Part(user_id=uid, batch_id=batch, number=number, state=state, reason=reason, entries=1_000,
                                sets=0, from_date=start, to_date=end, payload=json.dumps(payload)))


def progress_of(state="writing", **changed) -> import_parts.Progress:
    values = dict(state=state, reason=None, entries_total=61_500, entries_written=24_000, parts_total=62,
                  parts_done=24, review=0, next_at=None, undo_total=0, undo_done=0, first=date(2016, 1, 3),
                  last=date(2026, 12, 10))
    return import_parts.Progress(**{**values, **changed})


def never(*_, **__):
    raise AssertionError("called on an account with no run")


READERS = {name: getattr(import_parts, name) for name in ("progress", "writing_span", "unwritten", "stop")}


def spy(monkeypatch, name) -> list:
    """import_parts' own function name (as imported, never a stand-in set before), each call's arguments after the
    session kept in the list returned."""
    real, asked = READERS[name], []

    def counted(s, *args, **kwargs):
        asked.append(args)
        return real(s, *args, **kwargs)

    monkeypatch.setattr(import_parts, name, counted)
    return asked


@pytest.fixture
def no_run_calls(monkeypatch):
    """Every reader of a run raises if called: an account with no run never reaches import_parts."""
    for name in ("progress", "writing_span", "unwritten", "stop"):
        monkeypatch.setattr(import_parts, name, never)


def read_csv(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))


# ---------------------------------------------------------------- the import page's list, record and undo

def test_history_lists_progress(person, monkeypatch):
    plain = a_batch(person, digest="a")
    an_item(person, plain, "bodyweight", 7)
    writing = a_batch(person, digest="b", namespace="hevy")
    an_item(person, writing, "lift_session", 8)
    a_run(person, writing, "writing")
    a_part(person, writing, 25)
    looking = a_batch(person, digest="c")
    a_run(person, looking, "done", written=61_500, review=3)
    shown = {writing: progress_of(), looking: progress_of("done", entries_written=61_500, review=3, first=None,
                                                          last=None)}
    asked = spy(monkeypatch, "progress")
    listed_ = {b["id"]: b for b in import_history.listing(person)}
    assert listed_[plain]["state"] == "Imported" and listed_[plain]["progress"] is None
    assert listed_[writing]["state"] == "Writing" and listed_[writing]["kinds"] == "1 lift session"
    assert listed_[writing]["progress"] == dataclasses.asdict(shown[writing])
    assert listed_[looking]["state"] == "Imported, 3 days to look at"
    assert sorted(b for _, b in asked) == sorted([writing, looking])  # a batch with no run is never asked
    record = import_history.record(person, writing)
    assert record["progress"] == dataclasses.asdict(shown[writing]) and record["state"] == "Writing"
    assert import_history.record(person, plain)["progress"] is None


@pytest.mark.parametrize("state,words", [("queued", "Accepted"), ("waiting", "Waiting"), ("paused", "Paused"),
                                         ("undoing", "Undoing")])
def test_each_unfinished_state_has_its_word_in_the_list(person, monkeypatch, state, words):
    batch = a_batch(person)
    a_run(person, batch, state, reason="stuck" if state == "paused" else None)
    assert [b["state"] for b in import_history.listing(person)] == [words]


def test_undo_of_a_run_batch_answers_the_shape_the_page_reads(site, monkeypatch):
    client, _, uid, _ = site
    batch = a_batch(uid)
    an_item(uid, batch, "bodyweight", 7)
    an_item(uid, batch, "bodyweight", 9, outcome="updated")
    a_run(uid, batch, "writing")
    stopped = spy(monkeypatch, "stop")
    view = import_history.undo_view(uid, batch)
    with db.new_session() as s:
        code = import_undo._code(s.get(import_store.Batch, batch))
    assert view["code"] == code and view["batch"] == batch and view["any"] is True
    assert (view["goes"]["count"], view["back"]["count"], view["expired"]["count"]) == (1, 1, 0)
    assert view["progress"] == dataclasses.asdict(progress_of(first=None, last=None))
    assert import_history.undo(uid, batch, "0" * 24)["error"] == "not_found" and stopped == []
    done = import_history.undo(uid, batch, code)
    assert done["batch"]["id"] == batch and done["state"] == "undoing", done
    assert [(a[0].id, a[1].id, a[2], a[3]) for a in stopped] == [(uid, batch, code, "web")]
    progress = import_history.record(uid, batch)["progress"]
    assert (progress["state"], progress["undo_total"], progress["undo_done"]) == ("undoing", 1, 0)
    stopped.clear()
    answered = client.post(PAGE, data={"csrf_token": _csrf(client), "action": "undo", "batch": str(batch),
                                       "code": code})
    assert answered.status_code == 303 and answered.headers["location"] == f"{PAGE}?batch={batch}"
    assert [(a[0].id, a[1].id, a[2], a[3]) for a in stopped] == [(uid, batch, code, "web")]


def test_a_run_still_being_checked_has_nothing_to_undo(person, monkeypatch):
    batch = a_batch(person, "staged")
    a_run(person, batch, "ready")
    monkeypatch.setattr(import_parts, "stop", never)
    with db.new_session() as s:
        code = import_undo._code(s.get(import_store.Batch, batch))
    assert import_history.undo(person, batch, code)["error"] == "nothing_to_undo"
    assert import_history.undo_view(person, batch) is None


def _csrf(client) -> str:
    from tests.test_rebirth_import_page import session_of
    return session_of(client)["csrf"]


# ---------------------------------------------------------------- the export

def test_export_part_way_and_unwritten_file(person, monkeypatch, tmp_path):
    plain = a_batch(person, digest="a")
    writing = a_batch(person, digest="b")
    an_item(person, writing, "bodyweight", 7)
    a_run(person, writing, "writing")
    a_part(person, writing, 24, "done", units=[("bodyweight", date(2016, 1, 2), {"kg": 79.5})])  # written: left out
    a_part(person, writing, 25, units=[("bodyweight", date(2016, 1, 3), {"kg": 80.5})])
    a_part(person, writing, 26, "review", reason="changed", units=[("food_entry", date(2016, 1, 4), {"dedupe_key": "k", "entries": [
               {"o": 1, "meal": "lunch", "description": "Rice", "kcal": 640, "source": "you_said",
                "estimated": False}]})])
    asked = spy(monkeypatch, "unwritten")
    whole = ok(export.export_data(person))
    files = whole["files"]
    names = list(files)
    assert names.index("import_mappings.csv") + 1 == names.index("import_unwritten.csv") == len(names) - 5
    assert names[-2:] == ["README.txt", "manifest.csv"]
    unwritten = read_csv(files["import_unwritten.csv"])
    assert [list(r) for r in unwritten[:1]] == [["batch_id", "part", "state", "kind", "date", "values"]]
    assert [tuple(r.values()) for r in unwritten] == [
        (str(writing), "25", "todo", "bodyweight", "2016-01-03", '{"kg":80.5}'),
        (str(writing), "26", "review", "food_entry", "2016-01-04",
         '{"description":"Rice","estimated":false,"kcal":640,"meal":"lunch","source":"you_said"}')]
    assert whole["rows"]["import_unwritten.csv"] == 2 and asked
    states = {r["batch_id"]: r["state"] for r in read_csv(files["import_batches.csv"]) if r["row"] == "batch"}
    assert states == {str(plain): "published", str(writing): "writing"}
    readme = files["README.txt"]
    assert readme.index("import_mappings.csv") < readme.index("import_unwritten.csv") < readme.index("manifest.csv")
    assert "writing" in readme.split("import_mappings.csv")[0]  # import_batches.csv's line names a run's states
    manifest = {r["file"]: r["rows"] for r in read_csv(files["manifest.csv"])}
    assert manifest["import_unwritten.csv"] == "2"
    sink = tmp_path / "out.zip"
    token = export.SINK.set(sink)
    try:
        streamed = ok(export.export_data(person))
    finally:
        export.SINK.reset(token)
    with zipfile.ZipFile(sink) as z:
        assert z.namelist() == names
        assert all(z.read(n).decode("utf-8") == files[n] for n in names if isinstance(files[n], str))
    assert streamed["rows"] == whole["rows"]


def test_a_run_with_no_part_left_exports_its_state_and_no_unwritten_file(person, monkeypatch):
    undoing = a_batch(person)
    a_run(person, undoing, "undoing")
    a_part(person, undoing, 1, "skipped")
    finished = a_batch(person, digest="b")
    a_run(person, finished, "done")
    a_part(person, finished, 1, "done")
    monkeypatch.setattr(import_parts, "unwritten", never)
    files = ok(export.export_data(person))["files"]
    assert "import_unwritten.csv" not in files and "import_unwritten" not in files["README.txt"]
    states = {r["batch_id"]: r["state"] for r in read_csv(files["import_batches.csv"]) if r["row"] == "batch"}
    assert states == {str(undoing): "undoing", str(finished): "published"}


# Each file's SHA-256 (first 16 hex digits) as export.py at c6b5f6f wrote it for the two accounts below, recorded on
# that tree before package C changed export.py: an account with imports and no run must export these exact bytes.
NO_IMPORTS = (
    ('account.csv', '1f7c3375c278cdd1'), ('lift_sessions.csv', '5fb97e54eaaa4669'),
    ('lift_sets.csv', '76f469a71e6da1d5'), ('bodyweight.csv', '625f6f9cf91bdf80'),
    ('measurements.csv', '0df6922c7dce1a35'), ('goals.csv', '0d41d6e83c5ad524'),
    ('saved_foods.csv', '18610617e0e4da7d'), ('routines.csv', '27d1fb1735b2ce8a'),
    ('programs.csv', 'a4c8b844ea3275b4'), ('food_entries.csv', '7f8ff3bad32e9810'),
    ('cardio_entries.csv', 'f09a35057f82bb42'), ('entry_versions.csv', '619b5f0a95a8be86'),
    ('feedback.csv', '3febd3ed0fb3e3e9'), ('weight_metadata.csv', 'd8c73cbdf6afee94'),
    ('weight_revisions.csv', 'd0b80966089b842d'), ('measurement_events.csv', '8d472c82750a6300'),
    ('measurement_revisions.csv', 'd0b80966089b842d'), ('lift_session_metadata.csv', '6ebe216b69598444'),
    ('cardio_metadata.csv', '6ebe216b69598444'), ('climb_metadata.csv', 'f4f13a32790401c6'),
    ('food_entry_metadata.csv', '6ebe216b69598444'), ('saved_food_metadata.csv', 'eabef43840ea67f8'),
    ('goal_metadata.csv', 'eabef43840ea67f8'), ('routine_metadata.csv', 'eabef43840ea67f8'),
    ('program_metadata.csv', 'eabef43840ea67f8'), ('fitness_revisions.csv', '619b5f0a95a8be86'),
    ('plan_changes.csv', '6334cd071f8de54c'), ('own_exercises.csv', '4df9f97a6d75eba3'),
    ('import_batches.csv', 'b6643c6ea86195d5'), ('import_mappings.csv', '1a54862051f6d11d'),
    ('day_facts.csv', '2307721b5446fd8e'), ('target_changes.csv', '792e6d62cdc87a96'),
    ('README.txt', '698ae2dd50287bdb'), ('manifest.csv', 'd9dad845235de7f4'),
)
WITHOUT_RUNS = (
    ('account.csv', '1f7c3375c278cdd1'), ('lift_sessions.csv', '5fb97e54eaaa4669'),
    ('lift_sets.csv', '76f469a71e6da1d5'), ('bodyweight.csv', '625f6f9cf91bdf80'),
    ('measurements.csv', '0df6922c7dce1a35'), ('goals.csv', '0d41d6e83c5ad524'),
    ('saved_foods.csv', '18610617e0e4da7d'), ('routines.csv', '27d1fb1735b2ce8a'),
    ('programs.csv', 'a4c8b844ea3275b4'), ('food_entries.csv', '7f8ff3bad32e9810'),
    ('cardio_entries.csv', 'f09a35057f82bb42'), ('entry_versions.csv', '619b5f0a95a8be86'),
    ('feedback.csv', '3febd3ed0fb3e3e9'), ('weight_metadata.csv', 'd8c73cbdf6afee94'),
    ('weight_revisions.csv', 'd0b80966089b842d'), ('measurement_events.csv', '8d472c82750a6300'),
    ('measurement_revisions.csv', 'd0b80966089b842d'), ('lift_session_metadata.csv', '6ebe216b69598444'),
    ('cardio_metadata.csv', '6ebe216b69598444'), ('climb_metadata.csv', 'f4f13a32790401c6'),
    ('food_entry_metadata.csv', '6ebe216b69598444'), ('saved_food_metadata.csv', 'eabef43840ea67f8'),
    ('goal_metadata.csv', 'eabef43840ea67f8'), ('routine_metadata.csv', 'eabef43840ea67f8'),
    ('program_metadata.csv', 'eabef43840ea67f8'), ('fitness_revisions.csv', '619b5f0a95a8be86'),
    ('plan_changes.csv', '6334cd071f8de54c'), ('own_exercises.csv', '4df9f97a6d75eba3'),
    ('import_batches.csv', '8dcb151ba9e39e8c'), ('import_mappings.csv', '1a54862051f6d11d'),
    ('day_facts.csv', '2307721b5446fd8e'), ('target_changes.csv', '792e6d62cdc87a96'),
    ('README.txt', '698ae2dd50287bdb'), ('manifest.csv', '3b5b772c5186b4f2'),
)


def _digests(files: dict) -> list:
    """[(name, digest)] in the order the archive holds them: the files' order is part of the bytes."""
    return [(name, hashlib.sha256(text if isinstance(text, bytes) else text.encode("utf-8")).hexdigest()[:16])
            for name, text in files.items()]


def test_export_without_runs_unchanged(person, make_user, no_run_calls):
    assert _digests(ok(export.export_data(person))["files"]) == list(NO_IMPORTS)
    first = a_batch(person, namespace="hevy", digest="a")
    an_item(person, first, "bodyweight", 7)
    an_item(person, first, "lift_session", 8)
    second = a_batch(person, digest="b", ready=2)
    an_item(person, second, "bodyweight", 9)
    an_item(person, second, "bodyweight", 10, outcome="updated")
    with db.session_scope() as s:
        s.get(import_store.Batch, second).status = "undone"
    an_undo(person, second, kept=1)
    a_batch(person, "staged", digest="c")
    a_batch(person, "cancelled", digest="d")
    assert _digests(ok(export.export_data(person))["files"]) == list(WITHOUT_RUNS)


@pytest.mark.parametrize("mixed", list(MIXED), indirect=True)
def test_off_the_folded_surface_no_reader_asks_for_a_run(mixed, no_run_calls):
    _, _, uid = mixed
    assert "import_unwritten.csv" not in ok(export.export_data(uid))["files"]
    assert "import_note" not in ok(log.get_log(uid)) and "import_note" not in ok(trends.get_trends(uid))


# ---------------------------------------------------------------- the reads say an import is still being written

def spanning(monkeypatch, uid, batch) -> list:
    """The batch's run writing, its one todo part from 3 Jan 2016 to 10 Dec 2026, and the real writing_span counted:
    the user ids it was asked for."""
    a_part(uid, batch, 25)
    return spy(monkeypatch, "writing_span")


NOTE = "An import is still being written for 3 Jan 2016 to 10 Dec 2026: these totals may grow."


def test_get_log_day_page_and_trends_say_part_way(site, monkeypatch):
    client, token, uid, _ = site
    monkeypatch.setattr(import_parts, "writing_span", never)
    assert "import_note" not in ok(log.get_log(uid)) and "import_note" not in ok(trends.get_trends(uid))
    batch = a_batch(uid)
    a_run(uid, batch, "writing")
    asked = spanning(monkeypatch, uid, batch)
    assert ok(log.get_log(uid, date="2026-12-10"))["import_note"] == NOTE
    assert ok(log.get_log(uid, date="2026-12-16", days=7))["import_note"] == NOTE
    assert "import_note" not in ok(log.get_log(uid, date="2026-12-12", days=2))  # days after the span's last
    assert ok(log.get_log_page(uid, date="2025-01-10"))["import_note"] == NOTE
    assert ok(trends.get_trends(uid))["import_note"] == NOTE
    assert asked and {a[0] for a in asked} == {uid}
    assert call(client, token, "get_log", date="2026-12-10")["import_note"] == NOTE  # fits the published schema
    assert call(client, token, "get_trends")["import_note"] == NOTE
    schemas = listed(client, token)
    for name in ("get_log", "get_trends"):
        field = schemas[name]["outputSchema"]["properties"]["import_note"]
        assert field["description"] == agent_text.IMPORT_NOTE_WORDS
        assert "import_note" not in schemas[name]["outputSchema"].get("required", [])


def test_a_run_done_or_only_checked_says_nothing(person, monkeypatch):
    for state, digest in (("done", "a"), ("ready", "b"), ("checking", "c"), ("stopped", "d")):
        a_run(person, a_batch(person, "staged" if state in ("ready", "checking") else "published", digest=digest),
              state)
    monkeypatch.setattr(import_parts, "writing_span", never)
    assert "import_note" not in ok(log.get_log(person)) and "import_note" not in ok(trends.get_trends(person))


def test_the_day_page_draws_the_import_note(site, monkeypatch):
    """Needs web.day_page (package B's file) to pass get_log's import_note to day.html: see the hand-over."""
    client, _, uid, _ = site
    batch = a_batch(uid)
    a_run(uid, batch, "writing")
    spanning(monkeypatch, uid, batch)
    inside = " ".join(client.get("/day/2026-12-10").text.split())
    assert NOTE in inside
    assert NOTE not in " ".join(client.get("/day/2026-12-12").text.split())


# ---------------------------------------------------------------- the chat's accepted answer

def test_chat_accepted_answer_and_schema(site):
    client, token, _, _ = site
    assert agent_text.IMPORT_ACCEPTED.format(entries="1,000 entries", next_at="22 Dec, 2:05 pm") == (
        "Accepted: 1,000 entries. Spotter writes them itself, from about 22 Dec, 2:05 pm. Nothing more to send.")
    _, result = mcp_schemas.folded_import(agent_text)
    assert result.model_fields["accepted"].description == agent_text.IMPORT_RESULT_WORDS["accepted"]
    tool = listed(client, token)["import_entries"]
    schema = tool["outputSchema"]
    assert "accepted" in schema["properties"] and "accepted" not in schema.get("required", [])
    for field in ("accepted", "within_import_limit", "note", "import_limit"):
        assert schema["properties"][field]["description"] == agent_text.IMPORT_RESULT_WORDS[field], field
    description = tool["description"]
    assert "accepted true" in description and "in parts" in description and "50,000" in description
    for text in (agent_text.IMPORT_ACCEPTED, agent_text.IMPORT_ACCEPTED_NOW, agent_text.IMPORT_ACCEPTED_SPLIT,
                 agent_text.IMPORT_ACCEPTED_QUEUED, agent_text.IMPORT_PROGRESS, agent_text.IMPORT_SPAN_NOTE,
                 agent_text.IMPORT_NOTE_WORDS, description,
                 *(agent_text.IMPORT_RESULT_WORDS[f] for f in ("accepted", "within_import_limit", "note"))):
        assert not tr.check(text, tr.CLAUDE), text


@pytest.mark.parametrize("mixed", list(MIXED), indirect=True)
def test_off_the_folded_surface_no_function_gains_a_field(mixed):
    client, token, _ = mixed
    tools = listed(client, token)
    assert "accepted" not in tools["import_entries"]["outputSchema"]["properties"]
    for name in ("get_log", "get_trends"):
        assert "import_note" not in tools[name]["outputSchema"]["properties"]
