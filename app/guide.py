"""guide (contract docs/contracts/log-and-guide.md): how to log each kind log takes, by topic.

Each answer is built once, at import, from the five log functions' own words: each one's description constant and its
argument model's schema (mcp_schemas.LOG_ARGUMENTS), which equals the input schema the function published until it was
no longer registered (log-and-guide.md, L6). The words stayed: guide is where they reach a model now. For a kind:
its own description; what its parts take, with each part field's own words and the line on the other forms Spotter
converts; its details as a schema, with the five's own words, units and ranges; and the words of the fields at log's
top. For topic log: every kind, its words, what it records, its parts and its details.

kind, the field log takes the word by, is read as topic (decision 44); both sent with two words is refused.

It imports app.log_shape and app.mcp_schemas from the app, never app.main, app.mcp_server or app.calllog.
"""

import copy
import json
from hashlib import sha256
from typing import Any

from app import rules
from app.log_shape import (
    ACTIVITY_COMMANDS, DETAIL_FIELDS, KIND_FUNCTIONS, KINDS, LOG_DESCRIPTION, MEASURE_COMMANDS, MEASURE_WORDS,
    OPEN_WORDS, PART_MAP, TOP_FIELDS, fold, resolve_kind,
)
from app.mcp_schemas import (
    CONVERTS_LINE, LOG_ARGUMENTS, LOG_BODYWEIGHT_DESCRIPTION, LOG_CARDIO_DESCRIPTION, LOG_FOOD_DESCRIPTION,
    LOG_LIFTS_DESCRIPTION, LOG_MEASUREMENT_DESCRIPTION, MEASURE_HOW, SET_NUMBER_DESCRIPTION, CardioCommand,
    LiftsCommand, MeasureCommand,
)

# guide's own words (model-read).
GUIDE_DESCRIPTION = (
    "How to log one kind of entry: what its parts take, and the fields log takes in details for that kind, with "
    "their units and rules. With topic log, every kind Spotter logs."
)
GUIDE_TOPIC_DESCRIPTION = "A kind, as log takes it, such as lifts or food. Or log, for every kind."

TOPICS = ("log", *KINDS)
# Each kind's function's own description, by the kind.
DESCRIPTIONS = {"lifts": LOG_LIFTS_DESCRIPTION, "bodyweight": LOG_BODYWEIGHT_DESCRIPTION,
                "measurement": LOG_MEASUREMENT_DESCRIPTION, "food": LOG_FOOD_DESCRIPTION,
                "cardio": LOG_CARDIO_DESCRIPTION}
PARTS_TAKEN = {"lifts": "One part a set.", "cardio": "Exactly 1 part: the session.",
               "bodyweight": "None: leave parts out.", "food": "None: leave parts out.",
               "measurement": "None: leave parts out."}
MEASURE_NOTE = ("details.kind is required with log's kind measurement. A measurement's own word as log's kind, such "
                "as waist or sleep_hours, fills in details.kind: it may then be left out, or sent as the same word.")
LOG_TOPIC_WORDS = ("log", "kinds", "logging")  # what reads as topic log, after fold


def _set_schema(schema: dict) -> dict:
    """The schema of one item of log_lifts' sets, through the list's own $ref: mcp_schemas.LogSetIn."""
    ref = schema["properties"]["sets"]["items"]["$ref"]
    return schema["$defs"][ref.rsplit("/", 1)[-1]]


def _part_words(schema: dict, kind: str) -> dict:
    """Each part field the kind keeps, with its function's own words for it."""
    if kind not in PART_MAP:
        return {}
    properties = (_set_schema(schema) if kind == "lifts" else schema)["properties"]
    return {sent: properties[own]["description"] for sent, own in PART_MAP[kind].items()}


def kind_answer(kind: str) -> dict:
    """guide's answer for one kind, from its function's description and argument model."""
    schema = LOG_ARGUMENTS[KIND_FUNCTIONS[kind]].model_json_schema()
    properties = schema["properties"]
    own = {k: copy.deepcopy(properties[k]) for k in DETAIL_FIELDS[kind]}
    details = {"type": "object", "properties": own, "additionalProperties": False,
               "required": [k for k in schema.get("required", []) if k in own]}
    used = {name: node for name, node in schema.get("$defs", {}).items() if f"#/$defs/{name}" in json.dumps(own)}
    if used:
        details["$defs"] = copy.deepcopy(used)
    taken = PARTS_TAKEN[kind] + (" " + properties["sets"]["description"] if kind == "lifts" else "")
    parts = {"takes": taken, "fields": _part_words(schema, kind)}
    if kind == "lifts":  # the words the function's list has for one set
        parts["each"] = _set_schema(schema)["description"]
    if kind in PART_MAP:  # a time or a distance in another form (decision 51)
        parts["converted"] = CONVERTS_LINE
    answer = {"topic": kind, "how": DESCRIPTIONS[kind], "parts": parts, "details": details,
              "top": {k: properties[k]["description"] for k in TOP_FIELDS if k in properties}}
    if kind == "measurement":
        answer["note"] = MEASURE_NOTE
    return answer


def log_answer(kinds: dict) -> dict:
    """guide's answer for topic log: every kind with its words, the first sentence of its description, its parts and
    its details."""
    words: dict[str, list] = {}
    for word, kind in OPEN_WORDS.items():
        words.setdefault(kind, []).append(word)
    words["measurement"] += sorted(MEASURE_WORDS)
    return {"topic": "log", "how": LOG_DESCRIPTION,
            "kinds": [{"kind": k, "words": words[k], "records": kinds[k]["how"].split(". ")[0] + ".",
                       "parts": PARTS_TAKEN[k], "details": list(DETAIL_FIELDS[k])} for k in KINDS]}


def build() -> dict:
    """Every topic's answer, by topic."""
    kinds = {kind: kind_answer(kind) for kind in KINDS}
    return {"log": log_answer(kinds), **kinds}


ANSWERS = build()


def switched() -> dict:
    """Every topic's answer once measurements have switched (Stage 3): measurement takes mode, unit and occurred_at
    (mcp_schemas.MeasureCommand), and its how says the modes. Every other topic is ANSWERS' own."""
    measured = copy.deepcopy(ANSWERS["measurement"])
    properties = MeasureCommand.model_json_schema()["properties"]
    fields = (*DETAIL_FIELDS["measurement"], *MEASURE_COMMANDS)
    measured["details"]["properties"] = {k: copy.deepcopy(properties[k]) for k in fields}
    measured["how"] = MEASURE_HOW
    overview = copy.deepcopy(ANSWERS["log"])
    for line in overview["kinds"]:
        if line["kind"] == "measurement":
            line["records"] = MEASURE_HOW.split(". ")[0] + "."
            line["details"] = list(fields)
    return {**ANSWERS, "log": overview, "measurement": measured}


SWITCHED_ANSWERS = switched()

# Once activities have switched (Stage 4): lifts take details.session_id and a part's set_number, and cardio takes
# details.occurred_at (mcp_schemas.LiftsCommand, CardioCommand). Each by its argument model's own words.
ACTIVITY_MODELS = {"lifts": LiftsCommand, "cardio": CardioCommand}


def with_activities(answers: dict) -> dict:
    """answers, with lifts and cardio as they are once activities have switched. Every other topic is the same."""
    out = {**answers, "log": copy.deepcopy(answers["log"])}
    for kind, model in ACTIVITY_MODELS.items():
        answer = copy.deepcopy(answers[kind])
        properties = model.model_json_schema()["properties"]
        for field in ACTIVITY_COMMANDS[kind]:
            answer["details"]["properties"][field] = copy.deepcopy(properties[field])
        if kind == "lifts":
            answer["parts"]["fields"]["set_number"] = SET_NUMBER_DESCRIPTION
        out[kind] = answer
    for line in out["log"]["kinds"]:
        line["details"] = [*line["details"], *ACTIVITY_COMMANDS.get(line["kind"], ())]
    return out


ACTIVITY_ANSWERS = {False: with_activities(ANSWERS), True: with_activities(SWITCHED_ANSWERS)}


# Once notes have switched (Stage 7), three more topics, each built when asked: context, how a note is saved and when
# one is read, saved, edited or replaced; guides, the text of CONTEXT.md, the longer guides there are; plateau, the
# plateau guide's own text (playbooks/plateau.md, the file the plateau review reads), with its version in note. A
# changed file is a changed answer and version.
CONTEXT_HOW = (
    "Saves a note the person asked Spotter to keep: a fact, a constraint, a preference or an intention that changes "
    "what good advice is for them. Never a number: weights, measurements, food and workouts are their own kinds. With "
    "sharing off, the answer only says it was saved. Before advice about training, food or the body, read the notes "
    "that fit with get_data, area context. Save a note only when the person asks you to keep something. If a note "
    "was wrong, change that note with edit_entry. If something changed, save a new note with supersedes, the old "
    "note's id. Set until only when the person gives a last day."
)
CONTEXT_FIELDS = {
    "text": "The note in the person's words, 1 to 1,024 characters. A longer one is refused, never cut.",
    "kind": "fact (when left out), constraint (something to work around, such as a sore shoulder), preference, or "
            "intention (something the person means to do).",
    "subject": "aims, body, food, training, life, or gaps (what the logged data misses).",
    "exercise": "The lift or activity the note is about, as list_exercises gives it. Leave out for a general note.",
    "body_region": "The part of the body it is about: a muscle, such as shoulders or lower back, or knee.",
    "for_date": "An intention's day, YYYY-MM-DD.",
    "until": "The note's last day, YYYY-MM-DD, only when the person gave one.",
    "supersedes": "The id of the person's note this one replaces: that one goes to history.",
}
CONTEXT_TOP = {"date": "The day the note became true, YYYY-MM-DD. Leave out for today.",
               "allow_repeat": "true saves it even when the same note was saved in the last 10 minutes.",
               "key": "A new key for each new note. Sent again with the same note, nothing is saved twice."}


def memory_answer(folded: str, read) -> dict | None:
    """The answer of topic context, guides or plateau, once notes have switched; None for any other topic. read(name):
    the bytes of guide name, plateau or guides (CONTEXT.md), read by the caller when asked (this module reads no file
    of its own)."""
    if folded == "context":
        properties = {name: {"type": "integer" if name == "supersedes" else "string", "description": words}
                      for name, words in CONTEXT_FIELDS.items()}
        return {"topic": "context", "how": CONTEXT_HOW, "top": dict(CONTEXT_TOP),
                "details": {"type": "object", "properties": properties, "additionalProperties": False,
                            "required": ["text", "subject"]}}
    if folded == "guides":
        try:
            listing = read("guides")
        except OSError:
            return _refusal("The list of guides cannot be read right now.", "Try again in a minute.")
        return {"topic": "guides", "how": listing.decode("utf-8")}
    if folded == "plateau":
        try:
            contract = read("plateau")
        except OSError:
            return _refusal("The plateau guide cannot be read right now.", "Try again in a minute.")
        return {"topic": "plateau", "how": contract.decode("utf-8"), "note": "sha256:" + sha256(contract).hexdigest()}
    return None


def _refusal(message: str, fix: str) -> dict:
    return rules.combine([rules.error("invalid_field", message, fix, field="topic")])


def answer(arguments: Any, measures: bool = False, activities: bool = False, memory=None) -> dict:
    """guide's answer for a call's arguments as sent: a topic's answer, or a refusal. kind is read as topic; both sent
    must fold to the same word. A copy, so a caller may change it. measures: measurements have switched, so the
    answers are SWITCHED_ANSWERS'. activities: activities have switched, so lifts and cardio are ACTIVITY_ANSWERS'.
    memory: notes have switched, so topics context, guides and plateau answer (memory_answer): the callable that
    reads a guide's bytes by its name. None otherwise.
    The caller says so: this module reads no store."""
    answers = (ACTIVITY_ANSWERS[bool(measures)] if activities else SWITCHED_ANSWERS if measures else ANSWERS)
    arguments = arguments if isinstance(arguments, dict) else {}
    unknown = [k for k in arguments if k not in ("topic", "kind")]
    sent = [arguments[k] for k in ("topic", "kind") if k in arguments]
    if unknown or not sent or not all(isinstance(word, str) for word in sent):
        return _refusal("guide takes topic or kind, as text: a kind, or log.",
                        "Send topic, such as lifts or food, or log for every kind.")
    topic = sent[0]
    if fold(topic) != fold(sent[-1]):
        return _refusal(f"guide takes one topic: topic '{rules.quote(topic)}' and kind '{rules.quote(sent[-1])}' are "
                        "not the same.", "Send topic alone, such as lifts or food, or log for every kind.")
    folded = fold(topic)
    if folded.startswith("log ") and folded != "log":
        folded = folded[4:]
    if memory is not None and (found := memory_answer(folded, memory)) is not None:
        return found
    if folded in LOG_TOPIC_WORDS:
        return copy.deepcopy(answers["log"])
    found = resolve_kind(folded)
    if found is None:
        return _refusal(f"'{rules.quote(topic)}' is not a topic of guide.",
                        "Send a kind: lifts, bodyweight, measurement, food or cardio. Or log, for every kind.")
    return copy.deepcopy(answers[found[0]])
