"""The words an assistant reads (Stage 8, package C, app/agent_text.py): the server's instructions, one description per
function, guide's answers and the can-and-cant file. Pinned as a SHA-256 per tool. Synthetic data only; no network;
in-process clients only."""

import hashlib
import json
import re

import pytest

from app import agent_text, db, guide as guides, mcp_server, short_list
from app.memory_store import MemoryChoice
from app.services import memory
from tests import text_rules as tr
from tests.conftest import claims, rpc, sign
from tests.test_feedback import compact
from tests.test_mcp import PAGE_SEND_EXCEPTION, model_texts, read_resource, sends_to_a_page, sentences, tool_list
from tests.test_rebirth_activity_surfaces import call, listed
from tests.test_rebirth_memory import SHOULDER, _use, choose, ok, raw, save, site, switched  # noqa: F401 - fixtures
from tests.test_rebirth_plans import ACTIVITY, FOOD, PLAN, _migrated
from tests.test_text_rules import doc_findings, report
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

# Every registered function in full, with every store switched: the SHA-256 of each tool as compact JSON with sorted keys,
# as PUBLISHED hashes the list with the flag off. Stage 8, package C: agent_text's words. Taken again on 2026-12-27
# (first-time-set-up.md): the functions' newer names, climbs, what get_figures answers for, guide's pages; and again
# (notebook.md): what a note is about and how long it lasts, its kinds, and one kept or dropped in one call. And on 2026-12-28
# (one-read.md, first-chat.md): a question, the order they work towards, the open questions, climbs with no tries.
# On 2026-12-29 (one-way-in.md): any goal by set_goal, weight as it was weighed, a new name kept, "undo that", drops in a set.
# On 2027-01-01: what a person takes and what it holds, at most and at least, set_look, a second value of a day refused, a write
# that changes or ends something says destructive, and no id of the account in an answer.
SWITCHED_TOOLS = {
    "whoami": "e0a75880f6b699fdfc10a3d9ec1a7ee7faccd4458eb82f0a16d0e0498235598b",
    "list_exercises": "21d5e46e2bc419ac65b19b3ec4cbbd998ed466b18bdb4986a05c407d470e8350",
    "log": "1a3961a3b626591c96c18f2a26a43413dbbe92e7386869847a5ac8c041821274",
    "guide": "3e8349b4451db1421649e1d1bd367115d5cd09636f75378ebbeb061b6ffd86e2",
    "set_goal": "a91e31c14789b495ca51e03582ab9f9646e54276b9e807083c2b7e46e0320be7",
    "get_progress": "92cbf5e9a9f2464245e9653d0243e539cc15b5e90cb8ff2329f73c352659cc49",
    "update_settings": "c6d7bd803fa28f58e4059c98af820c5f0a2d2dc50811ff6442e8f9d198b984e7",
    "get_log": "2f9ceda04857cc0e3b8e2ceb72f5e738f97ee40e877be1344babbcf70b242863",
    "edit_entry": "c39c89498bfe21d9fa59f782edbcb6ddbe6b31e107b358d7c4571809882024a0",
    "restore_entry": "fb2aa2e16e21eb79a6073d170e47cbeecc70072e1878e6d87cd1fae7bcbd05cf",
    "delete_entry": "7e727fb1fd76cd66205ccb6f676979b0496ec747b5791219ea537b48917ef0e5",
    "find_food": "5e2e4c71f8fbd7799db27e9761c9835dfe7fac1a97bcf02b89ae4a84bf65f834",
    "save_food": "ead1b75ae6879cd3b0cfa0ebcd0ff4aface1f291cb89ad26cf1f7dd1b70bc6e5",
    "get_trends": "f7a9b8d27857d06226f6f83e08115e339720bc7ab407fb2159a979f23c37ef96",
    "get_figures": "3796e16a4b4f0e70ce6b0b3566403ff33a5defecf8bd3cfa0f691b37c966b34a",
    "get_goals": "52f462400e038459b4b48adb7d4bf6a0e5b7fb3b7dc8d57464097b363a115f45",
    "import_entries": "73f65821a7565fdadf76b69e457059a9057a0d5d177186ff5ab22957def0b61b",
    "set_look": "7637373f0c883e2cee47adb42605338d232f0b6299c7f197b4bc56722fb135d3",
    "send_feedback": "3857a5203138c9aab550d9bb32f20f98404aaca0c596795da57a3a2810526cc1",
    "save_routine": "a24735f13ccaab0901a6418e661d9adcff6f3e86d7c6321f7cb29dab77bccef5",
    "save_program": "9129cd1b90dd5def140219575f06d6844dee74cdd4cf6078bedc9ab5c6d4ccf5",
    "get_routines": "cc986b9165b85547c66012e99d86bada3db2398a26e17c4860be1ab02fcefdef",
    "what_is_logged": "3d03c436d3b23443e7151b44db11edf71e0cdebcf12ec19e397cb448e4dbbd50",
    "get_data": "2d14f7bba6e27676dbd7f5da0ab13b79b590eee008a42962bda1a1d0b786a8b4",
}
SWITCHED_INSTRUCTIONS = "30f9120c922fea87b44b9fb39478a8be4803946b060b5af57de9d61ca1e25182"
# The list an app is given, whole: 21 functions, most of them as one line (app/short_list.py).
GIVEN_LIST = "d8faba0c58cb81df7cd07aeb1d02398406f1b652d2342e4c18ded869c7dc8ab8"

# The mixed states: some stores switched, not all six. Each keeps the old words.
SIZES = {"activity": ACTIVITY, "food": FOOD, "plan": PLAN, "memory": {"note": 0}}
TOKEN = re.compile(r"(?<![\w.])[a-z][a-z0-9]*(?:[._][a-z0-9]+)+(?![\w])")
# Values a description may name that are no field: an answer's code (ask_first, not_allowed) and a food's source tag.
VALUES = {"ask_first", "not_allowed", "you_said"}


def initialized(client, token) -> dict:
    return rpc(client, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                      "clientInfo": {"name": "test", "version": "0"}}, token=token).json()["result"]


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def property_names(schema) -> set:
    """Every property name anywhere in a schema, its $defs and nested objects included."""
    found = set()
    if isinstance(schema, dict):
        for key, value in schema.items():
            if key == "properties" and isinstance(value, dict):
                found |= set(value)
            found |= property_names(value)
    elif isinstance(schema, list):
        for value in schema:
            found |= property_names(value)
    return found


# ---------------------------------------------------------------- the pinned surface

def test_the_switched_tools_list_and_instructions_are_as_pinned(site):
    client, token, _, _ = site
    tools = listed(client, token)
    hashes = {name: sha(compact(tool)) for name, tool in tools.items()}
    assert hashes == SWITCHED_TOOLS
    assert sha(compact(tool_list(client, token))) == GIVEN_LIST
    assert sha(initialized(client, token)["instructions"]) == SWITCHED_INSTRUCTIONS


def test_the_switched_surface_takes_every_word_from_agent_text(site):
    client, token, _, _ = site
    tools = listed(client, token)
    words = agent_text.descriptions()
    assert set(words) == set(mcp_server.NEEDS)  # one description for each of the 22
    for name, text in words.items():
        assert tools[name]["description"] == text, name
    assert set(tools) - set(words) == {"get_figures"}  # the pilot three left this surface (Stage 11)
    assert initialized(client, token)["instructions"] == agent_text.INSTRUCTIONS
    assert read_resource(client, token, "spotter://can-and-cant")["text"] == agent_text.CAN_AND_CANT.read_text(
        encoding="utf-8")


def test_the_instructions_fit_in_4096_characters():
    assert len(agent_text.INSTRUCTIONS) <= agent_text.INSTRUCTIONS_LIMIT == 4096


# ---------------------------------------------------------------- the text rules

def test_every_word_on_the_switched_surface_keeps_the_text_rules(site):
    client, token, _, _ = site
    texts = model_texts(client, token)
    for topic in ("log", *guides.KINDS, "context"):
        answer = call(client, token, "guide", topic=topic)
        texts[f"guide {topic} how"] = answer["how"]
        for name, field in (answer.get("details") or {}).get("properties", {}).items():
            texts[f"guide {topic} details.{name}"] = field.get("description", "")
    texts.pop("spotter://can-and-cant")  # a doc: read a block at a time, below
    found = {where: tr.check(text, tr.CLAUDE) for where, text in texts.items()}
    assert not {where: f for where, f in found.items() if f}
    name = "docs/can-and-cant-switched.md"
    found = doc_findings(agent_text.CAN_AND_CANT.read_text(encoding="utf-8"), name, set())
    assert not found, "\n" + report(name, found)


def test_nothing_on_the_switched_surface_sends_the_person_to_a_page_but_the_permission_switch(site):
    client, token, _, _ = site
    # agent_text's words: the instructions, each description and the can-and-cant file. A field's own words are the
    # schema's, where "page" is a page of rows.
    texts = {where: text for where, text in model_texts(client, token).items()
             if where in ("instructions", "spotter://can-and-cant") or where.endswith(" description")}
    sending = [(where, s) for where, text in texts.items() for s in sentences(text) if sends_to_a_page(s)]
    assert all(s == PAGE_SEND_EXCEPTION for _, s in sending), sending


# ---------------------------------------------------------------- what the descriptions name

def test_every_input_packages_a_and_b_added_is_named_in_its_functions_description(site):
    client, token, _, _ = site
    tools = listed(client, token)
    for name, fields in agent_text.NEW_INPUTS.items():
        for field in fields:
            assert field in tools[name]["inputSchema"]["properties"], (name, field)
            assert re.search(rf"\b{field}\b", tools[name]["description"]), (name, field)


def test_no_description_names_a_field_its_function_lacks(site):
    client, token, _, _ = site
    tools = listed(client, token)
    details = set()
    for topic in guides.KINDS:
        details |= set(call(client, token, "guide", topic=topic)["details"]["properties"])
    details |= set(guides.CONTEXT_FIELDS)
    said_of = {short_list.said(name): tool for name, tool in tools.items()}  # each by the name an assistant reads it by
    problems = []
    for name, tool in tools.items():
        if name not in agent_text.DESCRIPTIONS:
            continue
        schemas = [tool["inputSchema"], tool.get("outputSchema") or {}]
        own = set().union(*(property_names(s) for s in schemas))
        if name == "log":  # no published answer schema: each kind's own, in the one answer shape
            own |= {"id", "revision", "summary"}
        text = tool["description"]
        for other in set(TOKEN.findall(text)) & set(said_of):  # a field of a function the description names
            schemas += [said_of[other]["inputSchema"], said_of[other].get("outputSchema") or {}]
        own |= set().union(*(property_names(s) for s in schemas))
        said = json.dumps(schemas)
        for token_ in TOKEN.findall(text):
            if token_ in said_of or token_ in own or token_ in said or token_ in VALUES:
                continue
            if token_.startswith("details.") and token_[len("details."):] in details:
                continue
            if "." in token_ and all(part in own for part in token_.split(".")):
                continue
            problems.append((name, token_))
    assert not problems, problems


# ---------------------------------------------------------------- guide, switched

def test_the_bodyweight_guide_gives_the_fields_only_logs_description_gave(site):
    client, token, _, _ = site
    answer = call(client, token, "guide", topic="bodyweight")
    assert {"kg", "lb", "weight", "mode", "action", "proposal", "occurred_at", "intent"} == set(
        answer["details"]["properties"])
    assert answer["how"] == agent_text.BODYWEIGHT_HOW
    overview = call(client, token, "guide", topic="log")
    assert [line["details"] for line in overview["kinds"] if line["kind"] == "bodyweight"] == [
        list(agent_text.WEIGHT_DETAILS)]
    tools = listed(client, token)
    assert "details.mode" not in tools["log"]["description"]  # one home: guide


def test_the_context_guide_places_a_sentence_and_draws_the_line_on_notes(site):
    client, token, _, _ = site
    how = call(client, token, "guide", topic="context")["how"]
    assert how == agent_text.CONTEXT_HOW
    for words in ("a goal, with set_goal", "set_goal too, with amount_of", "set_goal, with their words as text", "a setting, with update_settings",
                  "an entry, with write_log", "a note, with write_log, kind context, without being asked",
                  "Unless they ask for it, never a joke, a mood, somebody else's business, or your own guess.",
                  "change it with edit_entry", "save the new note and end the old one so",
                  "delete_entry with about, what it is about, drops it in one call"):
        assert words in how, words


def test_the_plateau_guide_is_unchanged(site):
    client, token, _, _ = site
    answer = call(client, token, "guide", topic="plateau")
    plateau = (mcp_server.ROOT / "playbooks" / "plateau.md").read_bytes().replace(b"\r\n", b"\n")
    assert answer["how"] == plateau.decode("utf-8") and answer["note"] == "sha256:" + hashlib.sha256(
        plateau).hexdigest()


# ---------------------------------------------------------------- the notes pointer, silent with notes off

@pytest.mark.parametrize("function, arguments", [("get_progress", {"exercise": "Bench Press"}),
                                                 ("get_progress", {}), ("get_trends", {}), ("get_goals", {})])
def test_context_true_on_an_account_that_turned_notes_off_is_the_same_bytes(site, function, arguments):
    client, token, uid, _ = site
    ok(call(client, token, "log", kind="lifts", parts=[{"movement": "Bench Press", "weight_kg": 60, "reps": 8}]))
    ok(save(uid))
    choose(uid, False, False)  # notes are on from joining, by the boxes ticked: off is the person's own choice
    with db.new_session() as s:
        assert not s.get(MemoryChoice, uid).keep and not memory.choices(s, uid)["keep"]
    plain = raw(client, token, function, **arguments)
    assert SHOULDER not in plain
    asked = raw(client, token, function, **arguments, context=True)
    assert asked == plain and "error" not in json.loads(asked)


def test_the_instructions_point_at_the_question_that_brings_the_notes_never_at_a_read_that_refuses():
    words = agent_text.INSTRUCTIONS
    assert "area context" not in words
    assert "For advice, a plan, a why, or how they are doing, use get_figures once, with question." in words


# ---------------------------------------------------------------- what the switched can-and-cant says, as built

def test_several_weigh_ins_a_day_are_kept_as_the_switched_can_and_cant_says(site):
    client, token, _, _ = site
    first = ok(call(client, token, "log", kind="bodyweight", details={"kg": 80, "mode": "reading"}))
    second = ok(call(client, token, "log", kind="bodyweight", details={"kg": 80.4, "mode": "reading"}))
    assert first["id"] != second["id"] and not second["replaced"]
    day = call(client, token, "get_log")["days"][0]
    assert {first["id"], second["id"]} <= {w["id"] for w in day["readings"]}
    assert "several a day" in agent_text.CAN_AND_CANT.read_text(encoding="utf-8")


def test_a_change_without_its_revision_changes_nothing_as_the_words_say(site):
    client, token, _, _ = site
    item = ok(call(client, token, "log", kind="lifts", parts=[{"movement": "Deadlift", "weight_kg": 100,
                                                               "reps": 5}]))
    assert item["revision"] == 1  # the answer's revision, to send with the next change
    refused = call(client, token, "edit_entry", kind="lift_session", entry_id=item["id"], notes="Late.")
    assert (refused["error"], refused["field"]) == ("missing_field", "revision")
    assert ok(call(client, token, "edit_entry", kind="lift_session", entry_id=item["id"], notes="Late.",
                   revision=1))["revision"] == 2


# Words only agent_text has: none of them reaches a surface with fewer than six stores switched.
def test_each_change_that_takes_a_revision_says_so(site):
    client, token, _, _ = site
    tools = listed(client, token)
    for name in ("edit_entry", "delete_entry", "restore_entry", "set_goal", "save_routine", "save_program"):
        assert "revision" in tools[name]["inputSchema"]["properties"], name
        assert re.search(r"\brevision\b", tools[name]["description"]), name
