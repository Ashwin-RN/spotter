"""guide (contract docs/contracts/log-and-guide.md): how to log each kind log takes, by topic.

Each kind's answer is built once, at import, from the kind's description and its argument model's schema
(mcp_schemas.LOG_ARGUMENTS): its own description; what its parts take, with each part field's own words and the line on
the other forms Spotter converts; its details as a schema, with their words, units and ranges; and the words of the
fields at log's top. For topic log: every kind, its words, what it records, its parts and its details. app.agent_text
adds to these the words an assistant is given beside them (agent_text.guide_answer).

Four more topics are built when asked (memory_answer): context, guides, plateau and workings.

kind, the field log takes the word by, is read as topic (decision 44); both sent with two words is refused.

It imports app.log_shape and app.mcp_schemas from the app, never app.main, app.mcp_server or app.calllog.
"""

import copy
import json
from hashlib import sha256
from typing import Any

from app import rules
from app.log_shape import (
    KIND_FUNCTIONS, KINDS, LOG_DESCRIPTION, MEASURE_WORDS, OPEN_WORDS, PART_MAP, TOP_FIELDS, fold, folded_details,
    resolve_kind,
)
from app.mcp_schemas import (
    CONVERTS_LINE, LOG_ARGUMENTS, LOG_BODYWEIGHT_DESCRIPTION, LOG_CARDIO_DESCRIPTION, LOG_FOOD_DESCRIPTION,
    LOG_LIFTS_DESCRIPTION, LOG_MEASUREMENT_DESCRIPTION,
)

GUIDE_TOPIC_DESCRIPTION = ("A function, such as set_goal. Or a kind, as write_log takes it, such as lifts or food. "
                           "Or context, guides, plateau or workings. Leave out for the index of every page.")
LONGER = ("plateau", "workings", "guides")  # the topics that are neither a function nor a kind

TOPICS = ("log", *KINDS)
# Each kind's function's own description, by the kind.
DESCRIPTIONS = {"lifts": LOG_LIFTS_DESCRIPTION, "bodyweight": LOG_BODYWEIGHT_DESCRIPTION,
                "measurement": LOG_MEASUREMENT_DESCRIPTION, "food": LOG_FOOD_DESCRIPTION,
                "cardio": LOG_CARDIO_DESCRIPTION}
PARTS_TAKEN = {"lifts": "One part a set.", "cardio": "Exactly 1 part: the session.",
               "bodyweight": "None: leave parts out.", "food": "None: leave parts out.",
               "measurement": "None: leave parts out."}
MEASURE_NOTE = ("details.kind is required with write_log's kind measurement. A measurement's own word as "
                "write_log's kind, such as waist or sleep_hours, fills in details.kind: it may then be left out, or sent as the same word.")
LOG_TOPIC_WORDS = ("log", "kinds", "logging")  # what reads as topic log, after fold


def _set_schema(schema: dict) -> dict:
    """The schema of one item of log_lifts' sets, through the list's own $ref: mcp_schemas.NumberedSetIn."""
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
    own = {k: copy.deepcopy(properties[k]) for k in folded_details(kind) if k in properties}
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
    """guide's answer for topic log, from every kind's own: each with its words, the first sentence of its description,
    its parts and its details."""
    words: dict[str, list] = {}
    for word, kind in OPEN_WORDS.items():
        words.setdefault(kind, []).append(word)
    words["measurement"] += sorted(MEASURE_WORDS)
    return {"topic": "log", "how": LOG_DESCRIPTION,
            "kinds": [{"kind": k, "words": words[k], "records": kinds[k]["how"].split(". ")[0] + ".",
                       "parts": PARTS_TAKEN[k], "details": list(kinds[k]["details"]["properties"])} for k in KINDS]}


def build() -> dict:
    """Every topic's answer, by topic."""
    kinds = {kind: kind_answer(kind) for kind in KINDS}
    return {"log": log_answer(kinds), **kinds}


ANSWERS = build()


# The four topics built when asked (Stage 7): context, how a note is saved and when one is read, saved, edited or
# replaced; guides, the text of CONTEXT.md, the longer guides there are; plateau, the plateau guide's own text
# (playbooks/plateau.md, the file the plateau review reads), with its version in note. A changed file is a changed
# answer and version. workings, how get_trends, get_progress and get_goals work their figures out, in full (contract
# first-time-set-up.md): what their own how says to a person who wants no workings is that it is here.
WHERE_LINE = (
    "Where each thing the person says belongs. A number to reach by a date, such as bench 100 kg by June: a goal, "
    "with set_goal. A daily or weekly amount, such as 2,000 kcal a day or 3 sessions a week: a target, with "
    "update_settings. A time zone or units: a setting, with update_settings. Something done or measured, with its "
    "numbers: an entry, with write_log and its kind. Something about the person that will shape later advice, such as a "
    "sore shoulder, training at home or a race in May: a note, with write_log, kind context, once they ask for it to "
    "be remembered. One sentence can hold two: a goal to bench 100 kg for a meet in June is a goal, and the meet a note "
    "if they ask."
)
CONTEXT_HOW = (
    "Saves a note the person asked to be kept: a fact, a constraint, a preference or an intention about "
    "themselves that changes what good advice is for them. A note is never a number: weights, measurements, food, "
    "workouts and goals are their own kinds. Save one only when the person asks to remember something "
    "about themselves that will matter later. A joke, a passing remark or a friend's injury stays out of notes. "
    "A remark about an entry goes in that entry's notes. A remark on a day, when the person asks to keep it, is a note "
    "with that date, today's too, with no kind or subject. A lasting fact is a note with a subject, so it stays with "
    "advice after 14 days. "
    "With sharing off, the answer only says it was saved. Before advice about training, food or the body, the "
    "notes that fit come with context true on get_figures, when the person shares them; "
    "get_data with area context reads them, and finds an older loose one by query or by dates. If a note was wrong, change that note with "
    "edit_entry, with its revision. If something in the person's life changed, save a new note with supersedes, "
    "the old note's id: the old one goes to history. Set until only when the person states a last day. "
    + WHERE_LINE
)
CONTEXT_FIELDS = {
    "text": "The note in the person's words, 1 to 1,024 characters. A longer one is refused, never cut.",
    "kind": "Leave out unless the person's words give one: constraint (something to work around), fact, preference, or "
            "intention (something the person means to do).",
    # life is not offered: a new note under it is refused (memory.says_about).
    "subject": "What a lasting fact is about: aims, body, food, training, or gaps (what the logged data misses).",
    "exercise": "The lift or activity the note is about, as list_exercises gives it. Leave out for a general note.",
    "body_region": "The part of the body it is about: a muscle, such as shoulders or lower back, or knee.",
    "for_date": "An intention's day, YYYY-MM-DD.",
    "until": "The note's last day, YYYY-MM-DD, only when the person gave one.",
    "supersedes": "The id of the person's note this one replaces: that one goes to history.",
}
CONTEXT_TOP = {"date": "The day the note became true, YYYY-MM-DD. Send it with a remark on a day, today's too. Otherwise leave "
                       "out for today.",
               "allow_repeat": "true saves it even when the same note was saved in the last 10 minutes.",
               "key": "A new key for each new note. Sent again with the same note, nothing is saved twice."}


def memory_answer(folded: str, read) -> dict | None:
    """The answer of topic context, guides, plateau or workings; None for any other topic. read(name): the bytes of guide
    name, plateau, guides (CONTEXT.md) or workings, read by the caller when asked (this module reads no file of its own)."""
    if folded == "context":
        properties = {name: {"type": "integer" if name == "supersedes" else "string", "description": words}
                      for name, words in CONTEXT_FIELDS.items()}
        return {"topic": "context", "how": CONTEXT_HOW, "top": dict(CONTEXT_TOP),
                "details": {"type": "object", "properties": properties, "additionalProperties": False,
                            "required": ["text"]}}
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
    if folded == "workings":
        return {"topic": "workings", "how": read("workings").decode("utf-8")}
    return None


def _refusal(message: str, fix: str) -> dict:
    return rules.combine([rules.error("invalid_field", message, fix, field="topic")])


def answer(arguments: Any, read) -> dict:
    """guide's answer for a call's arguments as sent: a topic's answer, or a refusal. kind is read as topic; both sent
    must fold to the same word. A copy, so a caller may change it. read: as memory_answer takes it."""
    arguments = arguments if isinstance(arguments, dict) else {}
    unknown = [k for k in arguments if k not in ("topic", "kind")]
    sent = [arguments[k] for k in ("topic", "kind") if k in arguments]
    if unknown or not sent or not all(isinstance(word, str) for word in sent):
        return _refusal("guide takes topic or kind, as text: a function or a kind.",
                        "Send topic, such as lifts or food, or write_log for every kind.")
    topic = sent[0]
    if fold(topic) != fold(sent[-1]):
        return _refusal(f"guide takes one topic: topic '{rules.quote(topic)}' and kind '{rules.quote(sent[-1])}' are "
                        "not the same.", "Send topic alone, such as lifts or food, or write_log for every kind.")
    folded = fold(topic)
    if folded.startswith("log ") and folded != "log":
        folded = folded[4:]
    if (found := memory_answer(folded, read)) is not None:
        return found
    if folded in LOG_TOPIC_WORDS:
        return copy.deepcopy(ANSWERS["log"])
    found = resolve_kind(folded)
    if found is None:
        return _refusal(f"'{rules.quote(topic)}' is not a topic of guide.",
                        "Send a function, such as set_goal, or a kind, such as lifts or food. Leave topic out for the "
                        "index of every page.")
    return copy.deepcopy(ANSWERS[found[0]])
