"""Own data only, for the nine tables the pilot and Stage 2 added, with the new weight store switched on.

Users A and B. B holds rows in every one of the nine tables, and a legacy weigh-in from before the switch. For each
(table, operation) pair below, A calls with B's id, key or token, the strongest one A could send: B's real id at B's
current revision, B's real key with the very same arguments, B's real token on the channel it was made for. The answer
must be the very same one A gets for an id or token that does not exist, and every column of every row B owns in these
tables (and in the legacy bodyweight table) must be as it was. A keyed write with B's key is a fresh write of A's own.
With A empty and B full, A's reads match an empty account's word for word and hold nothing of B's.

Each refusal has a positive control: the same call by the owner reaches the row, so no case passes only because a gate
refused before the lookup ran. tests/test_isolation.py's guard names each table here in EXEMPT, pointing to REACH.
"""

import json
import re
from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app import config, context_api, db, exercises, services
from app import weight_store as store
from app.context_models import ContextClimb
from app.models import Base, User, user_tables
from app.services import athlete_context as context
from app.services import consent, progress, weight
from app.services import context_import as upload
from app.services.context_activity import climb_history, record_climb
from app.services.context_queries import get_data_batch
from app.services.context_timeline import read_timeline
from app.services.export import export_data
from app.services.fields import AREAS
from tests.conftest import claims, new_database, rpc, settings, sign
from tests.test_isolation import EXEMPT
from tests.test_rebirth_weight import DAY, NOW, YESTERDAY, weigh
from tests.test_web import post, seam, sign_in, web_client  # noqa: F401 - seam and web_client are fixtures

NINE = ("weight_reading", "weight_revision", "weight_proposal", "fitness_receipt", "athlete_context_permission",
        "athlete_context_record", "athlete_context_version", "athlete_context_receipt", "context_climb")
MISSING = 10 ** 9
MISSING_TOKEN = "Zz9" * 11            # the shape of a real proposal token, held by nobody
MISSING_NOTE = "0" * 32               # the shape of a real note id, held by nobody
NOTE = "B private shoulder note 7Q"
NOTE2 = "B private shoulder note 7Q, second"
CLIMB = dict(on=date(2026, 12, 15), scale="V", grade="6", attempts=3, completed=True)
CSV = b"Day,Type,Scale\n2026-12-16,bodyweight,80.71\n"
CSV_COLUMNS = {"date": "Day", "kind": "Type", "weight": "Scale"}
# B's numbers, each a value nothing of A's or of an empty account could hold by chance.
SENTINELS = ("80.37", "80.61", "80.83", "80.29", "80.47", "91.13", "92.41", "77.13", "61.25", "80.71",
             NOTE, NOTE2, "user_B")

# table -> the tests in this file that hold A away from B's rows in it. test_the_reach_map_names_the_nine checks it.
REACH = {
    "weight_reading": ("test_a_gets_not_found_for_bs_reading", "test_a_reading_id_is_never_read_as_another_kind",
                       "test_a_gets_the_same_answer_over_mcp", "test_a_gets_the_same_page_for_bs_reading",
                       "test_as_import_never_matches_bs_readings"),
    "weight_revision": ("test_a_gets_not_found_for_bs_reading[edited-undo_edit]", "test_reads_at_large",
                        "test_a_export_holds_none_of_bs_weight_history"),
    "weight_proposal": ("test_a_cannot_resolve_bs_proposal", "test_a_cannot_confirm_or_cancel_bs_import",
                        "test_a_gets_the_same_answer_over_mcp", "test_a_gets_the_same_page_for_bs_proposal"),
    "fitness_receipt": ("test_bs_key_is_a_fresh_write_for_a", "test_bs_key_over_mcp_is_a_fresh_write_for_a"),
    "athlete_context_permission": ("test_permissions_are_per_person",),
    "athlete_context_record": ("test_a_cannot_change_bs_note", "test_bs_note_key_is_a_fresh_note_for_a",
                               "test_a_gets_the_same_page_for_bs_note", "test_plateau_shows_a_none_of_bs_notes",
                               "test_reads_at_large"),
    "athlete_context_version": ("test_a_cannot_change_bs_note", "test_reads_at_large"),
    "athlete_context_receipt": ("test_bs_note_key_is_a_fresh_note_for_a", "test_reads_at_large"),
    "context_climb": ("test_bs_climb_key_is_a_fresh_climb_for_a", "test_bs_climb_key_on_the_page_is_a_fresh_climb_for_a",
                      "test_reads_at_large"),
}


def held(user_id: int) -> dict:
    """Every column of every row the person owns in the nine tables and the legacy bodyweight table, read fresh."""
    out = {}
    with db.new_session() as s:
        for name in (*NINE, "bodyweight"):
            table = Base.metadata.tables[name]
            query = select(table).where(table.c.user_id == user_id).order_by(*table.primary_key.columns)
            out[name] = [dict(row) for row in s.execute(query).mappings()]
    return out


def revision_of(entry_id: int) -> int:
    with db.new_session() as s:
        row = s.get(store.Weight, entry_id)
        return row.revision if row is not None else 1


def outcome(call):
    """The answer, or the refusal a context service raises, as a dict to compare."""
    try:
        return call()
    except (context.ContextError, ValueError) as exc:
        return {"raised": type(exc).__name__, "code": str(exc)}


def sent_log(kg=None, key=None) -> dict:
    """log's arguments as an assistant sends them: a weigh-in, or with no kg one set of Bench Press."""
    if kg is None:
        return {"kind": "lifts", "date": DAY, "parts": [{"movement": "Bench Press", "weight_kg": 61.25, "reps": 7}],
                "key": key}
    return {"kind": "bodyweight", "date": DAY, "details": {"kg": kg, "mode": "reading"}, "key": key}

pytestmark = pytest.mark.old_side  # only weight is switched here; the pilot's tables are the rest


@pytest.fixture
def world(tmp_path, monkeypatch, make_user):
    """A and B on a freshly migrated database, B's legacy weigh-in written before the switch, then B's rows in each of
    the nine tables. A is the web sign-in's own subject, so a web client signs in as A."""
    previous = config.get_settings()
    url = "sqlite:///" + (tmp_path / "isolation.db").as_posix()
    new_database(url)
    monkeypatch.setattr(db, "utcnow", lambda: NOW)
    with upload._CACHE_LOCK:
        upload._DRAFTS.clear()
    try:
        config.use_settings(settings(database_url=url))
        with db.session_scope() as s:
            exercises.sync(s)
        a = make_user(subject="user_01WEB", time_zone="UTC")
        b = make_user(subject="user_B", time_zone="UTC")
        legacy = services.log_bodyweight(b.id, {"kg": 77.13, "date": "2026-12-10"}, "web")["id"]
        db.dispose()
        engine = db.make_engine(url)
        try:
            store.activate(engine, writer="candidate", historical_max=500)
        finally:
            engine.dispose()
        options = dict(database_url=url, rebuild_enabled=True, weight_writer="candidate")
        config.use_settings(settings(**options))
        with db.session_scope() as s:  # both may delete in the chat, set before any receipt holds their authority
            for uid in (a.id, b.id):
                person = s.get(User, uid)
                person.claude_can, person.delete_in_chat = "log_delete", True
        ids = SimpleNamespace(legacy=legacy)
        ids.live = weigh(b.id, 80.37, YESTERDAY)["id"]
        ids.edited = weigh(b.id, 80.61, DAY)["id"]
        assert services.edit_entry(b.id, "bodyweight", ids.edited, {"kg": 80.83, "revision": 1}, "web")["changed"]
        ids.deleted = weigh(b.id, 80.29, DAY)["id"]
        assert services.delete_entry(b.id, "bodyweight", ids.deleted, "web", revision=1)["deleted"]
        ids.keys = {"done": "b-done-weight-01", "lift": "b-done-lift-0001", "hold": "b-hold-weight-01"}
        ids.sent = {"done": sent_log(80.47, ids.keys["done"]), "lift": sent_log(key=ids.keys["lift"]),
                    "hold": sent_log(91.13, ids.keys["hold"])}
        ids.work = {"done": lambda uid: weigh(uid, 80.47, DAY),
                    "lift": lambda uid: services.log_lifts(uid, {"date": DAY, "sets": [
                        {"exercise": "Bench Press", "weight_kg": 61.25, "reps": 7}]}, "claude"),
                    "hold": lambda uid: weigh(uid, 91.13, DAY)}
        ids.answers = {}
        for name in ("done", "lift"):
            ids.answers[name] = weight.atomic(b.id, "log", ids.keys[name], ids.sent[name],
                                              lambda name=name: ids.work[name](b.id))
            assert "id" in ids.answers[name], ids.answers[name]
        context.set_permissions(b.id, retain=True, share=True)
        ids.note = context.create(b.id, key="b-note-create-1", kind="constraint", scope="Bench Press", text=NOTE,
                                  confirmed=True)["id"]
        assert context.edit(b.id, ids.note, key="b-note-edit-01", expected_revision=1, kind="constraint",
                            scope="Bench Press", text=NOTE2, confirmed=True)["revision"] == 2
        ids.climb_key = "b-climb-key-01"
        ids.climb = record_climb(b.id, **CLIMB, key=ids.climb_key, approved=True)["id"]
        # The proposals last, on today's readings as they stand, so nothing B writes after moves them.
        chat = weight.atomic(b.id, "log", ids.keys["hold"], ids.sent["hold"], lambda: ids.work["hold"](b.id))
        page = services.log_bodyweight(b.id, {"kg": 92.41, "date": DAY, "mode": "reading"}, "web")
        assert chat["error"] == page["error"] == "ask_first"
        ids.answers["hold"] = chat
        ids.tokens = {"chat": chat["proposal"], "page": page["proposal"]}
        rows = held(b.id)
        assert all(rows[name] for name in (*NINE, "bodyweight")), {k: len(v) for k, v in rows.items()}
        assert held(a.id) == {name: [] for name in (*NINE, "bodyweight")}
        yield SimpleNamespace(a=a.id, b=b.id, ids=ids, options=options)
    finally:
        with upload._CACHE_LOCK:
            upload._DRAFTS.clear()
        db.dispose()
        config.use_settings(previous)


def test_the_reach_map_names_the_nine():
    assert set(REACH) == set(NINE) and set(NINE) <= set(user_tables())
    names = {name for tests in REACH.values() for name in tests}
    assert {n.split("[")[0] for n in names} <= set(globals())
    for table, tests in REACH.items():  # once the guard names a table, its reason names these same tests
        reason = EXEMPT.get(table)
        assert reason is None or all(name in reason for name in tests), (table, reason)


# ---------------------------------------------------------------- weight_reading and weight_revision, by id

WEIGHT_OPS = {
    "get_entry": lambda u, i, r: services.get_entry(u, "bodyweight", i),
    "delete_page": lambda u, i, r: services.entry_to_delete(u, "bodyweight", i),
    "edit_web": lambda u, i, r: services.edit_entry(u, "bodyweight", i, {"kg": 80.9, "revision": r}, "web"),
    "edit_claude": lambda u, i, r: services.edit_entry(u, "bodyweight", i, {"kg": 80.9}, "claude"),
    "delete_web": lambda u, i, r: services.delete_entry(u, "bodyweight", i, "web", revision=r),
    "delete_claude": lambda u, i, r: services.delete_entry(u, "bodyweight", i, "claude", confirm="0" * 12,
                                                           revision=r),
    "restore_web": lambda u, i, r: services.restore_entry(u, "bodyweight", i, "web", revision=r),
    "restore_claude": lambda u, i, r: services.restore_entry(u, "bodyweight", i, "claude"),
    "undo_edit": lambda u, i, r: services.restore_entry(u, "bodyweight", i, "web", undo_edit=True, revision=r),
}
# The row of B's each operation reaches when B sends it: its positive control.
OWNER_TARGET = {"get_entry": "live", "delete_page": "live", "edit_web": "live", "edit_claude": "live",
                "delete_web": "live", "delete_claude": "live", "restore_web": "deleted", "restore_claude": "deleted",
                "undo_edit": "edited"}
TARGETS = ("live", "edited", "deleted", "legacy")
WEIGHT_PAIRS = [(t, op) for t in TARGETS for op in WEIGHT_OPS]


@pytest.mark.parametrize("target,op", WEIGHT_PAIRS, ids=[f"{t}-{o}" for t, o in WEIGHT_PAIRS])
def test_a_gets_not_found_for_bs_reading(world, target, op):
    entry_id = getattr(world.ids, target)
    revision = revision_of(entry_id)  # B's current revision: only ownership can refuse it
    before = held(world.b)
    mine = WEIGHT_OPS[op](world.a, entry_id, revision)
    missing = WEIGHT_OPS[op](world.a, MISSING, revision)
    assert mine.get("error") == "not_found", mine
    assert mine == missing  # word for word: nothing tells A the id exists
    assert held(world.b) == before


@pytest.mark.parametrize("op", WEIGHT_OPS)
def test_the_owner_reaches_the_row_with_the_same_call(world, op):
    entry_id = getattr(world.ids, OWNER_TARGET[op])
    result = WEIGHT_OPS[op](world.b, entry_id, revision_of(entry_id))
    assert "error" not in result and result["id"] == entry_id, result


@pytest.mark.parametrize("kind", ["measurement", "lift_session", "food_entry", "cardio_entry", "weight_reading",
                                  "weight_revision", "bodyweight_reading"])
def test_a_reading_id_is_never_read_as_another_kind(world, kind):
    """B's reading ids and legacy id under every other kind name: the answer A gets for an id that does not exist."""
    before = held(world.b)
    for entry_id in (world.ids.live, world.ids.deleted, world.ids.legacy):
        for call in (services.get_entry, services.entry_to_delete, services.delete_entry, services.restore_entry):
            assert call(world.a, kind, entry_id) == call(world.a, kind, MISSING), (call.__name__, entry_id)
    assert held(world.b) == before
    assert min(world.ids.live, world.ids.edited, world.ids.deleted) > 500 >= world.ids.legacy  # no id is both


def test_a_export_holds_none_of_bs_weight_history(world):
    mine, theirs = export_data(world.a)["rows"], export_data(world.b)["rows"]
    assert theirs["weight_revisions.csv"] == 2 and theirs["weight_metadata.csv"] == 4
    assert mine["weight_revisions.csv"] == mine["weight_metadata.csv"] == mine["bodyweight.csv"] == 0
    assert export_data(world.a, legacy=True)["rows"]["bodyweight.csv"] == 0
    assert export_data(world.b, legacy=True)["rows"]["bodyweight.csv"] == 1


def test_as_weigh_ins_on_bs_day_are_as_own(world, make_user):
    """B's exact value and date is no duplicate for A, and B's baseline never holds A's reading for asking."""
    before = held(world.b)
    first = weigh(world.a, 80.47)
    far = weigh(make_user(time_zone="UTC").id, 91.13)
    for r in (first, far):
        assert r["duplicate"] is False and "error" not in r and r["trend"]["weigh_ins"] == 1, r
    assert held(world.b) == before


def test_as_import_never_matches_bs_readings(world):
    """A imports B's own days and values: nothing of B's is already there or takes the day for A."""
    rows = [{"kind": "bodyweight", "date": "2026-12-14", "weight": 79.93},
            {"kind": "bodyweight", "date": YESTERDAY, "weight": 80.37}]
    sent = {"rows": rows, "dry_run": False, "weight_unit": "kg"}
    assert services.import_entries(world.b, {**sent, "rows": rows[:1]}, "claude")["row_outcomes"]["written"] == 1
    before = held(world.b)
    for dry in (True, False):
        r = services.import_entries(world.a, {**sent, "dry_run": dry}, "claude")
        assert r["row_outcomes"] == {"written": 2, "already_there": 0, "day_taken": 0, "failed": 0}, r
    assert held(world.b) == before
    assert services.import_entries(world.b, sent, "claude")["row_outcomes"]["written"] == 0  # B's own do match


# ---------------------------------------------------------------- weight_proposal, by token

PROPOSAL_PAIRS = [(token, action, by) for token in ("chat", "page") for action in ("confirm", "cancel")
                  for by in ("claude", "web")]


@pytest.mark.parametrize("token,action,by", PROPOSAL_PAIRS, ids=["-".join(p) for p in PROPOSAL_PAIRS])
def test_a_cannot_resolve_bs_proposal(world, token, action, by):
    secret = world.ids.tokens[token]
    before = held(world.b)
    for call in (lambda t: weight.resolve(world.a, t, action, by),
                 lambda t: services.log_bodyweight(world.a, {"action": action, "proposal": t}, by)):
        mine, missing = call(secret), call(MISSING_TOKEN)
        assert mine.get("error") == "proposal_expired" and mine == missing, mine
    assert held(world.b) == before
    channel = "claude" if token == "chat" else "web"
    kept = weight.resolve(world.b, secret, "confirm", channel)  # still B's to confirm
    assert kept["weigh_in"]["kg"] == (91.13 if token == "chat" else 92.41), kept


@pytest.mark.parametrize("action", ["confirm", "cancel"])
def test_a_cannot_confirm_or_cancel_bs_import(world, action):
    draft = upload.preview(world.b, CSV, columns=CSV_COLUMNS, weight_unit="kg")
    assert "token" in draft, draft
    before = held(world.b)
    assert [r for r in before["weight_proposal"] if r["payload"].find("import") >= 0], "the preview holds a proposal"
    call = upload.confirm if action == "confirm" else upload.cancel
    assert call(world.a, draft["token"]) == call(world.a, MISSING_TOKEN)
    assert held(world.b) == before
    assert upload.confirm(world.b, draft["token"])["counts"], "B's preview still confirms"


def test_as_take_back_invalidates_only_as_own(world):
    before = held(world.b)
    consent.take_back(world.a, "assistant")
    assert held(world.b) == before
    assert weight.resolve(world.b, world.ids.tokens["chat"], "confirm", "claude")["weigh_in"]["kg"] == 91.13


# ---------------------------------------------------------------- fitness_receipt, by key

@pytest.mark.parametrize("name", ["done", "lift", "hold"])
def test_bs_key_is_a_fresh_write_for_a(world, name):
    ids = world.ids
    before = held(world.b)
    mine = weight.atomic(world.a, "log", ids.keys[name], ids.sent[name], lambda: ids.work[name](world.a))
    assert "error" not in mine and mine["id"] != ids.answers[name].get("id"), mine  # A's own, never B's answer
    assert mine.get("proposal") is None  # B's baseline never holds A's reading
    assert held(world.b) == before
    assert len(held(world.a)["fitness_receipt"]) == 1
    again = weight.atomic(world.b, "log", ids.keys[name], ids.sent[name], lambda: pytest.fail("B's work ran again"))
    assert again == ids.answers[name]  # B's key still gives B's own answer


# ---------------------------------------------------------------- athlete_context_*, by id and by key

NOTE_FIELDS = dict(kind="constraint", scope="Bench Press", text="A was here", confirmed=True)
NOTE_OPS = {
    "edit": lambda u, i: context.edit(u, i, key="a-note-edit-01", expected_revision=2, **NOTE_FIELDS),
    "restore": lambda u, i: context.restore(u, i, key="a-note-restore", expected_revision=2, restore_revision=1,
                                            confirmed=True),
    "erase": lambda u, i: context.erase(u, i, key="a-note-erase-1", expected_revision=2, confirmed=True),
}


@pytest.mark.parametrize("op", NOTE_OPS)
def test_a_cannot_change_bs_note(world, op):
    context.set_permissions(world.a, retain=True, share=True)  # so the lookup, not a gate, answers
    before = held(world.b)
    mine = outcome(lambda: NOTE_OPS[op](world.a, world.ids.note))
    assert mine == {"raised": "ContextError", "code": "revision_conflict"}
    assert mine == outcome(lambda: NOTE_OPS[op](world.a, MISSING_NOTE))
    assert held(world.b) == before
    assert context.list_records(world.a) == []
    assert NOTE_OPS[op](world.b, world.ids.note)["revision"] == 3  # the owner's same call goes through


def test_bs_note_key_is_a_fresh_note_for_a(world):
    context.set_permissions(world.a, retain=True, share=True)
    before = held(world.b)
    mine = context.create(world.a, key="b-note-create-1", kind="constraint", scope="Bench Press", text=NOTE,
                          confirmed=True)
    assert mine["id"] != world.ids.note and mine["revision"] == 1
    edited = context.edit(world.a, mine["id"], key="b-note-edit-01", expected_revision=1, kind="constraint",
                          scope="Bench Press", text=NOTE2, confirmed=True)
    assert edited == {"id": mine["id"], "revision": 2}
    assert held(world.b) == before
    assert [r["id"] for r in context.list_records(world.a)] == [mine["id"]]
    assert context.create(world.b, key="b-note-create-1", kind="constraint", scope="Bench Press", text=NOTE,
                          confirmed=True) == {"id": world.ids.note, "revision": 1}  # B's replay, B's own receipt


def test_permissions_are_per_person(world):
    assert context.permissions(world.a) == {"retain": False, "share": False}  # B's yes is not A's
    assert context.list_records(world.a) == [] and context.records_for_read(world.a, "Bench Press") == ()
    before = held(world.b)
    context.set_permissions(world.a, retain=True, share=True)
    mine = context.create(world.a, key="a-own-note-01", kind="constraint", scope="Bench Press", text="A's own",
                          confirmed=True)
    context.set_permissions(world.a, retain=False, share=False)  # purges A's notes, never B's
    assert held(world.b) == before
    assert [r["text"] for r in context.records_for_read(world.b, "Bench Press")] == [NOTE2]
    context.set_permissions(world.a, retain=True, share=True)
    mine = context.create(world.a, key="a-own-note-02", kind="constraint", scope="Bench Press", text="A's own",
                          confirmed=True)
    context.set_permissions(world.b, retain=False, share=False)  # B's purge leaves A's note
    assert [r["id"] for r in context.list_records(world.a)] == [mine["id"]]
    assert [r["text"] for r in context.records_for_read(world.a, "Bench Press")] == ["A's own"]


def test_plateau_shows_a_none_of_bs_notes(world):
    context.set_permissions(world.a, retain=True, share=True)
    for day in ("2026-11-19", "2026-12-03", DAY):
        services.log_lifts(world.a, {"date": day, "sets": [{"exercise": "Bench Press", "weight_kg": 80, "reps": 5}]},
                           "web")
    mine = context_api.review(world.a, job="plateau", exercise="Bench Press")
    theirs = context_api.review(world.b, job="plateau", exercise="Bench Press")
    assert "error" not in mine and mine["evidence"]["context"] == [], mine
    assert [c["text"] for c in theirs["evidence"]["context"]] == [NOTE2]  # B's own note reaches B
    assert NOTE not in json.dumps(mine) and mine["evidence"]["evidence"]["sessions"] == 3


# ---------------------------------------------------------------- context_climb, by request key

def test_bs_climb_key_is_a_fresh_climb_for_a(world):
    before = held(world.b)
    same = record_climb(world.a, **CLIMB, key=world.ids.climb_key, approved=True)
    other = record_climb(world.a, **{**CLIMB, "grade": "7"}, key=world.ids.climb_key + "x", approved=True)
    assert same["status"] == other["status"] == "recorded" and world.ids.climb not in (same["id"], other["id"])
    assert record_climb(world.a, **{**CLIMB, "grade": "8"}, key=world.ids.climb_key, approved=True) == {
        "status": "key_conflict"}  # A's own first use of the key, never B's
    assert held(world.b) == before
    window = dict(start=date(2026, 12, 1), end=date(2026, 12, 17))
    assert sum(g["climbs"] for g in climb_history(world.a, **window)["groups"]) == 2
    assert sum(g["climbs"] for g in climb_history(world.b, **window)["groups"]) == 1
    assert record_climb(world.b, **CLIMB, key=world.ids.climb_key, approved=True) == {
        "status": "recorded", "id": world.ids.climb}


# ---------------------------------------------------------------- reads at large: A empty, B full

def reads(uid: int) -> dict:
    """Every read A's assistant or page could make of the person's own rows, keyed by what it is."""
    out = {"get_log": services.get_log(uid, days=14), "get_trends": services.get_trends(uid),
           "get_progress": services.get_progress(uid), "bench": services.get_progress(uid, "Bench Press"),
           "what_is_logged": services.what_is_logged(uid),
           "timeline": context_api.review(uid, job="timeline", start="2026-11-20", end=DAY),
           "climbing": context_api.review(uid, job="climbing", start="2026-11-20", end=DAY),
           "cursor": read_timeline(uid, start=date(2026, 12, 10), end=date(2026, 12, 17),
                                   before=f"{DAY}:bodyweight:{MISSING}"),
           "batch": get_data_batch(uid, [{"area": "weigh_ins"}, {"area": "lift_sets"}, {"area": "days"}]),
           "notes": (context.permissions(uid), context.list_records(uid), context.records_for_read(uid)),
           "get_days": services.get_days(uid), "bodyweight_view": progress.bodyweight_view(uid)}
    for area in (name for name, area in AREAS.items() if area.here()):
        out[f"get_data:{area}"] = services.get_data(uid, {"area": area})
    exported = export_data(uid)
    out["export"] = {name: text for name, text in exported["files"].items() if name != "account.csv"}
    return out


def test_reads_at_large(world, make_user):
    """A's reads match an empty account's word for word, none answers with an error, and B's same reads show B's."""
    empty = make_user(subject="user_C", time_zone="UTC")
    with db.session_scope() as s:
        person = s.get(User, empty.id)
        person.claude_can, person.delete_in_chat = "log_delete", True
    mine, blank, theirs = reads(world.a), reads(empty.id), reads(world.b)
    assert mine == blank
    errors = {k: v for k, v in mine.items() if isinstance(v, dict) and "error" in v}
    errors.update({f"batch:{i}": r for i, r in enumerate(mine["batch"]["results"]) if "error" in r})
    assert not errors, errors
    text, their_text = json.dumps(mine, default=str), json.dumps(theirs, default=str)
    for sentinel in SENTINELS[:-1]:
        assert sentinel not in text, sentinel
    for sentinel in ("80.37", "80.83", "80.47", "61.25", NOTE2):
        assert sentinel in their_text, sentinel  # the reads do reach these rows for their owner
    who = services.whoami(world.a)
    assert who["account_id"] == world.a and "user_B" not in json.dumps(who, default=str)
    assert "athlete_context.json" not in mine["export"] and "context_climbs.csv" not in mine["export"]
    assert {"athlete_context.json", "context_climbs.csv", "context_notes.csv"} <= set(theirs["export"])


def test_get_data_has_no_context_area(world):
    """No get_data area serves notes or climbs: asking for one is refused for both, with the same words."""
    for area in ("context", "athlete_context_record", "context_climb", "weight_revision", "weight_proposal"):
        mine = services.get_data(world.a, {"area": area})
        assert "error" in mine and mine == services.get_data(world.b, {"area": area}), (area, mine)


# ---------------------------------------------------------------- the MCP door

def mcp(client, subject):
    token = sign(claims(sub=subject), seed=False)

    def call(tool, **arguments):
        r = rpc(client, "tools/call", {"name": tool, "arguments": arguments}, token=token)
        assert r.status_code == 200, r.text
        return r.json()["result"]
    return call


MCP_CASES = {
    "edit_live": ("edit_entry", "live", lambda i, r: dict(kind="bodyweight", entry_id=i, kg=80.9, revision=r)),
    "delete_live": ("delete_entry", "live", lambda i, r: dict(kind="bodyweight", entry_id=i, revision=r)),
    "delete_confirm": ("delete_entry", "live",
                       lambda i, r: dict(kind="bodyweight", entry_id=i, revision=r, confirm="0" * 12)),
    "restore_deleted": ("restore_entry", "deleted", lambda i, r: dict(kind="bodyweight", entry_id=i, revision=r)),
    "undo_edited": ("restore_entry", "edited",
                    lambda i, r: dict(kind="bodyweight", entry_id=i, undo_edit=True, revision=r)),
    "restore_legacy": ("restore_entry", "legacy", lambda i, r: dict(kind="bodyweight", entry_id=i)),
    "confirm_chat": ("log", "chat", lambda t, r: dict(kind="bodyweight", details={"action": "confirm", "proposal": t},
                                                  key="a-resolve-key-1")),
    "cancel_chat": ("log", "chat", lambda t, r: dict(kind="bodyweight", details={"action": "cancel", "proposal": t},
                                                 key="a-resolve-key-1")),
    "confirm_page": ("log", "page", lambda t, r: dict(kind="bodyweight", details={"action": "confirm", "proposal": t},
                                                  key="a-resolve-key-1")),
}


@pytest.fixture
def mcp_a(world, web_client):
    client = web_client(**world.options)
    return mcp(client, "user_01WEB"), mcp(client, "user_B")


@pytest.mark.parametrize("case", MCP_CASES)
def test_a_gets_the_same_answer_over_mcp(world, mcp_a, case):
    call, call_b = mcp_a
    tool, target, args = MCP_CASES[case]
    if target in world.ids.tokens:
        mine, missing = world.ids.tokens[target], MISSING_TOKEN
        revision = None
    else:
        mine, missing = getattr(world.ids, target), MISSING
        revision = revision_of(mine)
    before = held(world.b)
    answer = call(tool, **args(mine, revision))
    assert answer["isError"] is True and answer["structuredContent"]["error"] in ("not_found", "proposal_expired")
    assert answer == call(tool, **args(missing, revision))
    assert held(world.b) == before
    if target not in ("legacy", "page"):  # no one reaches a legacy row after the switch; a page's token is the web's
        theirs = call_b(tool, **args(mine, revision))
        assert theirs["isError"] is False, theirs  # the owner's same call reaches the row


@pytest.mark.parametrize("name", ["done", "lift", "hold"])
def test_bs_key_over_mcp_is_a_fresh_write_for_a(world, mcp_a, name):
    call, call_b = mcp_a
    sent = world.ids.sent[name]
    before = held(world.b)
    answer = call("log", **sent)["structuredContent"]
    assert "error" not in answer and answer["id"] != world.ids.answers[name].get("id"), answer
    assert held(world.b) == before
    again = call("log", **sent)["structuredContent"]
    assert again == answer  # A's own receipt, A's own answer
    assert call_b("whoami")["structuredContent"]["account_id"] == world.b


def test_mcp_reads_show_a_none_of_bs(world, mcp_a):
    call, call_b = mcp_a
    context.set_permissions(world.a, retain=True, share=True)
    asks = [("whoami", {}), ("get_log", {}), ("get_trends", {}), ("get_progress", {}), ("what_is_logged", {}),
            ("review_context", dict(job="timeline", start="2026-11-20", end=DAY)),
            ("review_context", dict(job="climbing", start="2026-11-20", end=DAY)),
            ("query_context", dict(queries=[{"area": "weigh_ins"}, {"area": "days"}]))]
    asks += [("get_data", {"area": area}) for area in (name for name, area in AREAS.items() if area.here())]
    for tool, args in asks:
        mine, theirs = call(tool, **args), call_b(tool, **args)
        assert mine["isError"] is False and theirs["isError"] is False, (tool, args, mine)
        text = json.dumps(mine)
        assert not [s for s in SENTINELS if s in text], (tool, args)
    assert "80.83" in json.dumps(call_b("get_data", area="weigh_ins"))
    cursor = dict(job="timeline", start="2026-12-10", end=DAY)
    assert call("review_context", **cursor, before=f"{YESTERDAY}:bodyweight:{world.ids.live}") == call(
        "review_context", **cursor, before=f"{YESTERDAY}:bodyweight:{MISSING}")


# ---------------------------------------------------------------- the web door

def same_page(r) -> tuple:
    """What a page answers, with each render's own form keys taken out."""
    text = re.sub(r'(name="(?:csrf_token|key)"\s+value=")[^"]*"', r'\1"', r.text)
    text = re.sub(r'(value=")[^"]*("\s+name="(?:csrf_token|key)")', r'\1\2', text)
    return r.status_code, r.headers.get("location"), re.sub(r'nonce="[^"]*"', 'nonce=""', text)


@pytest.fixture
def page_a(world, web_client):
    client = web_client(**world.options)
    sign_in(client)
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(User)) == 2  # signed in as A, no new account
    return client


ENTRY_ROUTES = {
    "edit_get": ("GET", "edit", {}),
    "edit_post": ("POST", "edit", {"kg": "70.5", "updated_at": "{updated_at}", "revision": "{revision}"}),
    "delete_get": ("GET", "delete", {}),
    "delete_post": ("POST", "delete", {"revision": "{revision}"}),
    "restore_post": ("POST", "restore", {"revision": "{revision}"}),  # 2026-12-19: the Undo strip sends it
    "undo_post": ("POST", "restore", {"undo_edit": "true", "revision": "{revision}"}),
}


def ask(client, method, path, form):
    return client.get(path) if method == "GET" else post(client, path, **form)


def marks(entry_id: int) -> dict:
    """The revision and last change a page draws for a reading: the owner's own, so only ownership can refuse."""
    with db.new_session() as s:
        row = s.get(store.Weight, entry_id)
        return dict(revision=row.revision, updated_at=row.updated_at.isoformat()) if row else dict(
            revision=1, updated_at=NOW.isoformat())


# The reading of A's own each route reaches: its positive control.
OWN_TARGET = {"edit_get": "live", "edit_post": "live", "delete_get": "live", "delete_post": "live",
              "restore_post": "deleted", "undo_post": "edited"}


@pytest.mark.parametrize("route", ENTRY_ROUTES)
def test_the_page_routes_reach_as_own_reading(world, page_a, route):
    own = {"live": weigh(world.a, 70.11, YESTERDAY)["id"], "edited": weigh(world.a, 70.21)["id"],
           "deleted": weigh(world.a, 70.41)["id"]}
    assert services.edit_entry(world.a, "bodyweight", own["edited"], {"kg": 70.31, "revision": 1}, "web")["changed"]
    assert services.delete_entry(world.a, "bodyweight", own["deleted"], "web", revision=1)["deleted"]
    method, action, form = ENTRY_ROUTES[route]
    entry_id = own[OWN_TARGET[route]]
    r = ask(page_a, method, f"/entries/bodyweight/{entry_id}/{action}",
            {k: v.format(**marks(entry_id)) for k, v in form.items()})
    assert r.status_code == (200 if method == "GET" else 303), (r.status_code, r.text[:400])


@pytest.mark.parametrize("route", ENTRY_ROUTES)
def test_a_gets_the_same_page_for_bs_reading(world, page_a, route):
    method, action, form = ENTRY_ROUTES[route]
    for target in TARGETS:
        entry_id = getattr(world.ids, target)
        filled = {k: v.format(**marks(entry_id)) for k, v in form.items()}
        before = held(world.b)
        mine = ask(page_a, method, f"/entries/bodyweight/{entry_id}/{action}", filled)
        missing = ask(page_a, method, f"/entries/bodyweight/{MISSING}/{action}", filled)
        assert mine.status_code == 404, (target, mine.status_code)
        assert same_page(mine) == same_page(missing), target
        assert held(world.b) == before, target


@pytest.mark.parametrize("token,action", [("chat", "confirm"), ("page", "confirm"), ("page", "cancel")])
def test_a_gets_the_same_page_for_bs_proposal(world, page_a, token, action):
    before = held(world.b)
    mine = post(page_a, "/settings/weigh-in-confirm", action=action, proposal=world.ids.tokens[token])
    missing = post(page_a, "/settings/weigh-in-confirm", action=action, proposal=MISSING_TOKEN)
    assert mine.status_code == 400 and same_page(mine) == same_page(missing)
    assert held(world.b) == before


@pytest.mark.parametrize("action", ["edit", "restore", "erase"])
def test_a_gets_the_same_page_for_bs_note(world, page_a, action):
    context.set_permissions(world.a, retain=True, share=True)
    form = dict(action=action, revision="2", restore_revision="1", confirmed="yes", key="a-form-note-1",
                kind="constraint", scope="Bench Press", text="A was here", source_domain="", expires_at="")
    before = held(world.b)
    mine = post(page_a, "/settings/context", id=world.ids.note, **form)
    missing = post(page_a, "/settings/context", id=MISSING_NOTE, **form)
    assert mine.status_code == 400 and same_page(mine) == same_page(missing)
    assert held(world.b) == before
    own = context.create(world.a, key="a-own-note-01", kind="constraint", scope="Bench Press", text="A's own",
                         confirmed=True)
    context.edit(world.a, own["id"], key="a-own-note-02", expected_revision=1, kind="constraint",
                 scope="Bench Press", text="A's own, second", confirmed=True)
    assert post(page_a, "/settings/context", id=own["id"], **form).status_code == 303  # A's own: it goes through


@pytest.mark.parametrize("action", ["confirm", "cancel"])
def test_a_gets_the_same_page_for_bs_import(world, page_a, action):
    draft = upload.preview(world.b, CSV, columns=CSV_COLUMNS, weight_unit="kg")
    before = held(world.b)
    mine = post(page_a, "/settings/import", action=action, token=draft["token"])
    missing = post(page_a, "/settings/import", action=action, token=MISSING_TOKEN)
    assert same_page(mine) == same_page(missing)
    assert held(world.b) == before
    assert upload.confirm(world.b, draft["token"])["counts"]


def test_bs_climb_key_on_the_page_is_a_fresh_climb_for_a(world, page_a):
    before = held(world.b)
    r = post(page_a, "/settings/climbing", date=CLIMB["on"].isoformat(), scale="V", grade="6", attempts="3",
             completed="yes", key=world.ids.climb_key, confirmed="yes")
    assert r.status_code == 303, r.text
    assert held(world.b) == before
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(ContextClimb).where(ContextClimb.user_id == world.a)) == 1


# ---------------------------------------------------------------- the review of 2026-12-19

@pytest.mark.parametrize("kind", ["saved_food", "routine", "program", "goal"])
def test_a_reading_id_is_never_read_as_one_of_the_four_other_kinds(world, kind):
    """The kinds test_a_reading_id_is_never_read_as_another_kind leaves out: with it, every kind name there is."""
    before = held(world.b)
    for entry_id in (world.ids.live, world.ids.deleted, world.ids.legacy):
        for call in (services.get_entry, services.entry_to_delete, services.delete_entry, services.restore_entry):
            assert call(world.a, kind, entry_id) == call(world.a, kind, MISSING), (call.__name__, entry_id)
    assert held(world.b) == before
