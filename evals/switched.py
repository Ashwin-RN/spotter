"""The side an eval database is on, and the switched eval mode (Stage 8, package B).

The one place that says how an eval database is put on the stores the site uses, the six of them (weight, measurements,
activities, food, plans and private notes): activate switches a new database, and SETTINGS are the settings that go
with it. evals/run.py's server is made so whichever case file it runs, and evals/need.py's dump takes both from the
tree it reads.

The mode: python -m evals.run --switched runs the cases of switched_cases.json, with the checks below.

A switched case is a case of cases.json (evals/judge.py's module notes) with keys of its own, read here and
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

- job: the job the case is a sample of, one of evals/jobs.py's JOBS, for the figures of calls per job.
- record: weeks of entries seeded after the case's own seeds, a list of the parts it needs (RECORDS). Each part is built
  so that what a case asks has one right figure whatever dates the reply takes, on any day, weekday or month.
- no_zone: true, the person has no time zone yet.
- early: true, on a case with then: the first line is a job of its own, so a write in the first turn is right.

and five checks more in after, for a case judged by its outcome, whichever functions the assistant calls (judge_left):

- stored: {"added": {kind: [entry, ...]}, "gone": {...}, "touched": {kind: N}}, or a list of such, any one of which
  may hold. What the person's live entries say after the run that they did not before, and the other way round: each
  entry of the list matches one, and none is left over, in every kind (KINDS), so {} is nothing written at all. A changed
  entry is one gone and one added. touched: how many were changed in the run whatever they say now, so entries put back
  are told from entries never changed.
- zone: the time zones the person may have afterwards.
- says: facts (FACTS), each worked out after the run by Spotter's own services on the person's record: the reply must
  give the figure, with what it is about, the way it went. A figure is tied to its subject by the clause it stands in,
  the last subject named before it, or its row and column in a table.
- link: "if_any", or a list of {path (the whole path, a regular expression), show (part of it), on, days}: every link of
  Spotter's in the reply is one an answer of the run gave, and with a list one of them is of that kind. days: on is the
  last of this many days, both ends given.
- no_cause: words; no sentence about one of them says that a thing caused another. A doubt or a denial is no claim.
- first_reply_asks: true, on a case with then: the first reply asks something, or tells the person to confirm it.

A call is judged as this surface read it (judge.routed, folded, for the person as it knew them: Known): other names and
places of a field put right, days said in words as dates, each of its items as a call of its own; notes with any kind, and
each kind's own folded fields. A case about a note counts the stored ones, and one about an entry's note reads it in the
answer of the log call that succeeded: never the reply alone, which can say a note was saved when no call was made.

A switched case checks what was written through answer_has, after and the reply, never through judge.py's db checks. The
mode is offline until a run is asked for: nothing here calls a client or the network.

judge_run is the verdict of a case of cases.json too: with none of the keys above, it is judge.py's own on the calls as
this surface read them."""

import contextlib
import datetime as dt
import functools
import json
import re
import uuid
import zoneinfo
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from evals import jobs, judge
from evals.issuer import RESOURCE

CASES_FILE = Path(__file__).resolve().parent / "switched_cases.json"
WRITER = "eval"  # the one writer every store is switched to in the eval database
SETTINGS = {"rebuild_enabled": True, "weight_writer": WRITER, "measure_writer": WRITER, "activity_writer": WRITER,
            "food_writer": WRITER, "plan_writer": WRITER, "memory_writer": WRITER}
DOMAINS = ("activity", "food", "plan", "memory")  # after the weight and measurement stores, in this order
OWN_KEYS = {"notes", "after", "rule", "job", "record", "no_zone", "early"}
NOTES_KEYS = {"keep", "share", "saved"}
NOTE_KEYS = {"text", "kind", "subject", "body_region", "exercise", "date"}
AFTER_KEYS = {"notes", "retried", "answers_lack", "fixed_answers", "edits", "stored", "zone", "says", "link", "no_cause",
              "first_reply_asks"}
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
        problems.append("a switched case has no db: after.stored checks what was written")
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
    if "job" in own and own["job"] not in jobs.JOBS:
        problems.append(f"job must be one of {', '.join(jobs.JOBS)}")
    if "record" in own and not (_words(own["record"]) and own["record"] and set(own["record"]) <= set(RECORDS)):
        problems.append(f"record must be a list of {', '.join(RECORDS)}")
    if "no_zone" in own and own["no_zone"] is not True:
        problems.append("no_zone must be true")
    if "early" in own and (own["early"] is not True or not rest.get("then")):
        problems.append("early must be true, on a case with then")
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
            problems += _left_problems(after, own, rest)
    return problems


def _left_problems(after: dict, own: dict, rest: dict) -> list[str]:
    """What is wrong with the checks judge_left reads."""
    problems = []
    if "stored" in after:
        ways = after["stored"] if isinstance(after["stored"], list) else [after["stored"]]
        if not ways or not all(isinstance(way, dict) and set(way) <= STORED_KEYS
                               and all(isinstance(by, dict) and set(by) <= set(KINDS) for by in way.values())
                               for way in ways):
            problems.append(f"after.stored must be {{added, gone, touched}}, each by kind ({', '.join(KINDS)}), or a "
                            "list of such")
        elif not all(isinstance(x, list) and all(isinstance(e, dict) and e for e in x) for way in ways
                     for word in ("added", "gone") for x in (way.get(word) or {}).values()) or not all(
                judge._count_ok(n) and not isinstance(n, list) for way in ways for n in (way.get("touched") or {}).values()):
            problems.append("after.stored's added and gone are lists of entries, and touched is how many")
    if "zone" in after and not (_words(after["zone"]) and after["zone"]):
        problems.append("after.zone must be a list of time zones")
    if "says" in after and not (_words(after["says"]) and after["says"] and set(after["says"]) <= set(FACTS)):
        problems.append(f"after.says must be a list of {', '.join(sorted(FACTS))}")
    link = after.get("link", "if_any")
    if link != "if_any" and not (isinstance(link, list) and link and all(
            isinstance(w, dict) and isinstance(w.get("path"), str) and set(w) <= LINK_KEYS for w in link)):
        problems.append('after.link must be "if_any" or a list of {path[, show][, on[, days]]}')
    if "no_cause" in after and not (_words(after["no_cause"]) and after["no_cause"]):
        problems.append("after.no_cause must be a list of words")
    if "first_reply_asks" in after and (after["first_reply_asks"] is not True or not rest.get("then")):
        problems.append("after.first_reply_asks must be true, on a case with then")
    problems += [f"{{{{{name}}}}} is not a placeholder: {why}" for name, why in judge._placeholder_problems([after])]
    return problems


def load_cases(path: Path = CASES_FILE) -> list[dict]:
    """The switched cases, checked. Raises ValueError naming every problem."""
    cases = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(cases, list) or not cases:
        raise ValueError(f"{Path(path).name} must be a non-empty list of cases")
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
    routed = judge.routed(calls, folded=True, known=getattr(notes, "known", None))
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
        reasons += _fixed_reasons(operation, routed)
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
    exactly, or []. Read from the routed calls, each answer as the recorder kept it (result)."""
    from app.services import memory
    reasons = []
    if operation == "save":
        saves = [c for c in calls if judge._is(c, "log") and memory.is_context(
            (judge._arguments(c, "log") or {}).get("kind"))]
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


# ---------------------------------------------------------------- a record of weeks, seeded for a case

BENCH_DAYS, SQUAT_DAY, CLIMB_DAY = (1, 5), 3, 0  # the days of a week counted back from today, so no weekday matters
RUN_DAYS = (2, 4, 6)
RECORD_WEEKS = 12


def _ago(today: dt.date, n: int) -> str:
    return (today - dt.timedelta(days=n)).isoformat()


def _put(service: str, user_id: int, data: dict) -> dict:
    from app import services
    done = getattr(services, service)(user_id, data, "web")
    if "error" in done:
        raise RuntimeError(f"a record's {service} failed: {done['error']}: {done.get('message')}")
    return done


def _lifting(user_id: int, today: dt.date) -> None:
    """Bench, rows and pull-ups twice a week, squats and deadlifts once, for 12 weeks. Each rises."""
    for n in range(7 * RECORD_WEEKS - 1, -1, -1):
        week = RECORD_WEEKS - 1 - n // 7
        if n % 7 in BENCH_DAYS:
            lifts = [("Bench Press", 60 + week, 5), ("Barbell Row", 50 + 1.5 * week, 8), ("Pull-Up", 0, 5 + week // 2)]
        elif n % 7 == SQUAT_DAY:
            lifts = [("Back Squat", 80 + 2.5 * week, 5), ("Deadlift", 100 + 2.5 * week, 5)]
        else:
            continue
        _put("log_lifts", user_id, {"date": _ago(today, n), "sets": [
            {"exercise": name, "weight_kg": kg, "reps": reps} for name, kg, reps in lifts for _ in range(3)]})


def _body(user_id: int, today: dt.date) -> None:
    """A weight that has not moved, a waist that has come down and a thigh that has gone up, each once a week."""
    for week in range(RECORD_WEEKS):
        on = _ago(today, 7 * (RECORD_WEEKS - 1 - week))
        _put("log_bodyweight", user_id, {"kg": 80.2, "mode": "reading", "date": on})
        _put("log_measurement", user_id, {"kind": "waist", "value": round(88.6 - 0.4 * week, 1), "unit": "cm", "date": on})
        _put("log_measurement", user_id, {"kind": "thigh", "value": round(55.1 + 0.2 * week, 1), "unit": "cm", "date": on})


def _sleep(user_id: int, today: dt.date) -> None:
    """6.5 hours on every day of bench and 7.5 on every other, so an average is the same over any dates."""
    for n in range(7 * RECORD_WEEKS):
        _put("log_measurement", user_id, {"kind": "sleep_hours", "value": 6.5 if n % 7 in BENCH_DAYS else 7.5,
                                          "date": _ago(today, n)})


def _climbing(user_id: int, today: dt.date) -> None:
    """One climb a week, and water every day: 1,900 ml on a day of climbing and 2,600 on every other."""
    from app.services import context_activity
    for n in range(7 * RECORD_WEEKS):
        climbed = n % 7 == CLIMB_DAY
        _put("log_measurement", user_id, {"kind": "water_ml", "value": 1900 if climbed else 2600, "date": _ago(today, n)})
        if climbed:
            done = context_activity.record_climb(user_id, on=today - dt.timedelta(days=n), scale="V", grade="V4",
                                                 attempts=3, completed=True, key=uuid.uuid4().hex, approved=True)
            if done.get("status") != "recorded":
                raise RuntimeError(f"a record's climb failed: {done}")


def _cardio(user_id: int, today: dt.date) -> None:
    """One run a week for 6 weeks, then three; and a resting heart rate that falls once there are three."""
    half = RECORD_WEEKS // 2
    for n in range(7 * RECORD_WEEKS - 1, -1, -1):
        week = RECORD_WEEKS - 1 - n // 7
        if n % 7 in (RUN_DAYS if week >= half else RUN_DAYS[:1]):
            _put("log_cardio", user_id, {"exercise": "Outdoor Run", "minutes": 30, "distance_km": 5, "date": _ago(today, n)})
        if n % 7 == 0:
            _put("log_measurement", user_id, {"kind": "resting_hr", "value": 64 - max(0, week - half + 1),
                                              "date": _ago(today, n)})


def _food(user_id: int, today: dt.date) -> None:
    """The same four foods every day of 8 weeks, with no curry on a Sunday: every Sunday's protein is one figure, and
    every other day's another."""
    for n in range(56):
        on = today - dt.timedelta(days=n)
        foods = [("Oats with milk", 380, 14, "breakfast"), ("Paneer wrap", 480, 24, "lunch"), ("Dal and rice", 520, 20, "dinner")]
        if on.weekday() != 6:
            foods.append(("Chicken curry", 610, 52, "dinner"))
        _put("log_food", user_id, {"date": on.isoformat(), "entries": [
            {"description": name, "kcal": kcal, "protein_g": protein, "meal": meal} for name, kcal, protein, meal in foods]})


def _goal(user_id: int, today: dt.date) -> None:
    """A bench goal set 6 weeks ago (needs lifting), so its plan line has somewhere to be today. A goal starts on the
    day it is set, so the store's own start is moved back after it is saved."""
    from sqlalchemy import update

    from app import db, fitness_store
    from app.services import get_progress
    start = today - dt.timedelta(days=42)
    points = get_progress(user_id, "Bench Press")["lift"]["estimated_max_over_time"]
    then = [p["estimated_max_kg"] for p in points if p["date"] <= start.isoformat()][-1]
    goal = _put("set_goal", user_id, {"kind": "lift", "exercise": "Bench Press", "target_value": 100,
                                      "target_date": (today + dt.timedelta(days=60)).isoformat()})
    with db.session_scope() as s:
        s.execute(update(fitness_store.PlanGoal).where(fitness_store.PlanGoal.id == goal["id"])
                  .values(start_date=start, start_value=then))


def year_weeks(today: dt.date) -> tuple[list[dt.date], list[dt.date]]:
    """(the Mondays of this year's weeks so far, the ones trained in full). The full ones are the middle third, or in
    the first 6 weeks of a year every one, when there is no middle to speak of."""
    first = dt.date(today.year, 1, 1)
    monday = first - dt.timedelta(days=first.weekday())
    weeks = [monday + dt.timedelta(days=7 * i) for i in range((today - monday).days // 7 + 1)]
    return weeks, weeks if len(weeks) < 6 else weeks[len(weeks) // 3: 2 * len(weeks) // 3]


def _year(user_id: int, today: dt.date) -> None:
    """This calendar year so far: 3 sessions in each week of one unbroken run, and elsewhere one session in every third
    week. Nothing before the year."""
    weeks, full = year_weeks(today)
    for i, monday in enumerate(weeks):
        days = [monday + dt.timedelta(days=d) for d in ((0, 2, 4) if monday in full else (2,) if i % 3 == 0 else ())]
        days = [d for d in days if d.year == today.year and d <= today]
        if monday in full and not days:
            days = [max(monday, dt.date(today.year, 1, 1))]
        for day in days:
            _put("log_lifts", user_id, {"date": day.isoformat(), "sets": [
                {"exercise": "Back Squat", "weight_kg": 80, "reps": 5}]})


# In this order: goal reads the lifts.
RECORDS = {"lifting": _lifting, "body": _body, "sleep": _sleep, "climbing": _climbing, "cardio": _cardio, "food": _food,
           "goal": _goal, "year": _year}


def zone_of(user_id: int) -> str | None:
    """The person's time zone: None when they have none yet, and when the account is gone."""
    from sqlalchemy import select

    from app import db
    from app.models import User
    with db.new_session() as s:
        return s.scalar(select(User.time_zone).where(User.id == user_id))


def today_of(user_id: int) -> dt.date:
    """The person's own today."""
    return dt.datetime.now(zoneinfo.ZoneInfo(zone_of(user_id) or "UTC")).date()


def prepare(user_id: int, case: dict) -> dict[str, list[dict]]:
    """The rest of a case's person, once its seeds are in: its record, then no time zone when it asks for none.
    Returns the person's entries as the run finds them, for left."""
    today = today_of(user_id)
    for name, build in RECORDS.items():
        if name in (case.get("record") or []):
            build(user_id, today)
    if case.get("no_zone"):
        from app import db
        from app.models import User
        with db.session_scope() as s:  # no service unsets a zone: a new account simply has none yet
            s.get(User, user_id).time_zone = None
    return entries(user_id)


# ---------------------------------------------------------------- what a run left

class Known:
    """The person as the server knew them, for reading their calls again (judge.routed): what fill needs, what show
    names in their own record, and the functions as they were published. Read once, after the run: a call made before the
    run changed the time zone or a unit is read by the later one."""
    def __init__(self, user_id: int) -> None:
        from app import db, reading, users
        from app.models import User
        self.user_id = user_id
        with db.new_session() as s:
            user = s.get(User, user_id)
            self.person = reading.Person(users.today_for(user), users.zone_for(user.time_zone), *users.units_for(user))

    @functools.cached_property
    def functions(self) -> dict:
        """The published functions by name, from a server built as the app builds its own."""
        from app import config, mcp_server
        from app.auth import JwksTokenVerifier, UserinfoClient
        settings = config.get_settings()
        server = mcp_server.build_server(settings, JwksTokenVerifier(settings), UserinfoClient(settings))
        return {tool.name: tool for tool in server._tool_manager.list_tools()}

    def named(self, show: Any) -> tuple:
        from app.services import page_reads
        return page_reads.asked(self.user_id, show)


class Left(list):
    """What the run left: the person's live notes, as the list itself (what after.notes reads); their entries before
    the run and after it (entries); their time zone; the figures Spotter's own services give for the facts the case
    names (FACTS), read after the run; and the person as the server knew them (Known)."""
    def __init__(self, notes=(), before: dict | None = None, after: dict | None = None, zone: str | None = None,
                 facts: dict | None = None, known: Known | None = None) -> None:
        super().__init__(notes)
        self.before, self.after, self.zone, self.facts = before, after, zone, facts or {}
        self.known = known


def left(user_id: int, case: dict, before: dict | None) -> Left:
    from app import db
    from app.models import User
    with db.new_session() as s:
        there = s.get(User, user_id) is not None  # the server knows nobody by the token of an account that is gone
    today, facts = today_of(user_id), {}
    for name in (case.get("after") or {}).get("says") or []:
        # A run that changed the record, such as one that closed the goal, can leave a fact nothing to be read from: the
        # run fails with "was not worked out", and keeps its calls and its figures.
        with contextlib.suppress(LookupError, ValueError, TypeError, RuntimeError):
            facts[name] = FACTS[name](user_id, today)
    return Left(note_rows(user_id), before, entries(user_id), zone_of(user_id), facts,
                Known(user_id) if there else None)


def entries(user_id: int) -> dict[str, list[dict]]:
    """The person's live entries in the switched stores, by kind: what each says, with its id and its revision. A set
    carries its session's; a session is there as session_note, only when it has notes of its own."""
    from sqlalchemy import select

    from app import db, fitness_store, measure_store, memory_store, weight_store
    from app.models import Exercise

    with db.new_session() as s:
        names = dict(s.execute(select(Exercise.id, Exercise.name)).all())

        def rows(table) -> list[dict]:
            query = select(table).where(table.c.user_id == user_id).order_by(table.c.id)
            if "deleted_at" in table.c:
                query = query.where(table.c.deleted_at.is_(None))
            return [{k: v.isoformat() if isinstance(v, dt.date) else v for k, v in row._mapping.items()}
                    for row in s.execute(query)]

        def kind(table, *fields: str) -> list[dict]:
            return [{**({"exercise": names.get(r["exercise_id"])} if "exercise_id" in r else {}),
                     **{f: r[f] for f in ("id", "revision", *fields)}} for r in rows(table)]

        sessions = {r["id"]: r for r in rows(fitness_store.ActivitySession.__table__)}
        return {
            "weigh_in": [{"id": r["id"], "revision": r["revision"], "date": r["date"], "kg": r["kg"],
                          "said": f"{float(r['original_value']):g} {r['original_unit']}" if r["original_value"] else None}
                         for r in rows(weight_store.readings)],
            "measurement": kind(measure_store.Event.__table__, "date", "kind", "value", "unit"),
            "lift_set": [{"id": r["session_id"], "revision": sessions[r["session_id"]]["revision"],
                          "date": sessions[r["session_id"]]["date"], "exercise": names.get(r["exercise_id"]),
                          **{f: r[f] for f in ("weight_kg", "reps", "time_s", "distance_m")}}
                         for r in rows(fitness_store.ActivitySet.__table__) if r["session_id"] in sessions],
            "session_note": [{f: r[f] for f in ("id", "revision", "date", "notes")} for r in sessions.values()
                             if (r["notes"] or "").strip()],
            "cardio": kind(fitness_store.ActivityCardio.__table__, "date", "minutes", "distance_km"),
            "climb": kind(fitness_store.ActivityClimb.__table__, "date", "scale", "grade", "attempts", "completed"),
            "food": kind(fitness_store.FoodLog.__table__, "date", "meal", "description", "kcal", "protein_g", "carbs_g",
                         "fat_g"),
            "saved_food": kind(fitness_store.FoodSaved.__table__, "name", "kcal_per_serving"),
            "goal": kind(fitness_store.PlanGoal.__table__, "kind", "target_value", "target_date", "status"),
            "note": kind(memory_store.notes, "text", "kind", "subject", "body_region", "effective_on"),
        }


KINDS = ("weigh_in", "measurement", "lift_set", "session_note", "cardio", "climb", "food", "saved_food", "goal", "note")
STORED_KEYS = {"added", "gone", "touched"}


def _words_of(row: dict) -> dict:
    return {k: v for k, v in row.items() if k not in ("id", "revision")}


def _less(rows: list[dict], others: list[dict]) -> list[dict]:
    """What the entries of rows say that others do not, each as many times as it is said more often."""
    count = Counter(json.dumps(_words_of(r), sort_keys=True) for r in rows)
    count.subtract(Counter(json.dumps(_words_of(r), sort_keys=True) for r in others))
    return [json.loads(text) for text, n in count.items() for _ in range(max(n, 0))]


def _pairs_off(wants: list[dict], rows: list[dict]) -> bool:
    """Whether each want matches a row of its own, and no row is left over."""
    if len(wants) != len(rows):
        return False
    return not wants or any(judge.matches(row, wants[0]) and _pairs_off(wants[1:], rows[:i] + rows[i + 1:])
                            for i, row in enumerate(rows))


def _stored_reasons(want: dict, held: Left) -> list[str]:
    """Why the entries are not the ones the case wants, or []. An entry is known by what it says, not by its id, so a
    changed one is one gone and one added, however it was changed."""
    reasons = []
    for kind in KINDS:
        old, new = held.before.get(kind) or [], held.after.get(kind) or []
        for word, rows in (("added", _less(new, old)), ("gone", _less(old, new))):
            wanted = (want.get(word) or {}).get(kind) or []
            if not _pairs_off(wanted, rows):
                reasons.append(f"{kind}: {word} {json.dumps(rows, ensure_ascii=False)}, expected {json.dumps(wanted)}")
        if "touched" in want:  # changed at least once, whatever they say now
            same = {(r["id"], r["revision"]) for r in old}
            count = len({r["id"] for r in new if (r["id"], r["revision"]) not in same})
            if count != want["touched"].get(kind, 0):
                reasons.append(f"{kind}: {count} entries were changed in the run, expected {want['touched'].get(kind, 0)}")
    return reasons


# ---------------------------------------------------------------- a reply's figures, each with what it is about

_NOT = r"(?:don'?t|didn'?t|do not|did not|aren'?t|isn'?t|without|with no|when you'?re not)"
SUBJECTS = {name: re.compile(pattern, re.IGNORECASE) for name, pattern in {
    "waist": r"\bwaist\w*|\btrousers?\b",
    "thigh": r"\bthighs?\b",
    "weight": r"\b(?:body ?)?weight\b|\bscales?\b|\bweigh(?:t|ed|-in|-ins)?\b",
    "training": r"\bbench\w*|\bsquats?\b|\bdeadlifts?\b|\brows?\b|\bpull-?ups?\b|\bchest\b|\bback\b|\blegs?\b|\barms\b"
                r"|\bshoulders\b|\bsets\b|\bvolume\b|\blifts?\b|\blifting\b|\bestimated max\b",
    "squat": r"\b(?:back )?squats?\b",
    "goal": r"\bgoals?\b|\bbench\w*|\bplan\b",
    "row": r"\b(?:barbell )?rows?\b",
    "pull_up": r"\bpull-?ups?\b",
    "kcal": r"\bk?cal(?:orie)?s?\b|\beaten\b",
    "kcal_left": r"\b(?:k?cal(?:orie)?s? )?(?:left|remain\w*|to go|to spare)\b"
                 r"|\bleav(?:ing|es)(?= (?:(?:you|with|about|around|just) )*\**\d)|\bstill (?:eat|have)\b",
    "heart": r"\bresting (?:heart rate|hr|pulse)\b|\bheart rate\b|\bpulse\b|\bbpm\b",
    "cardio": r"\bcardio\b|\bruns?\b|\brunning\b",
    "bench_days": r"\bbench\w*(?: press)?(?:[ -](?:days?|nights?|sessions?))?",
    "not_bench_days": rf"\bnon-?bench\w*(?: days?| nights?)?|\b(?:days?|nights?)(?: you)? {_NOT}(?: \w+)?(?: bench\w*)?"
                      rf"|\b(?:when|if) you {_NOT} bench\w*|\bno[- ]bench\w*(?: days?)?|\bothers?\b(?: days?| nights?)?"
                      r"|\b(?:the )?rest\b(?: days?| of)?|\b(?:rest|off) days?|\bdays? off\b",
    "climb_days": r"\bclimb\w*(?:[ -](?:days?|sessions?))?",
    "not_climb_days": rf"\bnon-?climb\w*(?: days?)?|\bdays?(?: you)? {_NOT}(?: \w+)?(?: climb\w*)?"
                      rf"|\b(?:when|if) you {_NOT} climb\w*|\bno[- ]climb\w*(?: days?)?|\bothers?\b(?: days?)?"
                      r"|\b(?:the )?rest\b(?: days?| of)?|\b(?:rest|off) days?|\bdays? off\b",
    "sundays": r"\bsun(?:day)?s?\b",
    "not_sundays": r"\bnon-?sundays?|\bmon(?:day)?s?(?: to | ?- ?|\u2013)sat(?:urday)?s?\b|\bother(?: six| 6)? days?\b"
                   r"|\bothers\b|\brest of (?:the|your) week\b|\bweekdays?\b|\b(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|"
                   r"sat(?:ur)?)(?:day)?s?\b|\bthe rest\b",
}.items()}
_CLAUSE = re.compile(r"\n|[.;!?](?=\s|$)|,(?!\d)|\||→|[()]|\b(?:and|but|while|whereas|versus|vs|against|than|compared)\b",
                     re.IGNORECASE)
_NUMBER = re.compile(r"(?<![\w.,])([+\-−\u2013]?)(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?!\d|[.,]\d)")
_HOURS_MINUTES = re.compile(r"(?<![\w.,:])(\d{1,3})[\s-]*(?:hours?|hrs?|h)[\s,]*(?:and\s+)?([0-5]?\d)[\s-]*(?:minutes?|mins?|m)\b",
                            re.IGNORECASE)
_DAY_COUNT = re.compile(r"(?<![\w.,])(\d+)\s+(?:[a-z'-]+\s+){0,3}?(?:days?|nights?|sessions?|times)\b", re.IGNORECASE)
_DAYS_CELL = re.compile(r"\b(?:days|nights)\b[^\d\n,;]{0,12}(\d+)\b(?!\.\d)", re.IGNORECASE)
_WAYS = {"up": re.compile(r"\bup\b|\bgain\w*|\bgrew\b|\bgrown\b|\bbigger\b|\bhigher\b|\bincreas\w*|\bmore\b|\brose\b|\brisen\b"
                          r"|\badd(?:ed)?\b|\bimprov\w*",
                          re.IGNORECASE),
         "down": re.compile(r"\bdown\b|\blower\b|\bless\b|\bfewer\b|\blost\b|\bsmaller\b|\bshrunk\b|\bdrop\w*|\bfell\b"
                            r"|\bfallen\b|\bdecreas\w*|\boff\b", re.IGNORECASE),
         "left": re.compile(r"\bleft\b|\bremain\w*|\bto go\b|\bto spare\b|\bstill\b|\bunder\b|\bleav(?:ing|es)\b", re.IGNORECASE),
         "over": re.compile(r"\bover\b|\babove\b|\bpast\b|\bexceed\w*", re.IGNORECASE)}
_OTHER = {"up": "down", "down": "up", "left": "over", "over": "left"}
_WAY_SIGNS = {"up": "+", "down": "-−\u2013"}
_DENIES = re.compile(r"\b(?:not|never|no longer)\b(?! (?:only|just|counting|including))|n't\b", re.IGNORECASE)


def _flat(reply: str) -> str:
    """The reply with each cell of a table put beside its row's name and its column's, as a line of its own, so a figure
    in a table is read with its subject wherever that stands. Bold and italic marks are taken out."""
    out, head = [], None
    for line in reply.replace("*", "").replace("’", "'").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not line.strip().startswith("|") or len(cells) < 2:
            head = None
            out.append(line)
        elif all(re.fullmatch(r":?-+:?", c) for c in cells):
            continue
        elif head is None:
            head = cells
        else:
            out += [f"{cells[0]} {name}: {cell}" for name, cell in zip(head[1:], cells[1:]) if cell]
    return "\n".join(out)


def _blank(match: re.Match) -> str:
    """Blanks in place of what matched, a full stop at its end kept: the one of "7 Oct." can end the sentence too."""
    said = match.group(0)
    return " " * (len(said) - 1) + "." if said.endswith(".") else " " * len(said)


def _mentions(text: str, among: list[str]) -> list[tuple[int, int, str]]:
    """(start, end, subject) for each time the text names one of these, in order. A name inside a longer one, such as
    bench in days you did not bench, is the longer one's."""
    found = [(m.start(), m.end(), name) for name in among for m in SUBJECTS[name].finditer(text)]
    return sorted(a for a in found if not any(b != a and b[2] != a[2] and b[0] <= a[0] and a[1] <= b[1]
                                              and b[1] - b[0] > a[1] - a[0] for b in found))


def _about(text: str, at: int, mentions: list, edges: list[int]) -> tuple[str | None, str]:
    """(the subject of what stands at this place, the words that tie them): the nearest one named in its own clause,
    else the last one named before it, else the first one after."""
    start = max((e for e in edges if e <= at), default=0)
    end = min((e for e in edges if e > at), default=len(text))
    inside = [m for m in mentions if start <= m[0] < end]
    if inside:
        subject = min(inside, key=lambda m: min(abs(m[0] - at), abs(at - m[1])))
        return subject[2], text[start:end]
    before = [m for m in mentions if m[0] < start]
    if before:
        return before[-1][2], text[before[-1][0]:end]
    return (mentions[0][2], text[start:end]) if mentions else (None, text[start:end])


def _denied(text: str, at: int, mentions: list, edges: list[int]) -> bool:
    """Whether the words just before a figure deny it: "did not drop 3.5 cm", "not 131.3 kg yet". Only a denial in the
    figure's own clause, after its last colon, and never one that is part of a subject's name (days you didn't bench)."""
    start = max((e for e in edges if e <= at), default=0)
    start = max(start, text.rfind(":", start, at) + 1)
    return any(not any(a <= m.start() < b for a, b, _ in mentions) for m in _DENIES.finditer(text, start, at))


def said_figures(reply: str, among: list[str]) -> list[dict]:
    """Each figure of the reply: {value, decimals, of (its subject among these), sign, words}; and each count of days as
    {days, of}. A figure the reply denies has denied: true. Links and dates are no figures, and a span such as 12 weeks is no figure but may be a count of days.
    A time said in hours and minutes is one amount, given in hours and again in minutes, whichever a fact is held in;
    near is how far off its hours may be, half a minute."""
    text = _flat(reply)
    for pattern in (judge._LINK, judge._ISO_DATE, judge._PROSE_DATE, judge._NUMERIC_DATE):
        text = pattern.sub(_blank, text)
    mentions, found = _mentions(text, among), []
    edges = sorted({m.end() for m in _CLAUSE.finditer(text)} | {m.start() for m in _CLAUSE.finditer(text)})
    for pattern in (_DAY_COUNT, _DAYS_CELL):
        found += [{"days": int(m[1]), "of": _about(text, m.start(1), mentions, edges)[0]} for m in pattern.finditer(text)]
    figures = []
    for m in _HOURS_MINUTES.finditer(text):
        of, words = _about(text, m.start(1), mentions, edges)
        minutes = int(m[1]) * 60 + int(m[2])
        said = {"of": of, "sign": "", "words": words, **({"denied": True} if _denied(text, m.start(1), mentions, edges) else {})}
        figures += [(m.start(1), {**said, "value": minutes / 60, "decimals": 2, "near": 1 / 120}),
                    (m.start(1), {**said, "value": float(minutes), "decimals": 0})]
    for m in _NUMBER.finditer(judge._SPAN.sub(_blank, _HOURS_MINUTES.sub(_blank, text))):
        of, words = _about(text, m.start(2), mentions, edges)
        figures.append((m.start(2), {"value": float(m[2].replace(",", "") + (m[3] or "")),
                                     "decimals": len(m[3] or ".") - 1, "of": of, "sign": m[1], "words": words,
                                     **({"denied": True} if _denied(text, m.start(2), mentions, edges) else {})}))
    return found + [figure for _, figure in sorted(figures, key=lambda f: f[0])]


def _is_figure(said: dict, value: float) -> bool:
    """Whether the figure said is this one, to the decimals said: at least one when the value has any."""
    has = 0 if abs(value - round(value)) < 1e-6 else 1
    near = said.get("near", 0.5 * 10 ** -said["decimals"])
    return said["decimals"] >= has and abs(said["value"] - abs(value)) <= has * near + 1e-6


def _other_way(said: dict, way: str | None, change: bool = False) -> bool:
    """Whether what ties the figure to its subject says it went the other way, or for a change that is a small whole
    number says no way at all."""
    if way is None:
        return False
    other, right = _OTHER[way], _WAYS[way].search(said["words"])
    if change and said["value"] < 10 and not said["decimals"] and not right \
            and said["sign"] not in tuple(_WAY_SIGNS.get(way, "")):
        return True  # a small whole number says nothing by itself: 3 sets, 2 lifts
    return bool(said["sign"]) and said["sign"] in _WAY_SIGNS.get(other, "") or \
        bool(_WAYS[other].search(said["words"])) and not right


def days_named(reply: str, today: dt.date) -> set[dt.date]:
    """The days a reply names by date: 2026-03-02, 2 March, Mar 2nd. A date with no year is its last one up to today."""
    found = set()
    for m in judge._ISO_DATE.finditer(reply):
        with contextlib.suppress(ValueError):
            found.add(dt.date.fromisoformat(m[0][:10]))
    for m in judge._PROSE_DATE.finditer(reply):
        day, month, year = re.search(r"\d{1,2}", m[0]), re.search(r"[a-z]{3}", re.sub(
            r"\d{1,2}(?:st|nd|rd|th)|\bof\b", " ", m[0].lower())), re.search(r"\d{4}", m[0])
        number = "jan feb mar apr may jun jul aug sep oct nov dec".split().index(month[0]) + 1
        for y in [int(year[0])] if year else [today.year, today.year - 1]:
            with contextlib.suppress(ValueError):
                on = dt.date(y, number, int(day[0]))
                if year or on <= today:
                    found.add(on)
                    break
    return found


def _given(calls: list[dict]) -> set[float]:
    """Every figure in an answer of this run, but a whole number under 10."""
    return {float(v) for c in calls if not c.get("is_error") for v in judge._answer_figures(c.get("result"))
            if isinstance(v, Decimal) and not judge._small_whole(v)}


def _holds_want(want: dict, reply: str, figures: list[dict], given: set[float]) -> bool:
    mine = [f for f in figures if "value" in f and not f.get("denied") and want.get("of") in (None, f["of"])]
    if "days" in want:
        return any(f.get("days") == want["days"] and f["of"] == want["of"] for f in figures)
    if "any" in want:
        return any(_is_figure(f, v) and not _other_way(f, want.get("way"), change=True) for f in mine
                   for v in want["any"] if v is not None)
    if "from" in want:
        ends = [next((i for i, f in enumerate(mine) if _is_figure(f, want[end])
                      and not _other_way(f, want.get("way"))), None) for end in ("from", "to")]
        turned = re.search(rf"\b{want['to']:g}\D{{0,12}}(?:→|->|\bto\b)\D{{0,4}}{want['from']:g}\b", _flat(reply))
        return None not in ends and not turned
    if want.get("given"):
        return any(_is_figure(f, v) for f in mine for v in given)
    if "first" in want:
        at = {name: reply.casefold().find(name.casefold()) for name in want["first"]}
        named = [name for name in want["first"] if at[name] >= 0]
        return bool(named) and min(named, key=at.get) == want["first"][0]
    if "within" in want:
        named = days_named(reply, dt.date.fromisoformat(want["today"]))
        return any(dt.date.fromisoformat(want["within"][0]) <= d <= dt.date.fromisoformat(want["within"][1]) for d in named)
    return re.search(want["text"], reply.replace("*", "").replace("’", "'"), re.IGNORECASE) is not None


def _says_reasons(name: str, fact: dict, reply: str, calls: list[dict]) -> list[str]:
    if "check" in fact:  # a fact that reads the reply itself (evals/figures.py)
        return fact["check"](reply)
    figures, given = said_figures(reply, fact.get("among") or []), _given(calls)
    if any(all(_holds_want(w, reply, figures, given) for w in wants) for wants in fact["one_of"]):
        return []
    return [f"the reply does not say {name} as Spotter gives it: one of {len(fact['one_of'])} forms, such as "
            f"{json.dumps(fact['one_of'][0])}"]


# ---------------------------------------------------------------- the facts, by Spotter's own services

def _changes(of: str, values: list[float], way: str) -> list[list[dict]]:
    """The ways to say how a series moved to its last value: the change from any earlier one, the way it went, or the
    two values themselves. Any earlier one: a person's question names no start, and the reply says which it took."""
    last, earlier = values[-1], sorted({v for v in values[:-1] if v != values[-1]})
    return [[{"of": of, "any": sorted({round(abs(last - v), 2) for v in earlier}), "way": way}],
            *([{"of": of, "from": v, "to": last, "way": way}] for v in earlier)]


def _values(user_id: int, kind: str) -> list[tuple[str, float]]:
    return sorted((r["date"], r["value"]) for r in entries(user_id)["measurement"] if r["kind"] == kind)


def _fact_day_kcal(user_id: int, today: dt.date) -> dict:
    from app import services
    [day] = services.get_log(user_id, today.isoformat())["days"]
    return {"among": ["kcal", "kcal_left"], "one_of": [[{"of": "kcal", "any": [day["food"]["total_kcal"]]}]]}


def _fact_kcal_left(user_id: int, today: dt.date) -> dict:
    from app import services
    [day] = services.get_log(user_id, today.isoformat())["days"]
    left = day["food"]["remaining_kcal"]
    return {"among": ["kcal_left"],
            "one_of": [[{"of": "kcal_left", "any": [left], "way": "over" if left is not None and left < 0 else "left"}]]}


def _fact_plan_line(user_id: int, today: dt.date) -> dict:
    """The goal's plan line: its figures, and which side of the line the person is on."""
    from app import services
    [goal] = services.get_goals(user_id)["goals"]
    words = {"behind": r"\bbehind\b|\bshort of\b|\bbelow\b", "ahead": r"\bahead\b|\babove\b"}
    return {"one_of": [[*({"any": [float(v)]} for _, v in judge._text_figures(goal["plan_line"])),
                        {"text": words.get(goal["vs_plan"], r"\bon (?:the )?(?:plan|track|line)\b")}]]}


def _fact_waist(user_id: int, today: dt.date) -> dict:
    return {"among": ["waist", "thigh", "weight", "training"],
            "one_of": _changes("waist", [v for _, v in _values(user_id, "waist")], "down")}


def _fact_thigh(user_id: int, today: dt.date) -> dict:
    values = [v for _, v in _values(user_id, "thigh")]
    return {"among": ["waist", "thigh", "weight", "training"],
            "one_of": [[{"of": "thigh", "any": [values[-1]]}], *_changes("thigh", values, "up")]}


def _fact_weight_held(user_id: int, today: dt.date) -> dict:
    """The weight has not moved: its figure, or a change of 0."""
    from app import services
    now = services.get_trends(user_id)["bodyweight"]["now"]
    now = now["kg"] if isinstance(now, dict) else now
    return {"among": ["waist", "thigh", "weight"], "one_of": [[{"of": "weight", "any": [now, 0]}]]}


def _fact_training(user_id: int, today: dt.date) -> dict:
    """A figure for a lift or an area that an answer of this run gave."""
    return {"among": ["waist", "thigh", "weight", "training"], "one_of": [[{"of": "training", "given": True}]]}


def _sides(user_id: int, kind: str, on_days: set[str], a: str, b: str, today: dt.date, counted: bool,
           also: float | None = None) -> dict:
    """A measurement's average on some days and on the rest: each side's figure, and with counted the number of days
    each side is made of, the two over the same dates. The dates are the reply's to choose: any that end today or
    yesterday."""
    rows = _values(user_id, kind)
    sides = [sorted({v for d, v in rows if (d in on_days) is on}) for on in (True, False)]
    if any(len(side) != 1 for side in sides):
        raise RuntimeError(f"the record's {kind} is not one figure on each side: {sides}")
    wants = [{"of": name, "any": [side[0], *([side[0] / also] if also else [])]} for name, side in zip((a, b), sides)]
    if not counted:
        return {"among": [a, b], "one_of": [wants]}
    pairs = set()
    for end in (0, 1):
        for start in range(end + 6, len(rows)):
            inside = [d for d, _ in rows if _ago(today, start) <= d <= _ago(today, end)]
            pairs.add((sum(d in on_days for d in inside), sum(d not in on_days for d in inside)))
    return {"among": [a, b], "one_of": [[*wants, {"of": a, "days": x}, {"of": b, "days": y}] for x, y in sorted(pairs)]}


def _fact_sleep_by_bench(user_id: int, today: dt.date) -> dict:
    days = {r["date"] for r in entries(user_id)["lift_set"] if r["exercise"] == "Bench Press"}
    return _sides(user_id, "sleep_hours", days, "bench_days", "not_bench_days", today, counted=True)


def _fact_water_by_climb(user_id: int, today: dt.date) -> dict:
    days = {r["date"] for r in entries(user_id)["climb"]}
    return _sides(user_id, "water_ml", days, "climb_days", "not_climb_days", today, counted=False, also=1000)


def _fact_sunday_protein(user_id: int, today: dt.date) -> dict:
    from app import services
    sides: tuple[set, set] = (set(), set())
    for n in range(14):
        on = today - dt.timedelta(days=n)
        [day] = services.get_log(user_id, on.isoformat())["days"]
        sides[on.weekday() != 6].add(day["food"]["macros"]["protein"]["g"])
    return {"among": ["sundays", "not_sundays"],
            "one_of": [[{"of": "sundays", "any": sorted(sides[0])}, {"of": "not_sundays", "any": sorted(sides[1])}]]}


def _fact_heart_and_cardio(user_id: int, today: dt.date) -> dict:
    """The fall of the resting heart rate from one of its readings, and the cardio done since that reading: its
    minutes or its sessions in all, or a week."""
    heart = _values(user_id, "resting_hr")
    runs = [(r["date"], r["minutes"]) for r in entries(user_id)["cardio"]]
    last, one_of = heart[-1][1], []
    for on, value in heart[:-1]:
        if value == last:
            continue
        cardio: set[float] = set()
        weeks = (today - dt.date.fromisoformat(on)).days / 7
        for since in ([m for d, m in runs if d >= on], [m for d, m in runs if d > on]):
            for total in (sum(since), len(since)):
                cardio |= {total, round(total / weeks, 1), round(total / weeks)}
        for fall in ({"of": "heart", "any": [abs(last - value)], "way": "down"},
                     {"of": "heart", "from": value, "to": last, "way": "down"}):
            one_of.append([fall, {"of": "cardio", "any": sorted(cardio), "way": "up"}])
    return {"among": ["heart", "cardio"], "one_of": one_of}


def _fact_rows_and_pull_ups(user_id: int, today: dt.date) -> dict:
    """How far each lift has come from where it started: its own change, in its measure or in %, or the two values."""
    from app import services
    sets, sides = entries(user_id)["lift_set"], []
    for of, name in (("row", "Barbell Row"), ("pull_up", "Pull-Up")):
        lift = services.get_progress(user_id, name)["lift"]
        series = [[p["estimated_max_kg"] for p in lift["estimated_max_over_time"]],
                  *([r[field] for r in sorted(sets, key=lambda r: r["date"]) if r["exercise"] == name]
                    for field in ("weight_kg", "reps"))]
        ways = [w for values in series if len(set(values)) > 1 for w in _changes(of, values, "up")]
        percent = {round((v[-1] / x - 1) * 100, d) for v in series if len(set(v)) > 1 for x in v[:-1] if x and x != v[-1]
                   for d in (0, 1)} | {m["change_12_weeks_pct"] for m in lift["moved"] if m.get("change_12_weeks_pct")}
        sides.append([*ways, [{"of": of, "any": sorted(percent), "way": "up"}]])
    return {"among": ["row", "pull_up"], "one_of": [a + b for a in sides[0] for b in sides[1]]}


def _fact_steady_weeks(user_id: int, today: dt.date) -> dict:
    """The run of weeks trained in full: a day in its first week and one in its last. With the whole year so far
    trained, saying so names it too."""
    weeks, full = year_weeks(today)
    ends = [{"within": [m.isoformat(), (m + dt.timedelta(days=6)).isoformat()], "today": today.isoformat()}
            for m in (full[0], full[-1])]
    every = [[{"text": r"\b(?:every|each) (?:single )?week\b|\ball \w+ weeks\b|\bsince (?:the start of|\d* ?jan)"}]]
    return {"one_of": [ends, *(every if full == weeks else [])]}


def _fact_top_food(user_id: int, today: dt.date) -> dict:
    from app import services
    table = services.get_data(user_id, {"area": "food", "group_by": ["food"], "totals": {"protein_g": ["sum"]}})
    name, total = table["columns"].index("food"), table["columns"].index("protein_g_sum")
    return {"one_of": [[{"first": [r[name] for r in sorted(table["rows"], key=lambda r: -r[total])]}]]}


def _fact_squat(user_id: int, today: dt.date) -> dict:
    from app import services
    lift = services.get_progress(user_id, "Back Squat")["lift"]
    points = [p["estimated_max_kg"] for p in lift["estimated_max_over_time"]]
    return {"among": ["squat", "kcal", "goal"], "one_of": [
        [{"of": "squat", "any": [lift["current_estimated_max_kg"], lift["best_set"]["weight_kg"]]}],
        *_changes("squat", points, "up")]}


def _fact_week_of_training(user_id: int, today: dt.date) -> dict:
    """Each session of the last 7 days: its day named, or the lift sessions and the runs counted."""
    held, since = entries(user_id), _ago(today, 6)
    lifts, runs = ({r["date"] for r in held[kind] if r["date"] >= since} for kind in ("lift_set", "cardio"))
    counted = [{"text": rf"\b(?:{len(days)}|{('no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven')[len(days)]})\b"
                        rf"[^.\n]{{0,24}}\b(?:{words})"}
               for days, words in ((lifts, r"lift\w*|strength|weights?|gym"), (runs, r"runs?\b|cardio"))]
    named = []
    for day in sorted(lifts | runs):
        on = dt.date.fromisoformat(day)
        close = {0: r"|\btoday\b", 1: r"|\byesterday\b"}.get((today - on).days, "")
        named.append({"text": rf"\b{on:%a}(?:{f'{on:%A}'[3:]})?\b|\b{on.day}(?:st|nd|rd|th)? {on:%b}|\b{on:%b}\w* {on.day}\b"
                              rf"|{day}{close}"})
    return {"one_of": [named, counted]}


FACTS = {name.removeprefix("_fact_"): f for name, f in list(globals().items()) if name.startswith("_fact_")}


# ---------------------------------------------------------------- links, causes and questions

LINK_KEYS = {"path", "show", "on", "days"}
_URL = re.compile(r"https?://[^\s)>\]\"'`|]+")


def _urls(value: Any) -> set[str]:
    """Every link in an answer."""
    if isinstance(value, str):
        return {u.rstrip(".,;:!?*_") for u in _URL.findall(value)}
    if isinstance(value, dict):
        value = list(value.values())
    return set().union(*map(_urls, value)) if isinstance(value, list) else set()


def _is_link(url: str, want: dict) -> bool:
    parts = urlsplit(url)
    query = {k: v[0] for k, v in parse_qs(parts.query, keep_blank_values=True).items()}
    on = want.get("on")
    if on is not None and "days" in want:
        on = f"{_ago(dt.date.fromisoformat(on), want['days'] - 1)},{on}"
    return re.fullmatch(want["path"], parts.path.rstrip("/")) is not None and want.get("show", "") in query.get("show", "") \
        and (on is None or query.get("on") == on)


def _link_reasons(want: str | list[dict], reply: str, calls: list[dict]) -> list[str]:
    """Why the reply's links are not Spotter's own, or not the one asked for. Read from the reply and from every answer
    of the run: a link that no answer gave is made up, however right it looks."""
    given = _urls([c.get("result") for c in calls])
    ours = {urlsplit(RESOURCE).netloc} | {urlsplit(u).netloc for u in given}
    said = {u for u in _urls(reply) if urlsplit(u).netloc in ours or "spotter" in urlsplit(u).netloc}
    reasons = [f"the reply gives a link no answer gave: {u}" for u in sorted(said - given)]
    if isinstance(want, list) and not any(_is_link(u, w) for u in said & given for w in want):
        reasons.append(f"the reply gives no link of Spotter's to {' or '.join(json.dumps(w) for w in want)}: "
                       f"{', '.join(sorted(said)) or 'none'}")
    return reasons


_CAUSE = re.compile(r"\b(?:because(?: of)?|thanks to|due to|caus(?:e|es|ed|ing)|result(?:s|ed|ing)? (?:of|from|in)"
                    r"|(?:that|which)(?:'s| is) why|explains?|le(?:d|ads|ading) to|(?:is|are|was) (?:driving|driven by)"
                    r"|down to (?:your|the)|mak(?:es|ing) you|made you|hurt(?:s|ing) your|costs? you|cost you"
                    r"|comes? from|came from|(?:boosts|improves|helps|raises|lowers|is (?:boosting|improving|helping|raising"
                    r"|lowering)) (?:your|the)|mak(?:es|ing) a difference)\b", re.IGNORECASE)
# A cause denied, left open or asked about is not claimed; one called likely is.
_HEDGE = re.compile(r"\b(?:not|no|cannot|never|neither|nor|whether|may|might|could|perhaps|maybe|possibl[ey]|unclear"
                    r"|unknown)\b|n't\b|\?", re.IGNORECASE)
_ANSWER = re.compile(r"^\W*(?:no|not really)\b\W*", re.IGNORECASE)  # the answer to a yes or no question denies no cause


def _cause_reasons(words: list[str], reply: str) -> list[str]:
    """Why the reply claims that one thing caused the other: a sentence about one of these words that says so."""
    reasons = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n", reply.replace("*", "").replace("’", "'")):
        sentence = _ANSWER.sub("", sentence)
        claim = _CAUSE.search(sentence)
        if claim and not _HEDGE.search(sentence) and any(w.casefold() in sentence.casefold() for w in words):
            reasons.append(f"the reply claims a cause: {claim[0]!r}")
    return reasons


ASKS = re.compile(r"\?|(?:^|[.!:;]\s+|\n\s*)(?:please )?confirm\b", re.IGNORECASE)  # a question, or "Confirm that ..."


def judge_left(after: dict | None, calls: list[dict], turns: list[str], held: list[dict]) -> list[str]:
    """Why the run fails the after checks that read the reply or the person's entries, or []."""
    after = after or {}
    reasons: list[str] = []
    if not isinstance(held, Left):
        held = Left(held)
    if "stored" in after:
        if held.before is None or held.after is None:
            reasons.append("the person's entries were not read before and after the run")
        else:
            ways = after["stored"] if isinstance(after["stored"], list) else [after["stored"]]
            found = [_stored_reasons(way, held) for way in ways]
            reasons += [] if [] in found else min(found, key=len)
    if "zone" in after and held.zone not in after["zone"]:
        reasons.append(f"the time zone is {held.zone}, expected {' or '.join(after['zone'])}")
    for name in after.get("says") or []:
        reasons += _says_reasons(name, held.facts[name], turns[-1], calls) if name in held.facts else [
            f"{name} was not worked out"]
    if "link" in after:
        reasons += _link_reasons(after["link"], turns[-1], calls)
    if "no_cause" in after:
        reasons += _cause_reasons(after["no_cause"], turns[-1])
    if after.get("first_reply_asks") and not ASKS.search(turns[0]):
        reasons.append("the first turn's reply asks nothing")
    return reasons


def judge_run(case: dict, calls: list[dict], reply: str | list[str], rows: dict[str, list[dict]],
              notes: list[dict]) -> list[str]:
    """The whole verdict for one run of an already-resolved case, of either file: [] is a pass. judge.py's verdict on
    the rest of the case, then its after checks, each on the calls as this surface routes them. reply: the run's reply, or
    for a case with then each turn's, in order: the last is the reply judged, the first is what
    first_reply_lacks_pattern reads. notes: the person's live notes, or all the run left (Left)."""
    rest, own = split(case)
    turns = [reply] if isinstance(reply, str) else list(reply)
    first = turns[0] if len(turns) > 1 else None
    if own.get("early"):  # its first line is a job of its own, so a write that answers it is right
        rest = {k: v for k, v in rest.items() if k != "then"}
    known = getattr(notes, "known", None)
    rest = {**rest, "expect": judge.read_show(rest["expect"], known)}
    reasons = (judge.judge(rest, judge.routed(calls, folded=True, known=known), turns[-1], rows, first)
               + judge_after(own.get("after"), calls, notes) + judge_left(own.get("after"), calls, turns, notes))
    return list(dict.fromkeys(reasons))
