"""The list of functions an app reads at the start, the page of each in guide, and the names they had before.

LIST is the one table. Each function is one line of it, under what a person wants: its name, its words, and the inputs it
shows. The app reads the list in that order. A function is registered once, with its full words and inputs (mcp_server), and
everything here is made from that registration: the types of the inputs a line shows, and its whole page. So no word of a
page is written twice, and a new function needs one line here.

Four are open: they stand in the words written here, or in full with None. Every other one is a line, and stands on its own: it
shows each input its function takes, by name and type, at the top or in details. sent() opens details again before anything
reads the call, so a call is checked against the full inputs whichever way it came. A line says what a function does and what
goes in, never how to behave, and an input holds no closed list of words: those stand in the words and on the function's page,
so one more changes no input.

OLD_NAMES is the other table: a name that has left the list, and the function to use now. An app that connected before keeps
the list it had, so each still answers. Where same is true it was only named again: one function, registered, counted, limited
and logged under the name it always had. Any other is a function of its own, with its own service, that is not listed.

It imports nothing of the app, so any module may read a name from it."""

import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Listed:
    """One function in the list. says: its words, or None for its full ones. shows: the inputs it shows, a name each, or
    {name: its words}; None for every one, in full. deep: what it shows is shown with every field inside it. open: it is
    read in full at the start, so nothing is added to it."""
    name: str
    says: str | None = None
    shows: tuple | dict | None = ()
    deep: bool = False
    open: bool = False


@dataclass(frozen=True)
class Old:
    now: str
    same: bool = False


OLD_NAMES = {"log": Old("write_log", same=True), "get_log": Old("read_log", same=True),
             "get_trends": Old("get_figures"), "get_progress": Old("get_figures"), "get_goals": Old("get_figures")}

WRITE_LOG = (
    "Records what the person did, ate or measured: everything one message holds in one call, one item each, with its "
    "kind and:\n"
    "lifts: parts, one a set: {movement (with its equipment: band row), weight_kg or weight_lb, reps}, and what they say of "
    "it, never in notes: warm_up, side, reps_left (0: failure), setup (band colour), technique (their words). "
    "\"Dropped to\", no rest, rest-pause: next part, same_set true\n"
    "cardio: parts: [{movement, minutes, distance_km or distance_mi}], details: {avg_hr}\n"
    "bodyweight: details: {kg or lb}\n"
    "food: once eaten (\"save my\" and a meal or a snack, with no word they had it: save_food). "
    "details: {entries: [{description, portion (needed: 3 eggs), meal, kcal, estimated, protein_g, "
    "carbs_g, fat_g (they gave none of the 3: your estimate, also beside their kcal), macros_estimated (false: "
    "theirs)}]}, or from find_food: {usda_fdc_id, grams} or {saved_food_id, servings}, or the same as one before: "
    "{like: its id, times}. A food whose number does not fit their word for it, such as a splash of oil, 100 ml, "
    "goes in once they say which\n"
    "measurement: details: {kind, value}, such as waist, sleep_hours, steps\n"
    "climb: details: {scale, grade, completed, attempts (optional: only if they say how many)}\n"
    "taken: a pill, powder or supplement: details: {name (theirs), count (\"my Centrum\" is 1), form (their word, once), holds: [{name (the nutrient, not "
    "the compound), amount, unit, from}], per (how many the label's amount is for)}. from: said, label, web or estimate. amount null "
    "when the product is not known\n"
    "thing: details: {name, follow: true, unit (if new)}: a nutrient to track or watch, with no number to keep to\n"
    "exercise: details: {name, main, also, from: said or estimate}: the muscles of a new lift, when the answer asks\n"
    "context: details: {text, kind, about, lasts, unsaid}: what they say of themselves that would change a later answer: a limit, "
    "aim, preference, something they try. "
    "Never a joke, a mood, somebody else's business or your guess. text: their sentence. kind: limit (cannot, or do "
    "not want), aim, trying (a change to see if it helps) or fact. about: any "
    "word of theirs, such as knee, food or wedding. lasts: \"until changed\" (an aim, a rule, a "
    "habit), \"passing\" (a sore knee: gone in 2 weeks), or its last day as YYYY-MM-DD. "
    "unsaid, on a limit: figures never to bring up, such as calories. No note: what only sets up their question now; "
    "a number or grade to reach, even some day: use set_goal\n"
    "day: details: {state: rest, missed or trained}; off sick or away is rest\n"
    "event: details: {about: ill, away, race, block (a cut) or routine, word, until}\n"
    "number: details: {about, value, unit}: energy, mood, hunger, sleep-quality: of 10. Or a test's name: grip\n"
    "date only if not today; notes: what they say of it all. guide has a page of each kind.")
# For advice, a forecast or a why: in the opening text, on the page of get_figures and on those of the two other reads of the past.
PAST_RULE = (
    "For advice, a forecast or a why, first find what happened the last times this person did it or something near it, build "
    "the answer on that, and answer in the same reply.")
FIGURES = (
    "The one read for advice, a plan, a why, or how they are doing. Send question: the answer holds the figures, worked out, in "
    "sentences to quote, and beside them what bears on it: their limits, goals and notes, how it was before, what they usually "
    "eat and do. Of two notes that differ, the later is how it is now. One link draws the figures. Needs no earlier call. "
    "How a day or a week went is read_log.")
QUESTION = "What they said, word for word."
ABOUT = "What it is about, as a note's about: names, such as knee, squat, food, or a word of theirs, such as wedding."
THEN = (
    "The earlier time to set beside now, when they ask of one: a period, such as last month; best: when their lifts stood "
    "highest; or something they told Spotter, such as new job.")
SHOW = (
    "Left out: what about names. Or 1 to 10 names, the main one first. trends: the whole picture. goals: every goal and whether it is on track, or one, such "
    "as goal bench. progress: every lift. today's workout. how much to eat: what they should eat, where food is what they ate. Or a lift, an activity, or one of weight, waist, food, protein, "
    "workouts, sets, volume, cardio, climbs, sleep, steps, energy. Side by side: bench by sleep, food by weekday. Ahead: "
    "bench to 120 kg, weight in 8 weeks. One lift closer: bench set by set. More names: guide, topic get_figures.")
CARD = "false: no card. For talk, when they did not ask to see, compare or check a figure."
OVER = "4w, 12w, 1y, all, this month, last week or June 2026. Left out: the last 12 weeks for most."

LIST = {
    "Write it down": (
        Listed("write_log", WRITE_LOG, ("items",), deep=True, open=True),),
    "Read it back": (
        Listed("read_log", shows=None, open=True),
        Listed("get_data", "Exact rows, rankings, averages and counts over any dates, for what the others do not answer.",
               ("queries",)),
        Listed("what_is_logged", "What Spotter holds on them: each kind, how many and since when.")),
    "How it's going": (
        Listed("get_figures", FIGURES, {"question": QUESTION, "about": ABOUT, "show": SHOW, "then": THEN, "over": OVER,
                                        "card": CARD, "from_date": "", "to_date": "", "context": ""},
               open=True),),
    "Plan": (
        Listed("set_goal", "Keeps any goal they say: a number, an amount a day or week, also of a vitamin (low: \"400 mg\"), or words like get abs. At most: high. "
                           "At least: low.",
               ("kind", "exercise", "target_value", "low", "high", "target_date")),
        Listed("save_routine", "Saves or changes a workout they repeat, by its name.", ("name", "lifts")),
        Listed("save_program", "Saves which routine goes on which day of the week.", ("name", "blocks")),
        Listed("get_routines", "Their saved workouts and program.")),
    "Food and names": (
        Listed("find_food", "Finds a saved food, or one in the food table, before it is logged.", ("query",)),
        Listed("save_food", "Keeps a food or meal under their name, to log by it later, as in \"save my morning shake: milk, oats\". "
                            "Logs nothing.", ("name",)),
        Listed("list_exercises", "The names of lifts and activities.", ("search", "kind"))),
    "Put it right": (
        Listed("edit_entry", "Corrects a logged entry.", ("kind", "entry_id", "revision")),
        Listed("delete_entry", "Deletes one thing they named: at once a note or event, by about, or, on \"undo that\", each entry "
                               "of your last log, by entry_id. Else gives a link for it.", ("about", "kind", "entry_id", "revision", "confirm")),
        Listed("restore_entry", "Brings back something deleted, or undoes the last change, such as sets added.",
               ("kind", "entry_id", "revision", "undo_edit")),
        Listed("import_entries", "Brings their history over from another app: a preview first, then on their yes.",
               ("rows",))),
    "The person and Spotter": (
        Listed("whoami", "Whose account this is, with its units, time zone and targets."),
        Listed("update_settings", "Changes units, time zone, daily targets, what matters most to them, or how to answer them."),
        Listed("set_look", "Changes how their cards look, or stops them. A look they describe, such as like my paper notebook, goes in own.",
               {"own": "", "keep": "", "back": "", "new": ""}),
        Listed("guide", "The page of any one function or kind of entry, by its name as topic: its inputs, rules and units. "
                        "With no topic: the index of every page.", ("topic",), open=True),
        Listed("send_feedback", "Sends a note to Spotter's maker, for a person who wants to tell them something.", ("text",))),
}
REST = "details"  # where a line takes the inputs it does not show
OF_THE_CALL = ("items", "key")  # inputs of a whole call, never of what one entry's own details say

ROWS = {row.name: row for rows in LIST.values() for row in rows}
_WAS = {old.now: name for name, old in OLD_NAMES.items() if old.same}


# ---------------------------------------------------------------- one function, by either name

def registered(name: str) -> str:
    """The name a function is registered, counted, limited and logged under, from a name a call or a topic gives it."""
    return _WAS.get(name, name)


def said(name: str) -> str:
    """What a registered function is called in everything an assistant reads."""
    return OLD_NAMES[name].now if name in OLD_NAMES and OLD_NAMES[name].same else name


NAMES = tuple(ROWS)
REGISTERED = tuple(registered(name) for name in NAMES)


def check(functions) -> None:
    """Every function registered is in the list or in OLD_NAMES, and every name in either is a function."""
    wrong = {*functions} ^ {*REGISTERED, *OLD_NAMES}
    if wrong:
        raise RuntimeError(f"short_list does not match the functions: {sorted(wrong)}")


# ---------------------------------------------------------------- the list

def _options(node: dict) -> list[dict]:
    return [option for option in node.get("anyOf", [node]) if option.get("type") != "null"]


def _follow(node: dict, defs: dict) -> dict:
    """A schema node with its $ref followed, the words beside the $ref kept."""
    if "$ref" not in node:
        return node
    return {**defs.get(node["$ref"].rsplit("/", 1)[-1], {}), **{k: v for k, v in node.items() if k != "$ref"}}


def _brief(node: dict, words: str = "") -> dict:
    """An input as the list shows it: its type, a list with what it is a list of, an object with the parts it names, and no more."""
    kind = _options(node)[0]
    shown = {"type": kind.get("type", "object")}
    if shown["type"] == "array":
        shown["items"] = {"type": _options(kind.get("items", {}))[0].get("type", "object")}
    if "properties" in kind:
        shown["properties"] = kind["properties"]
    return {**shown, "description": words} if words else shown


_NAMED = {bool: "boolean", int: "integer", float: "number", str: "string"}


def _typed(node: dict, defs: dict, deep: bool) -> dict:
    """An input by its type alone, or by each of the types it may have, {} for any. deep: with every field it holds, by name and
    type, and which of them are needed."""
    kinds = [_follow(option, defs) for option in _options(_follow(node, defs))]
    if len(kinds) > 1:
        return {"anyOf": [_typed(kind, defs, deep) for kind in kinds]}
    [kind] = kinds
    if len(held := {_NAMED[type(one)] for one in kind.get("enum", ()) if one is not None}) > 1:  # words of more than one type
        return {"anyOf": [{"type": one} for one in sorted(held)]}
    named = kind.get("type", "object" if "properties" in kind else None)
    out = {"type": named if isinstance(named, str) else next(one for one in named if one != "null")} if named else {}
    if named == "array":
        out["items"] = _typed(kind.get("items", {}), defs, deep)
    if deep and kind.get("properties"):
        out["properties"] = {name: _typed(field, defs, deep) for name, field in kind["properties"].items()}
        out |= {"required": kind["required"]} if kind.get("required") else {}
    return out


def rest_of(row: Listed, schema: dict) -> bool:
    """Whether a function takes more than its line shows, which then goes in details."""
    return not row.open and bool(set(schema.get("properties", {})) - set(row.shows))


def shown(row: Listed, words: str, schema: dict) -> tuple[str, dict]:
    """(the words, the inputs) of a function in the list, from its full ones."""
    says = words if row.says is None else row.says
    if row.shows is None:
        return says, schema
    held = row.shows if isinstance(row.shows, dict) else dict.fromkeys(row.shows, "")
    takes, defs = schema.get("properties", {}), schema.get("$defs", {})
    inputs = {"type": "object", "properties": {name: _typed(takes[name], defs, True) if row.deep else _brief(takes[name], about)
                                               for name, about in held.items()}}
    if rest_of(row, schema):
        inputs["properties"][REST] = {"type": "object", "properties": {
            name: _typed(field, defs, False) for name, field in takes.items() if name not in held}}
    needed = [name for name in held if name in schema.get("required", ())]
    return says, {**inputs, "required": needed} if needed else inputs


def listing(tools) -> list:
    """The list, from the functions as the library lists them, each in full: a title, its hints and its icons stay."""
    full = {tool.name: tool for tool in tools}
    out = []
    for name, row in ROWS.items():
        tool = full[registered(name)]
        says, inputs = shown(row, tool.description, tool.input_schema)
        out.append(tool.model_copy(update={"name": name, "description": says, "input_schema": inputs, "output_schema": {"type": "object"}}))
    return out


# ---------------------------------------------------------------- a call

def sent(function: str, schema: dict, arguments: dict) -> tuple[dict, list[str]]:
    """(a call of a function by its registered name with what its line takes in details put where the function takes it,
    the names that were said twice, with two values). A function with no details of its own has every name put beside the
    others, so one it does not take is refused by its name. One with its own keeps them, as the same word can mean the entry
    or what was said of it: reading.tidy shares them out by the entry's kind, as it does for every call."""
    row, held = ROWS.get(said(function)), arguments.get(REST)
    takes = schema.get("properties", {})
    if row is None or not rest_of(row, schema):
        return arguments, []
    if isinstance(held, str):
        try:
            held = json.loads(held)
        except (ValueError, RecursionError):
            return arguments, []
    if not isinstance(held, dict):
        return arguments, []
    if REST in takes and isinstance(held.get(REST), dict):  # the list shows a function's own details inside these
        held = {**held[REST], **{name: value for name, value in held.items() if name != REST}}
    own, beside = REST in takes, {name: value for name, value in arguments.items() if name != REST}
    out, stays, twice = dict(beside), {}, []
    for name, value in held.items():
        if own and name not in OF_THE_CALL:
            stays[name] = value
        elif name in beside and beside[name] is not None and value is not None and beside[name] != value:
            twice.append(name)
        elif beside.get(name) is None:
            out[name] = value
    if stays:
        out[REST] = stays
    return out, twice


def shows_only_items(name: str) -> bool:
    """Whether the list shows a function, by the name a call gave it, with items and nothing beside them."""
    row = ROWS.get(name)
    return row is not None and tuple(row.shows or ()) == ("items",)


# What a refusal says of a call: that what was sent is not what the function takes. Its page then says what it takes.
NOT_TAKEN = ("invalid_field", "missing_field", "invalid_kind", "unknown_kind", "invalid_unit", "missing_unit", "invalid_query")


def with_page(function: str, refusal: dict) -> dict:
    """A refusal of what a call sent, with the page to open. Any other refusal as it is, and one that gives the entry it
    asks about: what to send next is in it already."""
    if refusal.get("error") not in NOT_TAKEN or "entry" in refusal:
        return refusal
    return {**refusal, "page": f"guide with topic {said(function)}"}


# ---------------------------------------------------------------- the pages

def key(text: str) -> str:
    """A topic as it is compared: its case, _ and - aside."""
    return " ".join(text.casefold().replace("_", " ").replace("-", " ").split())


INPUTS = "Inputs:"
ANSWER = " answer"  # after a function's name as topic: what each field of its answer means
_TOPICS = {key(name): registered(name) for name in (*NAMES, *OLD_NAMES)}
_TYPES = {"string": "text", "integer": "whole number", "number": "number", "boolean": "true or false", "array": "list",
          "object": "object"}


def _limits(node: dict) -> list[str]:
    said_ = [f"one of {', '.join(map(str, node['enum']))}"] if "enum" in node else []
    said_ += [f"always {node['const']}"] if "const" in node else []
    for low, high, of in (("minimum", "maximum", ""), ("minItems", "maxItems", " in it"), ("minLength", "maxLength", " characters")):
        least, most = node.get(low), node.get(high)
        if least is not None or most is not None:
            said_.append((f"{least} to {most}" if None not in (least, most) else f"at least {least}" if most is None
                          else f"at most {most}") + of)
    return said_


def lines(schema: dict) -> list[str]:
    """Every field of a function's schema in lines: its name, its type, whether it is needed, its limits and its words, then
    the fields of what it holds, further in. Fields of one object that share their words are said together, once, and what an
    object of $defs holds is told where it first stands."""
    defs, told = schema.get("$defs", {}), {}

    def inside(node: dict, at: str, words: str, depth: int) -> list[str]:
        out = []
        for option in _options(node):
            name = option.get("$ref", "").rsplit("/", 1)[-1]
            whole = _follow(option, defs)
            if whole.get("properties"):
                if name and name in told:
                    out.append("  " * depth + f"The fields of {told[name]}.")
                    continue
                if name:
                    told[name] = at
                    own = defs[name].get("description", words)  # what the object says of itself, beside its field's words
                    out += ["  " * depth + own] if own != words else []
                out += fields(whole, at, depth)
            for held in (whole.get("items"), whole.get("additionalProperties")):
                if isinstance(held, dict):
                    out += inside(held, at, words, depth)
        return out

    def fields(node: dict, at: str, depth: int) -> list[str]:
        by_words, out = {}, []
        for name, field in node["properties"].items():
            words = _follow(field, defs).get("description", "")
            by_words.setdefault(words or name, []).append((name, field, words))
        for same in by_words.values():
            if len(same) > 1:
                out.append("  " * depth + f"- {', '.join(name for name, *_ in same)}: {same[0][2]}")
                continue
            [(name, field, words)] = same
            kinds = [_follow(option, defs) for option in _options(_follow(field, defs))]
            types = list(dict.fromkeys(_TYPES.get(kind.get("type"), "any value") for kind in kinds))
            facts = [" or ".join(types), *(["needed"] if name in node.get("required", ()) else []),
                     *dict.fromkeys(limit for part in (field, *kinds) for limit in _limits(part))]
            out.append("  " * depth + f"- {name} ({', '.join(facts)})" + (f": {words}" if words else ""))
            out += inside(field, name, words, depth + 1)
        return out

    return fields(schema, "", 0) if schema.get("properties") else []


def topic_of(arguments) -> str | None:
    """The one topic a call of guide names, as compared, "" for none, or None for a call that is not of one topic."""
    arguments = arguments if isinstance(arguments, dict) else {}
    if set(arguments) - {"topic", "kind"}:
        return None
    named = [arguments[name] for name in ("topic", "kind") if arguments.get(name) is not None]
    if not all(isinstance(name, str) for name in named) or len({key(name) for name in named}) > 1:
        return None
    return key(named[0]) if named else ""


def index(kinds, longer) -> dict:
    """The answer of guide with no topic: every page, by what the person wants. kinds: what write_log takes, each a topic.
    longer: the topics that are neither a function nor a kind."""
    rows = [f"{category}: {', '.join(row.name for row in rows)}" for category, rows in LIST.items()]
    rows[0] += f". Kinds it takes, each a page too: {', '.join(kinds)}"
    return {"topic": "index", "how": "\n".join(["Every page, by what the person wants. Send one name as topic.", *rows,
                                                f"Longer pages: {', '.join(longer)}"])}


def page(function: str, tool, beside: dict) -> dict:
    """A function's page: its full words and every input, as it is registered, all in how: an app that connected before may
    check an answer against the fields it was given then. beside: what guide holds under its name already, such as the kinds
    under write_log's."""
    name, row = said(function), ROWS.get(said(function))
    inputs = lines(tool.parameters)
    if not inputs:
        inputs = ["None: send nothing."]
    elif row is not None and rest_of(row, tool.parameters):
        held = f"The list shows {', '.join(row.shows)}: any other goes" if row.shows else "Each goes"
        inputs = [f"{held} in {REST}, by its name here."] + inputs
    how = [tool.description, "\n".join([INPUTS, *inputs])]
    if tool.output_schema:
        how.append(f"What each field of its answer means: guide with topic {name}{ANSWER}.")
    out = {**{k: v for k, v in beside.items() if k not in ("topic", "how")}, "topic": name, "how": "\n\n".join(how)}
    if row is None:
        out["note"] = f"An older function, not in the list: {OLD_NAMES[function].now} answers for it now."
    return out


def answer_page(function: str, tool) -> dict:
    """What each field of a function's answer means."""
    return {"topic": f"{said(function)}{ANSWER}", "how": "\n".join(lines(tool.output_schema))}


def guide(arguments, find, held, kinds, longer) -> dict:
    """guide's answer to a call as sent. A function by its name, now or before, gives its page, and with "answer" after it
    the page of its answer; no topic gives the index; any other gives what held(call) does: a kind's page or a longer one, or
    a refusal. find(name): a function as it is registered."""
    topic = topic_of(arguments)
    if topic == "":
        return index(kinds, longer)
    if topic is not None and topic.endswith(ANSWER) and (function := _TOPICS.get(topic.removesuffix(ANSWER))) is not None:
        if find(function).output_schema:
            return answer_page(function, find(function))
        topic = topic.removesuffix(ANSWER)
    function = _TOPICS.get(topic) if topic else None
    beside = held({"topic": function} if function else arguments)
    if function is None and "error" not in beside:  # another word for what is a function: kinds, for write_log
        function = _TOPICS.get(key(beside["topic"]))
    if function is None:
        return beside
    return page(function, find(function), {} if "error" in beside else beside)
