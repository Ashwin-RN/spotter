"""Spotter's MCP server: the functions in NEEDS and two resources. Every person, the owner too, gets the same list.

The MCP library does the sign-in work: it serves the protected-resource metadata, answers 401 with
`resource_metadata`, and runs every call through the token verifier. Functions read the verified token
the library stored for this request; nothing here reads the Authorization header.

Scopes: the metadata advertises SCOPES, and a client asks the provider for what is advertised there
(the library's challenges carry no `scope=` of their own). The server requires only REQUIRED_SCOPES.

Calls in flight (security part 2, D2). SpotterServer.call_tool takes one of the app's call slots (common.Admission,
keyed on the token's subject) before the schema check and before the gate reads anything. With none free after the
pool's wait the call gets database_unavailable and no call-log row: the refusal is counted in memory and logged in one
warning line a minute. A crash in Spotter's own steps before the wrapper, or the library's unexpected-error class, is
internal_error, never the crash's own text (D14). "Unknown tool" stays the library's.

One wrapper runs every function (Wrapper.call below). In order: it notes the start time, reads the verified token, and
finds the person's account without making one (the gate: users.find_user). An account is made only on Spotter's own
page, with the person's yes (contract consent-and-policy.md, K3). No account, an account whose delete has started, or an
account without all three yeses at the current version (consent.can_share) is refused with consent_required and the link
to the choices page, before anything else: no refresh, no userinfo, no last_seen_at, and at most one bare call-log row a
minute per subject (calllog.refused_row, decision 19). A suspended account passes the gate and gets ACCOUNT_SUSPENDED at
once (D4): no userinfo, a refresh from the token only while its own window in memory is under the read limit, and a
sparse row (one a minute per account, function and code). Then the account's windows in memory (D3): writes, reads and
find_food's own limit, each counted before the call's row; over one, the existing too_many_writes or too_many_reads with
a sparse row, a keyed write first looked up, read only, for its kept answer. Then the call carries the gate's needs for
the re-check under the lock (common.CALL, D6). Then it refreshes the row from the token (users.refresh_user), asks the
provider's userinfo for a missing email or name (at most once per LOOKUP_EVERY seconds per person), starts the call's
call-log row (calllog.start), refuses a suspended account (ACCOUNT_SUSPENDED, every function and whoami too: contract
owner-accounts.md, decisions 13 and 14), checks the person's permission switch against NEEDS, checks the read limit for
a read-level function (services.common.check_reads: every read together), checks the shape of a write's key when one was
sent (invalid_key), runs the service with the account id (a write through services.weight.atomic, or items.write for the
three that take items: the work, its answer's check and the kept answer of its key in one transaction), turns a crash
into {error: internal_error, ...}, and completes the row (calllog.finish). The row exists before the service runs, so
the database counts of the write limit and the read limit count a call from its start. A write whose account changed
between the gate and the lock (common.AccountChanged) gets the suspended or consent answer and writes nothing. A query
cancelled by a database limit, a lock wait that ran out or no free pooled connection is DATABASE_DOWN:
database_unavailable, as for a database that is not there. The services, the user lookup and the call log are
synchronous and use the database, so each runs in a worker thread, never on the event loop.

The row carries the call's trace (app/calllog.py): what was sent (SpotterServer.call_tool holds the
arguments as the client sent them), the outcome, the step, the frame and the notes.

The owner's three (owner_calls, owner_feedback and owner_delete_feedback) left MCP (contract owner-pages.md): the
owner reads the call log and the notes on his own pages (/owner/calls, /owner/feedback), and a call of one by name is
the library's unknown function, with no row.

Every result is the service's own dict, as structured content and as compact JSON text. A service
error ({error, message, fix}) is flagged is_error. A duplicate is a success.

A write's own key (contract idempotency.md): each write function (common.WRITE_FUNCTIONS) takes key (Key). The
wrapper reads it from the arguments as sent, and no service is passed it. The same key with the same call again
gets the first answer's text back, word for word, and its row reads repeat.

A call that does not fit its function (contract inputs.md, decisions 1, 2, 3, 11 and 12). Every function publishes
additionalProperties false at its top level, and a set, a routine lift and a food entry at theirs. Before the library
validates, SpotterServer.call_tool checks the keys sent against the function's published properties, then validates
the arguments with the function's own argument model. Any unknown key or schema failure is Spotter's own refusal,
{error, message, fix} (schema_refusal: missing_field for a missing argument, invalid_field for every other, every
problem at once through rules.combine), run through Wrapper.call as a work that returns it, so it meets the same
order as every call (the gate, the account, the row, the switch, the read limit, the key's shape) and
writes one call-log row: a refused subject's misfit call gets consent_required, not the schema's words. An unknown function name is the library's own answer, with no row. Number and Whole (mcp_schemas)
refuse a bool and text outside rules.NUMBER_TEXT on every number and id argument; true and false arguments are
StrictBool.

Data on request (contract data-on-request.md): what_is_logged and get_data, reads at READ_ONLY after get_routines,
counted with every read. Every optional input of get_data takes null as left out (R2), and its filters and totals
are objects the service checks, so a bad value gets the service's words, not the schema's.

Log and guide (contract log-and-guide.md). log records entries of every kind, and guide says how, by topic; both are
registered right after list_exercises. Each of the five kinds of numbers has a function's name of its own (log_lifts and
the others, log_shape.KIND_FUNCTIONS) with its step (LOG_STEPS), argument model, result model and words. log runs the
kind through them; none is registered, so a call of one by name is the library's unknown function. The web's own rows
carry the names. A log call first meets misfit on log's own schema, like any call; then log_shape.route, on the
arguments as sent, gives the kind's function and its arguments in that function's own shape; then Wrapper.call("log",
...), so the account, the row, the switch and the key come first. The wrapper counts the call in the account's write
window in memory (D3), whatever happens to it next; each kind's service still runs the database count, so a log call
that the routing or the kind's argument model refuses meets only the first. kind= and word= are noted as the row starts
(own_notes), so a call refused before its work says them too. Inside the work, the kind's argument model checks the
routed arguments (misfit_model) and the kind's own step (LOG_STEPS) runs its service. Every refusal names log and each
field as sent (log_shape.said_as_sent). log publishes no output schema: each answer is still held to its kind's result
model here. guide's answer is held to RESULTS["guide"], and its row notes topic=. """

import dataclasses
import difflib
import functools
import inspect
import json
import logging
import time
import unicodedata
from collections import OrderedDict
from collections.abc import Callable
from contextvars import ContextVar
from datetime import timedelta
from typing import Annotated, Any, Literal
from urllib.parse import urlparse

import anyio.to_thread
from mcp.server.apps import APP_MIME_TYPE
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.routes import build_resource_metadata_url, create_protected_resource_routes
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ToolError, UnexpectedToolError
from mcp.server.mcpserver.utilities.func_metadata import FuncMetadata
from mcp.shared.exceptions import MCPError
from mcp.types import CallToolResult, Icon, TextContent, ToolAnnotations
from pydantic import BaseModel, BeforeValidator, Field, StrictBool, StrictInt, ValidationError, WithJsonSchema
from sqlalchemy.exc import InterfaceError, InternalError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.applications import Starlette
from starlette.routing import Route

from app import (answer_shape, calllog, db, details as said_details, guide as guides, items, links, log_shape, own_look_told, pieces, reading, rules,
                 services, shapes, short_list, users, wants)
from app.auth import JwksTokenVerifier, UserinfoClient
from app import cards as card_page
from app.config import ROOT, Settings
from app.mcp_schemas import (
    CARDIO_RULE, FOOD_NAME_RULE, FOOD_RULE, GOAL_KINDS_TEXT, IMPORT_ROWS, KEY_DESCRIPTION, NEAR_CUTOFF, NEAR_MISSES,
    PROGRAM_BLOCKS, PROGRAM_NAME, PROGRAM_START_ON, RESULTS, ROUTINE_LIFTS, SAID_ARGUMENTS, SHAPE_RESULTS, STEP_ARGUMENTS, LogClimbResult, LogTakenResult,
    EditEntryResult, ExercisesResult, Figures, FoodEntryIn, HeldIn, Key, LogSetIn, LoggedItemsResult, LooseNoteSaveResult, MealItemIn,
    LimitIn, Number, NumberedPartIn, ProgramBlockIn, ProgramDayIn, RoutineLiftIn, Said, SendFeedbackResult, SetIn, SetLookResult,
    UpdateSettingsResult, WhatIsLoggedResult, WhoamiResult, Whole, beside_a_plan, folded_import, folded_whoami, note_edit, note_entry,
    left_out_said_once, nulls_left_out, revised, shaped, shortly, showing_notes, untitled, viewed, whole_in, with_about, with_ask_field, with_climbs, with_context, with_day_facts,
    with_earlier_targets, with_entry_notes, with_first_log, with_held, with_import_note, with_items, with_left_out,
    with_next, with_older, with_queries, with_repeat, with_review, with_said, with_standing, with_told, with_worth_saying,
)
from app.models import CLAUDE_CAN, STATUSES, User
from app.services import account as account_service, log as log_service, page_reads, progress, review
from app.services import asks, bears_on, by_name, cards, common, consent, context_activity, context_queries, day_facts, due, exercises_own, food, goals, happened, imports, labels, lifts, looks, meaning, memory, own_works, plan_cards, question_card, read_cards, routines, taken, tracked, weight
from app.services.common import check_reads

log = logging.getLogger("spotter.mcp")

# CARDIO_RULE, FOOD_RULE and KEY_DESCRIPTION live in mcp_schemas, beside the five log functions' own words, and are
# imported above under the same names.

# Which entry to delete, and the two calls. Unlike the activity, a delete is never a guess, and the first call deletes
# nothing (contract switch, decisions 7 and 15). The instructions and delete_entry's description carry the same text.
# BACKLOG DELETE-LINK (2026-12-15): by default the preview carries a link to the page where the person deletes, and no
# call deletes; with the Settings switch on, the two calls stand. One text for both, keyed on the link.
DELETE_RULE = (
    "Delete only the entry the person named. Several fit: ask which first, never call "
    "delete_entry on a guess. At once: notes, events (by about), on \"undo that\" all of that log. "
    "Sets added or a correction: restore_entry, undo_edit. Else show the person the entry and its link, "
    "where they delete it. No link: ask, and delete only on a yes. Say what was deleted and that "
    "restore_entry brings it back. If the person did not want it deleted, restore it, and say they can turn deleting "
    "off on Settings."
)

# Which read answers which question. get_goals carries the same text.
GOALS_RULE = "To answer whether the person is on track, call get_figures, with show goals."

# A goal "by the end of March" names a month, not a day. set_goal's target_date carries the same text.
MONTH_END_RULE = (
    "A goal by the end of a month, such as by the end of March, takes that month's last day as target_date, the next "
    "one after today."
)

# The instructions' short form of MONTH_END_RULE, with its "Goals: " label (2026-11-20: room for the sentence on
# log_measurement). set_goal's description and target_date keep MONTH_END_RULE word for word.
GOALS_MONTH_END = (
    "Goals: a goal by the end of a month takes that month's last day as target_date, the next such day after today."
)

# How Claude words a reply: Spotter's figures as given, with their units, and no dashes between clauses.
# Its last sentence names plan_line, which every goal's numbers carry from stage 6 step 3 (GoalNumbers).
REPLY_RULE = (
    "How to reply: plain words, one fact a line. Quote each number as Spotter gives it, with its unit: never add "
    "decimals, never round further, and never recalculate one yourself. Where a summary gives a figure, say the "
    "summary's figure. Say \"about\" as a word, never as a symbol. No dashes between clauses: use a colon, a comma "
    "or a full stop. Name an estimate as an estimate. Where a goal carries plan_line, say it as written, "
    "and do not also quote latest, should_be_today or ahead_by."
)

# What clients are told to ask for. offline_access is what gets a client a refresh token.
SCOPES = ["openid", "profile", "email", "offline_access"]
# What a token must carry to get in: openid, without which the provider's userinfo cannot name the person.
REQUIRED_SCOPES = ["openid"]

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
# A write says destructive when any of its ways can write over, end, delete or send, whether or not it can be undone: a chat
# app may then ask the person first. WRITE is for a function whose every way only adds.
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
# Setting the same value twice changes nothing the second time.
SETTING = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=False)
# Changes, ends, deletes or sends one thing.
CHANGE = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=False)

# Every function's title and marks. One with a row in CARDS has its card's page too.
TITLES = {
    "whoami": ("Who am I", READ_ONLY),
    "list_exercises": ("List exercises", READ_ONLY),
    "log": ("Log an entry", WRITE),
    "guide": ("Guide", READ_ONLY),
    "set_goal": ("Set or change a goal", CHANGE),
    "get_progress": ("Get progress", READ_ONLY),
    "update_settings": ("Update settings", SETTING),
    "get_log": ("Get the log", READ_ONLY),
    "edit_entry": ("Edit an entry", CHANGE),
    "restore_entry": ("Restore an entry", CHANGE),
    "delete_entry": ("Delete an entry", CHANGE),
    "find_food": ("Find a food", READ_ONLY),
    "save_food": ("Save a food", SETTING),
    "get_trends": ("Get trends", READ_ONLY),
    "get_goals": ("Get goals", READ_ONLY),
    "import_entries": ("Import entries", WRITE),
    "set_look": ("Set the look", SETTING),
    "send_feedback": ("Send feedback", CHANGE),
    "save_routine": ("Save a routine", SETTING),
    "save_program": ("Save a program", SETTING),
    "get_routines": ("Get routines", READ_ONLY),
    "what_is_logged": ("What is logged", READ_ONLY),
    "get_data": ("Get data", READ_ONLY),
    "get_figures": ("Get figures", READ_ONLY),
}

# What each function needs the person's permission switch (claude_can) to be at least, in order. The switch has two
# settings, log and log_delete (models.CLAUDE_CAN): read is a need only, of the functions the read limit counts.
LEVELS = ("read", "log", "log_delete")
NEEDS = {
    "whoami": "read", "list_exercises": "read", "log": "log", "guide": "read",
    "get_progress": "read", "get_log": "read",
    "set_goal": "log", "update_settings": "log",
    "edit_entry": "log", "restore_entry": "log",
    "find_food": "read", "save_food": "log",
    "delete_entry": "log_delete",
    "get_trends": "read", "get_goals": "read",
    "import_entries": "log",
    "send_feedback": "log", "set_look": "log",
    "save_routine": "log", "save_program": "log", "get_routines": "read",
    "what_is_logged": "read", "get_data": "read",
}
# The read limit counts these together (services.common.check_reads): every function at the read level.
READ_FUNCTIONS = tuple(name for name, level in NEEDS.items() if level == "read")
# get_figures (Stage 10): a read beside those of NEEDS, which the Settings page lists.
FIGURES_READS = ("get_figures",)
ALL_READS = READ_FUNCTIONS + FIGURES_READS
# The reads whose answer goes out without its nulls (without_nulls), in the text and the structured copy alike. Each
# publishes its result as mcp_schemas.nulls_left_out gives it. In an edit's or a log's answer a null can mean cleared.
NULLS_LEFT_OUT = ("get_log",)
# The writes that take several entries in one call, as items (app/items.py).
WITH_ITEMS = ("log", "edit_entry", "restore_entry")
# The functions a chat app draws a card for: what works the card's figures out, of (account, function, answer, the time the call
# began), the page they are drawn on, and the sort of card, of which a person may want none (app/look.py). A delete has none: on
# most accounts it only gives a link.
CARDS: dict[str, tuple[Callable[..., dict | None], str, str]] = {
    "set_look": (cards.example, card_page.ADDRESS, "example"), "log": (cards.of, card_page.ADDRESS, "log"), "edit_entry": (cards.of, card_page.ADDRESS, "log"),
    "set_goal": (plan_cards.of, card_page.ADDRESS, "log"), "save_routine": (plan_cards.of, card_page.ADDRESS, "log"),
    "get_log": (lambda account, name, answer, began: read_cards.of(account, name, answer, began, (_READ.get() or {}).get("card") is not False), card_page.ADDRESS, "question"),
    "get_figures": (lambda account, _, answer, began: question_card.of(account, answer, *((_READ.get() or {}).get(name) for name in ("question", "show", "then", "card")), began),
                    card_page.ANSWER_ADDRESS, "question")}
# Each card's page, for the app that asks for its address: name, title, what it is, today's address, any older build's, the page.
CARD_PAGES = (
    ("logged", "The card for what was logged", "The page a chat app draws beside write_log's answer.",
     card_page.ADDRESS, card_page.OLDER, card_page.PAGE),
    ("answer", "The card for a question's answer", "The page a chat app draws beside get_figures' answer.",
     card_page.ANSWER_ADDRESS, card_page.ANSWER_OLDER, card_page.ANSWER_PAGE))


NOT_ALLOWED_MESSAGES = {"log": "This account lets the assistant read and log, not delete."}
# The one text in Spotter that sends a person to a page: only they can change what Claude may do.
NOT_ALLOWED_FIX = "The person can change what the assistant may do on the Settings page."
# A suspended account's answer to every call (owner-accounts.md, decision 14): its own code, so the owner can find these
# calls, and a fix that says there is nothing to retry, since the instructions say nothing of it. The owner's reason is
# never in it (decision 18).
SUSPENDED = STATUSES[1]
ACCOUNT_SUSPENDED = {"error": "account_suspended", "message": "This account is suspended.",
                     "fix": "Nothing to retry. Tell the person their account is suspended, and that they can still "
                            "export or delete their data on Spotter's Settings page."}
# The arguments of the call running, as the client sent them (SpotterServer.call_tool): what tried describes.
_SENT: ContextVar[dict | None] = ContextVar("spotter_sent_arguments", default=None)
# The same call as it was read (app/reading.py): names, places and words in Spotter's own
# (tidy), and, once the account is known, its days as dates and its bare numbers in the person's units (fill). The schema
# check, the note gate, the route and the work run on it. What was sent keeps the key's fingerprint and the call's row.
_READ: ContextVar[dict | None] = ContextVar("spotter_read_arguments", default=None)
_UNREAD: ContextVar[tuple] = ContextVar("spotter_unread_arguments", default=())  # what could not be read: refusals

# A write's own key (mcp_schemas.Key, KEY_DESCRIPTION): each write function takes key, and the wrapper reads it from
# the arguments as sent (_SENT), so a function declares it and never passes it on.

LOG_DAYS = (1, 14)  # what get_log takes; the service judges, the schema says it
# log's five kind words work too (log-and-guide.md, decision 52): log_shape.TABLE_WORDS maps each to its table word.
KIND_DESCRIPTION = "lift_session or lifts, bodyweight, measurement, food_entry or food, cardio_entry or cardio."
RESTORE_KIND_DESCRIPTION = (KIND_DESCRIPTION + " With undo_edit, saved_food too. Or routine or program, to bring back "
                            "a deleted one.")
# delete_entry takes a saved food (switch, ruling 1), a routine (routines, decision 11) and the program
# (routines-and-programs.md, decision 19)
DELETE_KIND_DESCRIPTION = KIND_DESCRIPTION + " Or saved_food, routine or program."
# restore_entry's kind takes a goal's undo (Stage 6), and the three plan writes and the delete and restore of a routine
# or the program take a revision.
PLAN_RESTORE_KIND = (" With undo_edit, goal, routine, program or exercise too: it undoes the last change. A goal's id comes "
                     "from set_goal or get_figures, with show goals.")
CLIMB_KIND = " Or climb."
TAKEN_KINDS = " Or taken or thing."
WORKS_KIND = " Or exercise."  # edit_entry's alone: no call deletes one, and restore_entry takes its undo
GOAL_REVISION = "With goal_id: the goal's revision, as set_goal or get_figures, with show goals, last gave it."
ROUTINE_REVISION = "When replacing a routine: its revision, as save_routine or get_routines last gave it."
PROGRAM_REVISION = "When replacing the program: its revision, as save_program or get_routines last gave it."
ENTRY_ID_DESCRIPTION = "The entry's id, from write_log or read_log, with the kind it came with."
RESTORE_ID_DESCRIPTION = (ENTRY_ID_DESCRIPTION + " A saved food's id comes from save_food or find_food, a routine's "
                          "from save_routine or get_routines, the program's from save_program or get_routines.")

CAN_AND_CANT_URI = "spotter://can-and-cant"
EXERCISES_URI = "spotter://exercises"

# Only these mean "the database is not there" (or too busy to answer: every pooled connection is in use, or
# a statement or lock wait ran past its limit, which psycopg raises as an OperationalError, or a transaction
# left idle past its limit, which psycopg raises as an InternalError). Any other error is a crash.
DATABASE_DOWN = (OperationalError, InterfaceError, InternalError, PoolTimeout, db.DatabaseNotConfigured)

# The MCP library logs at INFO on every call, and repeats a caller-chosen tool name when it refuses one.
# Its loggers (under "mcp") are held at WARNING: its warnings and errors still show.
LIBRARY_LOG_LEVEL = "WARNING"

LOOKUP_EVERY = 600.0  # seconds: userinfo is asked about one person at most this often
LOOKUP_MEMO_SIZE = 1024  # people remembered; the oldest is forgotten first
REFUSED_ROW_EVERY = 60.0  # seconds: a refused subject's calls write at most one row this often (decision 19)


def clock() -> float:
    """The memo's clock. Tests replace it."""
    return time.monotonic()


def _error(code: str, message: str, fix: str) -> dict:
    return {"error": code, "message": message, "fix": fix}


def internal_error(function: str) -> dict:
    return _error("internal_error", f"{short_list.said(function)} failed inside Spotter.",
                  "Retry once. If it fails again, tell the person Spotter had a problem.")


def database_unavailable() -> dict:
    return _error("database_unavailable", "Spotter cannot reach its database right now.",
                  "Wait a minute and retry. If it keeps failing, tell the person Spotter is down.")


class CancelledWeight(BaseModel):
    cancelled: Literal[True]
    summary: str


def _validate_write(function, model, result):
    if function == "log":
        special = (CancelledWeight if "cancelled" in result else EditEntryResult if "after" in result else
                   RESULTS["import_entries"] if "row_outcomes" in result else
                   several_logged() if "results" in result else None)
        if special is not None:
            model = shaped(special, True)
    model.model_validate(result)
    _json_text(result)


def several_logged() -> type[BaseModel]:
    """log's answer to items, and to the one yes for several weigh-ins."""
    from app import agent_text
    return with_worth_saying(with_next(with_ask_field(with_first_log(with_held(LoggedItemsResult, agent_text.HELD_WORDS), agent_text.FIRST_LOG_WORDS),
                                    agent_text.ASK_WORDS), agent_text.NEXT_STEP_WORDS), agent_text.WORTH_SAYING_WORDS)


def _json_text(result: dict) -> tuple[str, int]:
    """The result as compact JSON text, and its size in UTF-8 bytes. Raises when it cannot be sent as
    UTF-8 (a lone surrogate, say), so the caller can answer internal_error instead."""
    text = json.dumps(result, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return text, len(text.encode("utf-8"))


def without_nulls(answer):
    """The answer without the fields that hold null, at every depth. A list keeps its length, and an empty one stays."""
    if isinstance(answer, dict):
        return {name: without_nulls(value) for name, value in answer.items() if value is not None}
    return [without_nulls(value) for value in answer] if isinstance(answer, list) else answer


def level_of(claude_can) -> str:
    """The switch's level: one of the two settings (models.CLAUDE_CAN). Anything else counts as the lower, log,
    which never lets a delete through."""
    return claude_can if claude_can in CLAUDE_CAN else "log"


def not_allowed(function: str, claude_can) -> dict | None:
    """None when the switch allows this function; else the not_allowed answer. A function missing
    from NEEDS counts as needing the most: log refuses it. The server does not start with one (build_server)."""
    have = level_of(claude_can)
    need = "read" if function in FIGURES_READS else NEEDS.get(function, LEVELS[-1])
    if LEVELS.index(have) >= LEVELS.index(need):
        return None
    return {**_error("not_allowed", NOT_ALLOWED_MESSAGES[have], NOT_ALLOWED_FIX),
            "links": {"settings": links.page("settings")}}


# delete_entry's check of the switch again, on the locked row (contract hardening.md, D1): the service hands the row's
# claude_can to it after the lock, so a switch turned to log while the call waited refuses it in these same words.
DELETE_CHECK = functools.partial(not_allowed, "delete_entry")


def _claim(claims: dict, key: str) -> str | None:
    value = claims.get(key)
    return value if isinstance(value, str) else None


class LookupMemo:
    """When userinfo was last asked about each subject, so a person whose token cannot be looked up
    does not cost a network call on every function. Bounded: the oldest entry goes first."""

    def __init__(self, every: float = LOOKUP_EVERY, size: int = LOOKUP_MEMO_SIZE) -> None:
        self.every = every
        self.size = size
        self._asked: OrderedDict[str, float] = OrderedDict()

    def should_ask(self, subject: str) -> bool:
        """True, and the attempt is remembered, unless this subject was asked about within the window."""
        now = clock()
        last = self._asked.get(subject)
        if last is not None and now - last < self.every:
            return False
        self._asked[subject] = now
        self._asked.move_to_end(subject)
        while len(self._asked) > self.size:
            self._asked.popitem(last=False)
        return True


# ---------------------------------------------------------------- a call that does not fit its function

# How an item of a list is named in a refusal, as the services name it: "Set 1", "Entry 2", "Lift 1", "Row 3, set 2".
ITEM_WORDS = {"sets": "set", "set_details": "set_details row", "entries": "entry", "lifts": "lift", "rows": "row", "parts": "part", "items": "item",
              "blocks": "block", "days": "day", "queries": "query"}  # save_program's blocks and their days: "Block 1, day 2"
# An unknown key in an item (decision 2): the services' own words, by the list it was sent in. Each is
# (what the item is, the fix, NEAR_MISSES' row). The import's rows allow any key: its service refuses one.
# A list whose items are another model in one function is named by (function, list): the sets of log's lifts, checked
# under their routed name log_lifts (log_work), are LogSetIn (exercise-list.md R3), every other function's sets SetIn.
# log's parts are in SAID_FIELDS; its details are an open object, which route checks by the kind.
ITEM_FIELDS = {
    "sets": ("a set", f"Use: {', '.join(SetIn.model_fields)}.", "set"),
    ("log_lifts", "sets"): ("a set", f"Use: {', '.join(LogSetIn.model_fields)}.", "set"),
    "lifts": ("a lift", f"Use: {routines.LIFT_FIELDS_TEXT}.", "lift"),
    "items": ("a meal's item", f"Use: {', '.join(food.ITEM_FIELDS)}.", "item"),  # save_food's (macros-and-asking.md)
    # save_program's (routines-and-programs.md): a block, and a day inside one, named by the list the key was sent in
    "blocks": ("a block", f"Use: {', '.join(ProgramBlockIn.model_fields)}.", "block"),
    "days": ("a day", f"Use: {', '.join(ProgramDayIn.model_fields)}.", "day"),
    "queries": ("a query", f"Use: {', '.join(context_queries.FIELDS)}.", "query"),  # get_data's, an open object
}


# A set of edit_entry's and a part of log's take a number with no unit, and a part the number of its set too.
SAID_FIELDS = {
    **{("edit_entry", listed): ("a set", lambda: f"Use: {', '.join(set_said().model_fields)}.", "set")
       for listed in ("sets", "set_details")},
    ("log", "parts"): ("a part", lambda: f"Use: {', '.join(part_said().model_fields)}.", "part"),
}


# What may be said beside the numbers (shapes.DETAILS): the type of a row's value, by how it is kept, and each name's field.
SAID_TYPES = {shapes.AMOUNT: {"type": "number"}, shapes.FLAG: {"type": "boolean"}, shapes.CHOICE: {"type": "string"},
              shapes.LABEL: {"type": "array", "items": {"type": "string"}}}


def _told_fields() -> dict[str, tuple[dict, str]]:
    """{a name something is said of a set by: (its type, the row's own words)}, for mcp_schemas.with_told."""
    return {way.name if way else row.name: (SAID_TYPES[row.kept], f"{row.meaning[:1].upper()}{row.meaning[1:]}.")
            for row, way in shapes.detail_names(log_shape.SET).values()}


@functools.cache
def part_said() -> type[BaseModel]:
    """A part of log's: what may be said of a set beside its numbers is taken in it, two of it named."""
    from app import agent_text
    return with_told(with_said(NumberedPartIn, weight=agent_text.WEIGHT_WORDS, distance=agent_text.DISTANCE_WORDS),
                     _told_fields(), agent_text.TOLD_IN_LOG)


@functools.cache
def set_said() -> type[BaseModel]:
    """A set of edit_entry's: which set it is, and what may be said of it, as in a part."""
    from app import agent_text
    return with_told(with_said(SetIn, weight=agent_text.SET_WEIGHT_WORDS), _told_fields(), numbered=agent_text.WHICH_SET)


# What was said of a whole entry, in an edit: of the names guide gives, the amount that is of more than one kind is shown.
SaidOfWhole = Annotated[dict[str, Any] | None, WithJsonSchema({"anyOf": [{"type": "object", "properties": {
    row.name: {**SAID_TYPES[row.kept], "description": f"{row.label}."} for row in shapes.DETAILS
    if row.kept == shapes.AMOUNT and len(row.of) > 1}}]})]


def item_fields(function: str, inner) -> tuple[str, str, str] | None:
    """The row for an item of the list inner, SAID_FIELDS' or ITEM_FIELDS', or None. A food entry's fields are the
    service's to say (food.entry_fields)."""
    if (function, inner) in SAID_FIELDS:
        what, fix, row = SAID_FIELDS[function, inner]
        return what, fix(), row
    if inner == "entries":
        return ("a food entry", f"Use: {', '.join(food.entry_fields())}. source is decided by the server.", "entry")
    return ITEM_FIELDS.get((function, inner)) or ITEM_FIELDS.get(inner)


# What each published type takes, in a refusal's words: (message, fix).
TYPE_WORDS = {
    "number": ("{at}{field} must be a number, not {sent}.", "Give {field}{on} as a number{range}."),
    "integer": ("{at}{field} must be a whole number, not {sent}.", "Give {field}{on} as a whole number{range}."),
    "boolean": ("{at}{field} must be true or false, not {sent}.", "Send {field} as true or false, or leave it out."),
    "string": ("{at}{field} must be text, not {sent}.", "Give {field}{on} as text."),
    "array": ("{at}{field} must be a list, not {sent}.", "Send {field} as a list."),
}
TYPE_AS = {"number": "a number", "integer": "a whole number", "boolean": "true or false", "string": "text",
           "array": "a list", "object": "an object of named fields"}
RANGE_ERRORS = ("greater_than_equal", "less_than_equal", "greater_than", "less_than")
LENGTH_ERRORS = ("too_short", "too_long")


def _node(schema: dict, node: dict | None) -> dict | None:
    """A schema node with its $ref followed and a nullable anyOf reduced to its one other type."""
    for _ in range(4):
        if not isinstance(node, dict):
            return None
        if "$ref" in node:
            node = schema.get("$defs", {}).get(node["$ref"].rsplit("/", 1)[-1])
            continue
        options = [o for o in node.get("anyOf", []) if o.get("type") != "null"]
        if len(options) == 1:
            node = {**{k: v for k, v in node.items() if k != "anyOf"}, **options[0]}
            continue
        return node
    return node


def _types(schema: dict, node: dict | None) -> list[dict]:
    """Each type a field's schema node takes, null aside, in the order it lists them: one, for most."""
    node = _node(schema, node)
    if node is None:
        return []
    several = [_node(schema, o) or {} for o in node.get("anyOf", []) if o.get("type") != "null"]
    return several or [node]


def _inside(schema: dict, types: list[dict], part) -> list[dict]:
    """The types of the item or the named field that part is, in whichever of a node's types holds one."""
    held = [t.get("items") if isinstance(part, int) else t.get("properties", {}).get(part) for t in types]
    return next((_types(schema, node) for node in held if node is not None), [])


def _schema_at(schema: dict, loc: tuple) -> dict | None:
    """The published schema of the field at loc, its $ref followed; None where the schema names no such field. Of a
    field of several types, the first one listed: what its refusal asks for."""
    types = _types(schema, schema)
    for part in loc:
        types = _inside(schema, types, part)
    return types[0] if types else None


def _once_a_field(schema: dict, errors: list[dict]) -> list[dict]:
    """The failures, one for each field, each at the field's own place. Of a field of several types the library gives
    one failure a type, with its own name for the type in the place: that name is left out here. Where the value had
    the shape of one of the types and a field inside it is wrong, the one inside is said."""
    found: dict[tuple, dict] = {}
    for err in errors:
        types, place, named = _types(schema, schema), [], False
        for part in err.get("loc") or ():
            if len(types) > 1 and not named:  # the library's name for one of the types
                named = True
                continue
            types, named = _inside(schema, types, part), False
            place.append(part)
        found.setdefault(tuple(place), {**err, "loc": tuple(place)})
    return [err for place, err in found.items()
            if not any(len(other) > len(place) and other[:len(place)] == place for other in found)]


def _sent_at(arguments, loc: tuple, fallback):
    """The value at loc, as the client sent it (the library pre-parses list and object text); else fallback."""
    value = arguments
    for part in loc:
        if isinstance(part, int) and isinstance(value, list) and 0 <= part < len(value):
            value = value[part]
        elif isinstance(part, str) and isinstance(value, dict) and part in value:
            value = value[part]
        else:
            return fallback
    return value


def _shown(value) -> str:
    """A refused value as JSON writes it, cut by rules.quote, in single quotes when it is text: true, [1], {}, '12abc'."""
    if isinstance(value, str):
        return f"'{rules.quote(value)}'"
    try:
        text = json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        text = repr(value)
    return rules.quote(text)


def _place(loc: tuple) -> tuple[str, list]:
    """(where, the loc left): the items named on the way, as the services name them ("Row 3, set 2"), and the rest."""
    names, rest, i = [], list(loc), 0
    while i + 1 < len(rest) and isinstance(rest[i], str) and isinstance(rest[i + 1], int) and rest[i] in ITEM_WORDS:
        names.append(f"{ITEM_WORDS[rest[i]]} {rest[i + 1] + 1}")
        i += 2
    where = ", ".join(names)
    return where[:1].upper() + where[1:], rest[i:]


def _near(where: str, key: str, taken) -> str:
    """The sentence after an unknown key's fix (decision 3): NEAR_MISSES' row, else the nearest field by spelling."""
    sentence = NEAR_MISSES.get(where, {}).get(key)
    if sentence:
        return " " + sentence
    close = difflib.get_close_matches(key, list(taken), n=1, cutoff=NEAR_CUTOFF) if len(key) <= rules.NAME_MAX else []
    return f" The nearest field is {close[0]}." if close else ""


def key_shown(key) -> str:
    """A key as a message names it: a control or format character as its escape (a newline as \\n), cut by
    rules.quote."""
    text = str(key)
    return rules.quote("".join(repr(ch)[1:-1] if unicodedata.category(ch)[0] == "C" else ch for ch in text))


def said_twice(field: str) -> dict:
    """invalid_field for an input sent beside the others and in details, with two values."""
    shown = key_shown(field)
    return rules.error("invalid_field", f"{shown} is sent twice, in details and beside it, with two values.",
                       f"Send {shown} once.", field=shown)


def unknown_key(function: str, key: str, taken) -> dict:
    """invalid_field for a key a function does not take, at its top level (decision 2)."""
    name = short_list.said(function)
    takes = f"{name} takes: {', '.join(taken)}." if taken else f"{name} takes no fields: send none."
    return rules.error("invalid_field", f"'{key_shown(key)}' is not a field of {name}.",
                       takes + _near(function, key, taken))


def _problem(function: str, schema: dict, arguments: dict, err: dict) -> dict:
    """One pydantic failure, in Spotter's words (decision 11's table)."""
    loc = tuple(err.get("loc") or ())
    where, rest = _place(loc)
    kind = err.get("type")
    sent = _sent_at(arguments, loc, err.get("input"))
    at = f"{where}: " if where else ""
    on = f" on {where.lower()}" if where else ""
    inner = loc[-3] if len(loc) >= 3 and isinstance(loc[-2], int) else loc[0] if loc else None  # the list it was in
    item = item_fields(function, inner) if loc else None
    if kind == "extra_forbidden" and len(loc) >= 2 and item:
        what, fix, row = item
        key = str(loc[-1])
        taken = (_schema_at(schema, loc[:-1]) or {}).get("properties", {})
        return rules.error("invalid_field", f"{at}'{key_shown(key)}' is not a field of {what}.",
                           fix + _near(row, key, taken))
    if kind == "extra_forbidden":  # a forbidding object with no words of its own: named as at the top
        key = str(loc[-1]) if loc else ""
        taken = (_schema_at(schema, loc[:-1]) or {}).get("properties", {})
        return rules.error("invalid_field", f"{at}'{key_shown(key)}' is not a field of {short_list.said(function)}.",
                           f"Use: {', '.join(taken)}.")
    node = _schema_at(schema, loc) or {}
    whole = _node(schema, schema.get("properties", {}).get(loc[0])) if loc else None
    if not rest or isinstance(rest[-1], int):  # an item itself, or an item of a list of plain values
        if node.get("type") == "object" or not rest:
            taken = ", ".join(node.get("properties", {}))
            return rules.error("invalid_field", f"{at}it must be an object of named fields.",
                               f"Send each item with its named fields: {taken}." if taken or not item else
                               f"Send each item as an object of named fields. {item[1]}")
        field = f"{rest[-2]} item {rest[-1] + 1}" if len(rest) >= 2 else str(rest[-1])
    else:
        field = str(rest[-1])
    if kind == "missing":
        return rules.error("missing_field", f"{at}{field} is missing.", f"Give {field}{on}.")
    top = schema.get("properties", {}).get(loc[0], {}) if loc else {}
    lo = node.get("minimum", top.get("minimum"))
    hi = node.get("maximum", top.get("maximum"))
    span = rules.span(lo, hi, "count") if lo is not None and hi is not None else ""
    if kind in RANGE_ERRORS and lo is not None and hi is not None:
        return rules.error("invalid_field", f"{at}{field} {_shown(sent)} is outside {span}.",
                           f"Give {field}{on} from {span}.")
    if kind in LENGTH_ERRORS and whole is not None and "minItems" in whole and "maxItems" in whole:
        n = len(sent) if isinstance(sent, list | dict | str) else err.get("ctx", {}).get("actual_length", 0)
        lo_n, hi_n = whole["minItems"], whole["maxItems"]
        return rules.error("invalid_field", f"{field} holds {n} item{'' if n == 1 else 's'}: it takes {lo_n} to "
                                            f"{hi_n}.", f"Send {lo_n} to {hi_n} items in {field}.")
    shape = node.get("type")
    ranged = f", from {span}" if lo is not None and hi is not None else ""
    if shape in TYPE_WORDS:
        message, fix = TYPE_WORDS[shape]
        return rules.error("invalid_field", message.format(at=at, field=field, sent=rules.repeated(field, sent, _shown(sent))),
                           fix.format(field=field, on=on, range=ranged))
    taken = TYPE_AS.get(shape, "what its page says")
    return rules.error("invalid_field", f"{at}{field} {_shown(sent)} is not what {field} takes.",
                       f"Give {field}{on} as {taken}.")


def schema_refusal(function: str, schema: dict, arguments: dict, unknown: list,
                   failure: ValidationError | None) -> dict:
    """The one refusal for a call that does not fit its function: the unknown top-level keys, then the schema
    failures, as one answer (rules.combine). Security part 2, D8: at most imports.PROBLEMS_SHOWN problems, the
    unknown names and the schema failures together, so a long list of the wrong type gives a short answer."""
    taken = list(schema.get("properties", {}))
    shown = imports.PROBLEMS_SHOWN
    problems = [unknown_key(function, key, taken) for key in unknown[:shown]]
    errors = _once_a_field(schema, failure.errors()) if failure is not None and len(problems) < shown else []
    problems += [_problem(function, schema, arguments, err) for err in errors[:shown - len(problems)]]
    return rules.combine(problems)


# An input a function needs unless one of some others is sent. Its schema cannot say that, so it is told here.
NEEDED_UNLESS = {"get_figures": ("show", ("question", "about"))}


def blank(value) -> bool:
    """A value that says nothing, a text of spaces too."""
    return reading.nothing(value.strip() if isinstance(value, str) else value)


def lacks(tool, arguments: dict) -> list[str]:
    """What a call needs and does not hold: what its schema requires, or NEEDED_UNLESS'."""
    needs = list(tool.parameters.get("required", []))
    name, others = NEEDED_UNLESS.get(tool.name, (None, ()))
    if name and all(blank(arguments.get(other)) for other in others):
        needs.append(name)
    return [need for need in needs if arguments.get(need) is None]


def _with_missing(failure: ValidationError | None, missing: list[str], arguments: dict) -> ValidationError | None:
    """A schema failure with the fields NEEDED_UNLESS asks for, each as a required one would be told."""
    told = failure.errors() if failure is not None else []
    missing = [name for name in missing if not any(err["loc"][:1] == (name,) for err in told)]
    if not missing:
        return failure
    return ValidationError.from_exception_data("arguments", [
        *({"type": "missing", "loc": (name,), "input": arguments} for name in missing),
        *({key: err[key] for key in ("type", "loc", "input", "ctx") if key in err} for err in told)])


def misfit(tool, arguments: dict) -> tuple[list, ValidationError | None] | None:
    """(the unknown top-level keys, the schema failure) of a call, or None when it fits its function."""
    unknown = [key for key in arguments if key not in tool.parameters.get("properties", {})]
    try:
        tool.fn_metadata.validate_arguments(arguments)
        failure = None
    except ValidationError as exc:
        failure = exc
    if tool.name in NEEDED_UNLESS:
        failure = _with_missing(failure, lacks(tool, arguments), arguments)
    return (unknown, failure) if unknown or failure is not None else None


def read_arguments(model: type[BaseModel], arguments: dict) -> BaseModel:
    """The arguments as an argument model (mcp_schemas.LOG_ARGUMENTS) reads them, as the library reads a registered
    function's: a list or an object sent as JSON text is parsed first, by the library's own pre_parse_json, and a key
    the model does not take is left out, as the library's own model ignores it (misfit_model names it). Raises
    ValidationError."""
    parsed = FuncMetadata.model_construct(arg_model=model).pre_parse_json(arguments)
    taken = {field.alias or name for name, field in model.model_fields.items()}
    return model.model_validate({key: value for key, value in parsed.items() if key in taken})


def misfit_model(model: type[BaseModel], arguments: dict) -> tuple[list, ValidationError | None] | None:
    """misfit's form for an argument model in place of a registered function: (the unknown top-level keys, the schema
    failure) of the arguments, or None when they fit. The same answer misfit gave for the function the model is of
    while it was registered; schema_refusal takes it with model.model_json_schema(), which equals the input schema
    that function published."""
    taken = model.model_json_schema().get("properties", {})
    unknown = [key for key in arguments if key not in taken]
    try:
        read_arguments(model, arguments)
        failure = None
    except ValidationError as exc:
        failure = exc
    return (unknown, failure) if unknown or failure is not None else None


def as_sent(tool, arguments: dict) -> dict:
    """A call without its nulls (reading.without_nulls), before any other rule reads it. Where
    a null means something is said once a function: edit_entry's fields that one clears (EDIT_CLEARED, NOTE_CLEARED),
    and any other's nullable argument whose default is NOT_SENT."""
    schema = tool.parameters
    named = schema.get("properties", {})
    shapes = [named, *(shape.get("properties", {}) for shape in schema.get("$defs", {}).values())]  # its own, and its parts'
    holders = {name for shape in shapes for name, node in shape.items()
               if (_node(schema, node) or {}).get("type") in ("array", "object")}
    marked = tuple(name for name, field in tool.fn_metadata.arg_model.model_fields.items()
                   if field.default_factory is not None and field.default_factory() is NOT_SENT
                   and {"type": "null"} in named.get(name, {}).get("anyOf", ()))

    def clears(kind) -> tuple:
        if tool.name != "edit_entry":
            return marked
        # What is said of the whole entry, but for a name it publishes, which is the entry's own.
        return (*cleared_by_null(kind), *(name for name in reading.said_of("edit_entry", kind) if name not in named))

    try:
        return reading.without_nulls(tool.name, arguments, clears, holders | set(reading.LISTED_AS))
    except RecursionError:  # nested past any field Spotter has: left as sent, for the rules after this to refuse
        return arguments


def _less_nothing(function: str, schema: dict, node: dict | None, value, call: dict, takes: tuple | None = None):
    """A value of a call without the fields that are not taken there and that hold nothing (reading.nothing), through every
    list and object its published schema names fields of. takes: the fields that are, when the schema names more. A false
    sent to update_settings holds something, a setting turned off, and an edit's null can: each stays, and is refused."""
    node = _node(schema, node) or {}
    named = node.get("properties")
    if isinstance(value, list) and "items" in node:
        return [_less_nothing(function, schema, node["items"], one, one if isinstance(one, dict) else {}) for one in value]
    if not isinstance(value, dict) or named is None:
        return value

    def kept(name, one) -> bool:
        if name in (named if takes is None else takes) or not reading.nothing(one):
            return True
        # A false says something of a set, and in an edit so does a null or a blank: it clears.
        clears = function == "edit_entry" or function == "log" and one is False
        if clears and reading.key(name) in reading.SAID_OF_A_SET:
            return True
        if one is False and function == "update_settings":  # off is what the person asked: never dropped in silence
            return True
        # An edit's null clears a field: under another name of one it may be meant to, so it stays, and is refused.
        return function == "edit_entry" and reading.named_otherwise(function, call, name)

    own = reading.details_of(call.get("kind")) if function == "log" else None  # details lists every kind's fields
    return {name: _less_nothing(function, schema, named.get(name), one, call, own if name == "details" else None)
            for name, one in value.items() if kept(name, one)}


def _figures_meant(sent: dict, takes) -> dict:
    """A call of get_figures by what it says: a period under another name is over, and by, beside one name with none of its
    own, is the rest of that name. A call that holds two of one thing goes on as it was."""
    out = dict(sent)
    [names] = reading.NAMES["figures"]
    periods = [name for name in names if name in out and name not in takes and isinstance(out[name], str)]
    if len(periods) == 1 and all(reading.nothing(out.get(name)) for name in ("over", "from_date", "to_date")):
        [name], said = periods, out.pop(periods[0])
        out["over"] = f"{name} {said}" if name in ("since", "last") else said
    by = out.get("by")
    if "by" not in takes and isinstance(by, str) and by.strip():
        held = [name for name in out if name not in takes and name != "by"]
        name = "show" if not reading.nothing(out.get("show")) else held[0] if len(held) == 1 else None
        show = out.get(name) if name else None
        show = show[0] if isinstance(show, list) and len(show) == 1 else show
        if isinstance(show, str) and " by " not in f" {show} ":
            out[name] = f"{show} by {by.strip().removeprefix('by ')}"
            del out["by"]
    return out


def as_meant(tool, read: dict) -> dict:
    """A call, as tidy left it, by what the function publishes: a field it does not take that
    holds nothing is left out; and a read that needs one field, sent without it and with one field it does not take, a
    text or a list of texts, has that one as the field it needs. Any other call goes on as it was."""
    schema = tool.parameters
    out = _less_nothing(tool.name, schema, schema, read, read)
    if tool.name in FIGURES_READS:
        out = _figures_meant(out, schema.get("properties", {}))
    needs = [*schema.get("required", []), *([NEEDED_UNLESS[tool.name][0]] if tool.name in NEEDED_UNLESS and lacks(tool, out) else [])]
    unknown = [name for name in out if name not in schema.get("properties", {})]
    if tool.name not in ALL_READS or len(needs) != 1 or len(unknown) != 1 or not reading.nothing(out.get(needs[0])):
        return out
    said = out[unknown[0]]
    texts = said if isinstance(said, list) else [said]
    if not texts or not all(isinstance(text, str) and text.strip() for text in texts):
        return out
    meant = {**{name: one for name, one in out.items() if name != unknown[0]}, needs[0]: said}
    return meant if misfit(tool, meant) is None else out


def as_shown(name: str, schema: dict) -> dict:
    """A function's inputs as the list an app reads is made from them: log's with every field of every kind, the others' as they are."""
    from app import agent_text  # here: it reads this module
    return agent_text.every_kind(schema) if name == "log" else schema


class SpotterServer(MCPServer):
    """MCPServer whose metadata advertises SCOPES while tokens need only REQUIRED_SCOPES.

    mcp 2.3.0 feeds one setting, required_scopes, to both the scope check and the metadata's
    scopes_supported. So the app is built as usual, with REQUIRED_SCOPES, and its one metadata route is
    swapped for the library's own, built with SCOPES. Nothing of the route is written here.
    """

    def streamable_http_app(self, **kwargs) -> Starlette:
        app = super().streamable_http_app(**kwargs)
        auth = self.settings.auth
        path = urlparse(str(build_resource_metadata_url(auth.resource_server_url))).path
        found = [i for i, r in enumerate(app.router.routes) if isinstance(r, Route) and r.path == path]
        routes = create_protected_resource_routes(
            resource_url=auth.resource_server_url,
            authorization_servers=[auth.issuer_url],
            scopes_supported=SCOPES,
        )
        if len(found) != 1 or len(routes) != 1:  # the library changed shape: fail at start, not silently
            raise RuntimeError(f"expected one metadata route at {path}, found {len(found)}")
        app.router.routes[found[0]] = routes[0]
        return app

    wrapper: "Wrapper | None" = None  # build_server sets it: a schema refusal runs through it

    async def list_tools(self) -> list:
        """What an app reads at the start: the short list (short_list.listing), made from the functions as registered, less the
        card of each that this person wants no card of. With no slot free the list goes out as it is."""
        tools, admission = await super().list_tools(), self.wrapper and self.wrapper.admission
        if admission and self.wrapper.cards and await admission.slot(key := slot_key()):
            try:
                off = await anyio.to_thread.run_sync(cards_unwanted, key[1])
            finally:
                admission.free(key)
            tools = [tool.model_copy(update={"meta": None}) if tool.name in CARDS and CARDS[tool.name][2] in off else tool for tool in tools]
        return short_list.listing([tool.model_copy(update={"input_schema": as_shown(tool.name, tool.input_schema)}) for tool in tools])

    async def call_tool(self, name: str, arguments: dict[str, Any], context=None):
        """The library's call, with the arguments as sent held for the wrapper (tried) while it runs. A call that
        does not fit its function (misfit) is Spotter's refusal instead, through the wrapper; its words are built in
        the work, so a fault in them is internal_error with a row. An unknown function is the library's.

        D2: the call's slot first, keyed on the token's subject, before the schema check and before the gate reads
        anything: with none free after the wait, database_unavailable, and no row is written (the refusal is counted
        in memory). The wrapper is told the slot is held, so a call takes one slot.

        D14: an error of the library's unexpected-error class, or one raised by these steps before the wrapper, is
        the existing internal_error, its type and frames logged, never its text."""
        wrapper, asked, name = self.wrapper, name, short_list.registered(name)
        if wrapper is None:
            return await super().call_tool(name, arguments, context)
        if wrapper.admission is None:
            raise LookupError(name)  # built with no Admission: a wiring fault, never a fresh one
        try:
            if short_list.shows_only_items(asked):
                arguments = items.one_alone(arguments)
            return await self._slotted(wrapper.admission, name, arguments, context)
        except (MCPError, ToolError) as exc:
            if not isinstance(exc, UnexpectedToolError):
                raise  # the library's own answers, "Unknown tool" among them, stay
            crashed = exc
        except Exception as exc:  # noqa: BLE001 - Spotter's own steps before the wrapper
            crashed = exc
        log.error("MCP %s crashed before its work: %s", name, calllog.crash_text(crashed))
        return _plain(internal_error(name))

    async def _slotted(self, admission: common.Admission, name: str, arguments: dict[str, Any], context=None):
        key = slot_key()
        if not await admission.slot(key):
            admission.refused_slot("mcp")
            return _plain(database_unavailable())
        holding = _SLOT.set(key)
        try:
            return await self._spotter_call_tool(name, arguments, context)
        finally:
            _SLOT.reset(holding)
            admission.free(key)

    async def _spotter_call_tool(self, name: str, arguments: dict[str, Any], context=None):
        tool = self._tool_manager.get_tool(name)
        arguments, twice = short_list.sent(name, tool.parameters if tool else {}, arguments)
        held, called_by = _SENT.set(arguments), calllog.CALLED_BY.set(_called_by(context))
        was_read, was_unread = _READ.set(arguments), _UNREAD.set(())
        try:
            if tool is None:
                return await super().call_tool(name, arguments, context)  # the library's own answer
            read = await anyio.to_thread.run_sync(as_sent, tool, arguments)
            tidied = await anyio.to_thread.run_sync(reading.tidy, name, read)
            read, unread = await anyio.to_thread.run_sync(as_meant, tool, tidied.arguments), (
                *(said_twice(field) for field in twice), *tidied.problems)
            rest = of_the_rest(name, read, unread)
            _READ.set(read)
            _UNREAD.set(tuple(p for p in unread if p not in rest))
            # D8: the schema check runs in a worker thread, so a very long list never holds the event loop.
            found = await anyio.to_thread.run_sync(misfit, tool, read)
            if rest or (unread and found is not None):
                # What could not be read, and every name the function does not take. What is left of an unread value
                # would fail its type too: said once.
                unknown = found[0] if found is not None else []

                def refusal(account):
                    taken = list(tool.parameters.get("properties", {}))
                    problems = [*unread_refused(account, unread, rest), *(unknown_key(name, key, taken) for key in unknown)]
                    return rules.combine(problems[:imports.PROBLEMS_SHOWN]) or schema_refusal(
                        name, tool.parameters, read, *found)

                return await self.wrapper.call(name, BaseModel, refusal, refusal=True)
            if found is not None:
                unknown, failure = found

                def refusal(_account):
                    return schema_refusal(name, tool.parameters, read, unknown, failure)

                return await self.wrapper.call(name, BaseModel, refusal, refusal=True)
            return await super().call_tool(name, read, context)
        finally:
            _UNREAD.reset(was_unread)
            _READ.reset(was_read)
            calllog.CALLED_BY.reset(called_by)
            _SENT.reset(held)


def _called_by(context) -> str | None:
    """The app a call came from (calllog.app_name). Every call stands alone here (main: stateless_http), so what an app says of
    itself at initialize is gone by its first call: the connection has a name only where the call itself carries one, as
    the protocol has it from 2026-07-28. The User-Agent comes with every request."""
    if context is None:
        return None
    said = context.session.client_params
    return calllog.app_name(said and said.client_info.name, (context.headers or {}).get("user-agent"))


# D2: the slot the call holds, set by SpotterServer.call_tool for the call's life: Wrapper.call takes none of its own.
_SLOT: ContextVar = ContextVar("spotter_slot", default=None)


def slot_key() -> tuple:
    """The call's slot key (D2): the MCP door and the token's subject, as the token gives it. No read."""
    token = get_access_token()
    return "mcp", token.subject if token is not None else None


def _plain(result: dict) -> CallToolResult:
    """An error answer sent as it is, with no row: a slot refusal (D2) or a crash before the wrapper (D14)."""
    text, _ = _json_text(result)
    return CallToolResult(content=[TextContent(type="text", text=text)], structured_content=result, is_error=True)


# D6: what the MCP gate requires of an account (gate): active, no delete started, every box.
MCP_NEEDS = common.Needs(True, True, consent.BOXES)
# D3: the reads with a limit of their own (common.READ_LIMIT), counted in memory by the wrapper before the call's row.
LOOKUP_LIMITED = ("find_food",)


def consent_required() -> dict:
    """The answer to a call from a person with no account, an account being deleted, or an account without all three
    yeses at the current version (consent-and-policy.md, decision 10): the link to the choices page."""
    return _error("consent_required", "Spotter needs the person's choices first.",
                  "Before Spotter can be used here, the person signs in and makes their choices on this page: "
                  f"{links.page('consent')}. Give them the link.")


def gate(subject: str | None) -> User | None:
    """The caller's user row when the call may go on, else None (consent-and-policy.md, K3). Finds, never makes and
    never refreshes. No row, or a delete started: None. Suspended: the row, so the call meets the suspended answer as
    before, with its row. Not all three boxes given at the current version: None. Runs in a worker thread."""
    user = users.find_user(subject)
    if user is None or user.delete_started_at is not None:
        return None
    if user.status == SUSPENDED or consent.can_share(user):
        return user
    return None


def cards_unwanted(subject: str | None) -> frozenset[str]:
    """The sorts of card to leave off the list this person is given: none for one whose calls are refused, whose choices are not an app's
    to know. It never raises: the list then goes out as it is. Runs in a worker thread."""
    try:
        user = gate(subject)
        return frozenset() if user is None or user.status == SUSPENDED else looks.none_of(user.id)
    except Exception as err:  # noqa: BLE001 - a list with every card is still a list
        log.error("A look could not be read: %s.", calllog.crash_text(err))
        return frozenset()


def may_hold_notes(function: str) -> bool:
    """Whether an answer of this function can hold a private note: it takes context true, or it has a note call of its
    own (memory.gate_for), or it gives a plan (bears_on.beside_a_plan)."""
    return function in (*CONTEXT_READS, "get_routines") or memory.gate_for(function, {"kind": "context", "area": "context"}) is not None


def closed_now(function: str, subject: str | None, account_id: int, before: dict | None) -> dict | None:
    """The one check at both ends of a call: None when its answer may leave, else the
    refusal that holds now, in the door's own words and order: suspended, the choices missing, not allowed. before:
    weight.shared_authority as the call began. A change that closes nothing to this function (a delete setting during
    a read) keeps nothing back, but for two. A yes taken back during the call withholds the answer even when it was
    given again since. And a change of the note choices withholds an answer that may hold notes. Runs in a worker
    thread."""
    now = weight.shared_authority(account_id)
    if now is not None and now == before:
        return None
    found = gate(subject)
    if found is None or found.id != account_id:
        return consent_required()
    if found.status == SUSPENDED:
        return {**ACCOUNT_SUSPENDED}
    if now is None or before is None or now["consent"] != before["consent"]:
        return consent_required()
    refused = not_allowed(function, found.claude_can)
    if refused is None and now.get("notes") != before.get("notes") and may_hold_notes(function):
        refused = consent_required()
    return refused


ALREADY_DONE = "What this call asked for was already done, so do not send it again."


PART_DONE = "Only part of what this call asked for was done: read what was saved before you send anything again."


def withheld(refused: dict, answer: dict | None) -> CallToolResult:
    """A refusal in place of an answer the work had ready. answer: a write's own answer (calllog.did). What it wrote
    stands, so the refusal says so and asks for no retry; an answer that only asks for the person's yes wrote nothing,
    and the refusal says no more than that."""
    did = calllog.did(answer)
    if did & {"written", "duplicate"}:
        said = PART_DONE if did & {"waiting", "preview"} else ALREADY_DONE
        refused = {**refused, "message": f"{refused['message']} {said}"}
        if refused["error"] == "database_unavailable":
            refused["fix"] = "Wait a minute, then read what was saved. If it keeps failing, tell the person Spotter is down."
    return _plain(refused)


class Wrapper:
    """Runs one function call from start to call-log row. See the module notes for the order."""

    def __init__(self, userinfo: UserinfoClient, admission: common.Admission | None = None) -> None:
        self.userinfo = userinfo
        self.admission = admission  # create_app's one Admission; a call with none raises (Wrapper.call)
        self.memo = LookupMemo()
        # A refused subject's row: at most one a minute each (consent-and-policy.md, decision 19). One per built app.
        self.refused = LookupMemo(every=REFUSED_ROW_EVERY)
        self.cards = False  # Settings.cards, set by build_server

    async def _account(self, token: AccessToken | None, user: User) -> User:
        """The caller's row, refreshed from the token (what changed, and last_seen_at), and asked of userinfo for a
        missing email or name. Only for a row the gate let through."""
        claims = (token.claims if token is not None else None) or {}
        issuer = _claim(claims, "iss")
        user = await anyio.to_thread.run_sync(
            users.refresh_user, user, _claim(claims, "email"), _claim(claims, "name"), issuer)
        if token is None:
            return user
        if (user.email is None or user.name is None) and self.memo.should_ask(user.subject):
            email, name = await self.userinfo.lookup(token.token, user.subject)
            if email is not None or name is not None:
                user = await anyio.to_thread.run_sync(users.refresh_user, user, email, name, issuer)
        return user

    async def _refuse(self, function: str, started_at, subject: str | None) -> CallToolResult:
        """The consent_required answer, and the call's one bare row (calllog.refused_row) when this subject has none
        in the last minute. Nothing else is read or written: no refresh, no userinfo, no last_seen_at."""
        result = consent_required()
        if self.refused.should_ask(subject or ""):
            await anyio.to_thread.run_sync(calllog.refused_row, function, started_at, result["error"])
        text, _ = _json_text(result)
        return CallToolResult(content=[TextContent(type="text", text=text)], structured_content=result,
                              is_error=True)

    async def _sparse(self, function: str, started_at, account_id: int, result: dict) -> CallToolResult:
        """A refusal with no full row (D3, D4): the sparse row, one a minute per account, function and code."""
        if self.admission.sparse("mcp", account_id, function, result["error"]):
            await anyio.to_thread.run_sync(calllog.refused_row, function, started_at, result["error"], account_id)
        return await self._undrawn(function, account_id, _plain(result))

    def _over(self, function: str, account_id: int, sent: dict | None = None, read: dict | None = None) -> dict | None:
        """D3: the account's windows in memory, counted before the call's row: writes, reads, and find_food's own limit.
        The refusal, or None. A call that holds a list counts as many as it holds (common.counted), and a yes or a no to
        a weigh-in that waits has room of its own (common.room_for)."""
        window = common.WRITE_WINDOW_MINUTES * 60
        if function in common.WRITE_FUNCTIONS:
            n, limit = common.counted(function, sent), common.WRITE_LIMIT + common.room_for(function, read)
            over = (self.admission.count("w", account_id, limit, window) if n == 1 else
                    self.admission.count("w", account_id, limit, window, n))
            return None if over is None else common.too_many_writes(*over)
        if function in ALL_READS:
            n = common.counted(function, read or sent)  # as read: the names may have come under another field's name
            over = (self.admission.count("r", account_id, common.READS_LIMIT, window) if n == 1 else
                    self.admission.count("r", account_id, common.READS_LIMIT, window, n))
            if over is not None:
                return common.too_many_reads(*over, common.READS_LIMIT)
            if function in LOOKUP_LIMITED:
                over = self.admission.count(function, account_id, common.READ_LIMIT, window)
                return None if over is None else common.too_many_lookups(function, *over, common.READ_LIMIT)
        return None

    diagnostics = False  # build_server sets it from Settings.diagnostic_labels: the labels of _label on the call's row

    def _tried(self, function: str, sent: dict) -> str:
        """The call's tried (calllog.tried). A list that counts against a limit (common.COUNTED: get_data's queries, a
        call's items, the names of get_figures) as the call runs it (common.listed), written queries[n]: the row then
        carries its count, which the database's read count adds up after a restart (common.check_reads, batches). The
        count is never cut: past the column's length it is written first, as a word of its own, and only the field names
        are cut (calllog.tried, counted)."""
        lists = tuple(name for name in common.COUNTED.get(function, ()) if name in sent)
        return calllog.tried(function, {**sent, **{name: common.listed(sent[name]) for name in lists}},
                             counted=lists)

    async def _kept_over(self, function: str, account_id: int, sent: dict, read: dict) -> dict | None:
        """D3: a keyed write over a limit is looked up, read only: its kept answer, a refusal of its key (key_reused or
        already_done), or None when there is neither, so the limit's own refusal goes out."""
        key = sent.get("key") if function in common.WRITE_FUNCTIONS else None
        if not common.is_key(key):
            return None
        return await anyio.to_thread.run_sync(lambda: weight.atomic(
            account_id, function, key, sent, None, lookup_only=True, gate=memory.gate_for(function, read)))

    async def call(self, function: str, model: type[BaseModel], work: Callable[..., dict],
                   *, refusal: bool = False, after: Callable[[int, dict], dict] | None = None) -> CallToolResult:
        """Run `work(account_id)` in a worker thread and return its dict as the call's result. The app's Admission is
        held in the context for the services (common.ADMISSION) while it runs; the slot and the call context
        (common.CALL) the call takes are given back here however it ends. The answer is in the one answer shape
        (answer_shape). log's, edit_entry's and restore_entry's work also takes the USDA foods looked up before the lock
        (items.write), and refusal says that this work only refuses: nothing more of the call is read or looked up for
        it. after gives the answer with what is read of the record once the work is done and its lock let go: no part of
        the answer that is kept, so a call sent again is given it as it is then."""
        if self.admission is None:
            raise LookupError(function)  # built with no Admission: a wiring fault, never a fresh one
        write = function in common.WRITE_FUNCTIONS
        model, work = shaped(model, write), functools.partial(_shaped_work, function, work, write)
        slot, called = [], []
        if _SLOT.get() is None:  # not through call_tool: the slot is taken here, before the gate, as there (D2)
            key = slot_key()
            if not await self.admission.slot(key):
                self.admission.refused_slot("mcp")
                return _plain(database_unavailable())
            slot.append(key)
        held = common.ADMISSION.set(self.admission)
        try:
            return await self._call(function, model, work, called, refusal, after)
        finally:
            for token in called:
                common.CALL.reset(token)
            for key in slot:
                self.admission.free(key)
            common.ADMISSION.reset(held)

    async def _call(self, function: str, model: type[BaseModel], work: Callable[..., dict],
                    called: list, refusal: bool, after: Callable[[int, dict], dict] | None = None) -> CallToolResult:
        started_at = db.utcnow()
        start = time.monotonic()
        authority = None
        account_id = row_id = done = frame = None  # done: the work's own result, once it has one
        found = None  # the account the gate found
        started = reply = repeat = False  # repeat: the first answer again, from either guard: nothing ran
        sent = _SENT.get() or {}
        read = _READ.get() or sent
        tried = None  # built once the gate lets the call through: a refused call's row holds none (decision 19)
        notes = calllog.new_notes()  # in the context before the worker thread starts: its notes reach the row
        try:
            token = get_access_token()
            subject = token.subject if token is not None else None
            # The gate (consent-and-policy.md, K3): before anything else is read, refreshed or written for the call.
            found = await anyio.to_thread.run_sync(gate, subject)
            if found is None:
                return await self._refuse(function, started_at, subject)
            if found.status == SUSPENDED:  # D4: the suspended answer whatever the count, no userinfo, the sparse row
                # A window of its own, so a lift never finds the account over its limits; the refresh from the token
                # only while that window is under the read limit.
                if self.admission.count("suspended", found.id, common.READS_LIMIT,
                                        common.WRITE_WINDOW_MINUTES * 60) is None:
                    claims = (token.claims if token is not None else None) or {}
                    await anyio.to_thread.run_sync(users.refresh_user, found, _claim(claims, "email"),
                                                   _claim(claims, "name"), _claim(claims, "iss"))
                return await self._sparse(function, started_at, found.id, {**ACCOUNT_SUSPENDED})
            authority = await anyio.to_thread.run_sync(weight.shared_authority, found.id)
            if authority is None:  # closed since the gate read it, a moment ago
                closed = await anyio.to_thread.run_sync(closed_now, function, subject, found.id, None)
                if closed["error"] == common.SUSPENDED_CODE:
                    return await self._sparse(function, started_at, found.id, closed)
                return await self._refuse(function, started_at, subject)
            # A note call's choices first: its refusal comes before a limit, a bad key or a delete the account does
            # not allow, so it is the same bytes whatever else holds. A write runs the gate again under its lock.
            note_gate = memory.gate_for(function, read)
            note_refused = None if note_gate is None else await anyio.to_thread.run_sync(
                memory.check, found.id, note_gate)
            over = self._over(function, found.id, sent, read)
            if over is not None:
                if note_refused is not None:
                    return await self._sparse(function, started_at, found.id, note_refused)
                kept = await self._kept_over(function, found.id, sent, read)
                if kept is not None:  # the kept answer, word for word, as a repeat gets it
                    # Through the same check as a fresh reply: the authority it was looked up under still holds.
                    closed = await _closed(function, subject, found.id, authority)
                    if closed is not None:
                        return withheld(closed, kept)
                    return await self._undrawn(function, found.id, CallToolResult(
                        content=[TextContent(type="text", text=_json_text(kept)[0])], structured_content=kept, is_error="error" in kept))
                return await self._sparse(function, started_at, found.id, over)
            # D6: what this door required, checked again under the lock: active, no delete, all three boxes.
            called.append(common.CALL.set(common.Call(function, "claude", found.id, MCP_NEEDS)))
            user = await self._account(token, found)
            account_id = user.id
            tried = self._tried(function, sent)
            # The row exists before the service runs, so the write limit counts this call from its start.
            row_id = await _start_row(function, started_at, account_id, tried)
            started = True
            if function in ("log", "guide"):  # what the call says of itself, before anything can refuse it
                await anyio.to_thread.run_sync(own_notes, function, read, note_gate is not None)
            # A suspended account first, then the switch: before the service, so nothing is written. One the gate
            # found suspended got its answer above (D4); this is one suspended during the refresh.
            suspended = user.status == SUSPENDED
            refused = {**ACCOUNT_SUSPENDED} if suspended else note_refused or not_allowed(function, user.claude_can)
            if refused is None and function in ALL_READS:  # the read limit, before the read's work
                # Each query of a batch, this call's own and earlier ones, from their rows' tried.
                extra = 0 if row_id is not None else common.counted(function, read) - 1  # no row: this call's
                refused = await anyio.to_thread.run_sync(functools.partial(
                    check_reads, account_id, ALL_READS, common.READS_LIMIT, extra, batches=True))
            key = sent.get("key") if function in common.WRITE_FUNCTIONS else None
            # A write's own key: its shape, before anything looks it up. A note call's key is checked by
            # weight.atomic, after the note gate under the lock.
            if refused is None and key is not None and note_gate is None and not common.is_key(key):
                refused = common.invalid_key()
            if refused is None and not refusal:
                read, unread = await anyio.to_thread.run_sync(filled, function, read, user)
                _READ.set(read)
                if unread is not None:
                    problems = [*_UNREAD.get(), *unread.get("errors", [unread])]
                    rest = of_the_rest(function, read, problems)
                    _UNREAD.set(tuple(p for p in problems if p not in rest))  # said with each note's own problems
                    if rest:  # the work's answer, so a call sent again meets its kept answer first
                        said = await anyio.to_thread.run_sync(unread_refused, found.id, problems, rest)
                        work, refusal = (lambda *_: unread if said == [unread] else rules.combine(said)), True
            atomic = function in common.WRITE_FUNCTIONS and refused is None
            if atomic:
                check = dict(validate=functools.partial(_validate_write, function, model),
                             gate=memory.gate_for(function, read))
                if not refusal and function in WITH_ITEMS and not memory.is_context(read.get("kind")):
                    held = common.listed(read["items"]) if reading.several(read) else [read]
                    result = await anyio.to_thread.run_sync(lambda: items.write(
                        account_id, function, key, sent, held, functools.partial(work, account_id), unread=unread_notes(),
                        **check))
                else:
                    result = await anyio.to_thread.run_sync(lambda: weight.atomic(
                        account_id, function, key, sent, functools.partial(work, account_id), **check))
                repeat = isinstance(result, weight.Kept)
            else:
                result = refused or await anyio.to_thread.run_sync(work, account_id)
            if after is not None and "error" not in result:
                result = await anyio.to_thread.run_sync(after, account_id, result)
            if "error" in result:
                result = short_list.with_page(function, says_today(result, user))
            done, reply = result, True
            is_error = "error" in result
            # What goes out. The card and the labels below read the result itself, its nulls too.
            given = without_nulls(result) if function in NULLS_LEFT_OUT and not is_error else result
            if not is_error and not atomic:
                model.model_validate(given)  # a result that breaks its schema is Spotter's bug, not the caller's
            # Raises on anything that cannot be sent, such as a lone surrogate: then the answer is internal_error.
            text, size = _json_text(given)
            reply = False
        except common.AccountChanged as exc:  # D6: changed between the gate and the lock: nothing was written
            result = {**ACCOUNT_SUSPENDED} if exc.code == common.SUSPENDED_CODE else consent_required()
            is_error, done, given = True, result, result
            text, size = _json_text(result)
        except DATABASE_DOWN as exc:
            log.warning("MCP %s could not use the database: %s", function, type(exc).__name__)
            result, is_error, frame = database_unavailable(), True, calllog.frame_of(exc)
            given = result
            text, size = _json_text(result)
        except Exception as exc:  # noqa: BLE001 - the caller gets a typed error; the log gets type and frames
            log.error("MCP %s crashed: %s", function, calllog.crash_text(exc))
            result, is_error, frame = internal_error(function), True, calllog.frame_of(exc)
            given = result
            text, size = _json_text(result)

        ms = int((time.monotonic() - start) * 1000)
        if self.diagnostics:
            try:
                _label(function, sent, result)
            except Exception as exc:  # noqa: BLE001 - a label never changes an answer: it is left out instead
                log.warning("MCP %s: a diagnostic label could not be noted: %s", function, type(exc).__name__)
        code = result.get("error") if is_error else None
        # A reply that failed after the work finished reads as what the work did: a write that landed is written.
        outcome = calllog.outcome(done, function not in ALL_READS, repeat and not is_error)
        trace = (outcome,
                 calllog.step(code, reply), frame, notes)
        try:
            if not started:  # the call failed before its row was written (finding the person, say)
                row_id = await _start_row(function, started_at, account_id, tried)
            await anyio.to_thread.run_sync(calllog.finish, row_id, ms, not is_error, code, size, *trace)
        except Exception as exc:  # noqa: BLE001 - a lost log row never costs the person their answer
            log.warning("MCP %s: the call log could not be written: %s", function, type(exc).__name__)
        answer = CallToolResult(content=[TextContent(type="text", text=text)], structured_content=given,
                                is_error=is_error, _meta=await self._card(function, account_id, result, started_at))
        if not answer.meta and found is not None:
            answer = await self._undrawn(function, found.id, answer)
        # Last of all: the card reads the record too, so nothing that was read leaves after a yes was taken back.
        if authority is not None and account_id is not None:
            closed = await _closed(function, subject, account_id, authority)
            if closed is not None:
                return withheld(closed, done if function not in ALL_READS else None)
        return answer

    async def _card(self, function: str, account_id: int | None, result: dict, started_at) -> dict | None:
        """What the app's card draws, beside the answer and never in it (CARDS): the assistant's words get no
        longer. None for a function with no card, with cards off, and when it cannot be worked out: the words then go alone."""
        if not self.cards or function not in CARDS or account_id is None:
            return None
        drawn = await anyio.to_thread.run_sync(CARDS[function][0], account_id, function, result, started_at)
        if drawn:
            await anyio.to_thread.run_sync(looks.card_said, account_id, drawn)
        return drawn and {card_page.KEY: drawn}

    async def _undrawn(self, function: str, account_id: int, answer: CallToolResult) -> CallToolResult:
        """An answer that goes out with no figures: it says "draw nothing" to a person who wants no cards, for whom the card would
        else show a line of its words."""
        if self.cards and function in CARDS and await anyio.to_thread.run_sync(looks.off, account_id, CARDS[function][2]):
            return answer.model_copy(update={"meta": {card_page.KEY: cards.NOTHING}})
        return answer


async def _closed(function: str, subject: str | None, account_id: int, authority: dict) -> dict | None:
    """closed_now for an answer in hand: with the database away nothing says it may leave, so it does not."""
    try:
        return await anyio.to_thread.run_sync(closed_now, function, subject, account_id, authority)
    except DATABASE_DOWN:
        return database_unavailable()


def _shaped_work(function: str, work: Callable[..., dict], write: bool, account: int, *foods) -> dict:
    """A call's work, its answer in the one answer shape (answer_shape.shape)."""
    return answer_shape.shape(function, work(account, *foods), write)


# ---------------------------------------------------------------- what the account gives a call

def filled(function: str, read: dict, user) -> tuple[dict, dict | None]:
    """The call with what the account gives it (reading.fill): its days as dates, a bare number in the person's unit.
    And the refusal of what does not read, or None. An entry on an account with no time zone is refused here for every
    kind: today would be a guess. A note's own check comes after its gate (memory.save)."""
    if function == "log" and not memory.is_context(read.get("kind")):
        refused = memory.zone_problem(user)
        if refused is not None:
            return read, refused
    if function not in reading.DAYS:
        return read, None
    return reading.fill(function, read, reading.Person(
        users.today_for(user), users.zone_for(user.time_zone), *users.units_for(user)))


DATE_REFUSALS = ("invalid_date", "date_in_future", "date_too_old")


def of_the_rest(function: str, read: dict, problems) -> list[dict]:
    """What the reader refused of a call, less what it refused of a note: a note's own step says that, once the person's
    choices let it (memory.from_log, memory.beside). A note is log's one entry, or one of its items."""
    if function != "log":
        return list(problems)
    if memory.is_context(read.get("kind")):
        return []
    held = common.listed(read["items"]) if reading.several(read) else []
    notes = {i for i, item in enumerate(held if isinstance(held, list) else ())
             if isinstance(item, dict) and memory.is_context(item.get("kind"))}
    return [p for p in problems if p.get("item") not in notes]


def unread_notes() -> dict[int, list[dict]]:
    """What the reader refused of each note among the items of the call running, by its item, as the note's step says it."""
    found = {}
    for problem in _UNREAD.get():
        if "item" in problem:
            found.setdefault(problem["item"], []).append(reading.of_its_item(problem))
    return found


def unread_refused(account: int, problems, rest: list[dict]) -> list[dict]:
    """The problems a refusal of the whole call names: with notes off, nothing of a note is judged."""
    return list(problems) if len(rest) == len(problems) or memory.kept(account) else rest


def says_today(result: dict, user) -> dict:
    """A refusal of a day with today for the person, its weekday and its date, once where it says neither: in the
    answer's own fix, and in the fix of each refusal inside."""
    errors = result.get("errors")
    if not {result["error"], *(e.get("error") for e in errors or ())} & set(DATE_REFUSALS):
        return result
    today = users.today_for(user)
    weekday = rules.WEEKDAYS[today.weekday()].title()

    def one(e: dict) -> dict:
        if f"{weekday} {today.isoformat()}" in f"{e.get('message')} {e.get('fix')}":
            return e
        return {**e, "fix": f"{e.get('fix', '')} Today is {weekday} {today.isoformat()} for the person.".strip()}

    out = one(result)
    if errors:
        out["errors"] = [one(e) if e.get("error") in DATE_REFUSALS else e for e in errors]
    return out


def as_read(**given) -> dict:
    """These arguments of the call running, each as fill left it: a day said in words is a date by now. For a read, whose
    function took its arguments before the account was known."""
    read = _READ.get() or {}
    return {name: value if value is None or value is NOT_SENT or name not in read else read[name]
            for name, value in given.items()}


def with_view(function: str, sent: dict, answer: dict) -> dict:
    """One of the four reads' answers with the one link that draws it, in place of its own links. What the link names
    comes from the answer, never from the words sent. An answer that no link can say in full has no links."""
    if "error" in answer or "errors" in answer:
        return answer
    out = {name: value for name, value in answer.items() if name != "links"}
    try:
        ask = _drawn(function, sent, answer)
        out["links"] = {"view": links.view(pieces.query(ask))}
    except pieces.NoLink:
        pass
    return out


def _drawn(function: str, sent: dict, answer: dict) -> pieces.Ask:
    """The ask whose page shows this answer."""
    def ask(*wants, on=None, closed=False, scale=None) -> pieces.Ask:
        return pieces.Ask(tuple(wants), (), on, None, (), closed, scale, False)

    def ready(name: str) -> pieces.Want:
        return pieces.Want(name, None, None, None, False)

    def thing(exercise: str) -> pieces.Want:
        own = rules.own_row(exercise)
        name = (pieces.exercise(exercise) if own is None else
                f"{'activity' if own.kind == 'cardio' else 'lift'}:own:{own.id}")
        if name is None:
            raise pieces.NoLink("A name no link holds.")
        name, _, which = name.partition(":")
        return pieces.Want(name, which, None, None, False)

    if function == "get_log":
        return ask(ready(pieces.ONE_DAY), on=(rules.to_date(answer["from"]), rules.to_date(answer["to"])))
    if function == "get_trends":
        return ask(ready("trends"))
    if function == "get_goals":
        return ask(ready("goals"), closed=bool(sent.get("include_closed")))
    if "climbing" in answer:
        found = answer["climbing"]
        return ask(ready("climbs"), on=(rules.to_date(found["start"]), rules.to_date(found["end"])),
                   scale=found.get("scale"))
    if "lift" in answer or "cardio" in answer:
        return ask(thing(answer["lift" if "lift" in answer else "cardio"]["exercise"]))
    if sent.get("exercise") in (None, ""):
        return ask(ready("progress"))
    if len(answer["lifts"]) > pieces.NAMES_MAX:
        raise pieces.NoLink("More lifts than a link holds.")
    return ask(*(thing(lift["exercise"]) for lift in answer["lifts"]))


def queries_sent(sent) -> Any:
    """get_data's queries as the call runs them: sent as JSON text, parsed first as the library's
    own pre_parse_json parses it (text that is not JSON, or JSON of a string or a number, stays as sent); anything
    else as sent. None when none were sent. Never raises."""
    return common.listed(sent.get("queries")) if isinstance(sent, dict) else None


def _label(function: str, sent, result) -> None:
    """The allowlisted diagnostic labels of a call (calllog.LABELS), from what it was sent and the version a guide
    answer names: guide=, ctx=asked, q=, cursor=. Never a note's text, id or count, nor whether notes went out. Total:
    any argument of any shape gives its labels or none, so a label never changes an answer (the wrapper also keeps a
    fault here out of the answer)."""
    sent = sent if isinstance(sent, dict) else {}
    version = None
    if isinstance(result, dict) and "error" not in result:
        review = result.get("review") if function == "get_progress" else None
        version = (result.get("note") if function == "guide" else
                   review.get("guide_version") if isinstance(review, dict) else None)
    if isinstance(version, str) and version.startswith("sha256:"):
        calllog.label("guide", version[len("sha256:"):len("sha256:") + 8])
    if function in CONTEXT_READS and sent.get("context") is True:
        calllog.label("ctx", "asked")
    queries = queries_sent(sent) if function == "get_data" else None
    queries = queries if isinstance(queries, list) else []
    if queries:
        calllog.label("q", str(len(queries)))
    if function in ("get_data", "get_log"):
        paged = [sent] + [q for q in queries if isinstance(q, dict)]
        field = "before" if function == "get_log" else "cursor"
        calllog.label("cursor", "next" if any(q.get(field) is not None for q in paged) else "first")


async def _start_row(function: str, started_at, account_id: int, tried: str) -> int | None:
    """The call's call-log row, started in a worker thread. Any failure is None: the call still runs."""
    try:
        return await anyio.to_thread.run_sync(calllog.start, function, started_at, account_id, "claude", tried)
    except Exception as exc:  # noqa: BLE001 - a lost log row never costs the person their answer
        log.warning("MCP %s: the call log could not be written: %s", function, type(exc).__name__)
        return None


def _sent(**values) -> dict:
    """The arguments the caller sent, as the service's data dict. Left out: None, so service defaults apply."""
    return {k: v for k, v in values.items() if v is not None and v is not NOT_SENT}


class _NotSent:
    """The default of an argument where an explicit null means something (clear a target). The library
    validates no default and publishes none from a factory, so the argument stays optional; a call that
    leaves it out gets this marker, and one that sends null gets None."""

    def __repr__(self) -> str:
        return "NOT_SENT"


NOT_SENT = _NotSent()


def _nullable(**values) -> dict:
    """The arguments the caller sent, nulls included: only the ones left out are dropped."""
    return {k: v for k, v in values.items() if v is not NOT_SENT}


def not_sent():
    """A parameter default: Field(default_factory=...) keeps the marker out of the published schema."""
    return Field(default_factory=lambda: NOT_SENT)


def with_wants(function):
    """update_settings with a field for each question of app/wants.py in place of its **answers, before key: the library
    reads a function's fields from its signature, so one more question there is one more field here."""
    from app import agent_text
    signature = inspect.signature(function)
    *own, key, _answers = signature.parameters.values()
    fields = [inspect.Parameter(question.name, key.kind, default=not_sent(), annotation=Annotated[
        str | None, Field(description=agent_text.want_words(question))]) for question in wants.QUESTIONS]
    function.__signature__ = signature.replace(parameters=[*own, *fields, key])
    return function


# ---------------------------------------------------------------- the five log functions' steps

# Each turns one of the five's validated arguments into its service's data and calls the service, by Claude: log runs
# each kind's step through LOG_STEPS (log_work).
# The arguments come as keywords, one a field of the kind's argument model (mcp_schemas.LOG_ARGUMENTS), as a model
# gives them one level deep (dict(model)): a set and a food entry stay models. key is taken and passed to nothing: the
# wrapper reads it from the arguments as sent. The service is looked up when the step runs.

def log_lifts_step(account: int, *, sets: list[LogSetIn], date: str | None = None, notes: str | None = None,
                   allow_repeat: bool = False, new_session: bool = False, key: str | None = None,
                   session_id=None, occurred_at=None, details=None, no_load: bool = False) -> dict:
    """allow_repeat is taken and read by nothing, so it is not passed on: every call adds its sets. no_load:
    lifts.log_lifts'."""
    data = _sent(sets=[s.model_dump(exclude_none=True) for s in sets], date=date, notes=notes,
                 new_session=new_session or None, session_id=session_id, occurred_at=occurred_at, details=details)
    return services.log_lifts(account, data, "claude", **({"no_load": True} if no_load else {}))


def log_bodyweight_step(account: int, *, kg: float | None = None, lb: float | None = None, date: str | None = None,
                        allow_repeat: bool = False, key: str | None = None, intent=None, mode=None,
                        action=None, proposal=None, occurred_at=None, notes=None) -> dict:
    """mode: an assistant's weigh-in is a reading of its own, the one mode it may say. The mode that takes the place of
    the day's reading (weight.record) is for Spotter's own pages and callers.
    """
    if action and not key:
        return common.key_missing()
    if mode and mode != weight.READING:
        return weight.mode_refused()
    data = _sent(kg=kg, lb=lb, date=date, allow_repeat=allow_repeat or None, intent=intent,
                 mode=mode, action=action, proposal=proposal, occurred_at=occurred_at, notes=notes)
    return services.log_bodyweight(account, data, "claude")


def log_measurement_step(account: int, *, kind: str, value: float, date: str | None = None,
                         allow_repeat: bool = False, key: str | None = None, mode=None, unit=None,
                         occurred_at=None, notes=None, take_place: bool = True) -> dict:
    """take_place: measure.record's."""
    data = _sent(kind=kind, value=value, date=date, allow_repeat=allow_repeat or None, mode=mode, unit=unit,
                 occurred_at=occurred_at, notes=notes)
    return services.log_measurement(account, data, "claude", **({} if take_place else {"take_place": False}))


def log_food_step(account: int, *, entries: list[FoodEntryIn], date: str | None = None, allow_repeat: bool = False,
                  key: str | None = None, notes=None, foods: dict | None = None) -> dict:
    """foods: the USDA foods looked up before the account's lock (items.write)."""
    data = _sent(entries=[x.model_dump(exclude_none=True, by_alias=True) for x in entries], date=date,
                 allow_repeat=allow_repeat or None, notes=notes)
    return services.log_food(account, data, "claude", **({} if foods is None else {"foods": foods}))


def log_cardio_step(account: int, *, exercise: str, minutes: float, date: str | None = None,
                    distance_km: float | None = None, distance_mi: float | None = None,
                    incline_pct: float | None = None, speed_kmh: float | None = None, speed_mph: float | None = None,
                    avg_hr: int | None = None, machine_kcal: int | None = None, notes: str | None = None,
                    allow_repeat: bool = False, key: str | None = None, occurred_at=None, details=None,
                    plain: bool = False) -> dict:
    """plain: cardio.match_cardio's."""
    data = _sent(exercise=exercise, minutes=minutes, date=date, distance_km=distance_km, distance_mi=distance_mi,
                 incline_pct=incline_pct, speed_kmh=speed_kmh, speed_mph=speed_mph, avg_hr=avg_hr,
                 machine_kcal=machine_kcal, notes=notes, allow_repeat=allow_repeat or None, occurred_at=occurred_at,
                 details=details)
    return services.log_cardio(account, data, "claude", **({"plain": True} if plain else {}))


# Each of the five's step, by the function's name, in the order mcp_schemas.LOG_ARGUMENTS holds their models.
LOG_STEPS = {"log_lifts": log_lifts_step, "log_bodyweight": log_bodyweight_step,
             "log_measurement": log_measurement_step, "log_food": log_food_step, "log_cardio": log_cardio_step}


# ---------------------------------------------------------------- log and guide (contract log-and-guide.md)

# guide's kind, read as its topic (decision 44). The rest of guide's words are app.guide's.
GUIDE_KIND_DESCRIPTION = "The same as topic: send one or the other."


def own_notes(function: str, read: dict, context: bool) -> None:
    """What a log or a guide call says of itself, first on its row and once, whatever becomes of the call
    (Wrapper._call). A log call: the kind it resolved to, or none, and the word sent as the row may keep it
    (log_shape.note_word); a private note (context) is kind=context alone. A call of items notes neither: each item has
    its own kind, and tried counts them. A guide call: topic=none, until its work answers one. Never the text sent."""
    if function == "guide":
        calllog.note("topic", "none")
    elif context:
        calllog.note("kind", "context")
    elif not reading.several(read):
        routed = log_shape.route(read)
        calllog.note("kind", routed.kind or "none")
        calllog.note("word", routed.word)


def keep_own(account: int, kind: str, arguments: dict, value) -> dict:
    """details.own (Stage 9, package PX-B): each name the person said to keep as their own
    exercise, made before the kind's own step, a lift recording what its sets hold. A name no part holds is refused. And
    each of their own words for an exercise that is there (own_words)."""
    value = common.listed(value) if isinstance(value, str) and value.lstrip().startswith(("{", "[")) else value
    listed = value if isinstance(value, list) else [value]
    words, names = [one for one in listed if isinstance(one, dict)], [one for one in listed if not isinstance(one, dict)]
    out = own_words(account, words)
    if "error" in out or not names and words:
        return out
    names, err = exercises_own.sent_names(names if words else value, "details.own")
    if err:
        return err
    sent = arguments.get("sets") if kind == "lifts" else [arguments]
    sent = [p for p in sent if isinstance(p, dict)] if isinstance(sent, list) else []
    wanted = []
    for name in names:
        parts = [p for p in sent if isinstance(p.get("exercise"), str)
                 and rules.name_key(p["exercise"]) == rules.name_key(name)]
        if not parts or not rules.name_key(name):
            return exercises_own.unused("details.own", name, "parts")
        wanted.append((name, "lift", exercises_own.records_of(parts), None) if kind == "lifts" else (name, "cardio", None, None))
    kept = exercises_own.keep_named(account, wanted)
    if "error" in kept:
        return kept
    # A name made is said nothing of (2026-12-28): the entry's own line names it, as it names any other.
    return {**kept, "said": [*out["said"], *kept.get("taken", ())]}


def with_new_names(routed: log_shape.Routed, account: int) -> log_shape.Routed:
    """A log of lifts or of an activity with each name in it that is new in its details.own, to be kept as the person's own:
    one new name holds up nothing else that was said. One that may be a listed exercise stays out, and is asked about."""
    if routed.refusal is not None or routed.kind not in log_shape.OWN_KINDS:
        return routed
    rows = routed.arguments.get("sets") if routed.kind == "lifts" else [routed.arguments]
    named = [row["exercise"] for row in rows if isinstance(row, dict) and isinstance(row.get("exercise"), str)] \
        if isinstance(rows, list) else []
    if not named:
        return routed
    asked = routed.arguments.get("own")
    asked = common.listed(asked) if isinstance(asked, str) and asked.lstrip().startswith(("{", "[")) else asked
    asked = asked if isinstance(asked, list) else [] if asked is None else [asked]
    held = {rules.name_key(one.get("name") if isinstance(one, dict) else one) for one in asked}
    kind = "lift" if routed.kind == "lifts" else "cardio"
    new = [name for name in exercises_own.new_names(account, named, kind) if rules.name_key(name) not in held]
    return dataclasses.replace(routed, arguments={**routed.arguments, "own": [*asked, *new]}) if new else routed


def own_words(account: int, words: list[dict]) -> dict:
    """What the person said is their word for an exercise of the list or of their own, each {name, is}: saved, or an own
    exercise of that name merged into the one it is (exercises_own.word_for): {said: a sentence each}, or the first refusal.
    One that is saved already is said nothing of, so a call may be sent again."""
    said = []
    for one in words:
        name, of = (one.get(field) for field in log_shape.OWN_WORD)
        if set(one) != set(log_shape.OWN_WORD) or not all(isinstance(text, str) and text.strip() for text in (name, of)):
            return rules.error("invalid_field", "details.own: a word of the person's own needs name and is.",
                               "Send {\"name\": their word, \"is\": the exercise as list_exercises gives it}.",
                               field="details.own")
        out = exercises_own.word_for(account, name, of)
        if out.get("error") == "nothing_to_change":
            continue
        if "error" in out:
            return {**out, "field": "details.own"}
        said.append(out["said"])
    return {"said": said}


def alone(out: dict) -> dict:
    """An answer of one entry's own, without what the service gives an answer of several beside the summary that holds it
    (labels.told), or of what a food holds beside its note (food.log_food)."""
    return {name: value for name, value in out.items() if name not in ("new_words", "held_note")}


def log_work(routed: log_shape.Routed, account: int, foods: dict | None = None) -> dict:
    """One log call's work, in the wrapper (the module notes): route's refusal, or the kind's own
    argument model's refusal, or the kind's own step. A refusal names each field as log was sent it. A lift or cardio
    call first makes the names in details.own (keep_own), and a name it then misses is offered to keep as the person's
    own (rules.OFFER)."""
    if "own" not in (routed.arguments or {}):
        return alone(log_entry_work(routed, account, foods))

    def work():
        out = alone(log_entry_work(routed, account))
        said, new = out.pop("said", []), out.pop("new_lifts", [])
        if new:  # asked once, in the answer of the log that made it
            with db.session_scope() as s:
                ask = own_works.asked(s, account, new)
            out |= {"note": ask} if ask else {}
        return {**out, "summary": " ".join([*said, out["summary"]])} if said and isinstance(out.get("summary"), str) else out
    # The names and the log are one transaction under the account lock: a log refused for any reason (a second
    # unknown lift, a future date) leaves none of the names it asked to keep made, as an import's own does. One that
    # waits for the person's yes is not refused: its question stays.
    return exercises_own.all_or_none(account, work, refused=lambda out: "held" not in out and (
        "error" in out or "errors" in out))


def log_entry_work(routed: log_shape.Routed, account: int, foods: dict | None = None) -> dict:
    """An entry logged, the names in its details.own made first: the kind's own answer, and
    said, the sentence of each name made, and new_lifts, the lifts among them. It undoes nothing by itself: a single call runs it in all_or_none (log_work),
    and one of several in its savepoint (items.run)."""
    if routed.refusal is not None:
        return routed.refusal
    if "own" not in routed.arguments:
        return _log_offering(routed, account, foods)
    arguments = dict(routed.arguments)
    kept = keep_own(account, routed.kind, arguments, arguments.pop("own"))
    if "error" in kept:
        return kept
    out = _log_offering(dataclasses.replace(routed, arguments=arguments), account, foods)
    return out if "error" in out or "errors" in out else {
        **out, "said": kept["said"], "new_lifts": [one["name"] for one in kept.get("made", ()) if one["kind"] == "lift"]}


def _log_offering(routed: log_shape.Routed, account: int, foods: dict | None = None) -> dict:
    """_log_step, a lift or an activity it does not know offered to keep as the person's own (rules.OFFER)."""
    if routed.kind not in log_shape.OWN_KINDS:
        return _log_step(routed, account, foods)
    from app import agent_text
    with rules.offering(agent_text.OWN_LOG_FIELD):
        return _log_step(routed, account, foods)


def log_day_step(account: int, *, about: str | None = None, state: str | None = None, date: str | None = None,
                 notes: str | None = None, allow_repeat: bool = False, key: str | None = None) -> dict:
    return day_facts.log_day(account, _sent(about=about, state=state, date=date, notes=notes), "claude")


def log_happened_step(shape: str, account: int, **sent) -> dict:
    return happened.log(account, shape, _sent(**sent), "claude")


# log's step for each shape of app/shapes.py it takes (log_shape.SHAPE_DETAILS)
SHAPE_STEPS = {"day": log_day_step, **{shape: functools.partial(log_happened_step, shape) for shape in happened.KINDS}}


def log_climb_step(account: int, **sent) -> dict:
    return context_activity.log_climb(account, _sent(**sent), "claude")


def log_taken_step(account: int, *, holds=None, **sent) -> dict:
    told = {} if holds is None else {"holds": [one.model_dump(by_alias=True) for one in holds]}
    return taken.log(account, _sent(**sent) | told, "claude")


def log_thing_step(account: int, **sent) -> dict:
    return tracked.start(account, _sent(**sent), "claude")


def log_exercise_step(account: int, *, from_=None, **sent) -> dict:
    return own_works.start(account, _sent(**sent, **{"from": from_}), "claude")


STEPS = {**SHAPE_STEPS, "climb": log_climb_step, "taken": log_taken_step, "thing": log_thing_step, "exercise": log_exercise_step}  # and for each of log_shape.STEP_DETAILS


def says_more(routed: log_shape.Routed) -> bool:
    """Whether a routed call says something beside the numbers, of a set or of the whole, or when a workout began: with none
    of it, the kind's own model reads the call and its step is given nothing more."""
    told = SAID_ARGUMENTS.get(routed.function)
    if told is None:
        return False
    more = told.model_fields.keys() - routed.model.model_fields.keys()
    return bool(more & routed.arguments.keys()) or any("details" in row for row in routed.arguments.get("sets", ()))


def _log_step(routed: log_shape.Routed, account: int, foods: dict | None = None) -> dict:
    if routed.kind == "lifts" and set(log_shape.LIFT_ANSWER) & set(routed.arguments):  # the answer to a set that waits
        out = weight.resolve(account, routed.arguments.get("proposal"), routed.arguments.get("action"), "claude", "lifts")
        return with_clash(out, account, routed.kind, out["session"]["date"]) if "session" in out else out
    model = with_entry_notes(routed.model or STEP_ARGUMENTS[routed.kind])  # every kind takes notes (Stage 10)
    if says_more(routed):
        model = SAID_ARGUMENTS[routed.function]
    found = misfit_model(model, routed.arguments)
    if found is not None:
        refused = schema_refusal(routed.function or routed.kind, model.model_json_schema(), routed.arguments, *found)
        return log_shape.said_as_sent(refused, routed.kind, routed.converted)
    arguments = dict(read_arguments(model, routed.arguments))
    if routed.kind == "lifts":
        arguments["no_load"] = True
    elif routed.kind == "cardio":
        arguments["plain"] = True
    elif routed.kind == "food":
        arguments["foods"] = foods
    elif routed.kind == "measurement":  # the number as it was sent, which the event keeps beside its value (original_value)
        arguments["value"] = routed.arguments["value"]
        arguments["take_place"] = False  # a log adds: a second value of a day is refused, and edit_entry corrects the first
    elif routed.kind == "bodyweight" and not any(arguments.get(f) for f in ("mode", "action", "proposal")):
        arguments["mode"] = "reading"  # each weigh-in is one of its own: none takes another's place
    step = LOG_STEPS[routed.function] if routed.function else STEPS[routed.kind]
    out = step(account, **arguments)
    if "error" in out or "errors" in out:
        return log_shape.said_as_sent(out, routed.kind, routed.converted)
    return with_clash(out, account, routed.kind, arguments.get("date"))


def with_clash(out: dict, account: int, kind: str, on) -> dict:
    """What was logged of a day, with what the person said of that day when the two disagree."""
    against = "" if out.get("duplicate") or "changed" in out else day_facts.against(account, kind, on)
    return {**out, "summary": f"{out['summary']} {against}"} if against and isinstance(out.get("summary"), str) else out


# edit_entry's fields of a private note (Stage 7). state is a note's too, and what a person said of a day
# (app/shapes.py).
NOTE_FIELDS = ("text", "about", "lasts", "note_kind", "unsaid", "until", "subject", "body_region", "for_date")
MEMORY_STATE_WORDS = ("A note's state: resolved when it is no longer true, done or cancelled for an aim or something they "
                      "tried, active to open it again.")
BEFORE_ABOUT = "An older name for part of about: send about."  # subject and body_region, still read


GUIDES_FILE = ROOT / "CONTEXT.md"  # the list of the longer guides


def data_work(data: dict, queries, account: int) -> dict:
    """get_data's work: one query, or queries read together in one snapshot (context_queries.get_data_batch):
    never both."""
    if queries is None:
        return services.get_data(account, data) if "area" in data else rules.error(
            "missing_field", "area is missing.", "Name an area, as its own words give them, or send queries.",
            field="area")
    if data:
        return rules.error("invalid_field", "Send area and its fields, or queries, not both.",
                           "Put each query's own fields inside queries.", field="queries")
    return context_queries.get_data_batch(account, queries)


# The reads that take context true (Stage 8, package B): the notes that fit ride on the answer (memory.fitting). Each
# read's notes: get_progress the lift asked about (training without one), get_trends every subject, get_goals aims, and
# get_figures by what is asked for (page_reads.notes_of).
CONTEXT_READS = ("get_progress", "get_trends", "get_goals", "get_figures")
CONTEXT_WORDS = "true adds context: the person's notes that fit this answer."
PLAN_WORDS = ("With one lift: true adds review, the current program's coverage of the lift, the plateau guide's "
              "version and the one question to ask before advising, if any.")
RECOVERY_GAP_WORDS = "With plan: sleep when sleep may explain the stall. The review then asks about it."
CLIMB_FROM_WORDS = ("With exercise climbing: the first day, YYYY-MM-DD. Leave out for the 28 days ending to_date. "
                    "At most 366 days.")
CLIMB_TO_WORDS = "With exercise climbing: the last day, YYYY-MM-DD. Leave out for today."
CLIMB_SCALE_WORDS = "With exercise climbing: one grading scale, such as V. Leave out for every scale."
BEFORE_WORDS = ("The before of the last answer, as it came, for the days before that page, with the same days. Not "
                "with date.")
REPEAT_WORDS = ("true adds repeat: whether the person logged this saved food in the last 366 days, the serving it "
                "was logged on, and the question to ask before logging it again. query is then the food's name.")
REPEAT_FOOD_WORDS = "With repeat: the id of the food the person confirmed, from repeat's options."
REPEAT_SERVINGS_WORDS = "With repeat and food_id: the servings this time. repeat then gives the kcal."
QUERIES_WORDS = ("Instead of area and its fields: 1 to 5 queries read at one moment, each an object of this "
                 "function's own fields, such as {\"area\": \"food\", \"group_by\": [\"day\"]}. Each counts as "
                 "one read. results gives each query's answer or its error, in order, 30,000 bytes in all.")
AREA_OR_QUERIES = " Leave out with queries."


def revision_needed(account: int, function: str, kind, entry_id, **options) -> dict:
    """Stage 8, package B, pick 5: an edit, restore or delete over chat sent without the
    entry's revision changes nothing, so a change never lands on an entry the assistant has not read as it stands.
    It answers missing_field with the entry as it stands and its revision, to send again (entries.revision_asked),
    after every check the call itself makes before it shows the entry. The schema keeps revision optional, so a client
    holding the old list still sends the call. options: delete_entry's may_delete, restore_entry's undo_edit."""
    return services.entries.revision_asked(account, function, kind, entry_id, **options)


def with_fitting(answer: dict, account: int, asked: bool, *, exercise=None, subject=None) -> dict:
    """A read's answer with the notes that fit it when context true was sent (memory.fitting), after every other
    field; the answer itself, the same bytes, when it was not, when it is a refusal, or when none go out."""
    if not asked or "error" in answer or "errors" in answer:
        return answer
    return {**answer, **memory.fitting(account, exercise=exercise, subject=subject)}


# ---------------------------------------------------------------- log, edit_entry and restore_entry with items

def several_refused(function: str, read: dict) -> dict | None:
    """What is wrong with a call of items before anything is read of the account: another field beside them, then the
    list itself (items.shape). Every fault in one refusal, or None."""
    beside = [name for name, value in read.items() if name not in ("items", "key") and not reading.nothing(value)]
    problems = [] if not beside else [rules.error(
        "invalid_field", f"{', '.join(beside)} {'does' if len(beside) == 1 else 'do'} not go beside items.",
        "Put each entry's own fields in its item, its kind too. Only key, and a kind or a day they all share, go "
        "beside items.",
        field=beside[0])]
    wrong = items.shape(function, read["items"])
    return wrong if not problems else rules.combine([*problems, *(wrong.get("errors", [wrong]) if wrong else [])])


def log_one(account: int, foods: dict | None = None) -> dict:
    """log's one entry, as read."""
    return log_work(with_new_names(log_shape.route(_READ.get()), account), account, foods)


def log_read(foods: dict | None, account: int, item: dict, unread=()) -> dict:
    """One of several entries of log's, as read, or a note beside them, with what the reader refused of it."""
    if memory.is_context(item.get("kind")):
        return memory.beside(account, item, unread)
    return log_entry_work(with_new_names(log_shape.route(item), account), account, foods)


def typed(tool, item: dict, needs: tuple = ("kind", "entry_id")) -> tuple[dict | None, dict | None]:
    """An edit_entry or restore_entry call, or one item of one, as the function's own argument model reads it: (its
    arguments, None) or (None, the refusal). kind and entry_id (needs) are the function's to miss: with items they are left
    out, so its schema asks for neither."""
    problems = [rules.error("missing_field", f"{name} is missing.", f"Give {name}.") for name in needs
                if item.get(name) is None]
    found = misfit(tool, item)
    if found is not None:
        refused = schema_refusal(tool.name, tool.parameters, item, *found)
        problems += refused.get("errors", [refused])
    if problems:
        return None, rules.combine(problems)
    return dict(read_arguments(tool.fn_metadata.arg_model, item)), None


# edit_entry's fields that a null clears, an entry's and, beside them, a note's. Any other's null is not sent.
EDIT_CLEARED = ("notes", "attempts", "distance_km", "distance_mi", "incline_pct", "speed_kmh", "speed_mph", "avg_hr",
                "machine_kcal", "protein_g", "carbs_g", "fat_g", "portion")
NOTE_CLEARED = ("exercise", "note_kind", "unsaid", "subject", "until", "body_region", "for_date")


SHAPE_CLEARED = {"event": ("word", "until"), "number": ("moment", "method"), "taken": ("form",), "thing": ("same_as",),
                 "exercise": ("main", "also")}


def cleared_by_null(kind) -> tuple:
    """The fields that a null clears in an edit of this kind."""
    return EDIT_CLEARED + SHAPE_CLEARED.get(log_shape.shape_of(kind), ()) + (
        NOTE_CLEARED if reading.key(kind) in reading.NOTE_WORDS else ())


EDIT_READ = ("kind", "entry_id", "items", "key", "weight", "distance")  # read before the changes: no field of an entry


def edit_changes(given: dict) -> dict:
    """What one edit changes, from its typed arguments: every field that was sent, whatever
    the kind, so its service takes it or refuses it and none is dropped without a word. A null is not sent, but where
    it clears a field (cleared_by_null)."""
    cleared = cleared_by_null(given["kind"])
    changes = {name: value for name, value in given.items() if name not in EDIT_READ and value is not NOT_SENT
               and (value is not None or name in cleared)}
    names = log_shape.said_names(log_shape.SET)
    for listed in {"sets", "set_details"} & set(changes):
        changes[listed] = [{**x.model_dump(exclude_none=True, exclude=set(names)), **{
            name: getattr(x, name) for name in names if name in x.model_fields_set}} for x in changes[listed]]
    return changes


NAMES_A_SET = ("exercise", "set_number")  # what a row of set_details says beside the details of the set it names


def edit_said(changes: dict, kind) -> tuple[dict, dict | None]:
    """(an edit's changes with what they say beside the numbers checked, None) or ({}, the refusal of every fault): of each
    set of sets and of each row of set_details, and of the whole entry in details, each as details.check gives it, under
    the one name details, null in it for one that is cleared. None of it there, the changes are as they were. A kind whose
    own fields go in details has them beside the others: its service says which it takes."""
    out, problems = dict(changes), []
    if (own := reading.edited(kind)) and own.details and isinstance(out.get("details"), dict):
        out |= out.pop("details")

    def checked(level, said, where, entry=None):
        if level is None:  # its service says that this kind takes none
            return said
        found, err = said_details.check(level, said, entry, where)
        problems.extend(err.get("errors", [err]) if err else ())
        return found

    names = log_shape.said_names(log_shape.SET)
    if "sets" in out:
        rows = []
        for n, row in enumerate(out["sets"], start=1):
            said = {name: row[name] for name in names if name in row}
            row = {name: value for name, value in row.items() if name not in said}
            rows.append({**row, "details": checked(log_shape.SET, said, f"Set {n}")} if said else row)
        out["sets"] = rows
    if "set_details" in out:
        rows = []
        for n, row in enumerate(out["set_details"]):
            where = f"set_details[{n}]"
            which, said = {f: row[f] for f in NAMES_A_SET if f in row}, {f: v for f, v in row.items() if f not in NAMES_A_SET}
            missing = [name for name in NAMES_A_SET if which.get(name) is None]
            if missing or not said:
                problems.append(rules.error(
                    "missing_field", f"{where}: {' and '.join(missing) or 'what was said of the set'} is missing.",
                    "Send exercise, set_number as the last answer gave it, and what was said of that set."))
            rows.append({**which, "details": checked(log_shape.SET, said, where)})
        out["set_details"] = rows
    if "details" in out:
        found = checked(log_shape.level_of(kind), out.pop("details"), "details", {"minutes": changes.get("minutes")})
        if found:
            out["details"] = found
    return ({}, rules.combine(problems)) if problems else (out, None)


def unit_missing(given: dict) -> dict | None:
    """The refusal of a number with no unit that the reader left as it came: it is no field of this kind, or another
    unit beside it leaves in doubt what it is in."""
    bare = [name for name in ("weight", "distance") if given.get(name) is not None]
    bare += [f"sets[{i}].weight" for i, x in enumerate(given.get("sets") or ()) if x.weight is not None]
    return rules.combine([rules.error(
        "invalid_field", f"{name} cannot be read here.",
        "Send a weigh-in's weight as kg or lb, a set's as weight_kg or weight_lb, and a distance as distance_km or "
        "distance_mi.", field=name) for name in bare]) if bare else None


def is_label(kind) -> bool:
    """Whether an edit is of a label's word, wherever it is said, and of no one entry (services/labels.py)."""
    return reading.key(kind) == labels.KIND


def label_read(tool, account: int, item: dict) -> dict:
    """One word of a label changed in every entry, as read: details holds label, from and to, as sent. No one entry is
    changed, so an entry's id, its revision or a field of it is refused by name."""
    given, refused = typed(tool, item, ("kind",))
    if refused is not None:
        return refused
    beside = [name for name, value in item.items() if name not in ("kind", "details", "key") and not reading.nothing(value)]
    if beside:
        return rules.error("invalid_field", f"{', '.join(beside)} cannot be sent with kind {labels.KIND}.",
                           "Send kind and details alone. It changes the word in every entry.", field=beside[0])
    return services.edit_entry(account, labels.KIND, None, given["details"], "claude")


def edit_read(tool, account: int, item: dict) -> dict:
    """One edit as read, a call's own or one of several. Sent without its revision it
    changes nothing and answers the entry as it stands (revision_needed), and with an old one likewise."""
    if is_label(item.get("kind")):
        return label_read(tool, account, item)
    given, refused = typed(tool, item)
    refused = refused or unit_missing(given)
    if refused is not None:
        return refused
    kind, entry_id = given["kind"], given["entry_id"]
    if given["revision"] is None:
        return revision_needed(account, "edit_entry", kind, entry_id)
    changes, refused = edit_said(edit_changes(given), kind)
    if refused is not None:
        return refused
    out = services.edit_entry(account, kind, entry_id, changes, "claude")
    return as_it_stands(out, account, "edit_entry", kind, entry_id)


def restore_read(tool, alone: bool, account: int, item: dict) -> dict:
    """One restore or undo as read, as edit_read. alone false: one of several, which never takes the place of an entry
    the call did not name."""
    given, refused = typed(tool, item)
    if refused is not None:
        return refused
    kind, entry_id, undo = given["kind"], given["entry_id"], given["undo_edit"]
    if given["revision"] is None:
        return revision_needed(account, "restore_entry", kind, entry_id, undo_edit=undo)
    out = services.restore_entry(account, kind, entry_id, "claude", **_sent(undo_edit=undo or None,
                                 revision=given["revision"]), **({} if alone else {"take_place": False}))
    return as_it_stands(out, account, "restore_entry", kind, entry_id, undo_edit=undo)


def as_it_stands(refused: dict, account: int, function: str, kind, entry_id, **options) -> dict:
    """A change of an old revision answered with the entry as it stands (entries.as_it_stands). Not for a note: its
    text is the person's own words, which only a read of notes gives, never a refusal, whose words are followed."""
    if memory.is_context(kind):
        return refused
    return services.entries.as_it_stands(refused, account, function, kind, entry_id, **options)


def several_work(function: str, step: Callable[[dict | None, int, dict], dict], account: int, foods: dict) -> dict:
    """The work of a call of items, inside weight.atomic: every item by step(foods, account, item), all or none."""
    s = db.transaction.get()
    return items.run(s, s.info["locked_account"], function, common.listed(_READ.get()["items"]),
                     functools.partial(step, foods, account), foods, unread_notes())


# The items of a call as its schema shows them: a list of objects, whose fields agent_text.show_items adds. What is wrong
# with one is items.shape's to say, every fault at once, so the model takes any value.
ItemList = Annotated[Any, WithJsonSchema({"anyOf": [
    {"type": "array", "items": {"type": "object", "additionalProperties": True}, "minItems": 1,
     "maxItems": items.ITEMS_MAX}, {"type": "null"}]})]


def listing(fields: dict) -> Callable[[dict], None]:
    """A json_schema_extra that lists an open object's fields in its schema: any other still goes in, and is refused by
    the work, in its words."""
    def extra(schema: dict) -> None:
        shown = next(option for option in schema["anyOf"] if option.get("type") == "object")
        shown["properties"] = fields
    return extra


def with_first_offer(work: Callable[..., dict], account: int, *foods) -> dict:
    """log's work with first_log on its answer when it wrote the first entry this account ever held: whoami is no
    longer called first, so what a new person can set up is offered here, once (account.first_offer). The look and
    the write are one transaction, so a call sent again gets the same answer. Never on notes alone, whose private answer is
    fixed bytes. On any other entry, the one question there may be to ask (with_ask)."""
    s = db.transaction.get()
    first = account_service.first_offer(s, account) if s is not None and account_service.never_logged(s, account) else None
    out = work(account, *foods)
    entries = [row for row in out.get("results") or () if not memory.is_context(row["kind"])]
    if "cancelled" in out or "row_outcomes" in out or "results" in out and not entries or "written" not in calllog.did(
            {**out, "results": entries} if entries else out):
        return out
    if not first:
        return with_ask(s, out)
    return {**out, "first_log": first}


ASKING = ("held", "proposal", "units_note", "hand_check", "first_log")  # an answer with one asks something already


def with_ask(s, out: dict) -> dict:
    """A log's answer with ask, the one question Spotter offers to ask the person (asks.offer), when there is one now.
    None beside another question, in the answer to a yes, when what was logged is itself something said of a day, or when it
    is of an earlier day: a person filling in the days gone by may be about to log the one it would ask of."""
    if s is None or any(out.get(name) for name in ASKING):
        return out
    rows, read, user = out.get("results") or [out], _READ.get() or {}, s.info["locked_account"]
    answers = common.listed(read.get("details"))
    sent = common.listed(read.get("items")) if out.get("results") else [read]
    if (isinstance(answers, dict) and answers.get("action") or any(row.get("kind") in SHAPE_STEPS for row in rows)
            or any(rules.to_date(one["date"]) != users.today_for(user) for one in sent if common.sent(one.get("date")))
            or any(row.get("waiting") or row.get("note") for row in out.get("results") or ())):
        return out
    ask = asks.offer(s, user)
    return {**out, "ask": ask} if ask else out


def with_next_step(account: int, out: dict) -> dict:
    """A log's answer with next_step, for a workout of today, once a call: never beside a question, a set that waits or
    something that was there already."""
    rows = out.get("results") or [out]
    if any(out.get(name) for name in (*ASKING, "ask")) or any(
            row.get(name) for row in rows for name in ("duplicate", "waiting", "note")):
        return out
    ids = [row["id"] for row in rows if row.get("kind") == lifts.KIND and row.get("id")]
    return {**out, **due.beside(account, due.LOGGED, lambda m: due.lifts_of(m, ids))} if ids else out


def beside_a_save(account: int, out: dict) -> dict:
    """What is put beside a log's answer: the next step, then the limits that meet what was saved, less what the person never
    wants brought up."""
    return bears_on.at_save(account, with_next_step(account, {**out, **meaning.beside(account, out)}))


def before_page(date, before) -> dict:
    """get_log's date and before: a before that says a day asks for the days before it, which is a page ending the
    day before. Any other before is the last answer's cursor, as it came. A day before the first an entry can have goes on
    as it is, for get_log to refuse by its name."""
    day = rules.to_date(before) if date is None and isinstance(before, str) else None
    if day is None:
        return dict(date=date, before=before)
    return dict(date=(day if day < rules.EARLIEST else day - timedelta(days=1)).isoformat(), before=None)


# ---------------------------------------------------------------- get_figures

def one_name(value):
    """show sent as one name in place of a list of one."""
    return [value] if isinstance(value, str | dict) else value


Show = Annotated[list[str | dict[str, Any]], BeforeValidator(one_name)]
# An answer to a question holds more than its link draws, often enough to answer the next question with no page to show for it.
NEXT_QUESTION = ("The link draws results alone. For their next question, even about a part of this, call get_figures again with "
                 "show as their own word for it, and give its link.")


def with_next_question(answer: dict) -> dict:
    """An answer to a question, its note saying that the next question has a page of its own. One with no link says nothing of it."""
    if not answer.get("links"):
        return answer
    return {**answer, "note": " ".join(filter(None, (answer.get("note"), NEXT_QUESTION)))}


def figures_work(show, over, account: int, from_date=None, to_date=None, context: bool = False, question=None, about=None,
                 then=None) -> dict:
    """get_figures: the figures of what show names over one period, and the one link that draws them
    (page_reads.answer). A name that cannot be read is said beside the others, and refused when it is all there was. With a
    question, or what it is about: what bears on it too (bears_on), and show may be left out."""
    with db.reading():
        read = _figures_asked(show, over, account, from_date, to_date, question, about, then)
        if isinstance(read, dict):
            return read
        ask, missed, beside = read
        if beside is not None:  # their notes are among what bears on it, so context adds nothing
            return with_next_question(page_reads.answer(account, ask, missed, functools.partial(bears_on.begin, beside)))
        answer = page_reads.answer(account, ask, missed, functools.partial(bears_on.begin_quiet, show))
        of = page_reads.notes_of(account, ask) if context else {}
    return with_fitting(answer, account, context, **of)  # its notes are read after, by the choices as they are then


def _figures_asked(show, over, account: int, from_date, to_date, question, about, then) -> tuple | dict:
    """(the ask, the names in it that were not read, what bears on it or None), or the refusal."""
    beside = None
    show = by_name.names(show)
    question, about, then = (None if blank(sent) else sent for sent in (question, about, then))
    if question is not None or about is not None:
        beside = bears_on.asked(account, question, about, show, then)
        if isinstance(beside, dict):
            return beside
        show = show or list(beside.show)
    elif then is not None:
        return rules.error("missing_field", "then goes with a question.",
                           "Send question too: what the person said, word for word. Or put both times in show, such as "
                           "food this month vs last month.", field="question")
    days = as_read(from_date=from_date, to_date=to_date)
    start, end = (rules.to_date(days[name]) for name in ("from_date", "to_date"))
    if start is None and end is not None and isinstance(over, str):  # over held the first of certain days
        first = rules.to_date(over.strip())
        if first is not None:
            start, over = first, None
    if start is None and end is not None:
        return rules.error("missing_field", "to_date needs from_date, the first of the days.",
                           "Send from_date too, or over for how far back up to today.", field="from_date")
    on = None
    if start is not None and end is None and over is None:
        over = start.isoformat()  # one first day alone is a period up to today
    elif start is not None:
        on = (start, end or max(start, _today(account)))
    asked = page_reads.asked(account, show, over, on)
    if isinstance(asked, dict):
        return asked
    ask, missed = asked[0], tracked.with_figures(account, asked[1])
    if not (ask.wants or ask.questions or ask.less):
        of_show = [miss for miss in missed if miss["field"] != "over"]
        near = list(dict.fromkeys(name for miss in of_show if not miss.get("why") for name in miss["nearest"]))
        whys = list(dict.fromkeys(miss["why"] for miss in of_show if miss.get("why")))
        again = [f"Send show again with {'one of ' if len(near) > 1 else ''}{', '.join(near)}."] if near else []
        return rules.error(
            "invalid_field", " ".join(f"Not read: {miss['name']}." for miss in of_show) or "show names nothing.",
            " ".join([*whys, *again]) or f"Send show again with one of {', '.join(pieces.FALLBACK)}.", field="show")
    return ask, missed, beside


def _today(account: int):
    with db.reading() as s:
        return users.today_for(s.get(User, account))


def _guide_file(name: str) -> bytes:
    """A guide's bytes for guide's topics: plateau, the file the plateau review reads; guides, CONTEXT.md. Read as
    every guide file is (context_pilot.guide_bytes): its line endings LF whatever the checkout gave it. workings is no file
    but the words of the services that work the figures out (review.workings), and own_look is made from the choices of a look."""
    from app import context_pilot
    if name == "workings":
        return review.workings().encode("utf-8")
    if name == "own_look":
        return own_look_told.page().encode("utf-8")
    return context_pilot.guide_bytes(context_pilot._CONTRACT if name == "plateau" else GUIDES_FILE)


def context_log_work(account: int) -> dict:
    """log with kind context: memory.py saves the note, from the call as read, with what of it could not be."""
    return memory.from_log(account, dict(_READ.get() or {}), _UNREAD.get())


def guide_work(sent: dict, _account: int, find: Callable[[str], Any] | None = None) -> dict:
    """One guide call's work: the topic's answer, or its refusal, and topic= on the row: the topic answered, or
    none. find(name): a function as it is registered, whose page is made from it (short_list.guide). The served function
    always gives it; without it, guide has the pages of its own alone."""
    from app import agent_text
    held = functools.partial(agent_text.guide_answer, read=_guide_file)
    answer = held(sent) if find is None else short_list.guide(
        sent, find, held, (*log_shape.FOLDED_KINDS, *agent_text.SAID_TOPICS, "context"), guides.LONGER)
    calllog.note("topic", "none" if "error" in answer else answer["topic"])
    return answer


def site_identity(origin: str | None) -> dict:
    """The server's website and icons for serverInfo (icon-addresses.md), from the configured site origin, never a
    request's host. The PNG first, then the SVG. No origin: neither."""
    if origin is None:
        return {}
    return {"website_url": origin,
            "icons": [Icon(src=f"{origin}/static/apple-touch-icon.png", mime_type="image/png", sizes=["180x180"]),
                      Icon(src=f"{origin}/static/favicon.svg", mime_type="image/svg+xml", sizes=["any"])]}


def build_server(settings: Settings, verifier: JwksTokenVerifier, userinfo: UserinfoClient,
                 admission: common.Admission | None = None) -> MCPServer:
    """A fresh server per app: the library's session manager can be started only once. admission: create_app's one
    Admission (D1); a call or a resource read on a server built with none raises."""
    from app import agent_text
    # Each function's result, with the fields whose words are agent_text's. get_log's days: each entry's notes and a
    # day's climbs, what the person said of a day (app/shapes.py), import_note while an import is still being written
    # for them (import_history.span_note), where today stands, and the link that draws them.
    log_result = with_climbs(showing_notes(RESULTS["get_log"], agent_text.ENTRY_NOTES_WORDS), agent_text.CLIMBS_WORDS,
                             agent_text.ENTRY_NOTES_WORDS)
    log_result = with_day_facts(log_result, agent_text.KIND_OF_DAY_WORDS, agent_text.HELD_WORDS)
    log_result = with_import_note(with_older(log_result), agent_text.IMPORT_NOTE_WORDS)
    log_result = nulls_left_out(viewed(with_next(with_standing(log_result), agent_text.NEXT_STEP_WORDS)))
    routines_result = beside_a_plan(RESULTS["get_routines"])
    # One entry's answer, a note's too, or the answer to items.
    edit_result = with_held(note_edit(revised(RESULTS["edit_entry"])), agent_text.HELD_WORDS)
    restore_result = note_entry(revised(RESULTS["restore_entry"]))
    edit_result, restore_result = (with_items(shaped(x, True)) for x in (edit_result, restore_result))
    delete_result = with_about(note_entry(revised(RESULTS["delete_entry"])))
    # log's own answers, by kind: it publishes no output schema, and each answer is held to one of these.
    log_results = {"lifts": with_next(with_held(RESULTS["log_lifts"], agent_text.HELD_WORDS), agent_text.NEXT_STEP_WORDS),
                   "cardio": RESULTS["log_cardio"]}
    log_results |= {kind: showing_notes(RESULTS[f"log_{kind}"], agent_text.ENTRY_NOTES_WORDS)
                    for kind in ("bodyweight", "measurement", "food")} | {"climb": LogClimbResult, "taken": LogTakenResult, "thing": LogTakenResult,
                                                                               "exercise": LogTakenResult}
    log_results = {kind: with_worth_saying(with_ask_field(with_first_log(x, agent_text.FIRST_LOG_WORDS), agent_text.ASK_WORDS),
                                           agent_text.WORTH_SAYING_WORDS) for kind, x in log_results.items()}
    log_results |= {shape: with_first_log(x, agent_text.FIRST_LOG_WORDS) for shape, x in SHAPE_RESULTS.items()}
    data_result = with_queries(with_earlier_targets(RESULTS["get_data"], agent_text.EARLIER_TARGETS_WORDS))
    find_result, save_result = with_repeat(RESULTS["find_food"]), RESULTS["save_food"]
    whoami_result = folded_whoami(agent_text)
    progress_result = viewed(with_next(with_context(shaped(with_review(RESULTS["get_progress"]), False)),
                                       agent_text.NEXT_STEP_WORDS))
    trends_result = with_context(shaped(with_left_out(RESULTS["get_trends"], agent_text.LEFT_OUT_WORDS), False))
    trends_result = viewed(with_import_note(trends_result, agent_text.IMPORT_NOTE_WORDS))
    goals_result = viewed(with_context(shaped(RESULTS["get_goals"], False)))
    figures_result = with_context(Figures)
    import_row, import_result = folded_import(agent_text)
    part_model = part_said()
    revision_words = "Current revision of the entry, as its last answer gave it."
    more_kinds = CLIMB_KIND + agent_text.SHAPE_KINDS + TAKEN_KINDS  # after each function's own kind words
    words = agent_text.descriptions()
    server = SpotterServer(
        name="Spotter",
        version="0.1",
        **site_identity(settings.site_origin),
        instructions=agent_text.INSTRUCTIONS,
        log_level=LIBRARY_LOG_LEVEL,  # the library's own logging.basicConfig would otherwise set INFO
        token_verifier=verifier,
        auth=AuthSettings(
            issuer_url=settings.issuer,
            resource_server_url=settings.mcp_resource_url,
            required_scopes=REQUIRED_SCOPES,  # a token without one gets 403 insufficient_scope
            # The real audience check is the verifier's exact match on aud. The verifier reports the configured
            # address as the token's resource, so this setting only compares that address with itself.
            validate_token_resource=True,
        ),
    )
    # Also set on the logger itself, so it holds even when something else configured logging first.
    logging.getLogger("mcp").setLevel(LIBRARY_LOG_LEVEL)
    wrapper = Wrapper(userinfo, admission)
    wrapper.diagnostics = settings.diagnostic_labels
    wrapper.cards = settings.cards
    words["get_figures"] = agent_text.FIGURES_DESCRIPTION

    def listed(function: str):
        """What puts a function on the list. A chat app draws the page at its card's address each time it answers. Both
        spellings: the standard's, and the older one some apps still read."""
        (title, marks), address = TITLES[function], CARDS[function][1] if settings.cards and function in CARDS else None
        return server.tool(name=function, title=title, description=words[function], annotations=marks,
                           meta=address and {"ui": {"resourceUri": address}, "ui/resourceUri": address})

    server.wrapper = wrapper

    @listed("whoami")
    async def whoami() -> Annotated[CallToolResult, shaped(whoami_result, False)]:
        return await wrapper.call("whoami", whoami_result, lambda account: bears_on.whoami(account, services.whoami(account)))

    @listed("list_exercises")
    async def list_exercises(
        kind: Annotated[str | None, Field(description="lift or cardio: every exercise of that kind.")] = None,
        category: Annotated[str | None, Field(
            description="For lifts: squat, hinge, push, pull, carry, core or accessory. For cardio: walk, run, "
                        "cycle, row, swim, machine or other. Every exercise in it.")] = None,
        search: Annotated[str | None, Field(
            description="A word or two, such as row or hip thrust: up to 10 lifts and activities whose name, other "
                        "names or plain words hold it.")] = None,
    ) -> Annotated[CallToolResult, shaped(ExercisesResult, False)]:
        return await wrapper.call("list_exercises", ExercisesResult,
                                  lambda account_id: services.list_exercises(account_id, kind, category, search))

    # log and guide (contract log-and-guide.md), right after list_exercises: where log_lifts stood in the list. log
    # publishes no output schema (N6): its answer is the kind's own, held to that kind's result model by the wrapper.
    # log, guide, edit_entry and restore_entry work from the call as read (_READ), not from the arguments they declare,
    # which are there for the schema: one entry, or items.
    @listed("log")
    async def log_entry(
        kind: Annotated[str | None, Field(description=agent_text.LOG_KIND_WORDS)] = None,
        items: Annotated[ItemList, Field(description=agent_text.LOG_ITEMS_WORDS)] = None,
        parts: Annotated[list[part_model] | None, Field(description=agent_text.LOG_PARTS_WORDS)] = None,
        details: Annotated[dict[str, Any] | None, Field(
            description=agent_text.LOG_DETAILS_WORDS, json_schema_extra=listing(agent_text.log_details()))] = None,
        date: Annotated[str | None, Field(description=agent_text.LOG_DATE_WORDS)] = None,
        notes: Annotated[str | None, Field(description=agent_text.LOG_NOTES_WORDS)] = None,
        allow_repeat: Annotated[StrictBool, Field(description=log_shape.LOG_REPEAT_DESCRIPTION)] = False,
        key: Key = None,
    ) -> CallToolResult:
        read = _READ.get()
        if memory.is_context(read.get("kind")):  # a note: memory.py's own, before any kind is resolved
            return await wrapper.call("log", LooseNoteSaveResult, context_log_work)
        if reading.several(read):
            return await call_several("log", several_logged(), log_read, with_first_offer, after=beside_a_save)
        # The kind alone says which answer to hold it to. The work routes the call again, once fill has read its days.
        routed = await anyio.to_thread.run_sync(log_shape.route, read)
        return await wrapper.call("log", log_results.get(routed.kind, BaseModel),
                                  functools.partial(with_first_offer, log_one), after=beside_a_save)

    async def call_several(function: str, model: type[BaseModel], step, around=lambda work, *given: work(*given),
                           after=None):
        """A call of items: what is wrong with the list refuses it before anything is read of the account."""
        refused = await anyio.to_thread.run_sync(several_refused, function, _READ.get())
        if refused is not None:
            return await wrapper.call(function, model, lambda _account: refused, refusal=True)
        return await wrapper.call(function, model, functools.partial(around, functools.partial(
            several_work, function, step)), after=after)

    @listed("guide")
    async def guide(
        topic: Annotated[str | None, Field(description=guides.GUIDE_TOPIC_DESCRIPTION)] = None,
        kind: Annotated[str | None, Field(description=GUIDE_KIND_DESCRIPTION)] = None,
    ) -> Annotated[CallToolResult, shaped(RESULTS["guide"], False)]:
        return await wrapper.call("guide", RESULTS["guide"], functools.partial(
            guide_work, dict(_READ.get() or {}), find=server._tool_manager.get_tool))

    @listed("set_goal")
    async def set_goal(
        kind: Annotated[str | None, Field(
            description=f"{GOAL_KINDS_TEXT} For a target to reach or limits to keep; leave out with goal_id, amount_of, or words "
                        "alone.")] = None,
        amount_of: Annotated[str | None, Field(
            description="An amount to keep to: food, protein, carbs, fat, steps, sleep or water each day, workouts or cardio each "
                        "week. target_value is the amount: kcal, g, steps, hours, ml, workouts or minutes. When they say at most, "
                        "send it as high instead, and at least as low.")] = None,
        exercise: Annotated[str | None, Field(
            description="A lift, reps or times_weight goal: the lift. A cardio_best or distance goal: the cardio "
                        "activity. Each in the person's own words. One that is new is kept under them: no search first.")] = None,
        measurement_kind: Annotated[str | None, Field(
            description="A measurement goal: waist, hips, chest, arm, thigh or resting_hr.")] = None,
        distance_km: Annotated[Number | None, Field(
            description="A cardio_best goal: the distance in km, 0.1 to 300, when the person said km. A session at or "
                        "over it counts. A distance goal: its target, in place of target_value. Send distance_km or "
                        "distance_mi, never both.")] = None,
        distance_mi: Annotated[Number | None, Field(
            description="A cardio_best or distance goal: the distance in miles, 0.07 to 186.41, when the person said miles. "
                        "Spotter converts it. Send distance_km or distance_mi, never both.")] = None,
        target_value: Annotated[Number | None, Field(
            description="The target, in the kind's unit. A lift: an estimated one-rep max in weight_unit, above 0 to "
                        "666.67 kg or 1,469.75 lb. Body weight: in weight_unit, 20 to 400 kg or 44.1 to 881.84 lb. A "
                        "measurement: its own unit, cm for a body size, bpm for resting_hr. A cardio_best: minutes "
                        "for the distance, 1 to 600, at a speed from 0.1 to 60 km/h. Reps: 1 to 100. A times_weight: how many "
                        "times, up to 10. A climb: leave it out.")] = None,
        at_weight: Annotated[Number | None, Field(
            description="A reps goal: the weight they are at, in weight_unit. Leave it out with none added.",
            json_schema_extra=shortly)] = None,
        scale: Annotated[str | None, Field(
            description="A climb goal: V, Font, YDS, French, UIAA or Ewbank.", json_schema_extra=shortly)] = None,
        grade: Annotated[str | None, Field(description="A climb goal: the grade to reach.", json_schema_extra=shortly)] = None,
        aim: Annotated[str | None, Field(
            description="Keep, no target, date optional: hold (low/high), between (both).",
            json_schema_extra=shortly)] = None,
        low: Annotated[LimitIn, Field(description="Least.", json_schema_extra=shortly)] = None,
        high: Annotated[LimitIn, Field(description="Most.", json_schema_extra=shortly)] = None,
        target_date: Annotated[str | None, Field(
            description="The date to reach it by, YYYY-MM-DD, after today and at most 5 years on. With none said, leave "
                        "it out: do not ask for one first. With goal_id, the word none takes it away. " + MONTH_END_RULE)] = None,
        text: Annotated[str | None, Field(
            description="What they want, in their words. Alone, for what has no number, such as get abs: it is kept as a note.")] = None,
        start_value: Annotated[Number | None, Field(
            description="Where the person is now, in the kind's unit, weight_unit for a lift or body weight. Used only "
                        "when nothing is logged yet to start from. Left out, the first entry is the start.")] = None,
        direction: Annotated[str | None, Field(
            description="A body weight or measurement goal: down or up, when they say which.", json_schema_extra=shortly)] = None,
        weight_unit: Annotated[str | None, Field(
            description="kg or lb: the unit of target_value and start_value for a lift or body weight goal, as the "
                        "person said it. Leave it out for the person's units.weight. Never convert a number "
                        "yourself.")] = None,
        goal_id: Annotated[Whole | None, Field(
            description="To change a goal: its id, from set_goal or get_figures, with show goals. Leave out for a "
                        "new goal.")] = None,
        status: Annotated[str | None, Field(
            description="With goal_id: hit (reached), dropped, or open (reopen). With amount_of: dropped takes it away.")] = None,
        revision: Annotated[StrictInt | None, Field(description=GOAL_REVISION)] = None,
        key: Key = None,
    ) -> Annotated[CallToolResult, shaped(RESULTS["set_goal"], True)]:
        data = _sent(kind=kind, exercise=exercise, measurement_kind=measurement_kind, distance_km=distance_km,
                     distance_mi=distance_mi, target_value=target_value, target_date=target_date, text=text,
                     start_value=start_value, weight_unit=weight_unit, goal_id=goal_id, status=status,
                     revision=revision, at_weight=at_weight, scale=scale, grade=grade, aim=aim, low=low, high=high,
                     direction=direction, amount_of=amount_of)
        return await wrapper.call("set_goal", RESULTS["set_goal"],
                                  lambda account: exercises_own.keeping(account, goals.named(data),
                                      lambda: services.set_goal(account, data, "claude")))

    @listed("get_progress")
    async def get_progress(
        exercise: Annotated[str | None, Field(
            description="A lift or a cardio activity, as list_exercises gives it. Leave out for every lift.")] = None,
        plan: Annotated[StrictBool, Field(description=PLAN_WORDS)] = False,
        recovery_gap: Annotated[Literal["sleep"] | None, Field(description=RECOVERY_GAP_WORDS)] = None,
        from_date: Annotated[str | None, Field(description=CLIMB_FROM_WORDS)] = None,
        to_date: Annotated[str | None, Field(description=CLIMB_TO_WORDS)] = None,
        scale: Annotated[str | None, Field(description=CLIMB_SCALE_WORDS)] = None,
        context: Annotated[StrictBool, Field(description=CONTEXT_WORDS)] = False,
    ) -> Annotated[CallToolResult, progress_result]:
        climbing = isinstance(exercise, str) and " ".join(exercise.casefold().split()) in progress.CLIMB_WORDS

        def work(account: int) -> dict:
            answer = review.told(account, progress.review(account, exercise, plan=plan, recovery_gap=recovery_gap,
                                                          scale=scale, **as_read(from_date=from_date, to_date=to_date)))
            if answer.get("lift"):
                answer |= due.beside(account, due.LIFT, [answer["lift"]["exercise"]])
            return with_fitting(with_view("get_progress", {"exercise": exercise}, answer), account, context,
                                exercise=None if climbing else exercise,
                                subject="training" if climbing or exercise is None else None)
        return await wrapper.call("get_progress", progress_result, work)

    @listed("update_settings")
    @with_wants
    async def update_settings(
        time_zone: Annotated[str | None, Field(
            description="An IANA time zone name, such as Asia/Kolkata, from the city the person is in. "
                        "Not an abbreviation or an offset.")] = None,
        calorie_target_kcal: Annotated[Whole | None, Field(
            description="The daily calorie target, 800 to 10,000. null clears it.")] = not_sent(),
        protein_target_g: Annotated[Whole | None, Field(
            description="The daily protein target in grams, 1 to 2,500. null clears it.")] = not_sent(),
        carbs_target_g: Annotated[Whole | None, Field(
            description="The daily carbs target in grams, 1 to 2,500. null clears it.")] = not_sent(),
        fat_target_g: Annotated[Whole | None, Field(
            description="The daily fat target in grams, 1 to 1,111. null clears it.")] = not_sent(),
        target_sessions_per_week: Annotated[Whole | None, Field(
            description="Training sessions a week the person aims for, 0 to 14. null clears it.")] = not_sent(),
        target_cardio_minutes_per_week: Annotated[Whole | None, Field(
            description="Cardio minutes a week the person aims for, 0 to 3,000. null clears it.")] = not_sent(),
        add_back_exercise_kcal: Annotated[StrictBool | None, Field(
            description="true adds cardio calories back to the day's food total (net calories); false stops it.")]
            = not_sent(),
        weight_unit: Annotated[str | None, Field(
            description="kg or lb: how every page and every summary shows weights. Set it when the person asks, or "
                        "when they answer a units_note. No stored number changes.")] = None,
        distance_unit: Annotated[str | None, Field(
            description="km or mi: how every page and every summary shows distances, paces and speeds. Set it when "
                        "the person asks, or when they answer a units_note. No stored number changes.")] = None,
        suggest_questions: Annotated[StrictBool | None, Field(description=agent_text.SUGGEST_QUESTIONS_WORDS)] = None,
        towards: Annotated[list[str] | str | None, Field(description=agent_text.TOWARDS_WORDS)] = not_sent(),
        key: Key = None,
        **answers,
    ) -> Annotated[CallToolResult, shaped(UpdateSettingsResult, True)]:
        # A target sent as null is passed on, so the service clears it, and so is an answer, a skip; one left out is not
        # passed at all.
        data = {**_sent(time_zone=time_zone, weight_unit=weight_unit, distance_unit=distance_unit,
                        suggest_questions=suggest_questions),
                **_nullable(calorie_target_kcal=calorie_target_kcal, protein_target_g=protein_target_g,
                            carbs_target_g=carbs_target_g, fat_target_g=fat_target_g,
                            target_sessions_per_week=target_sessions_per_week,
                            target_cardio_minutes_per_week=target_cardio_minutes_per_week,
                            add_back_exercise_kcal=add_back_exercise_kcal, towards=towards, **answers)}
        return await wrapper.call("update_settings", UpdateSettingsResult,
                                  lambda account: services.update_settings(account, data, "claude"))

    @listed("get_log")
    async def get_log(
        date: Annotated[str | None, Field(
            description="The last day to show, YYYY-MM-DD. Leave out for today.")] = None,
        days: Annotated[Whole | None, Field(
            description="How many days to show, ending on date: 1 to 14. Leave out for one day.",
            json_schema_extra={"minimum": LOG_DAYS[0], "maximum": LOG_DAYS[1]})] = None,
        before: Annotated[str | None, Field(description=BEFORE_WORDS)] = None,
        card: Annotated[StrictBool, Field(description=agent_text.CARD_WORDS)] = True,  # noqa: ARG001
    ) -> Annotated[CallToolResult, log_result]:
        def work(account: int) -> dict:
            asked = before_page(**as_read(date=date, before=before))
            answer = log_service.get_log_page(account, climbs=True, **_sent(days=days), **asked)
            if "standing" in answer:  # its days end today
                answer |= due.beside(account, due.TODAY)
            return with_view("get_log", _sent(date=date, days=days), answer)
        return await wrapper.call("get_log", log_result, work)

    @listed("edit_entry")
    async def edit_entry(
        kind: Annotated[str | None, Field(
            description=KIND_DESCRIPTION + more_kinds + WORKS_KIND + agent_text.WITH_ITEMS)] = None,
        entry_id: Annotated[Whole | None, Field(description=ENTRY_ID_DESCRIPTION + agent_text.WITH_ITEMS)] = None,
        items: Annotated[ItemList, Field(description=agent_text.EDIT_ITEMS_WORDS)] = None,
        weight: Annotated[Said, Field(description=agent_text.EDIT_WEIGHT_WORDS)] = None,
        distance: Annotated[Said, Field(description=agent_text.EDIT_DISTANCE_WORDS)] = None,
        date: Annotated[str | None, Field(description="The new date, YYYY-MM-DD.")] = None,
        notes: Annotated[str | None, Field(description=agent_text.EDIT_NOTES_WORDS)] = not_sent(),
        sets: Annotated[list[set_said()] | None, Field(
            description="A lift session's whole new set list, in order: 1 to 60 sets. It replaces every set.")] = None,
        set_details: Annotated[list[set_said()] | None, Field(
            description=agent_text.SET_DETAILS_WORDS, json_schema_extra=shortly)] = None,
        details: Annotated[SaidOfWhole, Field(description=agent_text.EDIT_DETAILS_WORDS, json_schema_extra=shortly)] = None,
        kg: Annotated[Number | None, Field(
            description="A weigh-in's new weight in kg, 20 to 400. Send kg or lb, never both.")] = None,
        lb: Annotated[Number | None, Field(
            description="A weigh-in's new weight in lb, 44.1 to 881.84, as said.")] = None,
        value: Annotated[Number | None, Field(
            description="A measurement's or a number's new value, in its unit.", json_schema_extra=shortly)] = None,
        unit: Annotated[str | None, Field(
            description="in, for a body size in inches.", json_schema_extra=shortly)] = None,
        word: Annotated[str | None, Field(description="An event's words, or a test's name.")] = not_sent(),
        moment: Annotated[str | None, Field(description="A number's: before, during or after.")] = not_sent(),
        method: Annotated[str | None, Field(description="How a test was done.")] = not_sent(),
        meal: Annotated[str | None, Field(description="A food entry's meal: breakfast, lunch, dinner or snack.")] = None,
        description: Annotated[str | None, Field(description="A food entry's new description.")] = None,
        kcal: Annotated[Number | None, Field(
            description="A food entry's calories, as the person stated them. It becomes their own number.")] = None,
        estimated: Annotated[StrictBool | None, Field(
            description="true when you worked kcal out: it stays an estimate.")] = None,
        protein_g: Annotated[Number | None, Field(
            description="A food entry's protein in grams, as stated. null clears it.")] = not_sent(),
        carbs_g: Annotated[Number | None, Field(
            description="A food entry's carbs in grams, as stated. null clears it.")] = not_sent(),
        fat_g: Annotated[Number | None, Field(
            description="A food entry's fat in grams, as stated. null clears it.")] = not_sent(),
        portion: Annotated[str | None, Field(
            description="A food entry's portion, how much was eaten, in the person's words. null clears it.")]
            = not_sent(),
        grams: Annotated[Number | None, Field(description=agent_text.EDIT_GRAMS_WORDS, json_schema_extra=shortly)] = None,
        servings: Annotated[Number | None, Field(description=agent_text.EDIT_SERVINGS_WORDS, json_schema_extra=shortly)] = None,
        exercise: Annotated[str | None, Field(
            description="A cardio entry's activity, as list_exercises gives it.")] = not_sent(),
        minutes: Annotated[Number | None, Field(description="A cardio entry's minutes, 1 to 600.")] = None,
        distance_km: Annotated[Number | None, Field(
            description="A cardio entry's distance in km. null clears it.")] = not_sent(),
        distance_mi: Annotated[Number | None, Field(
            description="A cardio entry's distance in miles, as said. null clears it.")] = not_sent(),
        incline_pct: Annotated[Number | None, Field(
            description="A cardio entry's incline in percent. null clears it.")] = not_sent(),
        speed_kmh: Annotated[Number | None, Field(
            description="A cardio entry's speed in km/h. null works it out from distance and minutes.")] = not_sent(),
        speed_mph: Annotated[Number | None, Field(
            description="A cardio entry's speed in miles an hour, as said.")] = not_sent(),
        avg_hr: Annotated[Whole | None, Field(
            description="A cardio entry's average heart rate in bpm. null clears it.")] = not_sent(),
        machine_kcal: Annotated[Whole | None, Field(
            description="The calories the machine or watch showed. null clears it.")] = not_sent(),
        revision: Annotated[StrictInt | None, Field(description=revision_words)] = None,
        scale: Annotated[str | None, Field(description="A climb's grading system, such as V or Font.")] = None,
        grade: Annotated[str | None, Field(description="A climb's grade, such as V4.")] = None,
        attempts: Annotated[Whole | None, Field(description="A climb's attempts, 1 to 1,000. null clears it.")] = not_sent(),
        completed: Annotated[StrictBool | None, Field(description="Whether the climb was completed.")] = None,
        text: Annotated[str | None, Field(description="A note's new text, 1 to 1,024 characters.")] = None,
        state: Annotated[str | None, Field(
            description=MEMORY_STATE_WORDS + agent_text.EDIT_STATE_WORDS)] = None,
        until: Annotated[str | None, Field(
            description="An event's last day, YYYY-MM-DD, only when the person gave one. null clears it. For a note, "
                        "send lasts.")] = not_sent(),
        about: Annotated[list[str] | str | None, Field(description=agent_text.NOTE_ABOUT_WORDS)] = None,
        lasts: Annotated[str | None, Field(description=agent_text.NOTE_LASTS_WORDS)] = None,
        note_kind: Annotated[str | None, Field(description=agent_text.NOTE_KIND_WORDS)] = not_sent(),
        unsaid: Annotated[list[str] | str | None, Field(description=agent_text.NOTE_UNSAID_WORDS)] = not_sent(),
        subject: Annotated[str | None, Field(description=BEFORE_ABOUT)] = not_sent(),
        body_region: Annotated[str | None, Field(description=BEFORE_ABOUT)] = not_sent(),
        for_date: Annotated[str | None, Field(
            description="An aim's own day, YYYY-MM-DD. null clears it.")] = not_sent(),
        key: Key = None,
    ) -> Annotated[CallToolResult, shaped(edit_result, True)]:
        tool = server._tool_manager.get_tool("edit_entry")
        if reading.several(_READ.get()):
            return await call_several("edit_entry", edit_result,
                                      lambda _foods, account, item: edit_read(tool, account, item))
        return await wrapper.call("edit_entry", edit_result,
                                  lambda account, _foods=None: alone(edit_read(tool, account, _READ.get())))

    @listed("restore_entry")
    async def restore_entry(
        kind: Annotated[str | None, Field(
            description=RESTORE_KIND_DESCRIPTION + more_kinds + PLAN_RESTORE_KIND + agent_text.WITH_ITEMS)] = None,
        entry_id: Annotated[Whole | None, Field(description=RESTORE_ID_DESCRIPTION + agent_text.WITH_ITEMS)] = None,
        items: Annotated[ItemList, Field(description=agent_text.RESTORE_ITEMS_WORDS)] = None,
        undo_edit: Annotated[StrictBool, Field(
            description="true undoes the last edit of this entry, which must be live: the values from before it "
                        "come back. An edit can be undone for 90 days.")] = False,
        revision: Annotated[StrictInt | None, Field(description=revision_words)] = None,
        key: Key = None,
    ) -> Annotated[CallToolResult, shaped(restore_result, True)]:
        tool = server._tool_manager.get_tool("restore_entry")
        if reading.several(_READ.get()):
            return await call_several("restore_entry", restore_result,
                                      lambda _foods, account, item: restore_read(tool, False, account, item))
        return await wrapper.call("restore_entry", restore_result,
                                  lambda account, _foods=None: restore_read(tool, True, account, _READ.get()))

    @listed("delete_entry")
    async def delete_entry(
        kind: Annotated[str | None, Field(
            description=DELETE_KIND_DESCRIPTION + more_kinds + " With about: context, or leave it out.")] = None,
        entry_id: Annotated[Whole | None, Field(description=RESTORE_ID_DESCRIPTION + " Or send about.")] = None,
        about: Annotated[list[str] | str | None, Field(description=agent_text.DROP_ABOUT_WORDS)] = None,
        confirm: Annotated[str | None, Field(
            description="The confirm code from this entry's preview, when it gave one. Leave it out on the first "
                        "call. Send it only after the person has seen the entry and said yes.")] = None,
        revision: Annotated[StrictInt | None, Field(description=revision_words)] = None,
        key: Key = None,
    ) -> Annotated[CallToolResult, shaped(delete_result, True)]:
        def work(account: int) -> dict:
            if about is not None:
                return services.entries.drop_about(account, about, kind, entry_id, may_delete=DELETE_CHECK)
            missing = [rules.error("missing_field", f"{name} is missing.", f"Give {name}. {agent_text.DROP_ABOUT_FIX}", field=name)
                       for name, value in (("kind", kind), ("entry_id", entry_id)) if value is None]
            if missing:
                return rules.combine(missing)
            if revision is None:
                return revision_needed(account, "delete_entry", kind, entry_id, may_delete=DELETE_CHECK)
            out = services.delete_entry(account, kind, entry_id, "claude", **_sent(confirm=confirm, revision=revision),
                                        may_delete=DELETE_CHECK)
            return as_it_stands(out, account, "delete_entry", kind, entry_id, may_delete=DELETE_CHECK)
        return await wrapper.call("delete_entry", delete_result, work)

    @listed("find_food")
    async def find_food(
        query: Annotated[str, Field(description="What the person ate, in their words, such as banana or roti.")],
        limit: Annotated[Whole | None, Field(
            description="How many of each kind of match to return. Leave out for 8.")] = None,
        repeat: Annotated[StrictBool, Field(description=REPEAT_WORDS)] = False,
        food_id: Annotated[Whole | None, Field(description=REPEAT_FOOD_WORDS)] = None,
        servings: Annotated[Number | None, Field(description=REPEAT_SERVINGS_WORDS)] = None,
    ) -> Annotated[CallToolResult, find_result]:
        sent = _sent(limit=limit)
        if repeat or food_id is not None or servings is not None:
            return await wrapper.call("find_food", find_result, lambda account: food.find_food_repeat(
                account, query, limit, food_id=food_id, servings=servings) if repeat else rules.error(
                "invalid_field", "food_id and servings go with repeat true.", "Send repeat true with them."))
        return await wrapper.call("find_food", find_result,
                                  lambda account: services.find_food(account, query, **sent))

    @listed("save_food")
    async def save_food(
        name: Annotated[str, Field(description="The food's name, as the person says it, such as Roti.")],
        serving_label: Annotated[str | None, Field(
            description="What one serving is, such as 1 roti or 1 bowl. Needed but for a meal, which is 1 meal when "
                        "left out.")] = None,
        kcal_per_serving: Annotated[Number | None, Field(
            description="Calories in one serving, as the person gave them, 0 to 5,000. Needed but with items.")] = None,
        estimated: Annotated[StrictBool | None, Field(
            description="true when you worked the kcal out yourself, always: each entry logged from it is then marked as an "
                        "estimate. false when the person or a label gave it. Not with items: each has its own.")] = None,
        grams_per_serving: Annotated[Number | None, Field(description="Grams in one serving, if known.")] = None,
        protein_g_per_serving: Annotated[Number | None, Field(
            description="Protein in grams in one serving, as the person gave it, 0 to 1,250. Not with items. Left "
                        "out, a saved one is kept; null clears it.")] = not_sent(),
        carbs_g_per_serving: Annotated[Number | None, Field(
            description="Carbs in grams in one serving, as the person gave them, 0 to 1,250. Not with items. Left "
                        "out, a saved one is kept; null clears it.")] = not_sent(),
        fat_g_per_serving: Annotated[Number | None, Field(
            description="Fat in grams in one serving, as the person gave it, 0 to 555. Not with items. Left out, a "
                        "saved one is kept; null clears it.")] = not_sent(),
        macros_estimated: Annotated[StrictBool | None, Field(
            description="true when you worked the protein, carbs and fat out yourself. Left out, they are what the kcal "
                        "is.")] = None,
        items: Annotated[list[MealItemIn] | None, Field(
            description="A meal's foods, 2 to 30: a saved food by saved_food_id with servings, a USDA food by "
                        "usda_fdc_id with grams, or the person's own description and kcal, with any macros they gave. "
                        "A food you estimated goes with estimated true and its portion.")] = None,
        holds: Annotated[list[HeldIn] | None, Field(
            description="What else one serving holds, such as iron, a meal's as a whole. Each entry logged from it takes them. Left out, "
                        "what is saved is kept.")] = None,
        key: Key = None,
    ) -> Annotated[CallToolResult, shaped(save_result, True)]:
        # A macro sent as null is passed on, so the service clears it; one left out is not passed, so a saved one stays.
        data = {**_sent(name=name, serving_label=serving_label, kcal_per_serving=kcal_per_serving,
                        grams_per_serving=grams_per_serving, estimated=estimated, macros_estimated=macros_estimated,
                        items=None if items is None else [x.model_dump(exclude_none=True) for x in items],
                        holds=None if holds is None else [x.model_dump(exclude_none=True, by_alias=True) for x in holds]),
                **_nullable(protein_g_per_serving=protein_g_per_serving, carbs_g_per_serving=carbs_g_per_serving,
                            fat_g_per_serving=fat_g_per_serving)}
        return await wrapper.call("save_food", save_result,
                                  lambda account: services.save_food(account, data, "claude"))

    @listed("get_trends")
    async def get_trends(
        context: Annotated[StrictBool, Field(description=CONTEXT_WORDS)] = False,
    ) -> Annotated[CallToolResult, trends_result]:
        return await wrapper.call("get_trends", trends_result, lambda account: with_fitting(
            with_view("get_trends", {}, review.get_trends(account)), account, context))

    @listed("get_goals")
    async def get_goals(
        include_closed: Annotated[StrictBool, Field(
            description="true also lists the goals marked hit or dropped. Leave out for open goals only.")] = False,
        context: Annotated[StrictBool, Field(description=CONTEXT_WORDS)] = False,
    ) -> Annotated[CallToolResult, goals_result]:
        sent = _sent(include_closed=include_closed or None)
        return await wrapper.call("get_goals", goals_result, lambda account: with_fitting(
            with_view("get_goals", sent, review.told(account, services.get_goals(account, **sent))), account, context,
            subject="aims"))

    @listed("import_entries")
    async def import_entries(
        rows: Annotated[list[import_row], Field(
            description="The rows to bring over, oldest first: 1 to 200 a call, holding at most 1,000 sets and food "
                        "entries together. Keep one day's rows of a kind in the same call. Send the rest in the "
                        "next call.",
            json_schema_extra={"minItems": IMPORT_ROWS[0], "maxItems": IMPORT_ROWS[1]})],
        # Strict: true, false or left out. A loose value ("no", "off", 0) is refused here, never read as false.
        dry_run: Annotated[StrictBool, Field(
            description="true, or left out, checks every row and writes nothing. false writes them. Send false only "
                        "after the person has seen a preview and said yes.")] = not_sent(),
        # No unit has a default: one a row needs and the call left out is the service's missing_unit refusal.
        weight_unit: Annotated[str | None, Field(description=agent_text.IMPORT_WEIGHT_UNIT_WORDS)] = None,
        distance_unit: Annotated[str | None, Field(
            description="km or mi: the unit of every distance in these rows, as the export writes it, and of every "
                        "speed an hour. Needed when a row holds a distance or a speed: a call without it is "
                        "refused.")] = None,
        length_unit: Annotated[str | None, Field(
            description="cm or in: the unit of every body size (waist, hips, chest, arm, thigh) in these rows. "
                        "Needed when a row holds a body size: a call without it is refused.")] = None,
        key: Key = None,
        token: Annotated[str | None, Field(description=agent_text.IMPORT_TOKEN_WORDS)] = None,
        source: Annotated[str | None, Field(description=agent_text.IMPORT_SOURCE_WORDS)] = None,
        own: Annotated[list[str] | None, Field(description=agent_text.IMPORT_OWN_WORDS)] = None,
    ) -> Annotated[CallToolResult, shaped(import_result, True)]:
        # The fields the service takes and nothing else: it refuses any other. A row's fields go as sent.
        data = _sent(rows=[r.model_dump(exclude_none=True) for r in rows], dry_run=dry_run, weight_unit=weight_unit,
                     distance_unit=distance_unit, length_unit=length_unit,
                     token=token, source=source, own=own)
        return await wrapper.call("import_entries", import_result,
                                  lambda account: services.import_entries(account, data, "claude"))

    @listed("set_look")
    async def set_look(
        colour: Annotated[str | None, Field(
            description="One colour for all of it, as #rrggbb, from their word: #2ec27e for green. standard: Spotter's own.")] = None,
        hide: Annotated[list[str] | str | None, Field(
            description="What a meal's card leaves out, of what they follow, by its name: calories, protein, carbs, fat, water.")] = None,
        show: Annotated[list[str] | str | None, Field(description="What it brings back, by the same names.")] = None,
        lead: Annotated[str | None, Field(description="The one of them that stands first, and large.")] = None,
        chart: Annotated[str | None, Field(description="The day's calories: bar or dial.")] = None,
        size: Annotated[str | None, Field(description="After a log: full, or short, in words with no graph.")] = None,
        cards: Annotated[str | None, Field(
            description="When a card comes: always, questions (only with an answer to one) or never.")] = None,
        standard: Annotated[StrictBool | None, Field(description="true puts every choice back. Goes alone.")] = None,
        own: Annotated[dict[str, Any] | None, Field(description=agent_text.OWN_LOOK_WORDS, json_schema_extra=listing(own_look_told.INPUTS))] = None,
        new: Annotated[StrictBool | None, Field(description="With own. true: a whole new look, with nothing of the one they have.")] = None,
        back: Annotated[StrictBool | None, Field(description="true: the look in their own words before this one. Goes alone.")] = None,
        keep: Annotated[StrictBool | None, Field(description="true keeps it: only once they said yes to the example.")] = None,
        key: Key = None,
    ) -> Annotated[CallToolResult, shaped(SetLookResult, True)]:
        data = _sent(colour=colour, hide=hide, show=show, lead=lead, chart=chart, size=size, cards=cards, standard=standard, own=own, new=new, back=back,
                     keep=keep)
        return await wrapper.call("set_look", SetLookResult, lambda account: services.set_look(account, data, "claude"))

    # After the others, so everyone's list is those in their order, then this one (SpotterServer.list_tools).
    @listed("send_feedback")
    async def send_feedback(
        text: Annotated[str, Field(
            description="What the person wants to say, in their own words. Up to 10,000 characters.")],
        doing: Annotated[str | None, Field(
            description="What they were doing when it happened, in their words. Leave out when they did not "
                        "say.")] = None,
        expected: Annotated[str | None, Field(
            description="What they expected. Leave out when they did not say.")] = None,
        happened: Annotated[str | None, Field(
            description="What happened instead. Leave out when they did not say.")] = None,
        topic: Annotated[str | None, Field(
            description="What it is about: logging, food, lifts, cardio, goals, import, pages, setup or other. "
                        "Leave out when unsure.")] = None,
        key: Key = None,
    ) -> Annotated[CallToolResult, shaped(SendFeedbackResult, True)]:
        data = _sent(text=text, doing=doing, expected=expected, happened=happened, topic=topic)
        return await wrapper.call("send_feedback", SendFeedbackResult,
                                  lambda account: services.send_feedback(account, data))

    # A routine's two (contract routines.md), after send_feedback, so everyone's list is the ones above, then these;
    # save_program between them (routines-and-programs.md, the note of 2026-11-23), so the two writes stand together.
    @listed("save_routine")
    async def save_routine(
        name: Annotated[str, Field(
            description="The routine's name, as the person says it, such as Push day. 1 to 64 characters.")],
        lifts: Annotated[list[RoutineLiftIn], Field(description=ROUTINE_LIFTS)],
        revision: Annotated[StrictInt | None, Field(description=ROUTINE_REVISION)] = None,
        key: Key = None,
    ) -> Annotated[CallToolResult, shaped(RESULTS["save_routine"], True)]:
        data = _sent(name=name, lifts=[x.model_dump(exclude_none=True) for x in lifts], revision=revision)
        return await wrapper.call("save_routine", RESULTS["save_routine"],
                                  lambda account: exercises_own.keeping(account, routines.named(data),
                                      lambda: services.save_routine(account, data, "claude")))

    @listed("save_program")
    async def save_program(
        name: Annotated[str, Field(description=PROGRAM_NAME)],
        blocks: Annotated[list[ProgramBlockIn], Field(description=PROGRAM_BLOCKS)],
        start_on: Annotated[str | None, Field(description=PROGRAM_START_ON)] = None,
        revision: Annotated[StrictInt | None, Field(description=PROGRAM_REVISION)] = None,
        key: Key = None,
    ) -> Annotated[CallToolResult, shaped(RESULTS["save_program"], True)]:
        data = _sent(name=name, start_on=start_on, blocks=[x.model_dump() for x in blocks], revision=revision)
        return await wrapper.call("save_program", RESULTS["save_program"],
                                  lambda account: services.save_program(account, data, "claude"))

    @listed("get_routines")
    async def get_routines() -> Annotated[CallToolResult, routines_result]:
        return await wrapper.call("get_routines", routines_result,
                                  lambda account: bears_on.beside_a_plan(account, services.get_routines(account)))

    # Data on request's two (contract data-on-request.md), after get_routines, last in the list. Neither
    # description names an area or a field: what_is_logged's answer does.
    @listed("what_is_logged")
    async def what_is_logged() -> Annotated[CallToolResult, WhatIsLoggedResult]:
        return await wrapper.call("what_is_logged", WhatIsLoggedResult,
                                  lambda account: services.what_is_logged(account))

    @listed("get_data")
    async def get_data(
        area: Annotated[str | None, Field(description=agent_text.area_words() + AREA_OR_QUERIES)] = None,
        fields: Annotated[list[str] | None, Field(
            description="The fields to show, as area's words name them. Leave out for every field. Not with "
                        "group_by.")] = None,
        filters: Annotated[dict[str, Any] | None, Field(description=agent_text.DATA_FILTERS_WORDS)] = None,
        from_date: Annotated[str | None, Field(description=agent_text.DATA_FROM_WORDS)] = None,
        to_date: Annotated[str | None, Field(description=agent_text.DATA_TO_WORDS)] = None,
        group_by: Annotated[list[str] | None, Field(
            description="One or two groups: day, week, month, or a group area's words name. Each row is then one "
                        "group.", min_length=1, max_length=2)] = None,
        totals: Annotated[dict[str, Any] | None, Field(
            description="By field, as area's words name them: sum, avg, max, min, count, per_day or share, such as "
                        "{\"kcal\": [\"sum\", \"per_day\"]}.")] = None,
        order: Annotated[str | None, Field(
            description="A column of the answer to sort by, smallest first, or with a minus sign first for largest "
                        "first, such as -kcal_sum. Leave out for newest first, or largest first for groups by a "
                        "field.")] = None,
        limit: Annotated[whole_in(1, 300) | None, Field(
            description="The most rows: 1 to 300. Leave out for 100.")] = None,
        cursor: Annotated[str | None, Field(
            description="more from the last answer, as it came, with the same query.")] = None,
        view: Annotated[str | None, Field(
            description="Area context only: markdown gives the notes as Markdown.")] = None,
        queries: Annotated[list[dict[str, Any]] | None, Field(
            description=QUERIES_WORDS, min_length=1, max_length=5)] = None,
    ) -> Annotated[CallToolResult, data_result]:
        # Null is taken as left out (R2): _sent drops every None.
        data = _sent(area=area, fields=fields, filters=filters, from_date=from_date, to_date=to_date,
                     group_by=group_by, totals=totals, order=order, limit=limit, cursor=cursor, view=view)

        def work(account: int) -> dict:
            asked = as_read(queries=queries)["queries"]
            return data_work(as_read(**data), common.listed(asked), account)
        return await wrapper.call("get_data", data_result, work)

    @listed("get_figures")
    async def get_figures(
        show: Annotated[Show, Field(description=agent_text.SHOW_WORDS, min_length=1, max_length=pieces.NAMES_MAX)] = None,
        question: Annotated[str | None, Field(description=agent_text.QUESTION_WORDS)] = None,
        about: Annotated[list[str] | str | None, Field(description=agent_text.QUESTION_ABOUT_WORDS)] = None,
        then: Annotated[str | None, Field(description=agent_text.THEN_WORDS)] = None,
        over: Annotated[str | None, Field(description=agent_text.OVER_WORDS)] = None,
        from_date: Annotated[str | None, Field(description=agent_text.FIGURES_FROM_WORDS)] = None,
        to_date: Annotated[str | None, Field(description=agent_text.FIGURES_TO_WORDS)] = None,
        context: Annotated[StrictBool, Field(description=CONTEXT_WORDS)] = False,
        card: Annotated[StrictBool, Field(description=agent_text.CARD_WORDS)] = True,  # noqa: ARG001 - read by CARDS, and by no answer
    ) -> Annotated[CallToolResult, figures_result]:
        return await wrapper.call("get_figures", figures_result, functools.partial(
            figures_work, show, over, from_date=from_date, to_date=to_date, context=context, question=question, about=about,
            then=then))

    exercises: list[str] = []  # the exercise list's JSON, once read (D13)
    building = anyio.Lock()  # D13: one first load per server; a read landing during it waits and reads what it built

    def counted() -> None:
        """D13: each resource read counts under the token's subject, the read limit's numbers; past it, refused with
        the existing too_many_reads words."""
        if admission is None:
            raise LookupError(EXERCISES_URI)  # built with no Admission: a wiring fault, never a fresh one
        token = get_access_token()
        over = admission.count("resource", token.subject if token is not None else None, common.READS_LIMIT,
                               common.WRITE_WINDOW_MINUTES * 60)
        if over is not None:
            refusal = common.too_many_reads(*over, common.READS_LIMIT)
            raise ResourceError(f"{refusal['message']} {refusal['fix']}")

    @server.resource(
        CAN_AND_CANT_URI,
        name="can-and-cant",
        title="What Spotter can and cannot tell you",
        description="What Spotter records, what its numbers mean, and what it cannot know.",
        mime_type="text/markdown",
    )
    async def can_and_cant() -> str:
        counted()
        return await _resource(functools.partial(agent_text.CAN_AND_CANT.read_text, encoding="utf-8"))

    def card_pages(name: str, title: str, what: str, today: str, older: str, page: str) -> None:
        """One card's page, at today's address and at any older build's, so the cards of an old chat still draw after a release.
        Its home is the site, and it asks no outside address for anything."""
        says = dict(title=title, description=what, mime_type=APP_MIME_TYPE, meta={"ui": {
            "prefersBorder": False, "domain": settings.site_origin, "csp": {"connectDomains": [], "resourceDomains": []}}})

        @server.resource(today, name=name, **says)
        async def drawn_now() -> str:
            counted()
            return page

        @server.resource(older, name=f"{name}-older", **says)
        async def drawn_before(build: str) -> str:
            counted()
            return page

    for held in CARD_PAGES if settings.cards else ():
        card_pages(*held)

    @server.resource(
        EXERCISES_URI,
        name="exercises",
        title="The exercise list",
        description="Every exercise Spotter knows, as JSON, with its equipment and how its weight is logged.",
        mime_type="application/json",
    )
    async def exercise_list() -> str:
        counted()
        if not exercises:  # built on the first read that works (a failed one is not kept); the list changes at deploy
            async with building:
                if not exercises:  # looked at again under the lock: the read before this one may have built it
                    exercises.append(await _resource(
                        lambda: json.dumps(services.all_exercises(), separators=(",", ":"))))
        return exercises[0]

    registered = {tool.name for tool in server._tool_manager.list_tools()}
    # This check is the guard: the switch alone would let a function without a level through at log_delete.
    expected = {*NEEDS, *FIGURES_READS}
    if registered != expected:
        raise RuntimeError(f"NEEDS does not match the functions: {sorted(registered ^ expected)}")
    short_list.check(registered)
    for tool in server._tool_manager.list_tools():  # every function takes only the fields it lists (decision 1)
        tool.parameters["additionalProperties"] = False
    for tool in server._tool_manager.list_tools():  # the title in the annotations too; a copy, as the hints are shared
        tool.annotations = tool.annotations.model_copy(update={"title": tool.title})
    log_schema = server._tool_manager.get_tool("log").parameters
    log_schema["$defs"][part_model.__name__]["properties"]["movement"]["description"] = agent_text.MOVEMENT_WORDS
    for name in WITH_ITEMS:
        agent_text.show_items(server._tool_manager.get_tool(name).parameters)
    for name in (*WITH_ITEMS, *NULLS_LEFT_OUT):  # room for the fields: the first show each twice, and most of the others' can be left out
        left_out_said_once(server._tool_manager.get_tool(name).output_schema)
    for tool in server._tool_manager.list_tools():
        for published in filter(None, (tool.parameters, tool.output_schema)):
            published.pop("title", None)  # the model's own name: the function's stands above it
            untitled(published)
    return server


def names_in(schema: dict, inside: bool = True) -> set[str]:
    """The names a function's schema publishes: its arguments and the fields of every object in it, to its end. inside
    False: without the fields of an object that an argument writes out where it stands, as log's details does, so the
    arguments and the fields of the items ($defs) alone."""
    named = set(schema.get("properties", {}))
    parts = [*schema.get("$defs", {}).values()]
    if inside:
        parts += [part for key, held in schema.items() if key != "$defs"
                  for part in (held.values() if key == "properties" else held if isinstance(held, list) else [held])]
    return named.union(*(names_in(part, inside) for part in parts if isinstance(part, dict)))


def published_names() -> tuple[frozenset[str], frozenset[str]]:
    """Every name the functions publish, read from their schemas as the list an app reads shows them (as_shown, names_in), and
    those in their own schemas that are not only inside an argument, for the call log (calllog.known_names). The addresses are
    no site's: nothing is asked of them."""
    settings = Settings(authkit_domain="https://names.invalid", mcp_resource_url="https://names.invalid/mcp")
    server = build_server(settings, JwksTokenVerifier(settings), UserinfoClient(settings))
    schemas = {tool.name: tool.parameters for tool in server._tool_manager.list_tools()}
    return (frozenset().union(*(names_in(as_shown(name, schema)) for name, schema in schemas.items())),
            frozenset().union(*(names_in(schema, inside=False) for schema in schemas.values())))


async def _resource(read: Callable[[], str]) -> str:
    """Read a resource in a worker thread. A failure is logged by type and frames, never its message."""
    try:
        return await anyio.to_thread.run_sync(read)
    except DATABASE_DOWN as exc:
        log.warning("MCP resource could not use the database: %s", type(exc).__name__)
        raise ResourceError("Spotter cannot reach its database right now. Retry in a minute.") from None
    except Exception as exc:  # noqa: BLE001
        log.error("MCP resource crashed: %s", calllog.crash_text(exc))
        raise ResourceError("Spotter could not read this resource.") from None

