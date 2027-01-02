"""A trace, a climb and a word of feedback (contract first-chat.md, section C): which app a call came from, a climb whose tries
nobody counted, and when feedback is offered. The clock is the test's (Thursday 17 December 2026), the stores are SQLite files of the
test's own, the clients run in the process, and every name and entry is made up. No network."""
import csv
import io
import json
import re
from datetime import timedelta

import pytest
from alembic import command
from sqlalchemy import select

from app import calllog, db, services, short_list
from app.models import CallLog
from app.services import account, consent, context_activity, owner
from migrations import notebook_v1
from tests import signed_in
from tests.conftest import HEADERS
from tests.test_climbs_said import rows
from tests.test_day_facts import send  # noqa: F401 - a fixture
from tests.test_notebook_schema import _climb, base, insert, rows as held  # noqa: F401 - base is a fixture
from tests.test_owner_accounts import cells, fixed, owner_client  # noqa: F401 - fixtures but cells
from tests.test_rebirth_activity_surfaces import climb_forms, edit_fields, page_of
from tests.test_rebirth_memory import DAY, ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import post, seam, web_client  # noqa: F401 - fixtures

V5 = {"scale": "V", "grade": "V5", "completed": True}
MODERN = "2026-07-28"  # the first protocol whose every call may carry the app's own name


# ---------------------------------------------------------------- 1. which app a call came from

def called(send, agent=None, client=None, version=MODERN) -> CallLog:
    """The row of a whoami sent with this User-Agent and, where client is given, with the app's own name in the call."""
    params, headers = {"name": "whoami", "arguments": {}}, {**HEADERS, "Authorization": f"Bearer {send.token}", "User-Agent": agent or ""}
    if client is not None:
        headers |= {"MCP-Protocol-Version": version, "Mcp-Method": "tools/call", "Mcp-Name": "whoami"}
        params["_meta"] = {"io.modelcontextprotocol/protocolVersion": version, "io.modelcontextprotocol/clientCapabilities": {},
                           "io.modelcontextprotocol/clientInfo": {"name": client, "version": "9.8.7", "title": "Secret Title"}}
    r = send.client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params})
    assert r.status_code == 200 and "result" in r.json(), r.text[:400]
    with db.new_session() as s:
        return s.scalars(select(CallLog).order_by(CallLog.id.desc())).first()


@pytest.mark.parametrize("client, agent, name", [
    (None, "Made-Up.App_2/4.1 (Windows NT 10.0; Pixel 9) Other/3", "made-up.app_2"),
    (None, "madeup 4.1 iPhone", "madeup"),
    (None, "(Windows NT 10.0) madeup/1", None),  # it opens with a system and no product
    (None, "", None), (None, None, None), ("", "madeup/1", "madeup"), ("\u00e9\u4e2d", "madeup/1", "madeup"),
    ("My-App", "madeup/1", "my-app"), ("my-app/2.0 (Linux)", None, "my-app"), ("my\u00e9app<b>", None, "myappb"),
    ("a" * 60, None, "a" * 40), ("  my-app  ", None, "my-app")])
def test_an_apps_name_is_what_opens_it_and_nothing_else(client, agent, name):
    assert calllog.app_name(client, agent) == name


@pytest.mark.parametrize("said", ["someone@example.org/4.0", "someone@example.org", "@someone"])
def test_an_address_is_no_apps_name(said):
    assert calllog.app_name(said, said) is None and calllog.app_name(said, "madeup/1") == "madeup"


def test_a_call_keeps_the_name_the_app_gives_itself_else_the_one_that_opens_its_user_agent(send):
    agent = "MadeUp-Http/2.31 (Windows NT 10.0; Pixel 9)"
    by_agent, by_name = called(send, agent), called(send, agent, "My-App")
    assert (by_agent.app, by_name.app) == ("madeup-http", "my-app") and by_agent.function == by_name.function == "whoami"
    for row in (by_agent, by_name):
        kept = " ".join(str(getattr(row, c.name)) for c in CallLog.__table__.columns)
        assert not re.search(r"2\.31|Windows|Pixel|9\.8\.7|Secret", kept, re.I), kept
    assert called(send).app is None  # and no name of the call before


def test_a_page_and_a_row_with_no_account_name_no_app(send):
    called(send, "madeup/1")
    ok(send("log", kind="climb", details=V5))
    [form] = climb_forms(page_of(send.client, "/settings/climbing"))
    post(send.client, "/settings/climbing", **{**edit_fields(form), "grade": "V6", "action": "edit"})
    held_by = calllog.CALLED_BY.set("madeup")
    try:
        nobody = calllog.start("whoami", db.utcnow(), None, "claude")
    finally:
        calllog.CALLED_BY.reset(held_by)
    with db.new_session() as s:
        assert s.get(CallLog, nobody).app is None
        page = list(s.scalars(select(CallLog).where(CallLog.caller == "web")))
    assert page and {row.app for row in page} == {None}


@pytest.mark.parametrize("way", ["their health data erased", "their account deleted"])
def test_the_name_goes_with_the_account(send, way):
    row = called(send, "madeup/1")
    assert row.app == "madeup"
    if way == "their account deleted":
        assert services.delete_account(row.user_id)["deleted"] is True
    else:
        consent.take_back(row.user_id, "health")
        assert "error" not in account.purge(row.user_id)
    with db.new_session() as s:
        left = s.get(CallLog, row.id)
        assert left.user_id is None and left.app is None


def test_the_name_goes_with_its_row_after_the_same_days(send):
    row = called(send, "madeup/1")
    with db.session_scope() as s:
        s.get(CallLog, row.id).started_at = db.utcnow() - timedelta(days=calllog.CALL_LOG_DAYS, minutes=1)
    calllog._delete_old("call log", CallLog.started_at, db.utcnow() - timedelta(days=calllog.CALL_LOG_DAYS))
    with db.new_session() as s:
        assert s.get(CallLog, row.id) is None


def planted(uid, app, ago, ok=True, caller="claude"):
    with db.session_scope() as s:
        s.add(CallLog(user_id=uid, function="log", started_at=db.utcnow() - ago, ms=1, ok=ok, result_bytes=1, caller=caller, app=app,
                      error_code=None if ok else "invalid_field"))


def test_the_owners_page_counts_the_assistants_calls_by_app(owner_client, make_user):
    client, uid = owner_client, make_user().id
    with db.session_scope() as s:
        s.query(CallLog).delete()
    assert owner.calls_by_app() == [] and "by app" not in page_of(client, "/owner/calls")
    hour = timedelta(hours=1)
    for app, ago, good in (("one-app", hour, True), ("one-app", hour, False), ("two", hour, True), (None, hour, True),
                           ("one-app", 25 * hour, True)):  # the last is out of the page's 24 hours
        planted(uid, app, ago, good)
    planted(uid, None, hour, caller="web")
    found = owner.calls_by_app()
    assert {line["app"]: (line["calls"], line["failed_calls"]) for line in found} == {"one-app": (2, 1), "two": (1, 0), None: (1, 0)}
    assert found[0]["app"] == "one-app"
    page = page_of(client, "/owner/calls")
    table = page[page.index('<table class="rows" aria-label="Assistants\' calls by app">'):]
    lines = [[cells(row)[name] for name in ("Account", "Calls", "Failed")] for row in re.findall(r"<tr><td.*?</tr>", table, re.S)]
    assert lines[0] == ["one-app", "2", "1"] and sorted(lines[1:]) == [["Not known", "1", "0"], ["two", "1", "0"]]


# ---------------------------------------------------------------- 2. a climb with no number of tries

def none_said(send, **more):
    return ok(send("log", kind="climb", details={**V5, **more}, allow_repeat=True))


def test_a_climb_said_with_no_tries_is_kept_and_nothing_is_said_or_asked_of_them(send):
    out = none_said(send)
    [row] = rows(send.uid)
    assert row.attempts is None and out["entry"]["attempts"] is None
    assert out["summary"].startswith("V5 (V), completed, on ")
    said = json.dumps({name: value for name, value in out.items() if name != "entry"})
    assert not re.search(r"\b(attempts?|tries)\b", said), said
    again = ok(send("log", kind="climb", details=V5))
    assert again["duplicate"] is True and len(rows(send.uid)) == 1
    bare = send("log", kind="climb", details={"attempts": None})
    assert [e["field"] for e in bare["errors"]] == ["details.scale", "details.grade", "details.completed"]
    assert send("log", kind="climb", details={**V5, "attempts": 0})["error"] == "invalid_field"


def test_nobody_is_told_to_ask_for_the_tries(send):
    page = ok(send("guide", topic="climb"))
    assert page["details"]["required"] == ["scale", "grade", "completed"] and "never for the tries" in json.dumps(page)
    line = next(line for line in short_list.WRITE_LOG.splitlines() if line.startswith("climb:"))
    assert "attempts (optional: only if they say how many)" in line
    assert "attempts" not in context_activity.ASK_FOR


def test_an_edit_gives_the_tries_and_takes_them_off_again(send):
    entry = none_said(send)["entry"]
    given = ok(send("edit_entry", kind="climb", entry_id=entry["id"], revision=1, attempts=4))
    assert (given["before"]["attempts"], given["after"]["attempts"]) == (None, 4)
    left = ok(send("edit_entry", kind="climb", entry_id=entry["id"], revision=2, grade="V6"))
    assert left["after"]["attempts"] == 4  # an edit that does not name them leaves them
    off = ok(send("edit_entry", kind="climb", entry_id=entry["id"], revision=3, attempts=None))
    assert off["changed"] == ["attempts"] and rows(send.uid)[0].attempts is None
    back = ok(send("restore_entry", kind="climb", entry_id=entry["id"], revision=4, undo_edit=True))
    assert back["entry"]["attempts"] == 4


def test_the_page_takes_a_climb_with_no_tries_changes_it_and_says_nothing_of_them(send):
    client, uid = send.client, send.uid
    new = {"date": DAY.isoformat(), "scale": "V", "grade": "V4", "completed": "yes", "confirmed": "yes", "attempts": ""}
    assert post(client, "/settings/climbing", **new, key="page-climb-1").headers["location"].endswith("saved=1")
    assert rows(uid)[0].attempts is None
    page = page_of(client, "/settings/climbing")
    assert "V4 (V), completed, on " in page and "None" not in page
    assert not re.search(r'name="attempts"[^>]*required', page)
    [form] = climb_forms(page)
    assert re.search(r'name="attempts" value="(.*?)"', form)[1] == ""
    for typed, kept in (("3", 3), ("", None)):
        [form] = climb_forms(page_of(client, "/settings/climbing"))
        assert post(client, "/settings/climbing", **{**edit_fields(form), "attempts": typed, "action": "edit"}).status_code == 303
        assert rows(uid)[0].attempts == kept
    for wrong in ("0", "1001", "2.5", "some"):
        assert post(client, "/settings/climbing", **{**new, "attempts": wrong}, key=f"page-climb-{wrong}").status_code == 400
    day = page_of(client, f"/day/{DAY.isoformat()}")
    held = signed_in.panel(day, "Also logged")
    assert signed_in.rows(held) == {"V climb": "V4"}
    assert signed_in.text(signed_in.row(held, "V climb").find_all("p", "note")[0]) == "Completed."
    assert "V4 (V), completed, on " in page_of(client, f"/entries/climb/{rows(uid)[0].id}/delete")


def mixed(send):
    """5 climbs of a grade, 3 of them with their tries: 1, 1 and 4, the last not done. And one of another grade with none."""
    for more in ({"attempts": 1}, {"attempts": 1}, {"attempts": 4, "completed": False}, {}, {}, {"grade": "V7"}):
        none_said(send, **more)


def test_a_sum_of_tries_counts_those_given_and_says_of_how_many_climbs(send):
    mixed(send)
    out = ok(send("get_figures", show="climbs by grade"))
    text = json.dumps(out)
    assert "5 done of 6 climbed, 2 at the first try of the 3 with their tries given" in text
    assert "V5: 4 of 5 done, 2 at the first try, 3 tries for each done, 6 in all, tries given for 3 of 5" in text
    assert re.search(r"V7: 1 of 1 done(?!, \d)", text), text
    groups = ok(send("get_progress", exercise="climbing"))["climbing"]["groups"]
    assert groups == [
        {"scale": "V", "grade": "V5", "climbs": 5, "attempts": 6, "completed": 4, "first_attempt_completions": 2, "attempts_given_for": 3},
        {"scale": "V", "grade": "V7", "climbs": 1, "attempts": None, "completed": 1, "first_attempt_completions": None}]


def test_exact_rows_and_totals_leave_out_what_nobody_said_and_say_so(send):
    mixed(send)
    out = ok(send("get_data", queries=[
        {"area": "climbs"}, {"area": "climbs", "totals": {"attempts": ["sum", "avg", "count"]}},
        {"area": "climbs", "filters": {"grade": "V7"}}]))
    everyone, added, unsaid = (one["result"] for one in out["results"])
    at = everyone["columns"].index("attempts")
    assert sorted(str(row[at]) for row in everyone["rows"]) == ["1", "1", "4", "None", "None", "None"]
    assert added["totals"]["values"] == [6, 2, 3]
    assert added["note"] == everyone["note"] == "attempts was said for 3 of 6 climbs."
    assert "attempts" not in unsaid["columns"]
    [told] = ok(send("get_data", queries=[{"area": "climbs", "filters": {"attempts": 1}, "totals": {"attempts": ["sum"]}}]))["results"]
    assert told["result"]["note"].startswith("attempts was said for 3 of 6")
    [climbs] = [area for area in ok(send("what_is_logged"))["areas"] if area["area"] == "climbs"]
    assert [field[-1] for field in climbs["fields"] if field[0] == "attempts"] == [3]


def test_nothing_is_said_of_how_many_when_every_climb_has_its_tries(send):
    none_said(send, attempts=2)
    none_said(send, attempts=1)
    [out] = ok(send("get_data", queries=[{"area": "climbs", "totals": {"attempts": ["sum"]}}]))["results"]
    assert out["result"]["totals"]["values"] == [3] and "was said for" not in json.dumps(out)
    assert "tries given" not in json.dumps(ok(send("get_figures", show="climbs by grade")))


def test_tries_a_day_go_by_the_days_they_were_given_on(send):
    none_said(send, attempts=4)
    ok(send("log", kind="climb", details=V5, date=(DAY - timedelta(days=1)).isoformat()))
    [one] = ok(send("get_data", queries=[{"area": "climbs", "totals": {"attempts": ["per_day"]}}]))["results"]
    assert one["result"]["totals"]["values"] == [4]


def test_climbs_never_done_say_their_entries_where_no_tries_were_given(send):
    for more in ({"climb": "Red Wall"}, {"climb": "Blue Arete", "attempts": 5}, {"climb": "Blue Arete"}):
        none_said(send, **more, completed=False)
    text = json.dumps(ok(send("get_figures", show="climbs I tried and never did")))
    assert "Red Wall: 1 entry, " in text and "Blue Arete: 5 tries in 1 of 2 entries, " in text
    page = page_of(send.client, "/view?show=climbs~never-done")
    assert "Red Wall: 1 entry, " in page and "None" not in page


def text(held) -> str:
    return (held.decode("utf-8") if isinstance(held, bytes) else held).lstrip("\ufeff")


def test_the_day_and_the_export_hold_a_climb_with_none(send):
    none_said(send)
    none_said(send, attempts=2)
    lines = json.dumps(ok(send("get_figures", show="today")))
    assert "V5, completed" in lines and "V5, completed, 2 attempts" in lines and "None" not in lines
    [today] = ok(send("get_log"))["days"]
    assert [c.get("attempts") for c in today["climbs"]] == [None, 2]
    files = services.export_data(send.uid)["files"]
    [first, second] = csv.DictReader(io.StringIO(text(files["context_climbs.csv"])))
    assert (first["attempts"], second["attempts"]) == ("", "2")
    assert [c["attempts"] for c in json.loads(text(files["athlete_context.json"]))["climbing"]] == [None, 2]


# ---------------------------------------------------------------- 3. a word of feedback

def test_feedback_is_offered_once_to_the_unhappy_and_sent_only_on_their_yes(send):
    r = send.client.post("/mcp", headers={**HEADERS, "Authorization": f"Bearer {send.token}"},
                         json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    [line] = [t["description"] for t in r.json()["result"]["tools"] if t["name"] == "send_feedback"]
    assert line == "Sends a note to Spotter's maker, for a person who wants to tell them something."
    page = ok(send("guide", topic="send_feedback"))["how"]
    assert "offer once to send it as feedback, and send it only when they say yes" in page


# ---------------------------------------------------------------- the migration

def test_0040_goes_up_down_and_up_over_written_rows(base):
    engine, config = base
    call = dict(user_id=1, function="log", started_at="2026-12-20 08:00:00.000000", ms=5, ok=1, result_bytes=9, caller="claude")
    with engine.begin() as c:
        insert(c, "call_log", id=1, **call)
        _climb(c, attempts=3)
    before, climbs = held(engine, "SELECT * FROM call_log"), held(engine, "SELECT * FROM activity_climb")
    for _ in range(2):
        command.upgrade(config, "0040")
        assert held(engine, "SELECT * FROM call_log WHERE id = 1") == [{**before[0], "app": None}]
        with engine.begin() as c:
            insert(c, "call_log", id=2, **call, app="made-up")
            _climb(c, id=15, dedupe_key="none")
        assert held(engine, "SELECT id, attempts FROM activity_climb ORDER BY id") == [
            {"id": 14, "attempts": 3}, {"id": 15, "attempts": None}]
        with pytest.raises(RuntimeError, match="1 rows of activity_climb with no tries.*Nothing was changed"):
            command.downgrade(config, "0039")
        assert held(engine, "SELECT app FROM call_log ORDER BY id") == [{"app": None}, {"app": "made-up"}]
        with engine.begin() as c:
            c.exec_driver_sql("DELETE FROM activity_climb WHERE id = 15")
        command.downgrade(config, "0039")
        assert held(engine, "SELECT * FROM activity_climb") == climbs
        assert held(engine, "SELECT * FROM call_log ORDER BY id") == [before[0], {**before[0], "id": 2}]
        with engine.begin() as c:
            c.exec_driver_sql("DELETE FROM call_log WHERE id = 2")


@pytest.mark.parametrize("name", ["unsaid:food", "kit:barbell", "sort:easy", "figure:sleep", "a-sort-made-later:x"])
def test_0040_does_not_go_down_over_a_note_on_a_sort_the_older_form_has_no_place_for(name):
    held = {"kind": "limit", "about": json.dumps(["figure:food", name]), "lasts": "until changed"}
    assert notebook_v1.barred(held) == (notebook_v1.NO_PLACE,)
    assert notebook_v1.barred({**held, "about": json.dumps(["figure:food"])}) == ()
