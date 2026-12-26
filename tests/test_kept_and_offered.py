"""What a person wants of Spotter, given back and offered (contract first-time-set-up.md, pieces 2, 6 and 8, and the refusal
of piece 7): whoami, update_settings, first_log, the export and both ways to erase, a fifth question in a copy of the table,
library/wants.md against app/wants.py, and an action sent with no proposal. Through the app's own MCP endpoint, on made-up
data; no network."""
import csv
import io
import json
import re
import subprocess
import sys
from itertools import groupby
from pathlib import Path

import pytest
from sqlalchemy import select

from app import agent_text, db, links, log_shape, services, wants, web_auth
from app.services import account, export
from app.want_store import PersonWant
from tests.test_calls_first_log import FIRST
from tests.test_mcp import tool_list
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import DAY, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

ROOT = Path(__file__).resolve().parent.parent
NAMES = tuple(question.name for question in wants.QUESTIONS)
ANSWERS = {"focus": "lose_weight", "next_step": None, "detail": "takeaway", "missed": "push"}
WORDS = {"focus": "Lose weight", "detail": "Just the takeaway", "missed": "Push me"}
GOAL = {"kind": "bodyweight", "start_value": 80, "target_value": 75, "target_date": DAY.replace(year=DAY.year + 1).isoformat()}


def rows_of(files: dict, name: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(files[name].lstrip("\ufeff"))))


def held(uid) -> dict:
    with db.new_session() as s:
        return {row.name: row.answer for row in s.scalars(select(PersonWant).where(PersonWant.user_id == uid))}


# ---------------------------------------------------------------- a chat with no page at all

def test_a_chat_from_the_first_entry_to_the_first_goal_offers_each_thing_once(site):  # noqa: F811
    client, token, uid, _ = site
    first = ok(call(client, token, "log", **FIRST["bodyweight"][0]))["first_log"]
    assert agent_text.FIRST_LOG_QUESTIONS in first and "import_entries" in first and "goal" not in first

    me = ok(call(client, token, "whoami"))
    assert "wants" not in me and me["setup"]["missing"] == list(NAMES)
    assert me["setup"]["questions"] == [
        {"name": q.name, "asks": q.asks, "choices": [{"value": c.value, "words": c.words} for c in q.choices]}
        for q in wants.QUESTIONS]
    assert me["links"]["your_ai"] == links.page("your_ai") and "links.your_ai" in me["setup"]["how"]
    assert agent_text.PASTE_RULE not in json.dumps(me)  # the page has it

    some = ok(call(client, token, "update_settings", focus="lose_weight", next_step=None))
    assert some["changed"] == ["focus", "next_step"] and "offer" not in some
    me = ok(call(client, token, "whoami"))
    assert me["wants"] == {"focus": "Lose weight"} and me["setup"]["missing"] == ["detail", "missed"]
    assert [q["name"] for q in me["setup"]["questions"]] == ["detail", "missed"]

    last = ok(call(client, token, "update_settings", detail="Just the takeaway", missed="push"))
    assert wants.FIRST_GOAL["lose_weight"] in last["offer"] and "yes" in last["offer"]
    assert held(uid) == ANSWERS
    me = ok(call(client, token, "whoami"))
    assert me["wants"] == WORDS and "setup" not in me
    assert "offer" not in ok(call(client, token, "update_settings", focus="lift_heavier"))  # changed, not settled
    assert "first_log" not in ok(call(client, token, "log", **FIRST["food"][0]))


@pytest.mark.parametrize("focus", wants.FIRST_GOAL)
def test_the_first_entry_after_the_questions_offers_one_goal_by_what_matters_most(site, focus):  # noqa: F811
    client, token, _, _ = site
    settled = ok(call(client, token, "update_settings", **{**dict.fromkeys(NAMES), "focus": focus}))
    said = ok(call(client, token, "log", **FIRST["food"][0]))["first_log"]
    for text in (settled["offer"], said):
        assert [goal for goal in wants.FIRST_GOAL.values() if f": {goal}. " in text] == [wants.FIRST_GOAL[focus]]
    assert "questions" not in said and "import_entries" in said


def test_with_a_goal_open_no_goal_is_offered(site):  # noqa: F811
    client, token, _, _ = site
    ok(call(client, token, "set_goal", **GOAL))
    assert "offer" not in ok(call(client, token, "update_settings", **ANSWERS))
    assert ok(call(client, token, "log", **FIRST["food"][0]))["first_log"] == (
        f"{agent_text.FIRST_LOG} {agent_text.FIRST_LOG_IMPORT}")


def test_the_time_zone_is_missing_by_itself_and_beside_the_questions(site):  # noqa: F811
    from tests.test_calls_first_log import no_zone
    client, token, uid, _ = site
    no_zone(uid)
    both = ok(services.whoami(uid))["setup"]
    assert both["missing"] == ["time_zone", *NAMES] and account.SETUP_ZONE in both["how"] and account.SETUP_ASK in both["how"]
    ok(services.update_settings(uid, ANSWERS, "web"))
    zone = ok(call(client, token, "whoami"))["setup"]
    assert zone["missing"] == ["time_zone"] and "questions" not in zone and account.SETUP_ASK not in zone["how"]


# ---------------------------------------------------------------- not sent, null, and what the fields say

def test_each_question_is_a_field_that_says_what_to_send_and_only_a_null_is_a_skip(site):  # noqa: F811
    client, token, uid, _ = site
    fields = {t["name"]: t for t in tool_list(client, token)}["update_settings"]["inputSchema"]["properties"]
    assert list(fields)[-len(NAMES) - 1:] == [*NAMES, "key"]
    for question in wants.QUESTIONS:
        said = fields[question.name]["description"]
        assert question.asks in said and f"One of: {', '.join(c.value for c in question.choices)}. null" in said
    ok(call(client, token, "update_settings", weight_unit="lb"))
    assert held(uid) == {}  # not sent is not a skip
    ok(call(client, token, "update_settings", missed=None))
    assert held(uid) == {"missed": None}
    refused = call(client, token, "update_settings", missed="gently", detail="full")
    assert refused["error"] == "invalid_field" and "when_asked, briefly, straight, push" in refused["fix"]
    assert held(uid) == {"missed": None}


FIFTH = '''
import json, sys
from app import wants
fifth = wants.Question("coach", "Do you have a coach?", "Whether a coach is named.",
                       (wants.Choice("has_one", "Yes, I have one", "Names them.", "They have a coach."),))
wants.QUESTIONS += (fifth,)
wants.BY_NAME["coach"] = fifth
from app import config, db, mcp_server, services
from tests.conftest import new_database, settings
url = sys.argv[1]
new_database(url)
config.use_settings(settings(database_url=url))
db.dispose()
from app.models import User
now = db.utcnow()
with db.session_scope() as s:
    s.add(User(provider="workos", subject="s1", time_zone="UTC", created_at=now, updated_at=now, last_seen_at=now))
sent = services.update_settings(1, {"coach": "has_one"}, "web")
me = services.whoami(1)
mine = config.get_settings()
tools = mcp_server.build_server(mine, mcp_server.JwksTokenVerifier(mine), mcp_server.UserinfoClient(mine))._tool_manager
field = tools.get_tool("update_settings").parameters["properties"]["coach"]
print(json.dumps({"sent": sent, "me": me, "field": field, "file": services.export_data(1)["files"]["your_answers.csv"]}))
db.dispose()
'''


def test_a_fifth_question_in_the_table_shows_everywhere_with_no_other_change(tmp_path):
    ran = subprocess.run([sys.executable, "-X", "utf8", "-c", FIFTH, "sqlite:///" + (tmp_path / "fifth.db").as_posix()],
                         cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert ran.returncode == 0, ran.stderr[-2000:]
    out = json.loads(ran.stdout.splitlines()[-1])
    assert out["sent"]["changed"] == ["coach"] and out["me"]["wants"] == {"coach": "Yes, I have one"}
    assert out["me"]["setup"]["missing"] == list(NAMES)  # the 4 others were not asked
    assert "Do you have a coach? One of: has_one." in out["field"]["description"]
    assert "Do you have a coach?,\"Yes, I have one\"," in out["file"]


# ---------------------------------------------------------------- given back, and erased

def test_the_export_has_the_answers_in_words_only_when_there_is_one(person):  # noqa: F811
    before = services.export_data(person)["files"]
    assert export.ANSWERS_FILE_NAME not in before and export.ANSWERS_FILE_NAME not in before["README.txt"]
    ok(services.update_settings(person, ANSWERS, "web"))
    files = services.export_data(person)["files"]
    assert rows_of(files, export.ANSWERS_FILE_NAME) == [
        {"question": q.asks, "answer": WORDS.get(q.name, ""), "date": DAY.isoformat()} for q in wants.QUESTIONS]
    assert export.ANSWERS_FILE in files["README.txt"]
    with db.session_scope() as s:  # an answer and a question the table no longer has are given as they are kept
        s.scalar(select(PersonWant).where(PersonWant.name == "focus")).answer = "swim"
        s.scalar(select(PersonWant).where(PersonWant.name == "missed")).name = "gone"
    now = rows_of(services.export_data(person)["files"], export.ANSWERS_FILE_NAME)
    assert (now[0]["answer"], now[3]["question"], now[3]["answer"]) == ("swim", "gone", "push")


@pytest.mark.parametrize("erase", ["purge", "delete_account"])
def test_both_ways_to_erase_take_the_answers_and_leave_another_persons(person, make_user, monkeypatch, erase):  # noqa: F811
    monkeypatch.setattr(web_auth, "delete_identity", lambda *a, **k: True)
    other = make_user(time_zone="UTC").id
    for uid in (person, other):
        ok(services.update_settings(uid, ANSWERS, "web"))
    ok(getattr(account, erase)(person))
    assert held(person) == {} and held(other) == ANSWERS
    if erase == "purge":  # they were never asked
        assert services.whoami(person)["setup"]["missing"] == list(NAMES)


def test_the_import_page_and_both_policy_pages_name_the_answers():
    script = (ROOT / "app/static/import.js").read_text(encoding="utf-8")
    columns = ", ".join(f'"{c}"' for c in export.ANSWERS_COLUMNS)
    assert f"all(h, [{columns}])" in script
    for page in ("privacy", "health_data"):
        assert "what you want of spotter" in (ROOT / f"app/templates/{page}.html").read_text(encoding="utf-8").lower()


# ---------------------------------------------------------------- the rule page

def test_the_rule_page_holds_the_table_of_questions():
    lines = (ROOT / "library/wants.md").read_text(encoding="utf-8").splitlines()
    tables = [[[cell.strip() for cell in line.strip("|").split("|")] for line in found][2:]
              for is_row, found in groupby(lines, lambda line: line.startswith("|")) if is_row]
    code = lambda names: ", ".join(f"`{name}`" for name in names)  # noqa: E731
    *questions, orders, parts = tables
    assert questions == [[[c.words, f"`{c.value}`", c.does] for c in q.choices] for q in wants.QUESTIONS]
    assert [line for line in lines if line.startswith("### ")] == [f"### `{q.name}`: {q.asks}" for q in wants.QUESTIONS]
    assert [line for line in lines if line in {q.changes for q in wants.QUESTIONS}] == [q.changes for q in wants.QUESTIONS]
    skips = [re.search(r"`(\w+)`", line) for line in lines if line.startswith("A skip means: ")]
    assert [skip and skip[1] for skip in skips] == [q.skipped for q in wants.QUESTIONS]
    assert orders == [[f"`{focus}`" if focus else "not answered", code(order.starts), code(order.then), wants.FIRST_GOAL[focus]]
                      for focus, order in wants.ORDER.items()]
    assert {row[0].strip("`") for row in parts} == {p for order in wants.ORDER.values() for p in (*order.starts, *order.then)}


# ---------------------------------------------------------------- an action that answers nothing

TAKE_ACTION = [kind for kind in log_shape.FOLDED_KINDS if "action" in log_shape.folded_details(kind)]


@pytest.mark.parametrize("action", ["weigh_in", "confirm", "cancel"])
@pytest.mark.parametrize("kind", TAKE_ACTION)
def test_an_action_with_no_proposal_is_refused_by_its_own_name_before_all_else(site, kind, action):  # noqa: F811
    client, token, *_ = site
    whole = FIRST.get(kind, ({"kind": kind},))[0]
    for more in ({}, {"date": "2020-01-01"}, {"parts": []}):  # what else is wrong is not what is said
        sent = {**whole, **more, "details": {**whole.get("details", {}), "action": action}}
        out = call(client, token, "log", **sent)
        assert (out["error"], out["field"]) == ("invalid_confirmation", "details.action"), out
        assert len(out["errors"]) == 1 and "leave details.action out" in out["fix"] and "proposal" in out["fix"]
    assert "days" in ok(call(client, token, "get_log")) and not services.account_empty(1).get("error")


def test_the_kinds_that_take_an_action_are_those_with_a_question_that_waits():
    assert set(TAKE_ACTION) == {"lifts", "bodyweight"}


@pytest.mark.parametrize("data", [{"kg": 79.6, "action": "weigh_in"}, {"action": "confirm"}, {"kg": 9000, "action": "x"}])
def test_the_service_of_a_weigh_in_refuses_it_too(person, data):  # noqa: F811
    out = services.log_bodyweight(person, data, "web")
    assert (out["error"], out["field"]) == ("invalid_confirmation", "action") and "leave action out" in out["fix"]
    assert services.account_empty(person) == {"empty": True}
