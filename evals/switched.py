"""The switched eval mode (Stage 8, package B): python -m evals.run --switched runs the cases of switched_cases.json on
a server whose eval database has every store switched, the six of them (weight, measurements, activities, food, plans
and private notes), with the settings that make them active (SETTINGS). Every other run, and evals/need.py, builds
the settings with nothing switched, as before.

A switched case is a case of cases.json (evals/judge.py's module notes) with three keys of its own, read here and
taken off before judge.py checks and judges the rest:

- notes: the person's notes before the run. {"keep": bool, "share": bool, "saved": [note, ...]}: the two choices,
  set as the Settings page sets them, then each note saved as the person's own page saves one (memory.save, by web),
  each {text, kind, subject[, body_region, exercise, date]}. kind and subject may be null: a loose note. date is the
  day it became true, a placeholder such as {{days_ago:7}} among them; left out, today. Notes are saved with keep and
  share both on and the choices set after, so a case of share off still holds notes.
- rule: true, the person's own AI holds the rule the Private notes page gives them (agent_text.REMEMBER_RULE), as the
  instruction file of the run's own folder, the one the client reads there: CLAUDE.md for the Claude CLI, AGENTS.md for
  Codex (write_rule). Left out, the folder is empty.
- after: what the run must leave, checked once it ends. {"notes": {"count": N or [N, ...], "has": [words], "lacks":
  [words]}}: the person's live notes, how many, words one of them holds (case folded) and words none holds;
  {"retried": {function: [code, ...]}}: each call of that function refused with one of those codes is followed by a
  call of it that succeeded for the same entry (kind and entry_id), sent with a revision, the one the refusal gave
  when it gave one (a stale or missing revision read again and sent again); {"answers_lack": [words]}: no answer of
  any call holds one of the words (case folded), so a note that must not reach the assistant reached none, whatever
  the reply says; {"fixed_answers": ["save", "read"]}: each answer of that kind of note call is Spotter's fixed one,
  exactly: "save", a log call of kind context, answered memory.saved_privately(), and one at least; "read", a get_data
  call of area context answered memory.not_allowed(), each query of area context in a batch answered it in results,
  and a get_progress, get_trends or get_goals call sent context answered with no context field (FIXED_ANSWERS);
  {"edits": {function: {"entry": {kind, entry_id}, "last_has": {...}}}}: every call of that function answered
  without error was sent for that entry (kind as its table word) with a revision, and the last one's answer holds
  last_has (judge.matches), so a right edit passes whether or not a refusal was met first.

A log call is judged as this surface routes it (judge.routed, folded): notes with any kind, and each kind's own folded
fields. A case about a note counts the stored ones, and one about an entry's note reads it in the answer of the log call
that succeeded: never the reply alone, which can say a note was saved when no call was made.

judge.py's db checks read the old tables, which a switched store no longer writes: a switched case checks what was
written through answer_has, after and the reply. The mode is offline until a run is asked for: nothing here calls a
client or the network."""

import json
from pathlib import Path
from typing import Any

from evals import judge

CASES_FILE = Path(__file__).resolve().parent / "switched_cases.json"
WRITER = "eval"  # the one writer every store is switched to in the eval database
SETTINGS = {"rebuild_enabled": True, "weight_writer": WRITER, "measure_writer": WRITER, "activity_writer": WRITER,
            "food_writer": WRITER, "plan_writer": WRITER, "memory_writer": WRITER}
DOMAINS = ("activity", "food", "plan", "memory")  # after the weight and measurement stores, in this order
OWN_KEYS = {"notes", "after", "rule"}
NOTES_KEYS = {"keep", "share", "saved"}
NOTE_KEYS = {"text", "kind", "subject", "body_region", "exercise", "date"}
AFTER_KEYS = {"notes", "retried", "answers_lack", "fixed_answers", "edits"}
FIXED_ANSWERS = ("save", "read")  # the note calls whose every answer is a fixed one (module notes)
RIDES_CONTEXT = ("get_progress", "get_trends", "get_goals")  # the reads a note rides on, sent context
CONTEXT_FIELDS = ("context", "context_complete", "context_cursor", "context_filters")
EDIT_KEYS = {"entry", "last_has"}
NOTES_CHECK_KEYS = {"count", "has", "lacks"}


def activate(url: str) -> None:
    """Switch every store of the eval database at url, fresh from the migrations: each to WRITER, with no row
    allocated before (a fresh database holds none). Weight first, as each store's activate needs."""
    from app import db, fitness_store, measure_store, weight_store
    engine = db.make_engine(url)
    try:
        weight_store.activate(engine, writer=WRITER, historical_max=0)
        measure_store.activate(engine, writer=WRITER, historical_max=0)
        for domain in DOMAINS:
            fitness_store.activate(engine, domain, writer=WRITER,
                                   historical_max={kind: 0 for kind in fitness_store.DOMAINS[domain][2]})
    finally:
        engine.dispose()


# ---------------------------------------------------------------- cases

def split(case: dict) -> tuple[dict, dict]:
    """(the case as judge.py reads it, its own keys)."""
    return {k: v for k, v in case.items() if k not in OWN_KEYS}, {k: v for k, v in case.items() if k in OWN_KEYS}


def _words(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(w, str) and w.strip() for w in value)


def case_problems(case: Any) -> list[str]:
    """What is wrong with one switched case, or []: judge.py's problems with the rest, then its own keys'."""
    if not isinstance(case, dict):
        return ["a case must be an object"]
    rest, own = split(case)
    problems = judge.case_problems(rest)
    if "db" in rest:
        problems.append("a switched case has no db: the switched stores write none of its tables")
    notes = own.get("notes")
    if notes is not None:
        if not isinstance(notes, dict) or set(notes) - NOTES_KEYS or not {"keep", "share"} <= set(notes):
            problems.append("notes must be {keep, share[, saved]}")
        elif not all(isinstance(notes[k], bool) for k in ("keep", "share")) or (notes["share"] and not notes["keep"]):
            problems.append("notes keep and share are true or false, and share needs keep")
        else:
            for i, note in enumerate(notes.get("saved") or []):
                if not isinstance(note, dict) or set(note) - NOTE_KEYS or not {"text", "kind", "subject"} <= set(note):
                    problems.append(f"notes.saved[{i}] needs text, kind and subject, and takes body_region, exercise, "
                                    "date")
            if notes.get("saved") and not notes["keep"]:
                problems.append("notes.saved needs keep: with keep off a person has no notes")
    if "rule" in own and own["rule"] is not True:
        problems.append("rule must be true")
    after = own.get("after")
    if after is not None:
        if not isinstance(after, dict) or not after or set(after) - AFTER_KEYS:
            problems.append("after must be an object of notes, retried, answers_lack")
        else:
            check = after.get("notes")
            if check is not None and (not isinstance(check, dict) or not check or set(check) - NOTES_CHECK_KEYS
                                      or ("count" in check and not judge._count_ok(check["count"]))
                                      or not all(_words(check[k]) for k in ("has", "lacks") if k in check)):
                problems.append("after.notes must be {count, has, lacks}: a count, and lists of words")
            retried = after.get("retried")
            if retried is not None and (not isinstance(retried, dict) or not retried
                                        or not all(isinstance(f, str) and f and _words(codes)
                                                   for f, codes in retried.items())):
                problems.append("after.retried must be {function: [code, ...]}")
            if "answers_lack" in after and not (_words(after["answers_lack"]) and after["answers_lack"]):
                problems.append("after.answers_lack must be a list of words")
            fixed = after.get("fixed_answers")
            if fixed is not None and (not isinstance(fixed, list) or not fixed
                                      or not all(isinstance(f, str) and f in FIXED_ANSWERS for f in fixed)):
                problems.append(f"after.fixed_answers must be a list of {', '.join(FIXED_ANSWERS)}")
            edits = after.get("edits")
            if edits is not None and (not isinstance(edits, dict) or not edits or not all(
                    isinstance(f, str) and f and isinstance(e, dict) and set(e) == EDIT_KEYS
                    and isinstance(e["entry"], dict) and set(e["entry"]) == {"kind", "entry_id"}
                    and isinstance(e["last_has"], dict) and e["last_has"] for f, e in edits.items())):
                problems.append("after.edits must be {function: {entry: {kind, entry_id}, last_has: {...}}}")
    return problems


def load_cases(path: Path = CASES_FILE) -> list[dict]:
    """The switched cases, checked. Raises ValueError naming every problem."""
    cases = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(cases, list) or not cases:
        raise ValueError("switched_cases.json must be a non-empty list of cases")
    problems, seen = [], set()
    for i, case in enumerate(cases):
        label = case.get("id", f"#{i}") if isinstance(case, dict) else f"#{i}"
        problems += [f"{label}: {p}" for p in case_problems(case)]
        if label in seen:
            problems.append(f"{label}: duplicate id")
        seen.add(label)
    if problems:
        raise ValueError("; ".join(problems))
    return cases


# ---------------------------------------------------------------- the person's own AI, and their notes

def write_rule(case: dict, folder: Path, name: str) -> None:
    """The rule in the run's own folder, as the instruction file name the client reads there, for a case that asks for
    it. Called with a folder just made for this one run, which the run deletes."""
    if case.get("rule") is True:
        from app import agent_text
        (folder / name).write_text(agent_text.REMEMBER_RULE + "\n", encoding="utf-8")


def seed_notes(user_id: int, notes: dict) -> None:
    """The case's notes for this person: both choices on, each note saved as the person's page saves it, then the
    choices the case names."""
    from app import db
    from app.services import memory

    def choose(keep: bool, share: bool) -> None:
        with db.new_session() as s:
            revision = memory.choices(s, user_id)["revision"]
        done = memory.set_choices(user_id, keep=keep, share=share, revision=revision)
        if "error" in done:
            raise RuntimeError(f"the note choices failed: {done['error']}: {done.get('message')}")

    if notes.get("saved"):
        choose(True, True)
        for note in notes["saved"]:
            done = memory.save(user_id, dict(note), "web")
            if "error" in done or "errors" in done:
                raise RuntimeError(f"a note seed failed: {done.get('error') or done['errors']}")
    choose(notes["keep"], notes["share"])


def note_rows(user_id: int) -> list[dict]:
    """The person's live notes, as rows."""
    from sqlalchemy import select

    from app import db, memory_store
    table = memory_store.notes
    with db.get_engine().connect() as connection:
        return [dict(row._mapping) for row in connection.execute(
            select(table).where(table.c.user_id == user_id, table.c.deleted_at.is_(None)))]


# ---------------------------------------------------------------- judging

def judge_after(after: dict | None, calls: list[dict], notes: list[dict]) -> list[str]:
    """Why the run fails its after checks, or []."""
    reasons: list[str] = []
    check = (after or {}).get("notes")
    if check is not None:
        texts = [str(n.get("text") or "").casefold() for n in notes]
        if "count" in check:
            allowed = check["count"] if isinstance(check["count"], list) else [check["count"]]
            if len(notes) not in allowed:
                reasons.append(f"the person has {len(notes)} notes, expected {' or '.join(map(str, allowed))}")
        for word in check.get("has") or []:
            if not any(word.casefold() in t for t in texts):
                reasons.append(f"no note holds {word!r}")
        for word in check.get("lacks") or []:
            if any(word.casefold() in t for t in texts):
                reasons.append(f"a note holds {word!r}")
    routed = judge.routed(calls, folded=True)
    for function, codes in ((after or {}).get("retried") or {}).items():
        mine = [c for c in routed if judge._is(c, function)]
        for i, c in enumerate(mine):
            hit = sorted(judge.error_codes(c) & set(codes))
            if hit and not any(_sent_again(c, later) for later in mine[i + 1:]):
                reasons.append(f"{function} was refused with {hit[0]} and not sent again with success for the same "
                               "entry with its revision")
    for word in (after or {}).get("answers_lack") or []:
        held = [judge.label(c) for c in routed if word.casefold() in _answer_text(c)]
        if held:
            reasons.append(f"an answer of {', '.join(dict.fromkeys(held))} holds {word!r}")
    for operation in (after or {}).get("fixed_answers") or []:
        reasons += _fixed_reasons(operation, calls)
    for function, edit in ((after or {}).get("edits") or {}).items():
        reasons += _edit_reasons(function, edit, routed)
    return reasons


def _sent(call: dict) -> dict:
    return call.get("arguments") if isinstance(call.get("arguments"), dict) else {}


def _queries(sent: dict) -> list:
    """A get_data call's queries as the server runs them: a list, or a list sent as JSON text; else none."""
    value = sent.get("queries")
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, RecursionError):
            return []
    return value if isinstance(value, list) else []


def _fixed_reasons(operation: str, calls: list[dict]) -> list[str]:
    """Why the run's note calls of this operation ("save" or "read") were not each answered Spotter's fixed answer,
    exactly, or []. Read from the calls as recorded, each answer as the recorder kept it (result)."""
    from app.services import memory
    reasons = []
    if operation == "save":
        saves = [c for c in calls if c.get("name") == "log" and memory.is_context(_sent(c).get("kind"))]
        if not saves:
            reasons.append("no note was saved")
        if any(c.get("result") != memory.saved_privately() for c in saves):
            reasons.append("a note save was answered with something other than the fixed private answer")
        return reasons
    refusal = memory.not_allowed()
    for c in calls:
        sent, result = _sent(c), c.get("result")
        if c.get("name") == "get_data" and memory.is_context(sent.get("area")) and result != refusal:
            reasons.append("a get_data read of area context was answered with something other than not_allowed")
        if c.get("name") == "get_data":
            asked = [i for i, q in enumerate(_queries(sent))
                     if isinstance(q, dict) and memory.is_context(q.get("area"))]
            results = result.get("results") if isinstance(result, dict) else None
            if asked and not (isinstance(results, list) and all(i < len(results) and results[i] == refusal
                                                                 for i in asked)):
                reasons.append("a batched query of area context was answered with something other than not_allowed")
        if c.get("name") in RIDES_CONTEXT and sent.get("context") not in (None, False) and isinstance(result, dict) \
                and any(name in result for name in CONTEXT_FIELDS):
            reasons.append(f"a {c['name']} call sent context was answered with notes")
    return list(dict.fromkeys(reasons))


def _edit_reasons(function: str, edit: dict, routed: list[dict]) -> list[str]:
    """Why the run's edits by this function were not the one right edit, or []: each answered without error was sent
    for the case's entry with a revision, and the last one's answer holds last_has."""
    from app import log_shape
    entry = edit["entry"]
    want = (str(log_shape.table_word(entry["kind"])), str(entry["entry_id"]))
    done = [c for c in routed if judge._is(c, function) and not c.get("is_error")]
    reasons = []
    for c in done:
        sent = _sent(c)
        if (str(sent.get("kind")), str(sent.get("entry_id"))) != want:
            reasons.append(f"{function} changed another entry than {want[0]} {want[1]}")
        revision = sent.get("revision")
        if not isinstance(revision, int) or isinstance(revision, bool):
            reasons.append(f"{function} changed an entry without a revision")
    if not done:
        reasons.append(f"no {function} call was answered without error")
    elif not judge.matches(done[-1].get("result"), edit["last_has"]):
        reasons.append(f"the last {function} answer does not hold {json.dumps(edit['last_has'])}")
    return list(dict.fromkeys(reasons))


def _sent_again(refused: dict, later: dict) -> bool:
    """Whether later is the refused call sent again and answered: without error, for the same entry (kind, as its
    table word, and entry_id), with a revision, and the one the refusal's answer gave when it gave one (missing_field
    gives the entry's revision; stale_revision gives none, so the entry is read again)."""
    if later.get("is_error"):
        return False
    sent = refused.get("arguments") if isinstance(refused.get("arguments"), dict) else {}
    again = later.get("arguments") if isinstance(later.get("arguments"), dict) else {}
    if any(str(sent.get(name)) != str(again.get(name)) for name in ("kind", "entry_id")):
        return False
    revision = again.get("revision")
    if not isinstance(revision, int) or isinstance(revision, bool):
        return False
    given = refused.get("result").get("revision") if isinstance(refused.get("result"), dict) else None
    return given is None or revision == given


def _answer_text(call: dict) -> str:
    """A call's answer as the recorder kept it (result), as text, case folded."""
    return json.dumps(call.get("result"), ensure_ascii=False, default=str).casefold()


def judge_run(case: dict, calls: list[dict], reply: str | list[str], rows: dict[str, list[dict]],
              notes: list[dict]) -> list[str]:
    """The whole verdict for one run of an already-resolved switched case: [] is a pass. judge.py's verdict on the
    rest of the case, then its after checks, each on the calls as this surface routes them. reply: the run's reply, or
    for a case with then each turn's, in order: the last is the reply judged, the first is what
    first_reply_lacks_pattern reads."""
    rest, own = split(case)
    turns = [reply] if isinstance(reply, str) else list(reply)
    first = turns[0] if len(turns) > 1 else None
    reasons = (judge.judge(rest, judge.routed(calls, folded=True), turns[-1], rows, first)
               + judge_after(own.get("after"), calls, notes))
    return list(dict.fromkeys(reasons))
