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
    "whoami": "c3796d8d50c6df8e41745be191474e45cd636d44a4d77e5c279d3d604955dceb",
    "list_exercises": "3b424829031b828c45b1055a9a0d48bda9f603c456910ae38c878b78a231be12",
    "log": "e0c1e3c54bbfef71c40efea78934a101c61efb9109c30274f623bc79cc8aa457",
    "guide": "7942c3acd64b7a21cfd2da44add1f248ee67c4f54dcd455d77155459054f54ff",
    "set_goal": "9dc9c2cad677224b8387ab38426756520448c8f094db6517738cda3262962615",
    "get_progress": "b78ce799f615e70b84ec1e348463e18d831c63d018843ef2236f2c2013c1030f",
    "update_settings": "499f660de1e454c803dfe0b52cd96e28a1ae47c3329be6d346d1e6393379efba",
    "get_log": "7dae549ab788614cfeae26fe92352da4daa7b79f18623d632f8c080f8b7f3816",
    "edit_entry": "b2e461bae926c9bcfc8cfd01f00e8a5167691c39ce6bc858662c14107eda40b5",
    "restore_entry": "6085d3b8eb278b88dc2022ff015b22bd756bbf59b072df93d23f8a53093ab1a6",
    "delete_entry": "c085a9b0063cdbce1a9d4c168588b73ef6ce0039493d390ac4fcb140d5050c10",
    "find_food": "ac49bb4927366998569a7c2928b3d633cf3b76a73581fea91571bfb74c176de5",
    "save_food": "92612147826d76a7419f84228eb695a2dd2329e26b57e8b6bebbcbdf6824b50e",
    "get_trends": "52261887dd8f6fffc096c76d94bff68ec58887848b9a87e1c7d51e3852681053",
    "get_figures": "2577f1f778712bd9ee20c6f4a6533e3d867ad2b3be0694a134bc3f1e4e2d9b70",
    "get_goals": "a046eb014aaecf4b4160315c1897dd97dbec332374e95d6db7dd800ecce40c75",
    "import_entries": "10269ec5ca36270933cb704f237abb426d8e7051c1d6083184d36da6bbae3f99",
    "send_feedback": "ceaeacaae86fc242c87338516efaff01cba2e32a1fc7062131c39c6f67584430",
    "save_routine": "7c6b01e34f8a455f7347489dad521027bf6457fc6b168e271d29df0dea40e3f3",
    "save_program": "0de7461cead87d80164349ecf167a34d7520bc0a509d84d132adb1322f814298",
    "get_routines": "4779619a079d196c3ef9ab8e8718581cdf9c5cca0962a8788339c432ff718eed",
    "what_is_logged": "e63c2b1b38f2a56c9235d94d3f4535f9e1038e5dabdb1a778ac7d2d34901926c",
    "get_data": "f90c89d47a1939c90f01f02dfb1632085255298ee90ba242df300a3a78ae4934",
    "review_context": "66e190aa6521b53839bd6be23d50e40351d30cd02ea6440ce0d92a0ca9dd15de",
    "query_context": "c985e7969f1756fbf158ec5aecc26af04c66c2b313dfa5c79072bc5701692a49",
    "record_precision": "e9146167c109046efbc058df966b21936b0c7eab5dfb461abf2ef5a8b6f34cce",
}
SWITCHED_INSTRUCTIONS = "65bd8e7397d421410fc9d5872d06456091590993020c036f219f21b4fedb6d6f"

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
    for name in ("review_context", "query_context", "record_precision"):  # the pilot three keep their own
        assert tools[name]["description"] not in words.values()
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
    plateau = (mcp_server.ROOT / "playbooks" / "plateau.md").read_bytes()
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
