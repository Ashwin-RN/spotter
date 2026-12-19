"""Stage 6 on the surfaces: goals, routines and the program on the switched plan store, through the account delete,
the health purge and the delete page's counts, the export, the MCP functions and their published shapes, the Goals and
Routines pages, and the sweep.

With the plan switch off, every other store switched, each surface is as it was: no revision is published or sent and
the export has no plan file. Synthetic data only; no network; in-process clients only.
"""

import csv
import io
import json
import re
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import func, select

from app import calllog, config, db, exercises, fitness_store, services, weight_store
from app.models import Base
from app.services import account, consent, export, fields
from tests.conftest import claims, settings, sign
from tests.test_rebirth_activity_surfaces import call, listed, page_of
from tests.test_rebirth_food import WRITERS as NO_PLAN_WRITERS, _switch as switch_but_plans
from tests.test_rebirth_plans import (
    DAYS, NOW, PLAN, PULL, PUSH, WRITERS, _migrated, _switch, change_goal, ok, program, routine, weight_goal,
)
from tests.test_web import only_user, post, seam, sign_in, web_client  # noqa: F401 - fixtures

REVISION = re.compile(r'<input type="hidden" name="revision" value="(\d+)">')
CHANGED = "changed since this page was drawn"
UNDO = re.compile(r'<div class="ok undo">.*?</form>', re.S)
PLAN_TABLES = ("plan_goal", "plan_routine", "plan_program", "plan_change")
PLAN_KINDS = ("goal", "routine", "program")
LOCAL_DAY = "2026-12-17"  # NOW in Asia/Kolkata and in UTC


# ---------------------------------------------------------------- set-up

@pytest.fixture
def plans(tmp_path, monkeypatch):
    """Every store switched, plans too: (the options a web client needs, the clock)."""
    previous = config.get_settings()
    url = _migrated(tmp_path)
    _switch(url)
    options = dict(database_url=url, rebuild_enabled=True, **WRITERS)
    config.use_settings(settings(**options))
    clock = [NOW]
    monkeypatch.setattr(db, "utcnow", lambda: clock[0])
    with db.session_scope() as s:
        exercises.sync(s)
    try:
        yield options, clock
    finally:
        db.dispose()
        config.use_settings(previous)


@pytest.fixture
def no_plans(tmp_path, monkeypatch):
    """Every store switched but plans."""
    previous = config.get_settings()
    url = _migrated(tmp_path, "no-plans.db")
    switch_but_plans(url)
    options = dict(database_url=url, rebuild_enabled=True, **NO_PLAN_WRITERS)
    config.use_settings(settings(**options))
    monkeypatch.setattr(db, "utcnow", lambda: NOW)
    with db.session_scope() as s:
        exercises.sync(s)
    try:
        yield options
    finally:
        db.dispose()
        config.use_settings(previous)


@pytest.fixture
def person(plans, make_user):
    return make_user(time_zone="Asia/Kolkata").id


def _signed_in(web_client, options):
    client = web_client(**options)
    sign_in(client)
    user = only_user()
    assert "error" not in services.update_settings(user.id, {"time_zone": "UTC"}, "web")
    return client, sign(claims(sub=user.subject), seed=False), user.id


@pytest.fixture
def site(plans, web_client):
    """A signed-in page client on the switched plan store, the account's MCP token and its id."""
    return _signed_in(web_client, plans[0])


@pytest.fixture
def site_without_plans(no_plans, web_client):
    return _signed_in(web_client, no_plans)


def fill(uid):
    """A goal changed once, a lift goal changed once, two routines (one replaced) and a program replaced once: rows in
    each plan table and plan versions in fitness_revision. The first goal's id."""
    goal = ok(weight_goal(uid))
    ok(change_goal(uid, goal["id"], target_value=74))
    lift = ok(services.set_goal(uid, {"kind": "lift", "exercise": "Back Squat", "target_value": 140,
                                      "target_date": "2027-06-30", "start_value": 100}, "claude"))
    ok(change_goal(uid, lift["id"], target_value=145))
    ok(routine(uid))
    ok(routine(uid, items=list(reversed(PUSH))))
    ok(routine(uid, "Pull day", PULL))
    ok(program(uid))
    ok(program(uid, name="Upper two"))
    return goal["id"]


def held(uid) -> dict:
    """This person's rows in each plan table, and their plan versions in fitness_revision."""
    out = {}
    with db.session_scope() as s:
        for name in PLAN_TABLES:
            table = Base.metadata.tables[name]
            out[name] = s.scalar(select(func.count()).select_from(table).where(table.c.user_id == uid))
        kept = fitness_store.revisions
        out["plan versions"] = s.scalar(select(func.count()).select_from(kept).where(
            kept.c.user_id == uid, kept.c.kind.in_(PLAN_KINDS)))
    return out


def rows_of(text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))


def mark_of(response, name):
    assert response.status_code == 303, (response.status_code, response.text[-300:])
    return parse_qs(urlsplit(response.headers["location"]).query)[name][0]


def forms(page: str, action: str) -> list[str]:
    return re.findall(rf'<form method="post" action="{re.escape(action)}".*?</form>', page, re.S)


def revision(uid, kind, entry_id) -> int:
    return services.get_entry(uid, kind, entry_id)["entry"]["revision"]


def live(uid, kind, entry_id) -> bool:
    """Whether this routine or program is live, as get_routines reads it."""
    read = services.get_routines(uid)
    if kind == "program":
        return (read.get("program") or {}).get("id") == entry_id
    return entry_id in [r["id"] for r in read["routines"]]


# ---------------------------------------------------------------- 1. erasure

def test_deleting_the_account_takes_every_plan_row_and_leaves_another_accounts(person, make_user):
    other = make_user(time_zone="UTC").id
    fill(person)
    fill(other)
    mine, theirs = held(person), held(other)
    assert all(mine.values()), mine
    with db.session_scope() as s:
        shown = account._extra_counts(s, person, closure=True)
    assert {t: shown[t] for t in PLAN_TABLES} == {t: mine[t] for t in PLAN_TABLES}  # the delete page counts them
    done = account.delete_account(person)
    assert done["deleted"] and {t: done["rows"][t] for t in PLAN_TABLES} == {t: mine[t] for t in PLAN_TABLES}
    assert held(person) == dict.fromkeys(mine, 0)
    assert held(other) == theirs


def test_the_purge_takes_every_plan_row_and_keeps_the_account(person, make_user):
    other = make_user(time_zone="UTC").id
    fill(person)
    fill(other)
    mine, theirs = held(person), held(other)
    done = account.purge(person)
    assert done["purged"] and {t: done["rows"][t] for t in PLAN_TABLES} == {t: mine[t] for t in PLAN_TABLES}
    assert held(person) == dict.fromkeys(mine, 0)
    assert held(other) == theirs
    assert services.get_goals(person, include_closed=True)["goals"] == []
    assert services.get_routines(person)["routines"] == []


def test_the_registry_names_each_plan_table_as_health_data():
    erased = {m.__table__.name for m in account.ERASED}
    added = {m.__table__.name for m in account.ADDED}
    assert set(PLAN_TABLES) <= erased and set(PLAN_TABLES) <= added
    assert not set(PLAN_TABLES) & {m.__tablename__ for m in account.NOT_HEALTH}
    assert set(PLAN_TABLES) <= set(fields.OTHER_TABLES)


def test_a_switched_routine_or_goal_is_what_the_account_holds(person):
    from app import web
    assert web.holds_health_data(person) is False and services.account_empty(person)["empty"] is True
    ok(routine(person))
    assert web.holds_health_data(person) is True
    assert "routine" not in services.whoami(person, ("save_routine",)).get("setup", {}).get("missing", [])
    assert services.account_empty(person)["empty"] is True  # a routine is no entry, as before
    ok(weight_goal(person))
    assert services.account_empty(person)["empty"] is False  # an open goal is
    assert "goal" not in services.whoami(person).get("setup", {}).get("missing", [])


def test_the_delete_page_counts_the_switched_plans_once(person):
    from app import web
    fill(person)
    counts = dict(web._delete_counts(person))
    assert (counts["Goals"], counts["Routines"], counts["Programs"]) == (2, 2, 1)
    assert counts[web.EXTRA_DELETE_LABELS["plan_change"]] == held(person)["plan_change"]
    assert not {"plan_goal", "plan_routine", "plan_program", "plan_change"} & set(counts)


OLD_ROWS = """INSERT INTO user (id,provider,subject,time_zone,created_at,updated_at,last_seen_at)
    VALUES ({uid},'workos','before-{uid}','UTC',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP);
INSERT INTO goal (id,user_id,kind,unit,start_value,start_date,direction,target_value,target_date,status,text,
    created_at,updated_at) VALUES ({uid},{uid},'bodyweight','kg',80,'2026-12-01','down',75,'2027-03-31','open','',
    CURRENT_TIMESTAMP,CURRENT_TIMESTAMP);
INSERT INTO routine (id,user_id,name,name_key,lifts,saved_on,created_at,updated_at)
    VALUES ({uid},{uid},'Push day','push day','[]','2026-12-01',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP);
INSERT INTO program (id,user_id,name,start_on,blocks,created_at,updated_at)
    VALUES ({uid},{uid},'Old','2026-12-01','[]',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"""


def _old_count(name, uid):
    table = Base.metadata.tables[name]
    with db.session_scope() as s:
        return s.scalar(select(func.count()).select_from(table).where(table.c.user_id == uid))


def test_an_account_with_plans_from_before_the_switch_is_deleted_and_purged_cleanly(tmp_path, monkeypatch):
    """The old goal, routine and program tables are retired at activation: no insert, no update. The delete and the
    purge need neither, and the legacy export still reads them."""
    previous = config.get_settings()
    url = _migrated(tmp_path, "old-plans.db")
    engine = db.make_engine(url)
    with engine.begin() as c:
        for uid in (1, 2, 3):
            for statement in OLD_ROWS.format(uid=uid).split(";"):
                c.exec_driver_sql(statement)
    engine.dispose()
    _switch(url)
    try:
        config.use_settings(settings(database_url=url, rebuild_enabled=True, **WRITERS))
        monkeypatch.setattr(db, "utcnow", lambda: NOW)
        with db.session_scope() as s:
            exercises.sync(s)
        for uid in (1, 2):
            consent.agree(uid, consent.BOXES)
            ok(routine(uid, "Leg day", PULL))  # a switched row beside the old ones
        legacy = services.export_data(1, legacy=True)["files"]
        assert [r[0] for r in rows_of(legacy["goals.csv"])[1:]] == ["1"]
        assert [r[0] for r in rows_of(legacy["routines.csv"])[1:]] == ["1"]
        assert [r[0] for r in rows_of(legacy["programs.csv"])[1:]] == ["1"]
        current = services.export_data(1)["files"]
        assert rows_of(current["goals.csv"])[1:] == [] and len(rows_of(current["routines.csv"])) == 2

        done = account.delete_account(1)
        assert done["deleted"], done
        assert (done["rows"]["goal"], done["rows"]["routine"], done["rows"]["program"]) == (1, 1, 1)
        assert done["rows"]["plan_routine"] == 1
        purged = account.purge(2)
        assert purged["purged"], purged
        assert (purged["rows"]["goal"], purged["rows"]["routine"], purged["rows"]["program"]) == (1, 1, 1)
        assert purged["rows"]["plan_routine"] == 1
        for name in ("goal", "routine", "program"):
            assert (_old_count(name, 1), _old_count(name, 2), _old_count(name, 3)) == (0, 0, 1), name
        assert (_old_count("plan_routine", 1), _old_count("plan_routine", 2)) == (0, 0)
        with pytest.raises(Exception, match="retired"):  # still retired after the deletes
            with db.session_scope() as s:
                table = Base.metadata.tables["goal"]
                s.execute(table.update().where(table.c.id == 3).values(text="x"))
    finally:
        db.dispose()
        config.use_settings(previous)


# ---------------------------------------------------------------- 2. export

def test_the_export_carries_the_switched_plans_under_the_old_headers(person, make_user):
    goal_id = fill(person)
    fill(make_user(time_zone="UTC").id)  # another account's plans: none of them is in this export
    files = services.export_data(person)["files"]
    legacy = services.export_data(person, legacy=True)["files"]
    for name in ("goals.csv", "routines.csv", "programs.csv"):
        assert rows_of(files[name])[0] == rows_of(legacy[name])[0], name  # the old header
        assert rows_of(legacy[name])[1:] == [], name  # the old tables hold nothing of this person's
    goals = {r[0]: dict(zip(rows_of(files["goals.csv"])[0], r)) for r in rows_of(files["goals.csv"])[1:]}
    assert int(min(goals)) > PLAN["goal"] and goals[str(goal_id)]["target_value"] == "74"
    assert sorted(goals.values(), key=lambda g: g["id"])[1]["exercise"] == "Back Squat"
    assert [r[1] for r in rows_of(files["routines.csv"])[1:]] == ["Push day", "Pull day"]
    assert [r[1] for r in rows_of(files["programs.csv"])[1:]] == ["Upper two"]

    header, *versions = rows_of(files["fitness_revisions.csv"])
    assert header == list(export.VERSION_COLUMNS)
    assert sorted(r[0] for r in versions) == ["goal", "goal", "program", "routine"]
    squat = next(json.loads(r[5]) for r in versions if r[0] == "goal" and r[1] != str(goal_id))
    assert squat["exercise"] == "Back Squat" and "exercise_id" not in squat and "user_id" not in squat
    assert squat["target_value"] == 140

    header, *changed = rows_of(files["plan_changes.csv"])
    assert header == ["kind", "entry_id", "on_date", "field", "old", "new", "created_at"]
    assert ["goal", str(goal_id), LOCAL_DAY, "target_value", "75", "74"] in [r[:6] for r in changed]
    assert ["program", rows_of(files["programs.csv"])[1][0], LOCAL_DAY, "name", "Upper", "Upper two"] in [
        r[:6] for r in changed]
    assert len(changed) == held(person)["plan_change"]
    for name, kind in (("goal_metadata.csv", "goal"), ("routine_metadata.csv", "routine"),
                       ("program_metadata.csv", "program")):
        header, *revised = rows_of(files[name])
        listed_ids = [r[0] for r in rows_of(files[f"{kind}s.csv"])[1:]]
        assert header == ["id", "revision"] and [r[0] for r in revised] == listed_ids, name
        assert [int(r[1]) for r in revised] == [revision(person, kind, int(r[0])) for r in revised], name

    readme = files["README.txt"]
    assert all(f"{name}_metadata.csv" in readme for name in PLAN_KINDS)
    assert "plan_changes.csv" in readme and "fitness_revisions.csv" in readme and "goal" in readme
    assert legacy["README.txt"] == export.README and "plan_changes.csv" not in legacy


def test_without_the_plan_switch_the_export_has_no_plan_file(no_plans, make_user):
    uid = make_user(time_zone="UTC").id
    ok(weight_goal(uid))
    ok(routine(uid))
    files = services.export_data(uid)["files"]
    assert not {"plan_changes.csv", "goal_metadata.csv", "routine_metadata.csv", "program_metadata.csv"} & set(files)
    assert "plan_changes.csv" not in files["README.txt"] and "goal_metadata.csv" not in files["README.txt"]
    assert "revision" not in rows_of(files["goals.csv"])[0] and "revision" not in rows_of(files["routines.csv"])[0]
    assert all(r[0] not in PLAN_KINDS for r in rows_of(files["fitness_revisions.csv"])[1:])


# ---------------------------------------------------------------- 3. MCP

PLAN_DEFS = {"set_goal": ("RevisedGoal", "RevisedGoalNumbers"), "get_goals": ("RevisedGoalNumbers", "RevisedClosedGoal"),
             "get_progress": ("RevisedGoalNumbers",), "save_routine": ("RevisedSavedRoutine",),
             "save_program": ("RevisedSavedProgram",), "get_routines": ("RevisedRoutineToLog", "RevisedProgramToday")}


def test_the_plan_functions_publish_and_take_a_revision(site):
    client, token, uid = site
    tools = listed(client, token)
    for name in ("set_goal", "save_routine", "save_program"):
        assert {"type": "integer"} in tools[name]["inputSchema"]["properties"]["revision"]["anyOf"], name
    for name, defs in PLAN_DEFS.items():
        for model in defs:
            assert "revision" in tools[name]["outputSchema"]["$defs"][model]["required"], (name, model)
    assert "goal" in tools["restore_entry"]["inputSchema"]["properties"]["kind"]["description"]

    goal = call(client, token, "set_goal", kind="bodyweight", target_value=75, target_date="2027-03-31",
                start_value=80)
    first = goal["goal"]["revision"]
    assert goal["progress"]["revision"] == first
    changed = call(client, token, "set_goal", goal_id=goal["id"], target_value=74, revision=first)
    assert changed["goal"]["revision"] == first + 1
    stale = call(client, token, "set_goal", goal_id=goal["id"], target_value=73, revision=first)
    assert stale["error"] == "stale_revision"
    undone = call(client, token, "restore_entry", kind="goal", entry_id=goal["id"], undo_edit=True,
                  revision=first + 1)
    assert undone["entry"]["target_value"] == 75 and undone["entry"]["revision"] == first + 2

    push = call(client, token, "save_routine", name="Push day", lifts=PUSH)
    pull = call(client, token, "save_routine", name="Pull day", lifts=PULL)
    again = call(client, token, "save_routine", name="Push day", lifts=list(reversed(PUSH)),
                 revision=push["routine"]["revision"])
    assert again["routine"]["revision"] == push["routine"]["revision"] + 1 and pull["routine"]["revision"] == 1
    assert call(client, token, "save_routine", name="Push day", lifts=PUSH,
                revision=push["routine"]["revision"])["error"] == "stale_revision"
    plan = call(client, token, "save_program", name="Upper", start_on="2026-12-14",
                blocks=[{"weeks": 8, "days": DAYS}])
    assert call(client, token, "save_program", name="Upper", start_on="2026-12-14", blocks=[{"weeks": 6, "days": DAYS}],
                revision=plan["program"]["revision"] + 1)["error"] == "stale_revision"
    read = call(client, token, "get_routines")
    assert read["program"]["revision"] == plan["program"]["revision"]
    assert {r["name"]: r["revision"] for r in read["routines"]} == {"Push day": 2, "Pull day": 1}
    call(client, token, "set_goal", goal_id=goal["id"], status="dropped", revision=first + 2)
    closed = call(client, token, "get_goals", include_closed=True)["closed"]
    assert [g["revision"] for g in closed] == [first + 3]
    lift = call(client, token, "set_goal", kind="lift", exercise="Back Squat", target_value=140,
                target_date="2027-06-30", start_value=100)
    assert call(client, token, "get_progress")["goals"][0]["revision"] == lift["goal"]["revision"]
    assert "error" not in services.log_lifts(uid, {"date": LOCAL_DAY, "sets": [
        {"exercise": "Back Squat", "weight_kg": 100, "reps": 5}]}, "claude")
    squat = call(client, token, "get_progress", exercise="Back Squat")["lift"]
    assert squat["goal"]["revision"] == squat["goals"][0]["revision"] == lift["goal"]["revision"]


def test_without_the_plan_switch_the_plan_functions_publish_and_take_no_revision(site_without_plans):
    client, token, _ = site_without_plans
    tools = listed(client, token)
    for name in ("set_goal", "save_routine", "save_program"):
        assert "revision" not in tools[name]["inputSchema"]["properties"], name
    published = json.dumps(tools)
    for defs in PLAN_DEFS.values():
        assert not any(f'"{model}"' in published for model in defs)
    assert "goal" not in tools["restore_entry"]["inputSchema"]["properties"]["kind"]["description"]
    push = call(client, token, "save_routine", name="Push day", lifts=PUSH)
    assert "revision" not in push["routine"]


# ---------------------------------------------------------------- 4. pages

def test_the_goal_buttons_send_the_goals_revision(site, make_user):
    client, _, uid = site
    goal = ok(weight_goal(uid))["id"]
    now = revision(uid, "goal", goal)
    shown = forms(page_of(client, "/goals"), f"/goals/{goal}/status")
    assert len(shown) == 2 and all(REVISION.search(f).group(1) == str(now) for f in shown)
    ok(change_goal(uid, goal, target_value=74))  # another client, since the page was drawn
    stale = post(client, f"/goals/{goal}/status", status="dropped", revision=str(now))
    assert stale.status_code == 409 and CHANGED in stale.text
    bare = post(client, f"/goals/{goal}/status", status="dropped")
    assert bare.status_code == 409 and CHANGED in bare.text
    assert services.get_entry(uid, "goal", goal)["entry"]["status"] == "open"  # nothing written
    dropped = post(client, f"/goals/{goal}/status", status="dropped", revision=str(now + 1))
    assert mark_of(dropped, "saved") == "dropped" and "notes=" not in dropped.headers["location"]  # nothing ignored
    reopen = forms(page_of(client, "/goals"), f"/goals/{goal}/status")
    assert len(reopen) == 1 and REVISION.search(reopen[0]).group(1) == str(now + 2)
    assert mark_of(post(client, f"/goals/{goal}/status", status="open", revision=str(now + 2)), "saved") == "open"
    theirs = ok(weight_goal(make_user(time_zone="UTC").id))["id"]
    for sent in ({}, {"revision": "1"}):
        assert post(client, f"/goals/{theirs}/status", status="dropped", **sent).status_code == 404


@pytest.mark.parametrize("kind", ["routine", "program"])
def test_a_routines_or_the_programs_delete_and_undo_send_its_revision(site, kind, make_user):
    client, _, uid = site
    ok(routine(uid))
    ok(routine(uid, "Pull day", PULL))
    made = ok(routine(uid, items=list(reversed(PUSH))) if kind == "routine" else program(uid))
    if kind == "program":
        made = ok(program(uid, name="Upper two"))
    item, under = made["id"], ("" if kind == "routine" else "program/")
    now = revision(uid, kind, item)
    assert now == 2
    drawn = forms(page_of(client, "/routines"), f"/routines/{under}{item}/delete")
    assert len(drawn) == 1 and REVISION.search(drawn[0]).group(1) == str(now)
    linked = page_of(client, f"/entries/{kind}/{item}/delete")
    assert REVISION.search(forms(linked, f"/routines/{under}{item}/delete")[0]).group(1) == str(now)

    for sent in ({}, {"revision": str(now - 1)}):
        refused = post(client, f"/routines/{under}{item}/delete", **sent)
        assert refused.status_code == 409 and CHANGED in refused.text
    assert live(uid, kind, item)
    mark = mark_of(post(client, f"/routines/{under}{item}/delete", revision=str(now)), "deleted")
    assert mark == f"{kind}:{item}:{now + 1}"
    strip = UNDO.search(page_of(client, f"/routines?deleted={mark}")).group(0)
    assert f'action="/routines/{under}{item}/restore"' in strip and REVISION.search(strip).group(1) == str(now + 1)
    for sent in ({}, {"revision": str(now)}):
        refused = post(client, f"/routines/{under}{item}/restore", **sent)
        assert refused.status_code == 409 and CHANGED in refused.text
    assert not live(uid, kind, item)
    assert mark_of(post(client, f"/routines/{under}{item}/restore", revision=str(now + 1)), "restored") == kind
    assert live(uid, kind, item)

    other = make_user(time_zone="UTC").id
    ok(routine(other))
    ok(routine(other, "Pull day", PULL))
    theirs = ok(routine(other) if kind == "routine" else program(other))["id"]
    for action in ("delete", "restore"):
        for sent in ({}, {"revision": "1"}):
            assert post(client, f"/routines/{under}{theirs}/{action}", **sent).status_code == 404


def test_without_the_plan_switch_the_pages_send_no_revision(site_without_plans):
    client, _, uid = site_without_plans
    goal = ok(weight_goal(uid))["id"]
    push = ok(routine(uid))["id"]
    ok(routine(uid, "Pull day", PULL))
    ok(program(uid))
    for path in ("/goals", "/routines", f"/entries/routine/{push}/delete"):
        assert 'name="revision"' not in page_of(client, path), path
    assert mark_of(post(client, f"/routines/{push}/delete"), "deleted") == f"routine:{push}"
    assert 'name="revision"' not in UNDO.search(page_of(client, f"/routines?deleted=routine:{push}")).group(0)
    assert mark_of(post(client, f"/routines/{push}/restore"), "restored") == "routine"
    assert mark_of(post(client, f"/goals/{goal}/status", status="hit"), "saved") == "hit"


# ---------------------------------------------------------------- 5. the sweep

def _sweep_after_the_version_days(clock, monkeypatch):
    clock[0] += timedelta(days=calllog.VERSION_DAYS + 1)
    monkeypatch.setattr(calllog, "_swept_keys", None)
    monkeypatch.setattr(calllog, "_retry_keys", None)
    calllog.sweep()
    assert calllog._retry_keys is None


def test_the_sweep_takes_plan_versions_past_their_days_and_keeps_plan_change(person, plans, monkeypatch):
    fill(person)
    before = held(person)
    assert before["plan versions"] == 4 and before["plan_change"] > 0
    _sweep_after_the_version_days(plans[1], monkeypatch)
    after = held(person)
    assert after["plan versions"] == 0
    assert {t: after[t] for t in PLAN_TABLES} == {t: before[t] for t in PLAN_TABLES}  # the dated record stays


def test_with_plans_alone_switched_the_sweep_still_takes_their_versions(tmp_path, monkeypatch, make_user):
    previous = config.get_settings()
    url = _migrated(tmp_path, "plans-alone.db")
    engine = db.make_engine(url)
    try:
        weight_store.activate(engine, writer="candidate", historical_max=500)
        fitness_store.activate(engine, "plan", writer="candidate", historical_max=PLAN)
    finally:
        engine.dispose()
    clock = [NOW]
    try:
        config.use_settings(settings(database_url=url, rebuild_enabled=True, weight_writer="candidate",
                                     plan_writer="candidate"))
        monkeypatch.setattr(db, "utcnow", lambda: clock[0])
        with db.session_scope() as s:
            exercises.sync(s)
        assert fitness_store.active("plan") and not fitness_store.active("activity")
        uid = make_user(time_zone="UTC").id
        ok(routine(uid))
        ok(routine(uid, items=list(reversed(PUSH))))
        assert held(uid)["plan versions"] == 1
        _sweep_after_the_version_days(clock, monkeypatch)
        assert held(uid)["plan versions"] == 0
    finally:
        db.dispose()
        config.use_settings(previous)
