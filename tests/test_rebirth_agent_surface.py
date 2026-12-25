"""The words an assistant reads once every store has switched (Stage 8, package C, app/agent_text.py): the server's
instructions, one description per function, guide's switched answers and the second can-and-cant file. Pinned as a
SHA-256 per tool, as tests/test_feedback.py pins the surface with the flag off. Every other surface, the flag off and
each mixed state, keeps the old words: checked against the existing pins' own values, imported. Synthetic data only;
no network; in-process clients only."""

import hashlib
import json
import re

import pytest

from app import agent_text, config, db, fitness_store, guide as guides, mcp_server, measure_store, weight_store
from app.memory_store import MemoryChoice
from app.services import memory
from tests import text_rules as tr
from tests.conftest import claims, rpc, sign
from tests.test_feedback import INSTRUCTIONS_AS_BUILT, PUBLISHED, compact
from tests.test_mcp import (
    CAN_AND_CANT, PAGE_SEND_EXCEPTION, model_texts, read_resource, registered_tools, sends_to_a_page, sentences,
)
from tests.test_rebirth_activity_surfaces import call, listed
from tests.test_rebirth_memory import _use, ok, raw, site, switched  # noqa: F401 - fixtures
from tests.test_rebirth_plans import ACTIVITY, FOOD, PLAN, _migrated
from tests.test_text_rules import doc_findings, report
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

# The tools list with every store switched: the SHA-256 of each tool as compact JSON with sorted keys, as PUBLISHED
# hashes the list with the flag off. Stage 8, package C: agent_text's words.
SWITCHED_TOOLS = {
    "whoami": "1805e7c91a09042ddc1d7dd76edde46e2add306803cc2fc46d1fd179960d766b",
    "list_exercises": "c3370faff1ca6fc0f6db9fffb6e2a775f47d8a59bc153f8b8e1b95d97bfbb3a9",
    "log": "db849036778c28b576859979b71989b1e1bffb1f646938e2520a07f254bd748d",
    "guide": "7942c3acd64b7a21cfd2da44add1f248ee67c4f54dcd455d77155459054f54ff",
    "set_goal": "50ccc75430617f383fe20a5de958171108ac8a20e21e166ab1e898f8f71eee8f",
    "get_progress": "e226ee94293a9badc9f2bdddbd08d2ed37688dc53d54327759dc69d02cffb8c3",
    "update_settings": "281331635fb91078dd3e122b1427b1fd7737e9c5ec7277bf29e51eab77904886",
    "get_log": "c30d6098817dc3e25cab98105cc91a7eb908b637453268518807b4e2c9e2e543",
    "edit_entry": "02379d468aa27d972b1f9dd95fb7c6cf1e7256b4f5467051b170268f170635be",
    "restore_entry": "503bed868b4c04fa03bf4816129dbf41622074d61c42009555144f823e8a4d6b",
    "delete_entry": "a2cc4e1e84a87bcb86b0cac03a92b44e7597fad758b746977715e23181b4cfd7",
    "find_food": "ac49bb4927366998569a7c2928b3d633cf3b76a73581fea91571bfb74c176de5",
    "save_food": "92612147826d76a7419f84228eb695a2dd2329e26b57e8b6bebbcbdf6824b50e",
    "get_trends": "1fec2537ec3634c166c944a1ef7e276de30f9077df582dee14221663fd050566",
    "get_figures": "b0fd399334a4c41413c9f94ee0ce466a4a4b71d5a69b1d0243864d53791e74e1",
    "get_goals": "489052ea1cc28838f1c264168c1ecc7a3374a88df3679fef76265479ec9813e1",
    "import_entries": "f2f3dc83fb95580637e860856860d750a142c29afd4daeb62dadeef0a0acdb5f",
    "send_feedback": "ceaeacaae86fc242c87338516efaff01cba2e32a1fc7062131c39c6f67584430",
    "save_routine": "7c6b01e34f8a455f7347489dad521027bf6457fc6b168e271d29df0dea40e3f3",
    "save_program": "0de7461cead87d80164349ecf167a34d7520bc0a509d84d132adb1322f814298",
    "get_routines": "4779619a079d196c3ef9ab8e8718581cdf9c5cca0962a8788339c432ff718eed",
    "what_is_logged": "e63c2b1b38f2a56c9235d94d3f4535f9e1038e5dabdb1a778ac7d2d34901926c",
    "get_data": "7907753ae4b6051721d7bc90f57dcccd55ee8f08bc903e6a7dbec60a71ddf08b",
}
SWITCHED_INSTRUCTIONS = "b8323c7aa4376644c78043a648e9b63ea153766addf587d53a93278e4c3b4864"

# The mixed states: some stores switched, not all six. Each keeps the old words.
MIXED = {
    "weight only": ("weight",),
    "five, no notes": ("weight", "measure", "activity", "food", "plan"),
    "notes, no food": ("weight", "measure", "activity", "plan", "memory"),
}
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


@pytest.fixture
def mixed(request, tmp_path, monkeypatch, web_client):
    """A signed-in account on a surface with the stores of request.param switched: (client, token, user id)."""
    previous = config.get_settings()
    url = _migrated(tmp_path, "mixed.db")
    stores = MIXED[request.param]
    engine = db.make_engine(url)
    try:
        for store in stores:
            if store == "weight":
                weight_store.activate(engine, writer="candidate", historical_max=500)
            elif store == "measure":
                measure_store.activate(engine, writer="candidate", historical_max=600)
            else:
                fitness_store.activate(engine, store, writer="candidate", historical_max=SIZES[store])
    finally:
        engine.dispose()
    try:
        options, _ = _use(url, monkeypatch, {f"{store}_writer": "candidate" for store in stores})
        client = web_client(**options)
        sign_in(client)
        user = only_user()
        yield client, sign(claims(sub=user.subject), seed=False), user.id
    finally:
        db.dispose()
        config.use_settings(previous)


# ---------------------------------------------------------------- the pinned surface

def test_the_switched_tools_list_and_instructions_are_as_pinned(site):
    client, token, _, _ = site
    tools = listed(client, token)
    hashes = {name: sha(compact(tool)) for name, tool in tools.items()}
    assert hashes == SWITCHED_TOOLS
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
    # What the two packages added: the folded fields, popped on every other surface, and get_data's queries.
    assert agent_text.NEW_INPUTS == {**mcp_server.FOLDED_FIELDS, "get_data": ("queries",)}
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
    problems = []
    for name, tool in tools.items():
        if name not in agent_text.DESCRIPTIONS:
            continue
        schemas = [tool["inputSchema"], tool.get("outputSchema") or {}]
        own = set().union(*(property_names(s) for s in schemas))
        if name == "log":  # no published answer schema: each kind's own, in the one answer shape
            own |= {"id", "revision", "summary"}
        text = tool["description"]
        for other in set(TOKEN.findall(text)) & set(tools):  # a field of a function the description names
            schemas += [tools[other]["inputSchema"], tools[other].get("outputSchema") or {}]
        own |= set().union(*(property_names(s) for s in schemas))
        said = json.dumps(schemas)
        for token_ in TOKEN.findall(text):
            if token_ in tools or token_ in own or token_ in said or token_ in VALUES:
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
    for words in ("a goal, with set_goal", "a target, with update_settings", "a setting, with update_settings",
                  "an entry, with log", "a note, with log, kind context", "A joke, a passing remark or a friend's "
                  "injury stays out", "change that note with edit_entry", "save a new note with supersedes",
                  "Set until only when the person states a last day"):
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
def test_context_true_on_an_account_that_never_turned_notes_on_is_the_same_bytes(site, function, arguments):
    client, token, uid, _ = site
    ok(call(client, token, "log", kind="lifts", parts=[{"movement": "Bench Press", "weight_kg": 60, "reps": 8}]))
    with db.new_session() as s:  # never turned on: no row of choices at all, so both off
        assert s.get(MemoryChoice, uid) is None and not memory.choices(s, uid)["keep"]
    plain = raw(client, token, function, **arguments)
    asked = raw(client, token, function, **arguments, context=True)
    assert asked == plain and "error" not in json.loads(asked)


def test_the_instructions_point_at_context_true_never_at_a_read_that_refuses():
    words = agent_text.INSTRUCTIONS
    assert "context true" in words and "area context" not in words
    assert "get_progress, get_trends or get_goals" in words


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


# ---------------------------------------------------------------- every other surface keeps the old words

@pytest.mark.old_side
def test_with_the_flag_off_the_published_surface_is_the_pinned_one(make_client, http, token_for):
    hashes = {name: sha(compact(tool)) for name, tool in registered_tools(make_client()).items()}
    assert {name: hashes[name] for name in PUBLISHED} == PUBLISHED
    published = json.dumps(registered_tools(make_client()), ensure_ascii=False)
    assert not [words for words in AGENT_ONLY if json.dumps(words)[1:-1] in published]
    token = token_for()
    assert sha(initialized(http, token)["instructions"]) == INSTRUCTIONS_AS_BUILT
    assert read_resource(http, token, "spotter://can-and-cant")["text"] == CAN_AND_CANT.read_text(encoding="utf-8")


# Words only agent_text has: none of them reaches a surface with fewer than six stores switched.
AGENT_ONLY = (agent_text.CHANGE_LINE, agent_text.CONTEXT_LINE.strip(), agent_text.NOTES_RULE,
              agent_text.REVISION_RULE, agent_text.IMPORT_RULE, agent_text.SETTINGS_RULE, agent_text.BODYWEIGHT_HOW,
              agent_text.WHERE_LINE, "The person's notes are not among its areas", "For older days, send the before")


@pytest.mark.parametrize("mixed", sorted(MIXED), indirect=True)
def test_each_mixed_state_keeps_the_old_words(mixed):
    client, token, uid = mixed
    assert sha(initialized(client, token)["instructions"]) == INSTRUCTIONS_AS_BUILT
    assert read_resource(client, token, "spotter://can-and-cant")["text"] == CAN_AND_CANT.read_text(encoding="utf-8")
    published = json.dumps(listed(client, token), ensure_ascii=False)
    assert not [words for words in AGENT_ONLY if json.dumps(words)[1:-1] in published]
    assert call(client, token, "guide", topic="bodyweight")["how"] != agent_text.BODYWEIGHT_HOW
    context = rpc(client, "tools/call", {"name": "guide", "arguments": {"topic": "context"}}, token=token).json()
    how = context["result"]["structuredContent"].get("how")
    assert how != agent_text.CONTEXT_HOW and (how is None or how == guides.CONTEXT_HOW)


def test_each_change_that_takes_a_revision_says_so(site):
    client, token, _, _ = site
    tools = listed(client, token)
    for name in ("edit_entry", "delete_entry", "restore_entry", "set_goal", "save_routine", "save_program"):
        assert "revision" in tools[name]["inputSchema"]["properties"], name
        assert re.search(r"\brevision\b", tools[name]["description"]), name
