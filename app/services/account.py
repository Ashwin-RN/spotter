"""The account, its settings, and the shared exercise list.

whoami(user_id)
    The signed-in person's account: account_id (the row id), user_id (the sign-in provider's subject,
    the same value the token's sub and the Settings page show), email, name, time zone, today's date
    for them, their targets, their units (users.units_for: kg and km until chosen), what Claude may do,
    and links, links.hi_there always. wants: what they answered to the questions of app/wants.py, in
    words, absent while they answered none. Until a time zone is
    set, today is the UTC date and time_zone_note tells Claude to set it with update_settings. While the
    account is empty, by account_empty's rule, new_account_note tells Claude to give the person links.hi_there once. While
    the time zone is not set or a question was never asked, setup says so: missing names them, how says what to do, first
    holds the open questions, which are asked together (wants.TOWARDS), and questions each pick with its choices (contracts
    first-time-set-up.md, piece 6, and first-chat.md, A). A question answered or skipped is asked no more. A read: no lock, no
    write limit, no write.

setup_steps(offered=())
    The steps of a first day the hi there page lists, in SETUP_STEPS' order (contract first-day.md). offered: the
    function names on offer (mcp_server.NEEDS); a step that needs a function (SETUP_NEEDS) is on offer only while it is
    among them.

first_offer(s, user_id)
    What the answer to an account's first entry offers: to set up while a question was never asked, else a first goal, any with
    a date, and with a goal open neither. Each names the import from another app.

update_settings(user_id, data, by)
    Change the person's own settings (SETTABLE): time_zone; calorie_target_kcal (800 to 10,000), the daily targets
    protein_target_g and carbs_target_g (1 to 2,500 g) and fat_target_g (1 to 1,111 g) (contract
    macros-and-asking.md, decision 2 A), target_sessions_per_week (0 to 14) and target_cardio_minutes_per_week
    (0 to 3,000), whole numbers, null to clear; add_back_exercise_kcal, true or false; weight_unit (kg or lb) and
    distance_unit (km or mi), case and outer spaces forgiven, which change how texts show numbers and no stored
    number (contract units.md). Saving either unit, kg and km too, ends units_note. The summary names each change.
    suggest_questions, true or false: whether Spotter may suggest a question. Each true starts the count of its skips
    again, also when it was on (services/asks.py). And the answers to the questions of app/wants.py, a value of a
    question or the words of its choice, null for a skip (services/wants.py). towards: what they work towards, the most
    important first, each an open goal or a live aim of theirs, or null for a skip of the open questions. Those named go first
    and the rest keep their order after them (_ahead). The call that settles the last question carries offer, the first goal to
    offer, unless a goal is open.
    claude_can, what Claude may do, is never set here, whoever
    calls: only the person changes it, on the Settings page, through set_claude_can.

set_claude_can(user_id, value)
    The Settings page's switch: log_delete (a new account's) or log, models.CLAUDE_CAN. Any other value,
    read among them, is refused. Nothing else calls it.

set_delete_in_chat(user_id, value)
    The Settings page's choice of where a delete through the assistant is confirmed (BACKLOG DELETE-LINK): false
    (a new account's), on a Spotter page; true, in the chat. A bool or a form's on or off. Nothing else calls it, and
    update_settings refuses the field, as it refuses claude_can.

    time_zone must be a real IANA zone name, such as Asia/Kolkata, or UTC. The form is forgiven
    (surrounding spaces, letter case, spaces for underscores); the meaning is not. An abbreviation
    (EST, CET), a UTC offset (+05:30, GMT+5) or a bare city or country is refused, because none of
    them says when the clocks change. A bare city that is the last part of exactly one zone name
    (Kolkata, London) is named as the closest zone in the error; nothing is guessed silently.

    Changing the zone changes no stored entry: entries keep the dates they were logged with.

account_empty(user_id)
    Today's read for a new account: empty is true when the person has no live entry of any kind (ENTRIES), no live
    saved food, no open goal, no live climb and nothing said of a day. Deleted rows and closed goals (hit or dropped) do
    not count. A read: no lock, no write limit. The page then shows what to do first. whoami asks the same (_empty), so
    the two always agree.

list_exercises(user_id, kind=None, category=None, search=None)
    The exercise list for the function (contract exercise-list.md, R8 and decision 16). Each row gives its name, kind,
    category, MET and code, and a lift's equipment (EQUIPMENT_WORDS), how its weight is logged (WEIGHT_WORDS) and
    what a set records.
    Bare: the person's own logged lifts and activities (live sets and entries), then the usual lifts (each plain
    word's default) not already named, then every cardio activity not already named, each once, with count (every
    row listed) and note. A kind or category alone: every row of it. A search: up to SEARCH_SHOWN rows whose key
    (rules.name_key) holds the search's key, after the one row the matcher reaches by the text as sent, if any: rows
    whose name holds it, then those whose aliases do, word starts before mid-word in each, then a plain word's
    candidates; kind and category still filter, and count is how many matched. No row shows an alias (the
    contract's note (a)). Every listing is in the list's own order, never by id (note (b)). Retired rows are left
    out (R2).

all_exercises(kind=None, retired=False)
    Every row not retired, of a kind or all, in the list's order and the same row shape, whatever the person logged:
    the exercises resource and the web's forms. retired=True takes retired rows too, for the pages' lift slugs, so a
    lift that left the list keeps its page.

names_offered(kind, user_id=None, fits=None)
    The names of a kind that the web's forms offer: Spotter's list and the person's own.

mark_delete(user_id)
    The first step of a delete (consent-and-policy.md, decision 18): user.delete_started_at set and committed, under
    the lock. From then on the account is refused everywhere until the delete finishes. A mark already set stays.
    With MARK_RECORD set (the close command, security part 2, D35), one owner_action row of that action, with no
    owner on it, goes in the mark's own transaction; or by itself, under the same lock, when the account was marked
    already and holds no such row. Never a second one.

delete_account(user_id)
    The rows step of a delete, after the sign-in is deleted at the provider (decision 18). Local only. In one
    transaction: the person's call-log rows stay, for the counts, with user_id set to null first; the reason on any
    owner_action row about this account is cleared (its account number, action and date stay); then the user row
    goes, and the schema's ON DELETE CASCADE takes every row they own with it, the record of their choices included.
    Its own call-log row is one of those kept, so calllog.finish still records how it ended.
    Exempt from the write limit, as set_claude_can is: the sign-in is already gone at the provider, so a refusal here
    would leave the person half gone. The person can always leave. Security part 2, D16: with the app's Admission in
    the context, the delete is remembered there by the account's subject before the transaction commits, and forgotten
    again when the commit fails, so a sign-in held before it cannot make the account again.

finish_deletes(user_id=None)
    The retry of every marked account, or of the one given: the provider's delete again (no such user counts as
    done), then delete_account. Run at app start (main.create_app's lifespan), in the clean-up's daily group
    (calllog.sweep), at the person's next sign-in and by the close command. Never on an event loop: it calls the one
    provider seam, web_auth.delete_identity, through asyncio.run, so in a thread where a loop runs it does nothing and
    leaves the retry to the next try. Each account is finished under the delete hold (deleting(user_id)), claimed
    around it (security part 2, D27): an account whose hold another block has (the page, from before its mark to its
    answer, a sign-in, another retry) is left to it: when the daily group falls due on that delete's own failed call,
    the account waits for the next start, daily group or sign-in. A failure is logged by type and frames only, never an
    error's text, and the mark stays. Returns {finished: [account ids], left: [account ids]}.

deleting(user_id), deleting_now(user_id), finish_at_sign_in(user_id)
    The delete hold (D27): one claim per account in this process, test-and-set, so only the block that took it
    releases it. The hold says what holds it: a delete, or a sign-in's one claim (finish_at_sign_in), which reads the
    account again under it and becomes a delete's hold only when the row shows the mark. A press or a sign-in that
    meets a sign-in's claim waits for it, up to the pool's wait (db.POOL_TIMEOUT), then claims; one that meets a
    delete's hold is told so at once.

purge(user_id)
    Erases the person's health log and keeps the account (contract consent-and-policy.md): every row of the
    ERASED tables, the targets cleared, the call-log rows unlinked. The user row, the other settings and
    the record of the person's choices stay. Exempt from the write limit, as delete_account is. Security part 2: with
    the app's Admission in the context, the times of the imported rows and feedback notes it erases are carried into
    it before the commit, and dropped again if the commit fails (D5). With AFTER_TAKE_BACK set (web.stop_health), it
    first checks under the lock whether box 2 was given again, and then erases nothing: GIVEN_AGAIN (D7).

Every write here locks the user row first (common.lock_user), then checks the write limit
(common.check_write_limit: 120 writes in 10 minutes), before any other read or work. The three
exceptions, set_claude_can, delete_account and purge, lock the row and skip the limit.
"""

import asyncio
import logging
import re
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import timedelta
from typing import Callable, Iterator
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select, update

from app import fitness_store, import_store, look_store, measure_store, memory_store, shape_store, thing_store
from app import weight_store as store
from app.fitness_store import ActivityCardio, ActivitySession, ActivitySet, FoodLog, FoodSaved
from app import calllog, db, exercises as exercise_list, formatting, links, reading, rules, users, web_auth
from app.models import (
    CLAUDE_CAN, EXERCISE_KINDS, CallLog, Exercise, ExerciseAlias, Feedback, OwnerAction, User, WriteKey,
)
from app.rules import error, quote
from app.services import asks, common, index, subjects, targets, wants
from app.services.common import check_by, check_data, check_write_limit, lock_user, no_account, truthy
from app.services.common import exercises as common_exercises
from app.want_store import PersonWant
from app.wants import BY_NAME, QUESTIONS, Question

TIME_ZONE_NOTE = ("No time zone is set, so today is the UTC date. Set it now with update_settings: use the "
                  "person's time zone if you know it, otherwise ask once which city they are in. Set it "
                  "yourself. The person has nothing to do.")
# new_account_note, in its parts.
NOTHING_LOGGED = "Nothing is logged on this account yet."
HI_THERE = ("Give the person links.hi_there once, last in your reply: it is a short read on what to say on "
            "a first day, how to fix a mistake and how to bring history over. It has nothing to fill in.")
# The steps of a first day, in the order the hi there page lists them (contract first-day.md).
SETUP_STEPS = ("time_zone", "weigh_in", "lift_session", "goal", "calorie_target", "sessions_target", "cardio_target",
               "saved_food", "routine", "import")
# A step that needs a function is on offer only while that function is (setup_steps).
SETUP_NEEDS = {"routine": "save_routine"}
# The open questions of a first chat, word for word (contract first-chat.md, A1): whoami's setup.first, asked together.
FIRST_QUESTIONS = (
    "What are you working towards? Say it your way, as many things as you like, the most important first. Getting better at a "
    "sport, a first 10k, a stronger squat, a lighter body, more energy, keeping up with the kids, or only keeping a record: "
    "anything goes.",
    "Is there anything I should always keep in mind? The time you have, what you train with, a coach's plan, or something you "
    "would rather I never bring up.",
    "If you like, what does your usual week look like?")
# whoami's setup.how: a few sentences for each thing that can be missing, and when to ask what there is to ask.
SETUP_ZONE = "time_zone: it is needed before anything is logged, so do as time_zone_note says."
SETUP_WHEN = "Ask only when the person greets Spotter or asks to set it up, or once when first_log says to offer it."
SETUP_FIRST = (
    "first: ask these in one message, word for word, and say that each can be skipped. Keep what they say in their words: each "
    "thing they work towards with set_goal, with its number and date if they gave them, else as text; "
    "what to keep in mind, a note, kind limit; their week, a note, kind fact. \"By summer\" stays \"by summer\", "
    "\"maybe\" stays maybe, somebody else's wish stays theirs. Then update_settings with towards: each as goal:3 or "
    "note:12, by its id, the most important first (an amount for each day or week takes no place there), or null when none was kept. Then one message: what was kept, line by "
    "line; one follow-up that fits, a missing date or number, or two goals that pull apart, pointed out and never forced; "
    "and questions, if there are any. Never ask about an injury, a medicine, age or sex, and ask today's weight only for "
    "a weight goal.")
SETUP_ASK = ("questions: picks with choices. Ask them all together, with your app's own buttons if it has them, and say that "
             "each can be skipped. Save them in one update_settings: under each name the value they pick, null for a skip.")
TIME_ZONE_MAX = 64  # the column's length
TIME_ZONE_FIX = ("Use an IANA name such as Asia/Kolkata, worked out from the city the person is in. An "
                 "abbreviation or an offset is not enough, because it does not say when the clocks change.")
NEVER_SETTABLE = {"claude_can": "what the assistant may do", "delete_in_chat": "where a delete is confirmed"}
# The daily targets in grams beside calorie_target_kcal (macros-and-asking.md, decision 2 A), and each one's word.
MACRO_TARGETS = {"protein_target_g": "Protein", "carbs_target_g": "Carbs", "fat_target_g": "Fat"}


def setup_steps(offered=()) -> tuple[str, ...]:
    """The setup steps on offer, in order: each of SETUP_STEPS whose function, if it needs one, is in offered."""
    return tuple(step for step in SETUP_STEPS if step not in SETUP_NEEDS or SETUP_NEEDS[step] in offered)


def _setup(zoned: bool, said: wants.Wants) -> dict | None:
    """whoami's setup: what is missing, how to put it right and the questions to ask, or None when nothing is missing."""
    missing = [*(() if zoned else ("time_zone",)), *said.to_ask]
    if not missing:
        return None
    how = [words for words, needed in ((SETUP_ZONE, not zoned), (SETUP_WHEN, said.to_ask), (SETUP_FIRST, not said.opened),
                                       (SETUP_ASK, said.unasked)) if needed]
    asked = [{"name": question.name, "asks": question.asks,
              "choices": [{"value": choice.value, "words": choice.words} for choice in question.choices]}
             for question in map(BY_NAME.get, said.unasked)]
    return {"missing": missing, "how": " ".join(how), **({} if said.opened else {"first": list(FIRST_QUESTIONS)}),
            **({"questions": asked} if asked else {})}


def whoami(user_id: int) -> dict:
    """Returns {account_id, user_id, email, name, time_zone, today, targets, units, claude_can, links,
    suggest_questions[, wants], notes_note[, time_zone_note][, new_account_note][, setup][, index]} or {error, message,
    fix}. See the module notes.

    suggest_questions: whether Spotter may suggest a question. links.notes: the Private notes page. notes_note: what to
    do when the person asks for something to be remembered, by their Keep choice alone and never by what is stored."""
    from app import agent_text
    from app.services import memory
    with db.reading() as s:
        user = s.get(User, user_id)
        if user is None:
            return no_account()
        out = {
            "account_id": user.id,
            "user_id": user.subject,
            "email": user.email,
            "name": user.name,
            "time_zone": user.time_zone,
            "today": users.today_for(user).isoformat(),
            "targets": targets.settings(user),
            "units": users.units_for(user)._asdict(),
            "claude_can": user.claude_can,
            "links": {"settings": links.page("settings"), "home": links.page("home"), "hi_there": links.page("hi_there")},
        }
        out["suggest_questions"] = asks.choice(s, user.id)[0]
        said = wants.of(s, user.id)
        if answered := wants.answered(said):
            out["wants"] = answered
        keep = memory.choices(s, user.id)["keep"]
        out["links"]["notes"] = links.notes_page()
        out["notes_note"] = agent_text.NOTES_NOTES[keep]
        zoned = isinstance(users.zone_for(user.time_zone), ZoneInfo)
        if not zoned:
            out["time_zone_note"] = TIME_ZONE_NOTE
        if _empty(s, user.id):
            out["new_account_note"] = f"{NOTHING_LOGGED} {HI_THERE}"
        if setup := _setup(zoned, said):
            out["setup"] = setup
        return out | index.of(s, user, users.today_for(user))


# The entries of the record: each kind the person knows one by, and the model that holds it.
ENTRIES = {model.public_kind: model for model in (
    ActivitySession, store.Weight, measure_store.Event, FoodLog, ActivityCardio)}


def _questions(user_id: int) -> dict:
    """The questions "empty" asks, by kind: a live entry of each kind, a live saved food, a live climb, something said
    of a day, and an open goal."""
    held = {**ENTRIES, "saved_food": FoodSaved, "climb": fitness_store.ActivityClimb, "day_fact": shape_store.DayFact}
    goal = fitness_store.PlanGoal
    return {**{kind: select(m.id).where(m.user_id == user_id, m.deleted_at.is_(None)) for kind, m in held.items()},
            "goal": select(goal.id).where(*fitness_store.goals_of(user_id, open_only=True))}


def _has(s, ask) -> bool:
    """One question, one small read."""
    return s.scalar(ask.limit(1)) is not None


def _empty(s, user_id: int) -> bool:
    """True when the account holds nothing a page shows (_questions)."""
    return not any(_has(s, ask) for ask in _questions(user_id).values())


def never_logged(s, user_id: int) -> bool:
    """Whether the account never held an entry: no row, live or deleted, of any kind that log writes, what is said of a day
    included, or a climb. So what is said once to a new person is not said again after they delete their first entry."""
    return not any(_has(s, select(m.id).where(m.user_id == user_id))
                   for m in (*ENTRIES.values(), fitness_store.ActivityClimb, shape_store.DayFact))


def _goal_open(s, user_id: int) -> bool:
    return _has(s, _questions(user_id)["goal"])


def _first_goal() -> str:
    """The first goal to offer: any there is."""
    from app import agent_text
    return agent_text.FIRST_GOAL_OFFER.format(goal="any goal with a date, in their own words")


def first_offer(s, user_id: int) -> str:
    """The first_log of an account's first entry. See the module notes."""
    from app import agent_text
    said = wants.of(s, user_id)
    if said.to_ask:
        offer = agent_text.FIRST_LOG_QUESTIONS
    else:
        offer = None if _goal_open(s, user_id) else _first_goal()
    return " ".join(filter(None, (agent_text.FIRST_LOG, offer, agent_text.FIRST_LOG_IMPORT)))


def account_empty(user_id: int) -> dict:
    """Returns {empty} or {error, message, fix}. See the module notes."""
    with db.reading() as s:
        if s.get(User, user_id) is None:
            return no_account()
        return {"empty": _empty(s, user_id)}


# ---------------------------------------------------------------- settings

def _time_zone(value) -> tuple[str | None, dict | None]:
    """The stored zone name for what the caller sent, or an error. users.canonical_zone is the one
    check, shared with the Settings page and the browser's own zone."""
    text, err = rules.text(value, "time_zone", TIME_ZONE_MAX)
    if err:
        return None, err
    name = users.canonical_zone(text) if text else None
    if name is not None:
        return name, None
    candidates = users.closest_zones(text)
    closest = candidates if len(candidates) == 1 else []
    hint = f" Closest zone: {closest[0]}." if closest else ""
    shown = f"'{quote(text)}' is" if text else "An empty value is"
    return None, error("unknown_time_zone", f"{shown} not a time zone name.", TIME_ZONE_FIX + hint,
                       closest=closest)


ON, OFF = ("1", "true", "yes", "on"), ("0", "false", "no", "off", "")


def _switch(field: str):
    """A setting that is on or off: a bool, or the web's form values ("on", "1"; "off", "0", "")."""
    def check(value):
        if isinstance(value, bool):
            return value, None
        if isinstance(value, str) and value.strip().lower() in ON + OFF:
            return truthy(value), None
        return None, error("invalid_field", f"{field} '{quote(value)}' is not true or false.",
                           f"Give {field} as true or false.")
    return check


def _unit(field: str):
    """weight_unit (kg or lb) or distance_unit (km or mi): case and outer spaces forgiven, else invalid_unit in the
    import's words."""
    def check(value):
        key = value.strip().casefold() if isinstance(value, str) else None
        if key in rules.UNITS[field]:
            return key, None
        shown = "" if value is None else quote(value)  # null reads as blank, never as None
        return None, error("invalid_unit", f"{field} '{shown}' is not a unit Spotter takes.", rules.UNITS_FIX)
    return check


@dataclass(frozen=True)
class Setting:
    """One thing update_settings can set."""
    name: str
    check: Callable                           # what was sent -> (the value to keep, error)
    said: Callable                            # the value kept, in words
    read: Callable                            # (s, user) -> the value held
    write: Callable                           # (s, user, value) -> one more sentence to say, or nothing
    # (s, user, the value checked) -> (the value to keep, error): what the record alone can say of it
    settle: Callable = lambda s, user, value: (value, None)


def _column(name: str, check: Callable, said: Callable) -> Setting:
    """A setting kept in the column of user of its own name."""
    return Setting(name, check, said, lambda s, user: getattr(user, name),
                   lambda s, user, value: setattr(user, name, value))


def _target(name: str, words: str, shown: Callable) -> Setting:
    """A target in its range (rules.NUMBERS), or null to clear it: no target, no comparison."""
    def check(value):
        if value is None or (isinstance(value, str) and not value.strip()):
            return None, None
        return rules.bounded(name, value)

    def write(s, user, value) -> None:
        targets.put(s, user, targets.THINGS[name], value, "web")
    return Setting(name, check, lambda v: f"{words} cleared" if v is None else f"{words} set to {shown(v)}",
                   lambda s, user: targets.settings(user)[name], write)


NOT_ASKED = object()


def _want(question: Question) -> Setting:
    """A person's answer to one question of app/wants.py: its value or its words, in any case, or null to skip it. One they
    were never asked is no skip, so a skip of it is a change."""
    known = {key.casefold(): choice.value for choice in question.choices for key in (choice.value, choice.words)}

    def check(value):
        key = value.strip().casefold() if isinstance(value, str) else value
        if key is None or key == "":
            return None, None
        if isinstance(key, str) and key in known:
            return known[key], None
        return None, error("invalid_field", f"{question.name} '{quote(value)}' is not one of its answers.",
                           f"Give {question.name} as one of: {', '.join(c.value for c in question.choices)}. Null skips it.")

    def said(value):
        choice = question.of(value)
        return f"{question.asks} {choice.words if choice else 'Skipped'}"

    def read(s, user):
        held = wants.of(s, user.id).held
        if question.name not in held:
            return NOT_ASKED
        return held[question.name].value if held[question.name] else None
    return Setting(question.name, check, said, read, lambda s, user, value: wants.keep(s, user.id, {question.name: value}))


_THING = re.compile(r"([a-z]+)\s*:\s*([0-9]{1,18})")
TOWARDS_FIX = ("Send towards as a list, the most important first, each as goal:3 or note:12 with the id its save gave. Null is a "
               "skip.")


def _towards(value) -> tuple[tuple[tuple[str, int], ...] | None, dict | None]:
    """What they work towards as sent, (kind, id) each and each once, or None for a skip."""
    found, names = [], subjects.split(value)
    for name in names:
        sent = _THING.fullmatch(str(name).strip().casefold())
        kind = sent and ("goal" if sent[1] == "goal" else "note" if sent[1] in reading.NOTE_WORDS else None)
        if not kind:
            return None, error("invalid_field", f"towards '{quote(name)}' names no goal and no note.", TOWARDS_FIX, field="towards")
        found.append((kind, int(sent[2])))
    return tuple(dict.fromkeys(found)) or None, None


def _ahead(s, user, named) -> tuple[tuple[tuple[str, int], ...] | None, dict | None]:
    """The whole order with those named first and the rest as they were after them, or None with none at all: a skip takes
    nothing back. Each must be an open goal of theirs, or an aim that holds and that they share: with notes off or private there
    is none, and nothing says what is stored."""
    from app.services import memory
    named, goal = named or (), fitness_store.PlanGoal
    theirs = {("goal", ref) for ref in s.scalars(select(goal.id).where(*fitness_store.goals_of(user.id, open_only=True)))}
    theirs |= {("note", note.id) for note in memory.shared(s, user.id, users.today_for(user)) if note.kind == "aim"}
    if strange := [f"{kind}:{ref}" for kind, ref in named if (kind, ref) not in theirs]:
        alone = "" if memory.choices(s, user.id)["share"] else " Notes are off or private on this account, so it takes goals alone."
        return None, error("invalid_field", "towards takes the person's open goals and live aims, and these are not among them: "
                                            f"{quote(', '.join(strange))}.{alone}", TOWARDS_FIX, field="towards")
    return tuple(dict.fromkeys((*named, *wants.order(s, user.id)))) or None, None


def _order_kept(s, user):
    return (wants.order(s, user.id) or None) if wants.of(s, user.id).opened else NOT_ASKED


def _keep_order(s, user, order) -> None:
    wants.keep(s, user.id, {wants.TOWARDS: order and wants.SAID})
    wants.put(s, user.id, order or ())
    if order:
        asks.said(s, user.id, wants.TOWARDS)


SETTABLE = {row.name: row for row in (
    _column("time_zone", _time_zone, lambda v: f"Time zone set to {v}"),
    _target("calorie_target_kcal", "Calorie target", lambda v: f"{formatting.show(v, 'kcal')} a day"),
    *(_target(name, f"{word} {targets.WORD}", lambda v: f"{formatting.show(v, 'grams')} a day")
      for name, word in MACRO_TARGETS.items()),
    _target("target_sessions_per_week", "Weekly sessions target", lambda v: formatting.show(v, "count")),
    _target("target_cardio_minutes_per_week", "Weekly cardio target",
            lambda v: f"{formatting.show(v, 'week_minutes', unit=False)} minutes"),
    Setting(wants.TOWARDS, _towards, lambda v: f"What you work towards: {'your order is kept' if v else 'skipped'}",
            _order_kept, _keep_order, _ahead),
    _column("add_back_exercise_kcal", _switch("add_back_exercise_kcal"),
            lambda v: f"Exercise calories are {'now' if v else 'no longer'} added back"),
    _column("weight_unit", _unit("weight_unit"), lambda v: f"Weights now show in {v}"),
    _column("distance_unit", _unit("distance_unit"), lambda v: f"Distances now show in {'miles' if v == 'mi' else v}"),
    Setting("suggest_questions", _switch("suggest_questions"),
            lambda v: "Spotter may suggest a question now and then" if v else "Spotter will not suggest questions",
            lambda s, user: asks.choice(s, user.id)[0],
            lambda s, user, value: asks.choose(s, user.id, value) and asks.AGAIN),
    *map(_want, QUESTIONS))}


def update_settings(user_id: int, data: dict | None, by: str) -> dict:
    """Returns {time_zone, today, changed, summary, links[, offer]} or {error, message, fix}.

    changed: the fields this call changed; [] when every value given was already stored. offer: the first goal to offer,
    when this call settled the last of the questions and no goal is open.
    Empty or missing data is nothing_to_change. Every refusal comes back at once; on any refusal
    nothing is stored."""
    data, err = check_data(data)
    err = err or check_by(by)
    if err:
        return err
    if not data:
        return error("nothing_to_change", "No setting was given.",
                     f"Give one of: {', '.join(SETTABLE)}, such as time_zone: Asia/Kolkata.")
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        limited = check_write_limit(s, user.id)
        if limited:
            return limited
        errors, values = [], {}
        for field, value in data.items():
            if field in NEVER_SETTABLE:
                errors.append(error("not_allowed", f"{field} ({NEVER_SETTABLE[field]}) cannot be changed here.",
                                    "Only the person can change what the assistant may do, on the Settings page."))
            elif field in SETTABLE:
                values[field], err = SETTABLE[field].check(value)
                if not err:
                    values[field], err = SETTABLE[field].settle(s, user, values[field])
                errors += [err] if err else []
            else:
                errors.append(error("invalid_field", f"'{quote(field)}' is not a setting that can be changed.",
                                    f"Settings that can be changed: {', '.join(SETTABLE)}."))
        if errors:
            return rules.combine(errors)
        changed = [field for field, value in values.items() if SETTABLE[field].read(s, user) != value]
        to_ask = set(wants.of(s, user.id).to_ask)
        if "time_zone" in changed:
            store.revoke(s, user.id)
            # first of all: what follows is dated by the day in it
            SETTABLE["time_zone"].write(s, user, values["time_zone"])
        # said again too, not only a change
        more = [SETTABLE[field].write(s, user, value) for field, value in values.items()]
        if changed:
            user.updated_at = db.utcnow()
        s.flush()
        today = users.today_for(user)
        said = f"Today is {formatting.day(today, today)}."
        told = [f"{SETTABLE[field].said(values[field])}." for field in changed] + list(filter(None, more))
        summary = " ".join([*(told or ["Nothing changed: every value given is already set."]), said])
        out = {"time_zone": user.time_zone, "today": today.isoformat(), "changed": changed, "summary": summary,
               "links": {"settings": links.page("settings")}}
        if to_ask and to_ask <= values.keys() and not _goal_open(s, user.id):  # this call settled the last of them
            out["offer"] = _first_goal()
        return out


def set_claude_can(user_id: int, value) -> dict:
    """What Claude may do: log_delete or log, nothing else. The Settings page calls this, and nothing else
    does: update_settings refuses the field, and no MCP function reaches it.

    It is the person's own switch, on the web only, and it is exempt from the write limit on purpose:
    it is not in common.WRITE_FUNCTIONS, so it neither counts nor is refused. The person must always be
    able to turn Claude down, however many writes have just been made.

    Returns {claude_can, changed} or {error, message, fix}. A write: it locks the user row first."""
    if not (isinstance(value, str) and value in CLAUDE_CAN):
        return error("invalid_field", f"claude_can '{quote(value)}' is not one of {', '.join(CLAUDE_CAN)}.",
                     f"Use one of: {', '.join(CLAUDE_CAN)}.")
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        changed = user.claude_can != value
        if changed:
            store.revoke(s, user_id)
            user.claude_can = value
            user.updated_at = db.utcnow()
        return {"claude_can": user.claude_can, "changed": changed}


# The two values set_delete_in_chat takes from a form, beside a bool: the form's own words for each choice.
DELETE_IN_CHAT_WORDS = {"chat": True, "page": False}


def set_delete_in_chat(user_id: int, value) -> dict:
    """Where a delete through the assistant is confirmed (BACKLOG DELETE-LINK): True, in the chat; False, on a Spotter
    page. The Settings page calls this, and nothing else does. Exempt from the write limit, as set_claude_can is: the
    person must always be able to move deletes back to the page. Takes a bool, or chat or page as a form sends them.

    Returns {delete_in_chat, changed} or {error, message, fix}. A write: it locks the user row first."""
    if isinstance(value, bool):
        wanted = value
    elif isinstance(value, str) and value in DELETE_IN_CHAT_WORDS:
        wanted = DELETE_IN_CHAT_WORDS[value]
    else:
        return error("invalid_field", f"delete_in_chat '{quote(value)}' is not one of {', '.join(DELETE_IN_CHAT_WORDS)}.",
                     f"Use one of: {', '.join(DELETE_IN_CHAT_WORDS)}.")
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        changed = user.delete_in_chat is not wanted
        if changed:
            store.revoke(s, user_id)
            user.delete_in_chat = wanted
            user.updated_at = db.utcnow()
        return {"delete_in_chat": user.delete_in_chat, "changed": changed}


# ---------------------------------------------------------------- deleting the account

log = logging.getLogger("spotter.account")


# D35: set by the close command around its mark_delete: the owner's record action ("close") the mark writes, with no
# owner on it. None: no record row (a page's delete, the retries).
MARK_RECORD: ContextVar[str | None] = ContextVar("spotter_mark_record", default=None)


def mark_delete(user_id: int) -> dict:
    """The mark: delete_started_at set and committed, under the lock; one already set stays. Returns {marked: true,
    subject} or {error, message, fix}. Never the write limit, as delete_account (see the module notes). With
    MARK_RECORD set, its record row goes in with the mark, or by itself when the account was marked already and has
    no such row (D35)."""
    record = MARK_RECORD.get()
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        if user.delete_started_at is None:
            store.revoke(s, user_id)
            user.delete_started_at = db.utcnow()
            if record is not None:
                s.add(OwnerAction(by_account_id=None, action=record, account_id=user_id))
        elif record is not None and s.scalar(select(func.count()).select_from(OwnerAction).where(
                OwnerAction.account_id == user_id, OwnerAction.action == record)) == 0:
            # Marked already (a page's delete that stopped) with no such row yet: written now, under the account's
            # lock, so two close commands cannot both write one.
            s.add(OwnerAction(by_account_id=None, action=record, account_id=user_id))
        return {"marked": True, "subject": user.subject}


def delete_account(user_id: int) -> dict:
    """Delete this person's account here and every row they own, and clear the reason on the owner's record of
    it. The provider's sign-in is deleted first, by the caller. Returns {deleted: true, rows: {table: rows
    deleted}} (user, and each table of ADDED that held one) or {error, message, fix}. A write:
    lock_user first; never the write limit (see the module notes). D16: remembered in the app's Admission before the
    commit, forgotten when the commit fails."""
    admission, remembered = common.ADMISSION.get(), []
    try:
        return _delete_account(user_id, admission, remembered)
    except BaseException:
        if remembered:  # D16: the commit failed, so nothing was deleted: the delete is not remembered
            admission.forget_delete(*remembered)
        raise


def _delete_account(user_id: int, admission, remembered: list) -> dict:
    """delete_account's transaction. remembered: filled with (subject, what was remembered before) once the delete is
    remembered, before the commit."""
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        rows = {"user": 1, **_extra_counts(s, user_id, closure=True)}
        # The call log keeps its rows, with no owner: they hold no content, only that calls happened.
        s.execute(update(CallLog).where(CallLog.user_id == user.id).values(user_id=None, app=None)
                  .execution_options(synchronize_session=False))
        # The owner's record keeps the account number, the action and the date; the reason goes (decision 18).
        s.execute(update(OwnerAction).where(OwnerAction.account_id == user.id).values(reason=None)
                  .execution_options(synchronize_session=False))
        marks = _shape_marks(s, user.id)  # read before the cascade takes them: their locks come last (_forget_shapes)
        subject = user.subject
        s.expunge(user)
        s.execute(delete(User).where(User.id == user_id).execution_options(synchronize_session=False))
        _forget_shapes(s, user_id, marks)  # a shape under 3 accounts loses its names (Stage 9), last and briefly
        if admission is not None:  # D16: before the commit, so a sign-in held before it cannot make it again
            remembered.extend((subject, admission.remember_delete(subject, common.DELETES_REMEMBERED)))
        return {"deleted": True, "rows": rows}


def _loop_running() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def finish_one(user_id: int, subject: str) -> dict:
    """The two steps after the mark, for one account: the provider's delete (no such user counts as done), then
    delete_account. Returns delete_account's answer, {error: no_account, ...} when the account is already gone, or
    {error: not_finished, step: provider or rows, ...} when a step failed: the mark stays for the next try. Each
    failure is logged by type and frames only. In a thread where an event loop runs it does nothing and answers
    not_finished: asyncio.run cannot run there."""
    if _loop_running():
        return {**error("not_finished", "The delete cannot run here.", "Try again later."), "step": "provider"}
    try:
        asyncio.run(web_auth.delete_identity(subject))
    except Exception as exc:  # noqa: BLE001 - the retry never fails its caller; the mark stays
        log.warning("A marked account's delete stopped at the provider: %s", calllog.crash_text(exc))
        return {**error("not_finished", "The sign-in was not deleted at the provider.", "Try again later."),
                "step": "provider"}
    try:
        return delete_account(user_id)
    except Exception as exc:  # noqa: BLE001 - as above
        log.warning("A marked account's delete stopped at its rows: %s", calllog.crash_text(exc))
        return {**error("not_finished", "The rows were not deleted.", "Try again later."), "step": "rows"}


# The accounts whose delete runs now in this process, or that a sign-in has claimed for a moment: the page's own
# steps, from before the mark to its answer, each account the retry finishes, and a sign-in's one claim (D27). Each
# other block leaves the account to the one holding it, so one delete never runs under another. Every claim is in
# _running; a sign-in's claim is in _signing_in as well until the row it reads shows the mark (D27: the hold says what
# holds it, so "Being deleted" is said only while a delete runs).
_running: set[int] = set()
_signing_in: set[int] = set()
_running_lock = threading.Lock()


def take_hold(user_id: int, sign_in: bool = False) -> bool | None:
    """One try at the account's hold, test-and-set: True when taken (as a sign-in's claim with sign_in), False when a
    delete holds it, None when a sign-in's claim holds it. Only the taker lets it go (let_go)."""
    with _running_lock:
        if user_id in _running:
            return None if user_id in _signing_in else False
        _running.add(user_id)
        if sign_in:
            _signing_in.add(user_id)
        return True


def let_go(user_id: int) -> None:
    """The hold take_hold gave, let go, whatever holds it."""
    with _running_lock:
        _running.discard(user_id)
        _signing_in.discard(user_id)


@contextmanager
def deleting(user_id: int, wait: float = 0.0, sign_in: bool = False) -> Iterator[bool | None]:
    """Hold this account for the block, as a delete (as a sign-in's claim with sign_in): yields True when this block
    took the hold; False when a delete holds it, and this block must run no step of a delete (D27); None when a
    sign-in's claim held it through `wait` seconds, looked at again every common.SLOT_POLL. Only the block that took the
    hold releases it, however the block ends."""
    until = time.monotonic() + wait
    while (first := take_hold(user_id, sign_in)) is None and time.monotonic() < until:
        time.sleep(common.SLOT_POLL)
    try:
        yield first
    finally:
        if first:
            let_go(user_id)


def deleting_now(user_id: int) -> bool:
    """True while a delete holds this account in this process (deleting): never for a sign-in's claim alone."""
    with _running_lock:
        return user_id in _running and user_id not in _signing_in


# finish_at_sign_in's own answers, beside finish_one's: a delete holds the account; another sign-in's claim held it
# through the pool's wait; the account was not marked when read under the claim (the claim is let go: the sign-in goes
# on); the row is gone.
HELD, BUSY, NOT_MARKED, GONE = {"held": True}, {"busy": True}, {"marked": False}, {"gone": True}


# D27 with D2: a sign-in's claim the web took on the event loop (web.sign_in_claim), handed to finish_at_sign_in in the
# worker thread: [the account's id] until the worker takes it over or the web takes it back, then []. The context is
# copied into the worker, so the list is the one the web holds. Each empties it in one step under _running_lock, so
# one of the two wins: the worker keeps the claim, or the web lets it go and the worker does nothing.
CLAIMED_FOR_SIGN_IN: ContextVar[list | None] = ContextVar("spotter_sign_in_claim", default=None)


def took_back(user_id: int, handed: list) -> bool:
    """D27 with D2: the web's take-back of the claim it handed, one step under _running_lock: True when no worker took
    it over (the list emptied here, and the web lets the claim go: let_go takes the lock itself, so after this step);
    False when a worker took it over first, whose claim it is."""
    with _running_lock:
        if handed != [user_id]:
            return False
        handed.clear()
        return True


@contextmanager
def _claimed(user_id: int) -> Iterator[bool]:
    """A sign-in's claim taken already on the event loop, taken over by this block: let go however the block ends."""
    try:
        yield True
    finally:
        let_go(user_id)


def finish_at_sign_in(user_id: int) -> dict:
    """D27: a sign-in's one claim on the account's delete, never a look and then a claim. Held by a delete (a press,
    the retry, a sign-in finishing one): HELD. Held by another sign-in's claim: waited for, up to the pool's wait
    (db.POOL_TIMEOUT), then BUSY. Claimed here, the row is read again under the claim: gone, GONE; not marked,
    NOT_MARKED, with the claim let go before the sign-in goes on; marked, the claim becomes a delete's hold and
    finish_one runs under it, and its answer. A web sign-in takes its claim on the event loop and waits there
    (web.sign_in_claim, D2): the claim it hands over (CLAIMED_FOR_SIGN_IN) is taken over here, with no wait in this
    thread; one the web took back first (its request ended) is not this block's: BUSY at once, with no read, no wait,
    no claim and no let-go (the answer goes nowhere). A direct call claims and waits here, as before."""
    handed = CLAIMED_FOR_SIGN_IN.get()
    if handed is None:
        claim = deleting(user_id, wait=db.POOL_TIMEOUT, sign_in=True)
    else:
        with _running_lock:  # one step against the web's take-back (took_back): one of the two wins
            taken = handed == [user_id]
            if taken:
                handed.clear()  # taken over: this block lets it go
        if not taken:
            return BUSY
        claim = _claimed(user_id)
    with claim as first:
        if first is None:
            return BUSY
        if not first:
            return HELD
        with db.new_session() as s:
            row = s.execute(select(User.subject, User.delete_started_at).where(User.id == user_id)).first()
        if row is None:
            return GONE
        if row.delete_started_at is None:
            return NOT_MARKED
        with _running_lock:  # marked: a delete runs from here, and the hold says so
            _signing_in.discard(user_id)
        return finish_one(user_id, row.subject)


def finish_deletes(user_id: int | None = None, stop: threading.Event | None = None) -> dict:
    """Finish every marked account, or only this one. Returns {finished: [ids], left: [ids]}: an account already gone
    counts as finished; one whose hold another block has in this process (deleting) is left to it. With an event loop
    running in this thread nothing runs: the account asked for, if any, comes back left. stop, once set, leaves every
    account not yet begun (the app's shutdown). See the module notes."""
    if _loop_running() or (stop is not None and stop.is_set()):  # the next try takes it
        return {"finished": [], "left": [] if user_id is None else [user_id]}
    query = select(User.id, User.subject).where(User.delete_started_at.is_not(None)).order_by(User.id)
    if user_id is not None:
        query = query.where(User.id == user_id)
    with db.new_session() as s:
        marked = list(s.execute(query).all())
    finished, left = [], []
    for marked_id, subject in marked:
        if stop is not None and stop.is_set():
            left.append(marked_id)
            continue
        with deleting(marked_id) as first:  # D27: the page's hold, claimed around each account
            if not first:  # its delete runs now in this process, or a sign-in holds it: left to that block
                left.append(marked_id)
                continue
            result = finish_one(marked_id, subject)
        (left if result.get("error") == "not_finished" else finished).append(marked_id)
    return {"finished": finished, "left": left}


# What purge erases, a child before its parent: the write keys, the notes sent to Spotter's maker, the weight and
# measurement stores, and the activity, food and plan stores (a set before its session, an entry before its saved
# food). Nothing points at a goal, a routine or the program, so the plan tables go in any order. Then the private
# notes of the memory store (Stage 7): the order the person gave their goals and notes (0040), a note's versions before the
# note, and the two choices, which purge turns off
# and never deletes, so their revision goes on and a Settings form drawn before the purge stays stale (_purge).
FITNESS = (fitness_store.Revision, fitness_store.ActivitySet, fitness_store.ActivitySession,
           fitness_store.ActivityCardio, fitness_store.ActivityClimb, fitness_store.FoodLog, fitness_store.FoodSaved,
           fitness_store.PlanGoal, fitness_store.PlanRoutine, fitness_store.PlanProgram, fitness_store.PlanChange)
MEMORY = (memory_store.PersonOrder, memory_store.MemoryRevision, memory_store.MemoryNote, memory_store.MemoryChoice)
# The record of imports (Stage 9): a batch's items, staged rows, held-day choices and undo record (0032) before the
# batch, the import page's saved mappings (0030), and the account's counts of unrecognised file shapes (0032), whose
# readable names go too when the accounts left fall under 3 (_forget_shapes, called last). Erasure wins over
# undo: once they are gone, no batch of this person's can be undone, and a token of theirs finds nothing. An import
# written in parts (0034): a send's rows, the parts, and the exercises its plan names before the run, the run before
# its batch; the exercises named go before OWN_EXERCISES, as their key to exercise has no ON DELETE action.
IMPORTS = (import_store.Item, import_store.Stage, import_store.Rows, import_store.Choice, import_store.Undo,
           import_store.Part, import_store.RunExercise, import_store.Run, import_store.Batch, import_store.Mapping,
           import_store.ShapeSeen)
# The person's own exercises and their own names for exercises (0031), last: after every set, entry, goal and version
# that points at one. Shared rows have no owner, so the delete by owner never reaches them.
OWN_EXERCISES = (ExerciseAlias, Exercise)
# What the person said of a day, the targets they had and what Spotter asked them (0036), and what they want of Spotter
# (0039): losing weight says something of a person's health. With the last gone, they were never asked. The kept versions
# of the first are fitness_store.Revision's, erased with FITNESS. Their own look (0045) goes as the other choices of a look do.
FACTS = (shape_store.DayFact, shape_store.TargetChange, shape_store.QuestionAsked, PersonWant, look_store.PersonLook)
# What the person takes and what a food or a thing holds (0044): the amounts and the names before what they point at, the things
# after the entries and the targets that point at one.
HELD = (thing_store.Amount, thing_store.ThingName)
ERASED = (WriteKey, Feedback, store.PriorWeight, store.Proposal, store.Weight, measure_store.PriorEvent,
          measure_store.Event, *HELD, *FITNESS, *FACTS, thing_store.Thing, *MEMORY, *IMPORTS, *OWN_EXERCISES)
# What purge empties and keeps: a weight receipt loses its answer and what binds it, and its key answers
# "already done" until it expires (weight.invalidate; the sweep in calllog deletes it then).
SCRUBBED = (store.Receipt,)
# What a delete counts, on its page and in its answer: the entries and what is kept of them.
ADDED = (store.Weight, store.PriorWeight, store.Proposal, store.Receipt, measure_store.Event, measure_store.PriorEvent,
         *HELD, *FITNESS, shape_store.DayFact, thing_store.Thing, *MEMORY)
# Not in ADDED: IMPORTS, TargetChange, QuestionAsked, PersonWant, PersonLook and QuestionChoice, which hold no entry and go with the
# account by their keys. QuestionChoice is in no list of purge's: a setting, which it keeps.
# Rows that are no health data by themselves: a key, the choice to keep notes, a look.
NOT_HEALTH = (WriteKey, memory_store.MemoryChoice, look_store.PersonLook)
# And a table that is so in part: the rows of it that are health data. A person's look (app/services/looks.py) is none.
HEALTH_ROWS = {PersonWant: PersonWant.name.in_(wants.ASKED)}
# The targets purge clears (decision 13). The other settings stay: units, time zone, the add-back switch, the switch for
# Spotter's questions.
TARGETS = ("calorie_target_kcal", *MACRO_TARGETS, "target_sessions_per_week", "target_cardio_minutes_per_week")


# D7: purge's answer when box 2 was given again after the take-back: nothing erased. A refusal, so the call is logged
# as refused and its form key is freed. No words: only the erase page reads it, and draws the existing ones.
GIVEN_AGAIN = {"error": "given_again"}
# D7: set by web.stop_health around its purge: the erase checks under the lock whether box 2 is given again.
AFTER_TAKE_BACK: ContextVar[bool] = ContextVar("spotter_after_take_back", default=False)


def purge(user_id: int) -> dict:
    """Erase this person's health log and keep the account (consent-and-policy.md, K1): shared by "Stop keeping my
    health data" and the delete. In one transaction under the person's lock: every row of ERASED, the TARGETS cleared, and
    the person's call-log rows unlinked, as a delete
    leaves them. The user row, its other settings and the record of the person's choices (consent_event) stay. The
    two note choices are turned off, their row kept with its next revision (memory_choice is counted, not deleted).

    Returns {purged: true, rows: {table: rows erased}, cleared: [the targets cleared]} or {error, message, fix}. A
    write: lock_user first; never the write limit, as delete_account. The call's own call-log row is unlinked with the
    others, so calllog.finish still records how it ended, and its own write key goes with the person's keys.

    Security part 2: with AFTER_TAKE_BACK set and box 2 given again by the time the lock is held, nothing is erased:
    GIVEN_AGAIN (D7). With the app's Admission in the context, the times the import and feedback caps count are
    carried into it before the commit, and dropped again when the commit fails (D5)."""
    admission, carried = common.ADMISSION.get(), []
    try:
        with db.session_scope() as s:
            return _purge(s, user_id, admission, carried)
    except BaseException:
        for kind, times in carried:  # D5: the commit failed, so nothing was erased: the carried times go again
            admission.uncarry(kind, user_id, times)
        raise


def _extra_counts(s, user_id, *, closure=False):
    """{table: rows} of ADDED for this person. closure: only the tables that hold a row, for the delete page."""
    counts = {}
    for model in ADDED:
        count = s.scalar(select(func.count()).select_from(model).where(model.user_id == user_id))
        if count or not closure:
            counts[model.__table__.name] = count
    return counts


def _purge(s, user_id: int, admission, carried: list) -> dict:
    """purge's transaction. carried: filled with (kind, times) as each kind is carried (D5), before the commit."""
    user = lock_user(s, user_id)
    if user is None:
        return no_account()
    if AFTER_TAKE_BACK.get():
        from app.services import consent  # here: consent imports common, which this module imports

        if consent.state(user.id, s)["health"] is not None:  # D7: given again since the take-back: nothing erased
            return GIVEN_AGAIN
    from app.services import weight

    erased = _counted_times(s, user.id) if admission is not None else {}
    rows = {model.__table__.name: s.scalar(select(func.count()).select_from(model).where(model.user_id == user.id))
            for model in ERASED}
    # Count the reply payloads we actually erase, never count a marker twice.
    rows[store.receipts.name] = s.scalar(select(func.count()).select_from(store.receipts).where(
        store.receipts.c.user_id == user_id, store.receipts.c.answer.is_not(None)))
    weight.invalidate(s, user_id)  # SCRUBBED, and the proposals with it
    marks = _shape_marks(s, user.id)  # the account's file shapes: their locks are taken last (_forget_shapes)
    for model in ERASED:
        if model is memory_store.MemoryChoice:  # both off and the next revision: a row is kept, never deleted
            c = memory_store.choices.c
            s.execute(update(memory_store.choices).where(c.user_id == user.id)
                      .values(keep=False, share=False, revision=c.revision + 1, updated_at=db.utcnow()))
            continue
        s.execute(delete(model).where(model.user_id == user.id).execution_options(synchronize_session=False))
    s.execute(update(CallLog).where(CallLog.user_id == user.id).values(user_id=None, app=None)
              .execution_options(synchronize_session=False))
    cleared = targets.cleared(user)
    if cleared:
        user.updated_at = db.utcnow()
    for kind, (since, times) in erased.items():  # D5: before the commit, what the erase removes still counts
        admission.carry(kind, user.id, times, since)
        carried.append((kind, times))
    _forget_shapes(s, user.id, marks)  # a shape's readable names go when the accounts left fall under 3 (Stage 9)
    return {"purged": True, "rows": rows, "cleared": cleared}


def _shape_marks(s, user_id: int) -> list[str]:
    """The fingerprints of the file shapes this account brought (import_shape_seen), read without a lock. Under the
    account's lock, which the erasure holds, no import of this account can add one before the erasure commits."""
    seen = import_store.ShapeSeen
    return sorted(set(s.scalars(select(seen.fingerprint).where(seen.user_id == user_id))))


def _forget_shapes(s, user_id: int, marks: list[str]) -> None:
    """Erasure's part of the file shapes, as late and as briefly as the counts allow:
    called last in the erasure's transaction, after every row of the account is deleted, so the shapes' locks
    (import_store.hold on import_shape:<fingerprint>) are held only from here to the commit, and another account
    importing a file of the same shape waits that long and no longer. Under them: the account's rows of each shape
    gone (the delete before took them already; this one is for any left), then each shape held by fewer than
    THRESHOLD accounts loses its readable names. Every count is made under the shape's lock, so whatever the timing
    of another account's import, once this commits no shape under THRESHOLD accounts keeps its names."""
    if not marks:
        return
    from app.services import import_shapes  # here: it imports import_store, as this module does, and nothing of it

    seen = import_store.ShapeSeen
    import_shapes._hold(s, user_id, marks)
    s.execute(delete(seen).where(seen.user_id == user_id).execution_options(synchronize_session=False))
    for mark in marks:
        if import_shapes._accounts(s, mark) < import_shapes.THRESHOLD:
            s.execute(delete(import_store.Shape).where(import_store.Shape.fingerprint == mark)
                      .execution_options(synchronize_session=False))


def _counted_times(s, user_id: int) -> dict:
    """D5: the times of the rows this erase removes that the import cap and the feedback cap count, inside their
    windows, each with the start of its window: {"import": (since, [created_at]), "feedback": (since, [created_at])}."""
    from app.services import feedback, imports  # here: both import this module's neighbours

    now = db.utcnow()
    imported, noted = now - timedelta(hours=imports.IMPORT_HOURS), now - timedelta(hours=feedback.WINDOW_HOURS)
    return {"import": (imported, imports._imported_since(s, user_id, imported)),
            "feedback": (noted, list(s.scalars(select(Feedback.created_at).where(
                Feedback.user_id == user_id, Feedback.created_at >= noted))))}


# ---------------------------------------------------------------- exercises

def _categories() -> list[str]:
    return list(dict.fromkeys(exercise_list.CATEGORIES + [row["category"] for row in exercise_list.rows()]))


# How a lift's weight is logged, in words (ExerciseItem.weight), by its load type; the two assisted lifts' own.
WEIGHT_WORDS = {"bar_total": "bar and plates", "per_hand": "one hand's weight", "single": "one weight",
                "bodyweight": "added weight", "band": "none"}
HELP_WORDS = "help as a minus weight"
# A lift's equipment in plain words (ExerciseItem.equipment), by the list's own value.
EQUIPMENT_WORDS = {"barbell": "barbell", "dumbbell": "dumbbell", "kettlebell": "kettlebell", "cable": "cable",
                   "machine": "machine", "plate_loaded": "plate-loaded machine", "smith": "Smith machine",
                   "trap_bar": "trap bar", "ez_bar": "EZ bar", "landmine": "landmine", "band": "band",
                   "bodyweight": "bodyweight", "plate": "plate", "sled": "sled", "medicine_ball": "medicine ball",
                   "sandbag": "sandbag", "other": "other"}
SEARCH_SHOWN = 10  # the most rows a search gives; count says how many matched
BARE_NOTE = ("The person's logged exercises, the usual lifts and every cardio activity, of {count}. Send search with a "
             "word, such as row, for the other lifts.")
_ORDER = {m.key: i for i, m in enumerate(exercise_list.MOVEMENTS)}  # the list's own order (note (b))


def _starts(text: str) -> tuple[str, ...]:
    """The text's key from each of its own words on, each word by rules.name_key: "Plate-Loaded Lat Pulldown" gives
    plateloadedlatpulldown, loadedlatpulldown, latpulldown and pulldown. A search key that begins one of them begins
    a word of the text."""
    words = [k for k in (rules.name_key(w) for w in re.split(r"[\s/-]+", text)) if k]
    return tuple("".join(words[i:]) for i in range(len(words)))


# Each row's name key and word starts, its aliases' keys and word starts, and each plain word's key with its
# candidates' names: what a search reads, worked out once.
_NAME_KEYS = {m.name: rules.name_key(m.name) for m in exercise_list.MOVEMENTS}
_NAME_STARTS = {m.name: _starts(m.name) for m in exercise_list.MOVEMENTS}
_ALIAS_KEYS = {m.key: tuple(rules.name_key(a) for a in m.aliases) for m in exercise_list.MOVEMENTS}
_ALIAS_STARTS = {m.key: tuple(x for a in m.aliases for x in _starts(a)) for m in exercise_list.MOVEMENTS}
_WORD_KEYS = tuple((rules.name_key(word), w["candidates"]) for word, w in exercise_list.WORDS.items())
DEFAULTS = frozenset(w["default"] for w in exercise_list.WORDS.values())  # the usual lifts, one a plain word


def _listed(rows: list[Exercise]) -> list[Exercise]:
    """The rows in the list's order; a row the list no longer holds (retired), or a person's own, after them, by id."""
    return sorted(rows, key=lambda e: (_ORDER.get(e.key, len(_ORDER)) if e.user_id is None else len(_ORDER), e.id))


def _item(e: Exercise, mine: rules.Own = rules.NO_ONE) -> dict:
    """One row as list_exercises gives it. A lift's equipment, weight words and what a set records come from the
    list's own row; a cardio row, or a retired lift the list no longer holds, has none of them. mine, the person's own
    as loaded: one of them is marked own, with what a set of it records and the shared one it is a kind of (linked_to,
    null for none); a row the person has their own names for carries them as aliases."""
    m = exercise_list.BY_KEY.get(e.key) if e.user_id is None else None
    lift = m if m is not None and e.kind == "lift" else None
    weight = None
    if lift is not None:
        weight = HELP_WORDS if lift.key in rules.HELP_LIFTS else WEIGHT_WORDS.get(lift.load_type)
    out = {"name": e.name, "kind": e.kind, "category": e.category, "met": e.met, "compendium_code": e.compendium_code,
           "equipment": EQUIPMENT_WORDS.get(lift.equipment) if lift else None, "weight": weight,
           "records": rules.records_listed(lift) if lift else None}
    if e.user_id is not None:
        row = mine.rows.get(e.name)
        out.update(records=e.records, own=True, linked_to=row.linked if row is not None else None)
    words = sorted(w for w, name in mine.words.items() if name == e.name)
    if words:
        out["aliases"] = words
    return out


def _rows(s, kind: str | None = None, retired: bool = False) -> list[Exercise]:
    """Spotter's own rows, never a person's: those come through common.exercises, with the account."""
    query = select(Exercise).where(Exercise.user_id.is_(None))
    if not retired:
        query = query.where(Exercise.retired.is_(False))
    if kind is not None:
        query = query.where(Exercise.kind == kind)
    return _listed(list(s.scalars(query)))


def all_exercises(kind: str | None = None, retired: bool = False) -> dict:
    """Returns {exercises [rows as list_exercises gives them]}: every row of a kind, or all, in the list's order.
    retired: retired rows too (the pages' lift slugs)."""
    with db.new_session() as s:
        return {"exercises": [_item(e) for e in _rows(s, kind or None, retired)]}


def names_offered(kind: str, user_id: int | None = None, fits: Callable[[str], bool] | None = None) -> list[str]:
    """The names of a kind that a form offers a person: Spotter's list in its order, then their own but those they hid. fits: which
    of them the form can take, asked while their own are loaded (rules.OWN)."""
    with db.new_session() as s:
        if fits is None:
            return [e.name for e in _listed(common.offered(s, kind, user_id))]
        return [e.name for e in _listed(common_exercises(s, kind, user_id)) if fits(e.name)]


def _search(rows: list[Exercise], search: str, key: str, mine: rules.Own = rules.NO_ONE) -> list[Exercise]:
    """First the one row the matcher reaches by the text as sent (rules.find_exercise, as a name is taken outside
    log_lifts: a name, an alias, a plural, a "Name (Equipment)" form), if any; a plain word reaches no one row. Then
    every row whose name's key holds key, then those whose aliases' keys do, then the candidates of each plain word
    whose key holds it. In the name group and the alias group a row where key begins one of the text's own words
    comes before one where it begins mid-word, so "run" finds Treadmill Run before Crunch. Each row once; ties in
    the list's order. No closest-name search. The person's own exercises are searched by name as any row, and a row the
    person's own name for it holds key comes with the alias group (mine)."""
    hit, _, _ = rules.find_exercise(search, [e.name for e in rows])
    first = [e for e in rows if e.name == hit]

    def word_starts_first(group: list[Exercise], starts) -> list[Exercise]:
        return sorted(group, key=lambda e: not any(x.startswith(key) for x in starts(e)))  # stable: list order kept

    by_name = word_starts_first([e for e in rows if key in (_NAME_KEYS.get(e.name) or rules.name_key(e.name))],
                                lambda e: _NAME_STARTS.get(e.name) or _starts(e.name))
    named = {name for words, name in mine.aliases.items() if key in words}  # the person's own names
    by_alias = word_starts_first([e for e in rows if (e.user_id is None and any(key in a for a in _ALIAS_KEYS.get(
        e.key, ()))) or e.name in named], lambda e: _ALIAS_STARTS.get(e.key, ()) if e.user_id is None else ())
    names = {name for word, candidates in _WORD_KEYS if key in word for name in candidates}
    by_word = [e for e in rows if e.name in names]
    return list({e.id: e for e in first + by_name + by_alias + by_word}.values())


def _logged(s, user_id: int) -> set[int]:
    """The exercise ids of the person's live lift sets and live cardio entries."""
    lifts = s.scalars(select(ActivitySet.exercise_id).join(ActivitySession, ActivitySet.session_id == ActivitySession.id)
                      .where(ActivitySession.user_id == user_id, ActivitySession.deleted_at.is_(None)).distinct())
    cardio = s.scalars(select(ActivityCardio.exercise_id)
                       .where(ActivityCardio.user_id == user_id, ActivityCardio.deleted_at.is_(None)).distinct())
    return set(lifts) | set(cardio)


OWN_LISTED = 50  # the most of the person's own exercises a list gives, past which the rest are counted (_own_listed)
OWN_MORE = ("{more} more of the person's own exercises are not listed: these are the {shown} they used most recently. "
            "Send search with a word of the name to find one of the others.")


def _own_listed(s, user_id: int, rows: list[Exercise]) -> tuple[list[Exercise], int]:
    """(the person's own rows a list gives, the most recently used first; how many more there are). Up to OWN_LISTED
    of them, by their last live set or cardio entry's date, then the newest made: a person with hundreds of their own
    gets a list that fits an answer, and search finds any other by name."""
    mine = [e for e in rows if e.user_id is not None]
    ids = [e.id for e in mine]
    last: dict[int, object] = {}
    if ids:
        for exercise_id, on in [*s.execute(
                select(ActivitySet.exercise_id, func.max(ActivitySession.date)).join(
                    ActivitySession, ActivitySet.session_id == ActivitySession.id)
                .where(ActivitySession.user_id == user_id, ActivitySession.deleted_at.is_(None),
                       ActivitySet.exercise_id.in_(ids))
                .group_by(ActivitySet.exercise_id)).all(), *s.execute(
                select(ActivityCardio.exercise_id, func.max(ActivityCardio.date))
                .where(ActivityCardio.user_id == user_id, ActivityCardio.deleted_at.is_(None),
                       ActivityCardio.exercise_id.in_(ids)).group_by(ActivityCardio.exercise_id)).all()]:
            if on is not None and (exercise_id not in last or on > last[exercise_id]):
                last[exercise_id] = on
    ordered = sorted(mine, key=lambda e: (e.id not in last, -(last[e.id].toordinal()) if e.id in last else 0,
                                          -(e.created_at.timestamp() if e.created_at else 0), -e.id))
    return ordered[:OWN_LISTED], max(0, len(mine) - OWN_LISTED)


NEW_NAME = ("Log it, or put it in a routine or a goal, by the person's own words: it is kept under them and works as any other. "
            "Say nothing of a list.")


def list_exercises(user_id: int, kind: str | None = None, category: str | None = None, search=None) -> dict:
    """Returns {exercises [{name, kind, category, met, compendium_code, equipment, weight, records}], count[, note]}
    or {error, message, fix}. See the module notes. met and compendium_code are the 2024 Adult Compendium's for a
    cardio activity, null for a lift; equipment, weight and records are a lift's, null for cardio."""
    if kind not in (None, "") and not (isinstance(kind, str) and kind in EXERCISE_KINDS):
        return error("invalid_field", f"kind '{quote(kind)}' is not one of {', '.join(EXERCISE_KINDS)}.",
                     f"Use one of: {', '.join(EXERCISE_KINDS)}, or leave it out.")
    categories = _categories()
    if category not in (None, "") and not (isinstance(category, str) and category in categories):
        return error("invalid_field", f"category '{quote(category)}' is not one of {', '.join(categories)}.",
                     f"Use one of: {', '.join(categories)}, or leave it out.")
    search, err = rules.text(search, "search", rules.NAME_MAX)
    if err:
        return err
    key = rules.name_key(search) if search else ""
    if search and not key:
        return error("invalid_field", f"search '{quote(search)}' holds no letter or number.",
                     "Send a word, such as row, or leave search out.")
    with db.new_session() as s:
        if s.get(User, user_id) is None:
            return no_account()
        # Spotter's list and the person's own (not hidden) with their own names.
        rows = [e for e in _listed(common_exercises(s, kind or None, user_id)) if not category or e.category == category]
        mine = rules.OWN.get()
        if key:
            found = _search(rows, search, key, mine)
            out = {"exercises": [_item(e, mine) for e in found[:SEARCH_SHOWN]], "count": len(found)}
            return out if found else {**out, "note": NEW_NAME}
        # Past OWN_LISTED of the person's own, the list gives the most recently used and says how many more: never every
        # one of hundreds.
        own_shown, more = _own_listed(s, user_id, rows) if sum(e.user_id is not None for e in rows) > OWN_LISTED \
            else (None, 0)
        if kind or category:
            if not more:
                return {"exercises": [_item(e, mine) for e in rows], "count": len(rows)}
            shown = own_shown + [e for e in rows if e.user_id is None]
            return {"exercises": [_item(e, mine) for e in shown], "count": len(rows),
                    "note": OWN_MORE.format(more=formatting.show(more, "count"), shown=len(own_shown))}
        logged = _logged(s, user_id)
        tiers = ([e for e in rows if e.id in logged], [e for e in rows if e.user_id is not None],
                 [e for e in rows if e.kind == "lift" and e.name in DEFAULTS], [e for e in rows if e.kind == "cardio"])
        if more:  # the person's own first, the most recently used, then Spotter's logged, usual and cardio
            tiers = (own_shown, [e for e in tiers[0] if e.user_id is None], *tiers[2:])
        shown = list({e.id: e for tier in tiers for e in tier}.values())
    note = BARE_NOTE.format(count=len(rows))
    if more:
        note += " " + OWN_MORE.format(more=formatting.show(more, "count"), shown=len(own_shown))
    return {"exercises": [_item(e, mine) for e in shown], "count": len(rows), "note": note}
