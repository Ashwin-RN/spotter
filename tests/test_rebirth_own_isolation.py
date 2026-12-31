"""Stage 9, package PX-A: account isolation for a person's own exercises and their own names for exercises (the
exercise and exercise_alias tables' owned rows), on the folded surface.

Users A and B. A's every answer is taken twice: first while B has no exercise or name of their own, then after B has
made an own lift and an own cardio activity, two names of their own (one for their own lift, one for Back Squat), and
logged, set a goal, saved a routine and kept a note on them. Each answer A gets the second time must be the very same
as the first: B's names, sent by A word for word, reach nothing of B's, and nothing of B's shows anywhere in what A
reads. That covers every MCP function (the test fails when one is added without a case here), the services behind
them, the pages, the export, the import page's name data and the MCP exercise resource. B's id sent to every write of
an own exercise answers as an id that does not exist, and B's rows stay as they were.

Package PX-B adds: the Your exercises page (/settings/exercises) and its every write, a personal lift's page at its
slug, the import page's made exercises and kept names, and the chat path that keeps a name as the person's own (log's
details.own, import_entries' own). A making B's names as A's own makes A's rows, never reaches B's.

The person's own list is held per call in a context variable (rules.OWN). Service calls here run in one thread, each
of A's straight after one of B's that loaded B's list, so a list carried over from B's call would show. Each refusal has
a positive control: the same words from B reach B's exercise. tests/test_isolation.py's guard names the two tables:
until its EXEMPT list points them here, it stays red (the report says so); REACH below says which tests hold them.
"""

import json
import re

import pytest
from sqlalchemy import func, select

from app import db, rules, services
from app.memory_store import MemoryNote
from app.models import Exercise, ExerciseAlias, User
from app.services import account, common, exercises_own as own_ex, export, import_file, memory
from tests.conftest import claims, rpc, sign
from tests.test_rebirth_activity_surfaces import call, listed
from tests.test_rebirth_memory import DAY, choose, ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

B_LIFT = "Qxsecret Sled 7Q"
B_CARDIO = "Qxsecret Row 7Q"
B_WORDS = "qxzz words"          # B's own name for B_LIFT
B_SQUAT = "qxyy lift words"     # B's own name for Back Squat
SENTINELS = ("qxsecret", "qxzz", "qxyy", "sled 7q", "row 7q")
MISSING = 10 ** 9

# table -> the tests in this file that hold A away from B's rows in it. test_the_reach_map_names_real_tests checks it.
REACH = {
    "exercise": ("test_every_mcp_function_answers_a_as_before_b_had_own_exercises",
                 "test_the_services_answer_a_as_before", "test_every_write_of_an_own_exercise_answers_bs_id_as_missing",
                 "test_the_pages_answer_a_as_before", "test_the_export_and_the_resource_hold_nothing_of_bs",
                 "test_a_may_use_the_same_names_and_each_sees_their_own",
                 "test_the_own_page_lists_and_changes_as_alone", "test_the_chat_keeps_bs_names_as_as_own_never_bs",
                 "test_the_import_page_makes_and_names_for_a_alone"),
    "exercise_alias": ("test_every_mcp_function_answers_a_as_before_b_had_own_exercises",
                       "test_the_services_answer_a_as_before", "test_every_write_of_an_own_exercise_answers_bs_id_as_missing",
                       "test_the_export_and_the_resource_hold_nothing_of_bs",
                       "test_a_may_use_the_same_names_and_each_sees_their_own",
                       "test_the_own_page_lists_and_changes_as_alone", "test_the_import_page_makes_and_names_for_a_alone"),
}


class World:
    def __init__(self, site, make_user):
        self.client, self.token, self.a, _ = site
        self.b = make_user(subject="user_B", time_zone="UTC").id
        self.token_b = sign(claims(sub="user_B"), seed=False)
        logged = ok(services.log_lifts(self.a, {"date": DAY.isoformat(), "sets": [
            {"exercise": "Back Squat", "weight_kg": 100, "reps": 5}]}, "claude"))
        self.session, self.revision = logged["id"], logged.get("revision", 1)
        ok(services.log_lifts(self.b, {"date": DAY.isoformat(), "sets": [
            {"exercise": "Back Squat", "weight_kg": 90, "reps": 5}]}, "claude"))
        for uid in (self.a, self.b):
            choose(uid, True, True)

    def build_b(self):
        """B's own exercises and names, and entries on them."""
        b = self.b
        self.b_lift = ok(own_ex.create(b, B_LIFT, linked_to="Back Squat"))["exercise"]["id"]
        self.b_cardio = ok(own_ex.create(b, B_CARDIO, kind="cardio"))["exercise"]["id"]
        ok(own_ex.alias(b, B_WORDS, B_LIFT))
        ok(own_ex.alias(b, B_SQUAT, "Back Squat"))
        ok(services.log_lifts(b, {"date": "2026-12-16", "sets": [{"exercise": B_WORDS, "weight_kg": 77, "reps": 5}]},
                              "claude"))
        ok(services.log_cardio(b, {"exercise": B_CARDIO, "minutes": 21, "date": "2026-12-16"}, "claude"))
        ok(services.set_goal(b, {"kind": "lift", "exercise": B_LIFT, "target_value": 95, "target_date": "2027-03-31"},
                             "claude"))
        ok(services.save_routine(b, {"name": "B Day", "lifts": [{"exercise": B_LIFT, "sets": 3, "reps": 5}]}, "claude"))
        ok(memory.save(b, {"text": "B note on the sled", "kind": "fact", "subject": "training", "exercise": B_LIFT},
                       "claude"))


@pytest.fixture
def world(site, make_user):
    return World(site, make_user)


def b_rows(uid):
    with db.new_session() as s:
        ex = [tuple(getattr(e, c.key) for c in Exercise.__table__.columns)
              for e in s.scalars(select(Exercise).where(Exercise.user_id == uid).order_by(Exercise.id))]
        names = [tuple(getattr(a, c.key) for c in ExerciseAlias.__table__.columns)
                 for a in s.scalars(select(ExerciseAlias).where(ExerciseAlias.user_id == uid).order_by(ExerciseAlias.id))]
    return ex, names


def clean(value) -> str:
    """An answer as text, with what differs from one call to the next by design taken out: a page's form token and
    form key, each drawn fresh for every page."""
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, default=str)
    return re.sub(r'name="(csrf_token|key)" value="[^"]+"', r'name="\1" value=""', text)


def no_sentinel(value):
    low = clean(value).lower()
    for word in SENTINELS:
        assert word not in low, (word, low[max(0, low.find(word) - 200):low.find(word) + 200])


# ---------------------------------------------------------------- every MCP function

def mcp_cases(w: World) -> dict:
    """Each MCP function with B's names in every field that takes one, else a call that writes nothing."""
    s, r = w.session, w.revision
    # An unknown name is kept as A's own, so the set sent is one no lift of reps takes: refused, by the name of the lift read.
    lift = lambda name: {"date": "2026-12-15", "sets": [{"exercise": name, "weight_kg": 50, "reps": 5, "distance_m": 10}]}  # noqa: E731
    return {
        "whoami": [{}],
        "list_exercises": [{}, {"kind": "lift"}, {"kind": "cardio"}, {"search": "Qxsecret"}, {"search": "qxzz"},
                           {"search": "qxyy"}, {"search": "sled"}, {"category": "not linked"}],
        "log": [{"kind": "lift_session", "details": lift(B_LIFT)}, {"kind": "lift_session", "details": lift(B_WORDS)},
                {"kind": "lift_session", "details": lift(B_SQUAT)},
                {"kind": "cardio_entry", "details": {"exercise": B_CARDIO, "minutes": 20}}],
        "guide": [{"kind": "lift_session"}],
        "set_goal": [{"kind": "lift", "exercise": B_LIFT, "target_value": 99, "target_date": "2027-03-31"},
                     {"kind": "lift", "exercise": B_WORDS, "target_value": 99, "target_date": "2027-03-31"},
                     {"kind": "cardio_best", "exercise": B_CARDIO, "distance_km": 5, "target_value": 20,
                      "target_date": "2027-03-31"}],
        "get_progress": [{}, {"exercise": B_LIFT}, {"exercise": B_WORDS}, {"exercise": B_CARDIO},
                         {"exercise": "Back Squat", "context": True}],
        "update_settings": [{"weight_unit": "stone"}],
        "get_log": [{}, {"date": "2026-12-16", "days": 2}],
        "edit_entry": [{"kind": "lift_session", "entry_id": s, "revision": r,
                        "sets": [{"exercise": B_LIFT, "weight_kg": 50, "reps": 5}]},
                       {"kind": "lift_session", "entry_id": s, "revision": r,
                        "sets": [{"exercise": B_WORDS, "weight_kg": 50, "reps": 5}]}],
        "restore_entry": [{"kind": "lift_session", "entry_id": s}],
        "delete_entry": [{"kind": "lift_session", "entry_id": s, "revision": r}],
        "find_food": [{"query": B_LIFT}],
        "save_food": [{"name": B_LIFT}],
        "get_trends": [{}, {"context": True}],
        "get_goals": [{}, {"include_closed": True, "context": True}],
        "import_entries": [{"rows": [{"kind": "lift_session", "date": "2026-12-01", "sets": [
            {"exercise": n, "weight": 50, "reps": 5}]} for n in (B_LIFT, B_WORDS, B_SQUAT)] + [
            {"kind": "cardio_entry", "date": "2026-12-01", "exercise": B_CARDIO, "minutes": 20}],
            "dry_run": True, "weight_unit": "kg", "distance_unit": "km"}],
        "send_feedback": [{}],
        "save_routine": [{"name": "A Day", "lifts": [{"exercise": B_LIFT, "sets": 3, "reps": 5}]},
                         {"name": "A Day", "lifts": [{"exercise": B_CARDIO, "minutes": 20}]}],
        "save_program": [{"name": "A plan", "start_on": "2026-12-21", "blocks": [{"routine": "B Day"}]}],
        "get_routines": [{}],
        "what_is_logged": [{}],
        "set_look": [{"lead": "protein"}, {"lead": B_LIFT}, {"hide": [B_WORDS]}],
        "get_data": [{"area": "lift_sets", "filters": {"exercise": B_LIFT}},
                     {"area": "lift_sets", "filters": {"exercise": B_WORDS}},
                     {"area": "lift_sets", "filters": {"family": B_LIFT}},
                     {"area": "lift_sets", "filters": {"exercises": [B_SQUAT]}},
                     {"area": "cardio", "filters": {"activity": B_CARDIO}},
                     {"area": "lift_sets"}, {"area": "context", "filters": {"exercise": B_LIFT}},
                     {"queries": [{"area": "lift_sets", "filters": {"exercise": B_LIFT}}, {"area": "lift_sessions"}]}],
        "get_figures": [{"show": [name]} for name in (B_LIFT, B_WORDS, B_SQUAT, B_CARDIO)],
    }


def mcp_answers(w: World, token) -> dict:
    out = {}
    for tool, calls in mcp_cases(w).items():
        for n, arguments in enumerate(calls):
            r = rpc(w.client, "tools/call", {"name": tool, "arguments": arguments}, token=token)
            assert r.status_code == 200, r.text[-400:]
            result = r.json()["result"]
            assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
            out[f"{tool}:{n}"] = result["structuredContent"]
    return out


def _settle(answers: dict) -> dict:
    """What differs between the two reads by design: an import preview's token and its batch's number, each new for
    every preview (the preview itself is a staged batch of A's own)."""
    out = json.loads(json.dumps(answers))
    for key, answer in out.items():
        if key.startswith("import_entries") and "error" not in answer:
            answer.pop("token", None)
            answer.get("batch", {}).pop("id", None)
    return out


def own_ids(uid) -> dict:
    with db.new_session() as s:
        return {e.name: e.id for e in s.scalars(select(Exercise).where(Exercise.user_id == uid))}


def exercise_ids(value) -> set:
    """Every exercise's id an answer holds, however deep."""
    if isinstance(value, dict):
        return {v for k, v in value.items() if k == "exercise_id" and v is not None}.union(*map(exercise_ids, value.values()))
    return set().union(*map(exercise_ids, value)) if isinstance(value, list) else set()


def test_every_mcp_function_answers_a_as_before_b_had_own_exercises(world):
    tools = set(listed(world.client, world.token))
    assert tools == set(mcp_cases(world)), tools ^ set(mcp_cases(world))
    for _ in range(2):  # a goal for a name Spotter does not know keeps it as A's own, so A's answers settle first
        mcp_answers(world, world.token)
    before = _settle(mcp_answers(world, world.token))
    own = own_ids(world.a)
    world.build_b()
    after = _settle(mcp_answers(world, world.token))
    changed = [k for k in before if before[k] != after[k]]
    assert not changed, {k: (before[k], after[k]) for k in changed[:3]}
    assert own_ids(world.a) == own and set(own) == {B_LIFT, B_WORDS}  # the 2 names A said themselves, each A's own row
    theirs = {world.b_lift, world.b_cardio}
    assert not theirs & {n for answer in after.values() for n in exercise_ids(answer)}
    for k in after:
        if k.startswith("list") and "error" not in after[k]:
            for row in after[k]["exercises"]:
                assert row["name"] not in own or row.get("id") in (None, own[row["name"]]), (k, row)
            assert B_CARDIO not in json.dumps(after[k]) and B_SQUAT not in json.dumps(after[k]), k
    # The positive control: B's same words reach B's own exercise over the same door.
    theirs = call(world.client, world.token_b, "list_exercises", search="qxzz")
    assert [e["name"] for e in theirs["exercises"]] == [B_LIFT]
    progress = call(world.client, world.token_b, "get_progress", exercise=B_WORDS)
    assert "error" not in progress and B_LIFT in json.dumps(progress)


# ---------------------------------------------------------------- the services, interleaved in one thread

def service_reads(w: World) -> dict:
    a, b = w.a, w.b

    def as_a(fn, *args, **kw):
        services.list_exercises(b)  # B's own list loaded in this thread first (rules.OWN)
        return fn(*args, **kw)

    def note_saved():
        """A's note on B's lift, taken out again: a second one like it would be answered as there already."""
        saved = as_a(memory.save, a, {"text": "A note", "kind": "fact", "subject": "training", "exercise": B_LIFT}, "claude")
        with db.session_scope() as s:
            row = s.get(MemoryNote, saved["id"])
            held = memory.names(row.about)
            s.delete(row)
        assert saved.pop("id") == saved["note"].pop("id")  # the next free number, whoever wrote the last one
        return {**saved, "stored": held}

    out = {
        "list": as_a(services.list_exercises, a),
        "list_lift": as_a(services.list_exercises, a, kind="lift"),
        "search": as_a(services.list_exercises, a, search="qxzz"),
        "search_own": as_a(services.list_exercises, a, search=B_LIFT),
        "progress": as_a(services.get_progress, a, B_LIFT),
        "progress_all": as_a(services.get_progress, a),
        "progress_page": as_a(services.get_progress, a, B_LIFT, for_page=True),
        "data": as_a(services.get_data, a, {"area": "lift_sets", "filters": {"exercise": B_WORDS}}),
        "notes": as_a(memory.read, a, {"area": "context", "filters": {"exercise": B_LIFT}}),
        "note_save": note_saved(),
        "routines": as_a(services.get_routines, a),
        "log": as_a(services.log_lifts, a, {"date": "2026-12-15", "sets": [
            {"exercise": B_WORDS, "weight_kg": 50, "reps": 5}]}, "claude"),
        "cardio": as_a(services.log_cardio, a, {"exercise": B_CARDIO, "minutes": 20}, "claude"),
        "goal": as_a(services.set_goal, a, {"kind": "lift", "exercise": B_LIFT, "target_value": 99,
                                            "target_date": "2027-03-31"}, "claude"),
        "import_page": as_a(import_file.page_data, a),
        "mergeable": as_a(own_ex.mergeable, a),
        "shared": as_a(account.all_exercises, retired=True),
        "alias_to_b": as_a(own_ex.alias, a, "my words", B_LIFT),
        "own_page": as_a(own_ex.listing, a),
        "own_lift_pages": as_a(own_ex.own_lift_names, a),
    }
    services.list_exercises(b)
    with db.new_session() as s:
        out["common"] = [e.id for e in common.exercises(s, None, a)]
        out["own"] = common.own(s, a).rows
    return out


def test_the_services_answer_a_as_before(world):
    before = service_reads(world)
    world.build_b()
    after = service_reads(world)
    assert clean(after) == clean(before)
    echoed = ("progress", "progress_page", "notes", "note_save", "log", "cardio", "goal", "alias_to_b", "data",
              "search_own")  # each answer names the words A sent, as it names any other unknown name
    no_sentinel({k: v for k, v in after.items() if k not in echoed})
    # A note keeps the words as A's own word, never as B's exercise, and a search by them finds nothing of B's.
    assert after["note_save"]["stored"] == [f"word:{B_LIFT.casefold()}", "figure:workouts"]
    assert after["notes"]["relevant"] == []
    for key in ("progress", "log", "cardio", "goal", "alias_to_b", "data"):
        assert "error" in after[key], (key, after[key])  # each refused, in the same words as before B's existed
    assert ok(services.list_exercises(world.b, search="qxzz"))["exercises"][0]["name"] == B_LIFT
    assert ok(services.log_lifts(world.b, {"date": "2026-12-15", "sets": [
        {"exercise": B_WORDS, "weight_kg": 50, "reps": 5}]}, "claude"))["summary"]


@pytest.mark.parametrize("write", ["rename", "link", "hide", "merge_into", "merge_target", "alias_target"])
def test_every_write_of_an_own_exercise_answers_bs_id_as_missing(world, write):
    world.build_b()
    a, mine = world.a, ok(own_ex.create(world.a, "A Own Drill"))["exercise"]["id"]
    calls = {"rename": lambda x: own_ex.rename(a, x, "Taken Name"),
             "link": lambda x: own_ex.link(a, x, "Back Squat"),
             "hide": lambda x: own_ex.hide(a, x),
             "merge_into": lambda x: own_ex.merge_into(a, x, "Back Squat"),
             "merge_target": lambda x: own_ex.merge_into(a, mine, x),
             "alias_target": lambda x: own_ex.alias(a, "a words", x)}
    held = b_rows(world.b)
    services.list_exercises(world.b)
    theirs = calls[write](world.b_lift)
    services.list_exercises(world.b)
    missing = calls[write](MISSING)
    assert theirs == missing and "error" in theirs, (theirs, missing)
    if write in ("rename", "link", "hide", "merge_into"):  # by B's name too: as a name A never made
        assert calls[write](B_LIFT)["error"] == "not_found"
    assert b_rows(world.b) == held


def test_a_may_use_the_same_names_and_each_sees_their_own(world):
    world.build_b()
    held = b_rows(world.b)
    mine = ok(own_ex.create(world.a, B_LIFT))["exercise"]
    assert mine["id"] != world.b_lift and mine["linked_to"] is None
    ok(own_ex.alias(world.a, B_WORDS, "Front Squat"))
    said = ok(services.log_lifts(world.a, {"date": "2026-12-14", "sets": [
        {"exercise": B_WORDS, "weight_kg": 40, "reps": 5}]}, "claude"))["summary"]
    assert "Front Squat" in said, said
    assert b_rows(world.b) == held
    theirs = ok(services.list_exercises(world.b, search="qxzz"))["exercises"]
    assert [(e["name"], e.get("aliases")) for e in theirs] == [(B_LIFT, [B_WORDS])]
    with db.new_session() as s:
        ids = {e.id for e in common.exercises(s, "lift", world.a)}
    assert world.b_lift not in ids and mine["id"] in ids
    progress = ok(services.get_progress(world.a, B_LIFT))
    assert "77" not in json.dumps(progress)  # B's set on B's exercise of that name


# ---------------------------------------------------------------- pages, the export and the resource

PAGES = ("/today", "/day/2026-12-16", "/day/2026-12-17", "/routines", "/progress", "/progress/back-squat",
         "/progress/qxsecret-sled-7q", "/goals", "/settings", "/settings/import", "/settings/context", "/foods",
         "/settings/exercises")


def pages(w: World) -> dict:
    out = {}
    for path in (*PAGES, f"/entries/lift_session/{w.session}/edit"):
        services.list_exercises(w.b)
        r = w.client.get(path)
        out[path] = (r.status_code, clean(r.text))
    return out


def test_the_pages_answer_a_as_before(world):
    before = pages(world)
    world.build_b()
    after = pages(world)
    for path in before:
        assert after[path][0] == before[path][0], path
        assert after[path][1] == before[path][1], path
        no_sentinel(after[path][1])


def resource(w: World, token) -> str:
    r = rpc(w.client, "resources/read", {"uri": "spotter://exercises"}, token=token)
    assert r.status_code == 200, r.text[-300:]
    return r.text


def test_the_export_and_the_resource_hold_nothing_of_bs(world):
    world.build_b()
    services.list_exercises(world.b)
    mine = ok(export.export_data(world.a))["files"]
    no_sentinel(mine)
    assert mine["own_exercises.csv"].lstrip("\ufeff").strip() == ",".join(export.OWN_COLUMNS)
    theirs = ok(export.export_data(world.b))["files"]
    assert B_LIFT in theirs["own_exercises.csv"] and B_SQUAT in theirs["own_exercises.csv"]
    assert B_LIFT in theirs["lift_sets.csv"] and B_LIFT not in mine["lift_sets.csv"]
    no_sentinel(resource(world, world.token))
    no_sentinel(resource(world, world.token_b))  # Spotter's list alone, whoever reads it
    no_sentinel(account.all_exercises(retired=True))


def test_erasing_a_leaves_bs_own_exercises_and_b_erasing_leaves_as(world):
    world.build_b()
    ok(own_ex.create(world.a, "A Own Drill"))
    held = b_rows(world.b)
    ok(account.purge(world.a))
    assert b_rows(world.b) == held and b_rows(world.a) == ([], [])
    ok(own_ex.create(world.a, "A Own Drill"))
    a_held = b_rows(world.a)
    ok(account.purge(world.b))
    assert b_rows(world.b) == ([], []) and b_rows(world.a) == a_held
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(MemoryNote).where(MemoryNote.user_id == world.b)) == 0


def test_the_reach_map_names_real_tests():
    names = set(globals())
    for table, tests in REACH.items():
        assert table in ("exercise", "exercise_alias")
        for name in tests:
            assert name.split("[")[0] in names, name


# ---------------------------------------------------------------- package PX-B: the page, the chat, the import page

def own_page_post(w: World, **fields):
    page = w.client.get("/settings/exercises").text
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    key = re.search(r'<input type="hidden" name="key" value="([^"]*)">', page).group(1)
    return w.client.post("/settings/exercises", data={"csrf_token": token, "key": key, **fields},
                         follow_redirects=False)


def test_the_own_page_lists_and_changes_as_alone(world):
    """A's page holds nothing of B's; every write of A's naming B's exercise by id or B's name by its words answers
    as it does for an id or words A never had, and B's rows stay. A's own lift has its page; B's slug is not A's."""
    world.build_b()
    held = b_rows(world.b)
    no_sentinel(world.client.get("/settings/exercises").text)
    for action, fields in [("rename", {"name": "Taken"}), ("link", {"linked_to": "Back Squat"}), ("hide", {}),
                           ("show", {})]:
        theirs = own_page_post(world, action=action, exercise=str(world.b_lift), **fields)
        missing = own_page_post(world, action=action, exercise=str(MISSING), **fields)
        assert theirs.status_code == missing.status_code == 400, action
        assert clean(theirs.text) == clean(missing.text), action
    theirs = own_page_post(world, action="unname", words=B_WORDS)
    assert theirs.status_code == 400 and "is not one of your names" in theirs.text
    assert b_rows(world.b) == held
    r = own_page_post(world, action="make", name=B_LIFT, kind="lift", records="reps")
    assert r.status_code == 303, r.text[-400:]
    mine = [e for e in own_ex.listing(world.a)["exercises"] if e["name"] == B_LIFT]
    assert len(mine) == 1 and mine[0]["id"] != world.b_lift and mine[0]["linked_to"] is None
    assert b_rows(world.b) == held
    assert own_ex.own_lift_names(world.b) == [B_LIFT] and own_ex.own_lift_names(world.a) == [B_LIFT]
    page = world.client.get("/progress/qxsecret-sled-7q")
    assert page.status_code == 200 and "77" not in clean(page.text)  # A's own lift's page: none of B's sets


def test_the_chat_keeps_bs_names_as_as_own_never_bs(world):
    """B's lift name sent by A: kept as any unknown name is, it is A's new lift, and A's set goes under it. B's own name
    for B's lift, kept by A, is a name of A's own exercise, not a way to B's."""
    world.build_b()
    held = b_rows(world.b)
    parts = [{"movement": B_LIFT, "weight_kg": 50, "reps": 5}]
    kept = call(world.client, world.token, "log", kind="lifts", parts=parts)
    assert "error" not in kept, kept
    preview = call(world.client, world.token, "import_entries", rows=[
        {"kind": "lift_session", "date": "2026-12-01", "sets": [{"exercise": B_WORDS, "weight": 50, "reps": 5}]}],
        weight_unit="kg", own=[B_WORDS])
    assert "error" not in preview, preview
    with db.new_session() as s:
        a_ids = {e.id: e.name for e in s.scalars(select(Exercise).where(Exercise.user_id == world.a))}
    assert set(a_ids.values()) == {B_LIFT, B_WORDS} and world.b_lift not in a_ids
    assert b_rows(world.b) == held
    progress = ok(services.get_progress(world.a, B_LIFT))
    assert "77" not in json.dumps(progress)
    theirs = call(world.client, world.token_b, "list_exercises", search="qxzz")  # the positive control
    assert [e["name"] for e in theirs["exercises"]] == [B_LIFT]


def test_the_import_page_makes_and_names_for_a_alone(world):
    """The import page's own exercises and kept names, sent with B's names: each made or kept for A alone; a kept
    name aimed at B's exercise is refused as one aimed at a name A never had."""
    world.build_b()
    held = b_rows(world.b)
    data = {"rows": [{"kind": "lift_session", "date": "2026-12-01",
                      "sets": [{"exercise": B_LIFT, "weight": 50, "reps": 5}]}],
            "units": {"weight_unit": "kg"}, "source": "generic", "left_out": [], "mappings": [],
            "own": [{"name": B_LIFT, "kind": "lift", "records": "reps", "linked_to": None}],
            "aliases": [{"words": "a words", "exercise": B_CARDIO}, {"words": B_SQUAT, "exercise": "Back Squat"}]}
    posted, error = import_file.posted(json.dumps(data))
    assert error is None, error
    services.list_exercises(world.b)
    staged = import_file.stage(world.a, posted)
    assert "error" not in staged, staged
    view = import_file.view(world.a, staged["batch"])
    said = " ".join(view["own"])
    assert f"Made {B_LIFT}, your own lift" in said and "'a words' was not kept" in said
    assert b_rows(world.b) == held
    mine = own_ex.listing(world.a)
    assert [e["name"] for e in mine["exercises"]] == [B_LIFT] and mine["exercises"][0]["id"] != world.b_lift
    assert mine["names"] == [{"words": B_SQUAT, "exercise": "Back Squat"}]
    assert B_CARDIO not in json.dumps(import_file.page_data(world.a))
