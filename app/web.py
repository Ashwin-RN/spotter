"""The web pages: the home page, sign-in, Today and every day, editing and deleting entries, Progress,
and Settings.

    /                              Home: what Spotter is, told as one scroll, and how each app adds it at this server's own
                                   address (app/site.py, app/site_apps.py, templates/site)
    /setup                         Set up: every app's steps, the line that starts it, and the rule to paste into the
                                   person's own AI, with where it goes. The same words for everyone, with no page limit
    /hi                            the hi there page whoami hands a new person's assistant: how to set up,
                                   in setup's own order, what to say, what Spotter works out, what it keeps
                                   and does not do, and what stays the person's own. The same words for
                                   everyone, signed in or out, with no page limit (contracts hi-there.md
                                   and first-day.md)
    /faq                           Questions: 9 doubts and their answers, the same for everyone, with no page limit
    /privacy, /health-data, /terms the three policy pages, word for word, for everyone, with no page limit; 503
                                   until OPERATOR_NAME, OPERATOR_CITY, OPERATOR_STATE and CONTACT_EMAIL are set
                                   (contract consent-and-policy.md)
    /sign-in                       the page: the Keep me signed in box and the button (signed in: on to /today)
    /sign-in/go                    the button, a GET: sets the state, the keep tick riding in it, then the provider
    /auth/callback                 checks `state`, finishes the sign-in, finds the user (refreshed, signed in, on to
                                   /today, or /consent while boxes 1 and 2 are not both given); a user marked for
                                   delete is finished first; a new person is held in the session, on to /consent
    /consent                       the three boxes (GET, POST): box 1 makes a held new person's account with the
                                   yeses in one transaction; an account gives the boxes it ticks
    /sign-out                      POST: ends the pages on every device (user.signed_out_at), then this session
    /today                         on to /day/<today in the person's zone>
    /day/{date}                    one day: sessions with sets and bests, the weigh-in, measurements;
                                   prev and next; a weigh-in form and a measurement form (POST to
                                   /day/{date}/weigh-in and /day/{date}/measurement)
    /entries/{kind}/{id}/edit      the fields the kind allows on the web (GET, POST); a saved edit goes back to
                                   the day with "{Kind} saved." and Undo
    /entries/{kind}/{id}/delete    POST: delete, back to the day with "{Kind} deleted." and Undo. GET: the page a delete
                                   through the assistant links to (BACKLOG DELETE-LINK), for any kind delete_entry
                                   takes: the entry and a Delete button that posts to that kind's own delete
    /entries/{kind}/{id}/restore   POST: undo a delete, back to the day; with undo_edit, undo the last edit,
                                   back to the day with "{Kind} edit undone."
    /progress                      one line per lift, the Trends card (get_trends), and the body weight
                                   chart, a line through the weigh-ins; ?weight=1w, 1m, 3m, 1y or all picks the
                                   chart's time frame (1m when missing or unknown)
    /progress/{lift}               one lift: its chart, bests and sessions; ?range=1w, 1m, 3m, 1y or all picks
                                   the chart's time frame (all when missing or unknown)
    /goals                         each open goal as its own card with its path chart (goal_charts), the
                                   closed ones (goal_charts too: one read, hardening D6);
                                   Hit, Drop and Reopen POST to /goals/{goal_id}/status; one form for a new
                                   goal (POST), one kind at a time (?kind=)
    /foods                         the saved foods as a table (list_saved_foods), a fold-out that saves one
                                   (POST, save_food); delete and Undo POST to /foods/{id}/delete and /restore,
                                   and so does the Undo of a food's edit, as an entry's does
    /foods/{id}/edit               one saved food's serving, kcal and grams (GET, POST)
    /routines                      the routines as a table, each item with its plan, the weight get_routines
                                   gives and last time, and no form; delete and Undo POST to /routines/{id}/delete
                                   and /restore. The program's card above them, this week's days from
                                   get_routines' program; its delete and Undo POST to
                                   /routines/program/{id}/delete and /restore
    /settings                      nine cards: the account, the time zone (POST), the units (POST, with its card
                                   field), the targets (POST to /settings/targets), the switch for what Claude may
                                   do (POST to /settings/claude-can) with where a delete is confirmed beside it (POST
                                   to /settings/delete-confirm), how Spotter answers (POST, with its card field:
                                   the questions of app/wants.py, each answer changed or taken back), the person's choices, the
                                   person's data (export, delete), and More (Saved foods, Saved routines, and Sign out for a phone). Each post
                                   lands on its own card, and a GET of /settings/targets, /settings/claude-can or
                                   /settings/delete-confirm goes to that card. With the Terms given and not the health data, only the choices, the data
                                   and Sign out
    /settings/export               POST: a zip of CSVs, one per table the person owns, behind its gate (ExportGate)
    /settings/stop-assistant       POST: takes back sending to the assistant (box 3)
    /settings/stop-health          GET: the export offer and the erase; POST: takes back box 2 and erases the health
                                   log, the account kept
    /settings/delete               GET: what goes; POST: the sign-in at the provider, then every row here,
                                   then the session, then a plain "deleted" page
    PLACEHOLDERS                   every other page links.py names, until its real page is built
    /view                          the page that draws what a link asks for (view_page). Signed out, its link is kept
                                   through the sign-in
    /owner/accounts                every account, with what each has logged, its status, a Suspend or Lift form
                                   (POST to /owner/accounts/status), and the record of the last 20 of those: the
                                   owner's alone, anyone else gets the 404 (contract owner-accounts.md). Not in
                                   PAGES and named by no link but the owner pages' own
    /owner/calls                   the call log: a line per account, one account's calls, or the calls with no
                                   account (contract owner-pages.md), the owner's alone as above
    /owner/feedback                the notes and the calls around each, and a delete for good after a confirm step
                                   (POST to /owner/feedback/delete), the owner's alone as above
    /robots.txt, /sitemap.xml      for crawlers: every page above but the public ones closed, and the public ones
                                   listed, from the site address, never the request's host (listing_routes, added
                                   by main.create_app, not by routes())

A suspended account (owner-accounts.md, decisions 15 to 17) can still sign in, and every row of PAGES and every
placeholder answers it with the one suspended page (403), whose handler is never run, but Export (/settings/export)
and Delete my account (/settings/delete): the page carries both, and Sign out. /, /hi, sign-in and sign-out are never
gated. The status is read from the row current_user loads on every request, so a suspension holds at once.

The person's choices (consent-and-policy.md) are read with the row on every request too, and gate every row of PAGES
after the mark and the status (consent_gated): with no box 1, only /consent, export, delete and sign out open; with
box 1 and not box 2, Settings by GET (restricted), export, delete and the two take-backs; boxes 1 and 2 open every
page. The owner's pages need box 1. Logging off, the time zone form is not drawn.

Every page but /, /setup, /hi, /faq, the three policy pages, /sign-in and /consent needs sign-in. Every web write calls the service Claude's function calls,
then writes a call-log row under the same function name (rule 9 of stage 3), so the write limit counts
web and Claude together. The services' error texts are written for Claude; the pages say what went
wrong in their own words.

The session is Spotter's own signed cookie. After sign-in it holds exactly the user id, the CSRF token,
the provider's session id (for signing out there too) and the sign-in time; later, the time of the last visit
(LAST_VISIT) and, for a kept sign-in, its mark (KEPT). Between the callback and box 1 a new person's subject, email
and name wait in it instead (HELD). No provider token ever goes into it. A session with no visit for SESSION_DAYS is
signed out, counted from the last visit (from the sign-in before the first renewal), and so is one made before the
person's last sign-out. A signed-in visit renews it at most once a RENEW_SECONDS (current_user). The cookie carries
Max-Age only when Keep me signed in was ticked (SessionCookie); otherwise it ends with the browser. Every non-GET
route checks the CSRF token first.

A link a chat gives, to /view or to a delete page, opened signed out goes through the sign-in beside its state (VIEW_KEPT,
kept_link): the callback takes it out with the state and lands on it once, for an account may_land names. An entry's forms
opened from a page of the record carry its link
as back, and landing gives the address of every exit. Both are read by read_view and built again from what it read:
nothing that was sent is ever an address.

A path no route answers gets the designed 404 page (fallback, mounted last by main.create_app), and a crash
in a page route the designed 500 page (PageErrors), both with the page header. Every web write's redirect
carries a mark (marked), so the page after it is calm.

Every form that writes carries a hidden key as its last field, new each time its page is drawn (form_key). The
same form sent again with the same fields writes nothing and lands where the first send did (logged_write,
contract idempotency.md). Sign out and the export write nothing through a service, and carry none.

Both edit forms carry the entry's updated_at as their page drew it, in a hidden field. The service refuses a
form older than the entry's last change (entry_changed, contract edit-history.md): nothing is saved, and the
page says so (changed_page).

Web sign-in fails closed: without the provider values, a session key or the site address, every page
but / and /hi says sign-in is not set up, no session is kept, and MCP is unaffected.

Database calls are synchronous, so they run in a worker thread, never on the event loop. A database that is
not there, or too busy (no free pooled connection, a query or lock wait past its limit), is the not-set-up
page, never a 500.

The page limit: more than PAGE_LIMIT loads of the signed-in pages by one person in PAGE_WINDOW_MINUTES is the
"Too many page loads" page (429), counted in memory (PageLoads). Writes keep the services' write limit.

The tabs that load ahead (contract signed-in-look.md, decision 22): an open tab asks for the other 3 once it is there, and
says so (AHEAD_HEADER). Such a request is no visit: it renews no session, and is counted beside the page limit, never in it.

Units (contract units.md R15 to R17): every render carries the person's units (page()), and every figure, unit word,
form field and chart follows them. Every number is stored in kg and km; a form shows a weight in lb or a distance in
miles under the service's own name for that unit (form_field), filled at the shown step, and an untouched one is never
sent (edit_changes). A kg and km account's pages are as they were.
"""

import asyncio
import contextlib
import hashlib
import inspect
import io
import ipaddress
import json
import logging
import math
import os
import re
import secrets
import tempfile
import threading
import time
import zipfile
from collections import deque
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache, partial
from pathlib import Path, PurePosixPath
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit
from xml.sax.saxutils import escape as xml_escape
from zoneinfo import ZoneInfo

import anyio
from itsdangerous import BadSignature
from jinja2 import Environment, FileSystemLoader, pass_context
from sqlalchemy.exc import IntegrityError, InterfaceError, InternalError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import QueryParams
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import HTTPConnection, Request
from starlette.responses import FileResponse, RedirectResponse, Response, StreamingResponse
from starlette.routing import BaseRoute, Mount, Route, request_response
from starlette.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from sqlalchemy import func, select

from app import calllog, charts, csrf, db, details as said_details, drawn, exercises as exercise_list, formatting, links, mcp_server, rules, services, signed_in_web, site
from app import (
    agent_text, day_rules, finish, fitness_store, grades, measure_store, metrics, pieces, shapes, short_list, users, web_auth,
    weight_store,
)
from app.services import weight as weight_service
from app.config import LOCAL_HOSTS, ROOT, Settings, get_settings
from app.models import CLAUDE_CAN, MEASUREMENT_KINDS, User
from app.services import account as account_checks, asks, body, common, consent, context_activity, lifts, measurements, slips
from app.services import days as days_, glance as page_glance
from app.services import progress as progress_data
from app.services import export as export_service
from app.services import feedback as feedback_service, food as food_service
from app.services import goals as goal_rules, owner as owner_service, programs, trends as trend_rules, usda
from app.services import import_parts, spells, targets as amounts_kept
from app.services import memory, wants as kept_wants
from app.services.routines import page_read as routine_page_read
from app.wants import QUESTIONS, Question

log = logging.getLogger("spotter")

HERE = Path(__file__).resolve().parent


def show_filter(value, quantity: str, widened: bool = False, *, unit: bool = True, page: bool = True,
                units=None) -> str:
    """formatting.show for a template: a page by default, so a no-break space goes before the unit.
    {{ x|show("kcal") }}; unit=False for a cell under a header that names the unit; page=False for
    text that keeps a plain space. units: the person's (contract units.md R15); None is kg and km."""
    return formatting.show(value, quantity, page=page, widened=widened, unit=unit, units=units)


@pass_context
def show_in_context(context, value, quantity: str, widened: bool = False, *, unit: bool = True, page: bool = True,
                    units=None) -> str:
    """The show filter: show_filter in the units the render carries (page() puts the person's in every one). A
    part of _parts.html sees only its arguments, so it is handed units and passes them on."""
    return show_filter(value, quantity, widened, unit=unit, page=page, units=units or context.get("units"))


@pass_context
def field_in_context(context, value, quantity: str, *, units=None) -> str:
    """The field filter: formatting.field in the render's units, so a lb or mi field is filled at the shown step."""
    return formatting.field(value, quantity, units=units or context.get("units"))


def time_utc(value: str, zone) -> str:
    """A call log time (UTC, as owner_service.utc writes it) as the hour and minute in the owner's zone, "14:05": the
    owner's calls tables' clock, beside day_utc's date (owner-pages.md). Unset or not a zone is UTC, as day_utc."""
    try:
        place = ZoneInfo(zone) if zone else timezone.utc
    except (KeyError, ValueError, OSError):
        place = timezone.utc
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(place).strftime("%H:%M")


# The one place numbers and dates reach a template: every figure on a page goes through these filters.
# field gives a form input's value at the decimals the store keeps, or at the shown step in lb or mi.
FILTERS = {"show": show_in_context, "day": formatting.day, "day_heading": formatting.day_heading,
           "days": formatting.days, "day_utc": formatting.day_utc, "time_utc": time_utc,
           "on_day": formatting.on_day, "on_day_utc": formatting.on_day_utc,
           "weekday_letter": formatting.weekday_letter, "field": field_in_context}

# The person's units on a form (contract units.md R15, decision 16): a stored field a form shows in lb or mi is
# drawn and posted under the service's own name for that unit. (stored field) -> (its field in lb or mi, which
# setting decides it). A kg and km account's forms draw and post the stored names, as before.
IN_UNITS = {"kg": ("lb", "weight"), "distance_km": ("distance_mi", "distance"), "speed_kmh": ("speed_mph", "distance")}
STORED_NAME = {other: field for field, (other, _) in IN_UNITS.items()}  # lb -> kg, distance_mi -> distance_km


def form_field(field: str, units=None) -> str:
    """The name a form draws and posts a stored field under, in these units: lb for kg with weights in lb,
    distance_mi and speed_mph for distance_km and speed_kmh with distances in miles, else the field itself."""
    other = IN_UNITS.get(field)
    if other is None or units is None:
        return field
    name, setting = other
    return name if (units.weight == "lb" if setting == "weight" else units.distance == "mi") else field


def posted_names(field: str, form, units=None) -> tuple[str, ...]:
    """The names a posted form carries a stored field under (IN_UNITS), each pair read on its own: kg or lb,
    distance_km or distance_mi, speed_kmh or speed_mph, by the name it posts. A page drawn before the units changed
    (update_settings while it was open) posts the names it drew, so each number is read in the unit it was typed
    in, never the new setting's. A name present but empty counts: emptied is a change. Both names of a pair are
    both given, so the service refuses them as edit_entry and the logging functions do (decision 4), and neither
    value is dropped. A form that posts neither: the name these units draw it under (form_field)."""
    other = IN_UNITS.get(field)
    if other is None:
        return (field,)
    return tuple(name for name in (field, other[0]) if name in form) or (form_field(field, units),)


STYLESHEET = HERE / "static" / "style.css"


def style_version(path: Path = STYLESHEET) -> str | None:
    """The stylesheet's version: the start of the SHA-256 of its bytes. Read once, when the app starts,
    and carried in the stylesheet link's query, so a deploy never serves an old copy from a cache.
    None when the file cannot be read: the pages lose their look, nothing else stops."""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    except OSError:
        log.warning("The stylesheet could not be read, so its link carries no version.")
        return None


def style_href(path: Path = STYLESHEET) -> str:
    """The stylesheet's address for every page head: with its version, or plain without one."""
    version = style_version(path)
    return "/static/style.css" if version is None else f"/static/style.css?v={version}"


def form_key() -> str:
    """A fresh key for one drawn form (contract idempotency.md, decision 11). Every form that writes carries one
    in a hidden field named key, so the same form sent twice writes once (logged_write)."""
    return secrets.token_urlsafe(16)


def _environment() -> Environment:
    env = Environment(loader=FileSystemLoader(str(HERE / "templates")), autoescape=True)
    env.filters.update(FILTERS)
    env.globals["style_href"] = style_href()
    env.globals["form_key"] = form_key
    # The public pages' own (templates/site).
    env.globals.update(site_files=site.FILES, site_pages=site.PAGES, site_menu=site.MENU, site_questions=site.QUESTIONS, site_answers=site.ANSWERS)
    env.filters.update(yours=site.yours, quoted=site.quoted)
    env.globals["unit_word"] = formatting.unit_word  # "Weight ({{ unit_word('weight', units) }})"
    env.globals["form_field"] = form_field  # the name a form field is drawn and posted under, in units
    # The drawings of a link's page, and the filter that holds each number to its unit there.
    env.filters["together"] = charts.together
    env.globals.update(strips_svg=charts.strips_svg, bars_svg=charts.bars_svg, body_figure=charts.body_figure)
    return env


templates = Jinja2Templates(env=_environment())

# D21: the cookie's name on an https site; a browser keeps a __Host- cookie only when it is Secure, has Path=/ and no
# Domain. Plain http (localhost) cannot set Secure, so it keeps the old name there.
SESSION_COOKIE = "__Host-spotter_session"
LOCAL_SESSION_COOKIE = "spotter_session"
# A session ends after this long with no visit (the owner's word, 2026-12-15: "stay signed in, 400 days"). A kept
# sign-in's cookie carries it as Max-Age, set again at each renewal.
SESSION_DAYS = 400
SESSION_SECONDS = SESSION_DAYS * 24 * 3600
# A signed-in visit renews the session at most once in this time: the session middleware writes the cookie only when
# the session changes, so renewing on every request would add a cookie to every answer.
RENEW_SECONDS = 24 * 3600
# A kept sign-in's Max-Age before 2026-12-15. A cookie made then holds no KEPT, so it cannot be told from an unticked
# one, and a renewal would take its Max-Age away. One with no LAST_VISIT is not renewed while younger than this; past
# it, no kept cookie of that time is left in a browser.
OLD_KEPT_SECONDS = 14 * 24 * 3600
MIN_SESSION_SECRET = 32  # characters
USER = "user_id"
PROVIDER_SESSION = "provider_session"
SIGNED_IN_AT = "signed_in_at"  # seconds since 1970, set once at sign-in
LAST_VISIT = "last_visit"  # seconds since 1970, set at each renewal; until the first, the sign-in time stands for it
KEPT = "kept"  # True in a kept sign-in's session, so a renewal sets the cookie's Max-Age again
STATE = "sign_in_state"
PKCE_VERIFIER = "sign_in_verifier"  # D26: the PKCE verifier beside the state while SIGN_IN_PKCE is on, gone with it
STATE_STARTED = "sign_in_started"  # D17: a signed-in start's own start time, beside the state, gone with it
STATE_ASKER = "sign_in_asker"  # D31: the account a fresh sign-in was asked for, beside the state, gone with it
# The link of a chat's that was opened signed out, beside the state, gone with it: the whole path, as kept_link writes it,
# never empty. The sign-in page's address and form carry it under the same name.
VIEW_KEPT = "view"
# What a browser keeps of one cookie, in bytes; it drops a longer one whole. COOKIE_REST: the most that the signature, its
# time and the cookie's attributes take of it.
COOKIE_MAX, COOKIE_REST = 4096, 128
# D31: export, delete account and every owner route need a sign-in no older than this, by SIGNED_IN_AT. A cap:
# revisited from the "Fresh sign-in asked for" line.
FRESH_SIGN_IN_SECONDS = 15 * 60
# D31: where a fresh sign-in lands, by its index, which rides in the state after TO_MARK: the page Export is on (its
# gates send a suspended person to the suspended page and a person with no box 1 to the choices page), the Delete
# page, and the three owner pages. A post is never replayed.
FRESH_TARGETS = ("/settings", "/settings/delete", "/owner/accounts", "/owner/calls", "/owner/feedback")
TO_MARK = ".to"
# D17: the callback refuses, before any exchange, a state this old or more: from the start time a signed-in start kept
# beside it (STATE_STARTED), else from when its cookie was signed (at /sign-in/go). A cap: revisited from the state-age
# line (D25).
STATE_SECONDS = 60 * 60
# D16: a held new person is used for at most HELD_SECONDS after the callback held them (a cap, revisited from the
# hold-age line), and a held post joins an existing account only when it is younger than JOIN_SECONDS (a double
# press, within the 10 s pool wait; revisited from the joined-row line).
HELD_SECONDS = 60 * 60
JOIN_SECONDS = 15
NEW_KEEP = "new_keep"  # D16: a held new person's keep tick, in the signed session from the sign-in itself
# The keep tick rides in the provider's state as this ending (contract consent-and-policy.md, decision 4): the state
# itself is the one thing sent there and back, so the tick needs no key of its own in the cookie.
KEEP_MARK = ".keep"
# A new person's identity, held in the signed session between the callback and box 1 (decision 2): no user row
# before box 1. With them PROVIDER_SESSION, SIGNED_IN_AT (when the callback held them) and the form token.
NEW_SUBJECT, NEW_EMAIL, NEW_NAME = "new_subject", "new_email", "new_name"
HELD = (NEW_SUBJECT, NEW_EMAIL, NEW_NAME)

# Pages links.py names that are not built yet: name -> route path. Each answers, behind sign-in, with a
# short "not built yet" page, so no link Spotter hands out is a dead end. Delete an entry when its
# real page arrives.
PLACEHOLDERS: dict[str, str] = {}

# The kinds of entry the web shows and edits, and the fields it offers for each (decision 7: sets are
# changed through Claude only in this stage).
EDIT_FIELDS = {
    "bodyweight": ("kg", "date", "notes"),
    "measurement": ("value", "date", "notes"),
    "lift_session": ("date", "notes"),
    # The macros and the portion (contract macros-and-asking.md, decision 16): an edit of a macro goes through
    # edit_entry, so its mark becomes the person's.
    "food_entry": ("description", "kcal", "meal", "date", "portion", "protein_g", "carbs_g", "fat_g", "notes"),
    "cardio_entry": ("exercise", "minutes", "distance_km", "incline_pct", "speed_kmh", "avg_hr", "machine_kcal",
                     "notes", "date"),
}


@dataclass(frozen=True)
class PageKind:
    """One kind of entry on the pages, which show, delete and bring back every one of these. words: its one spelling,
    "Weigh-in deleted." at the start of a line and "Edit weigh-in" inside one. view: whether /view gives its lines a
    place and a Delete."""
    words: str
    view: bool = True


PAGE_KINDS = {
    "bodyweight": PageKind("Weigh-in"),
    "measurement": PageKind("Measurement"),
    "lift_session": PageKind("Lift session"),
    "food_entry": PageKind("Food entry"),
    "cardio_entry": PageKind("Cardio session"),
    "climb": PageKind("Climb"),
    "day": PageKind("Kind of day", view=False),
    "event": PageKind("Event", view=False),
    "number": PageKind("Number", view=False),
}
PAGE_WORDS = {kind: row.words for kind, row in PAGE_KINDS.items()}  # the words each kind's strip starts with
KIND_NAMES = {kind: words.lower() for kind, words in PAGE_WORDS.items()}
NUMBER_FIELDS = {"kg", "value", "kcal", "minutes", "distance_km", "incline_pct", "speed_kmh", "avg_hr",
                 "machine_kcal", "kcal_per_serving", "grams_per_serving", "calorie_target_kcal",
                 "target_sessions_per_week", "target_cardio_minutes_per_week", *rules.MACROS, "protein_target_g",
                 "carbs_target_g", "fat_target_g"}
DATE_ERRORS = {"invalid_date", "date_in_future", "date_too_old", "day_taken"}
# The quantity of each number an edit form offers, for formatting.field: the decimals the store keeps.
FIELD_QUANTITIES = {"kg": "weigh_in", "kcal": "kcal", "minutes": "session_time", "distance_km": "km",
                    "incline_pct": "incline", "speed_kmh": "speed", "avg_hr": "bpm", "machine_kcal": "kcal",
                    "kcal_per_serving": "kcal_per_serving", "grams_per_serving": "grams",
                    **dict.fromkeys(rules.MACROS, "grams")}
# The fields a form gained later: the macros (contract macros-and-asking.md) and an entry's notes. A post that does not
# carry one, from a page drawn before it, leaves it as stored: only a field a form drew and sent back empty clears it.
NEWER_FIELDS = frozenset({*rules.MACROS, "portion", "protein_target_g", "carbs_target_g", "fat_target_g", "notes"})
# A food entry's macros on its page, each (its field, its word), in this order; Spotter's macros key for the day.
MACRO_WORDS = (("protein_g", "Protein"), ("carbs_g", "Carbs"), ("fat_g", "Fat"))
DAY_MACRO_KEYS = {"protein_g": "protein", "carbs_g": "carbs", "fat_g": "fat"}

MEALS = ("breakfast", "lunch", "dinner", "snack")
MEAL_CHOICES = tuple((meal, meal.capitalize()) for meal in MEALS)  # the Food fold-out's Meal choices
# Who supplied a food entry's number (rule 13), in words. An estimate is marked on the page.
SOURCE_WORDS = {"you_said": "you said", "saved_food": "saved food", "usda": "USDA", "claude_estimate": "estimate"}
# The same on Today, where each is a sentence of its own.
SOURCE_LINES = {"you_said": "You gave this number.", "saved_food": "From your saved foods.", "usda": "From USDA.",
                "claude_estimate": "Estimate."}
ATTRIBUTION = ("Calorie estimates use MET values from the 2024 Adult Compendium of Physical Activities "
               "(CC BY-NC-ND 4.0).")
# The daily goals in grams sit beside the calorie target (contract macros-and-asking.md, decision 2 A).
TARGET_FIELDS = ("calorie_target_kcal", "protein_target_g", "carbs_target_g", "fat_target_g",
                 "target_sessions_per_week", "target_cardio_minutes_per_week")
DRAWN = "drawn_"  # before a field's name: the hidden field that says what the form drew it with
TARGET_QUANTITIES = {"calorie_target_kcal": "kcal", "target_sessions_per_week": "count",
                     **dict.fromkeys(("protein_target_g", "carbs_target_g", "fat_target_g"), "grams"),
                     "target_cardio_minutes_per_week": "week_minutes"}
FOOD_FIELDS = ("name", "serving_label", "kcal_per_serving", "grams_per_serving")

# An entry's note, on its edit form: the words beside a refused one, then the line under every such field and its most
# characters.
NOTES_HELP = "Keep the notes to 2,000 characters or fewer."
NOTES_BOX = {"hint": "Your assistant sees this note with the entry.", "most": rules.TEXT_MAX}

# What a page says beside a field the service refused, in its own words: (kind, field) -> text.
FIELD_HELP = {
    # The day form's choice for water and steps.
    ("measurement", "mode"): "Choose Add to the day or Set the day's total. Only water and steps add to the day.",
    ("food_entry", "description"): "Give a description, up to 200 characters.",
    ("food_entry", "kcal"): "That kcal was not saved: give a number from 0 to 5,000. It is kept as a whole number.",
    ("food_entry", "meal"): "Choose breakfast, lunch, dinner or snack.",
    ("food_entry", "portion"): f"Say how much you had in up to {rules.TEXT_LIMITS['portion']} characters, or leave it "
                               "empty.",
    **{("food_entry", m): (f"Give the {word.lower()} in grams as a plain number, from "
                           f"{rules.span(*rules.NUMBERS[m][:2], 'grams')}, or leave it empty.")
       for m, word in MACRO_WORDS},
    ("cardio_entry", "exercise"): "Choose an activity from the list.",
    ("cardio_entry", "minutes"): "Give the minutes, from 1 to 600.",
    ("cardio_entry", "distance_km"): "Give the distance in km, from 0.01 to 300, or leave it empty.",
    ("cardio_entry", "incline_pct"): "Give the incline in %, from 0 to 40, or leave it empty.",
    ("cardio_entry", "speed_kmh"): "Give the speed in km/h, from 0.1 to 60, or leave it empty.",
    ("cardio_entry", "avg_hr"): "Give the average heart rate, 30 to 240, as a whole number, or leave it empty.",
    ("cardio_entry", "machine_kcal"): "Give the machine's number, 1 to 5,000, as a whole number, or leave it empty.",
    **{(kind, "notes"): NOTES_HELP for kind in ("bodyweight", "measurement", "food_entry", "cardio_entry")},
    # Foods' two forms: the limits are save_food's own (rules.TEXT_LIMITS, rules.NUMBERS). The kcal and grams lines
    # answer a typed comma or unit ("1,000", "58,5", "40g") as well as the range: save_food takes a plain number only.
    ("saved_food", "name"): f"Give the food a name, up to {rules.TEXT_LIMITS['name']} characters.",
    ("saved_food", "serving_label"): (f"Say what one serving is, such as 1 roti, up to "
                                      f"{rules.TEXT_LIMITS['serving_label']} characters."),
    ("saved_food", "kcal_per_serving"): ("Give the kcal in one serving as a plain number with no comma, from "
                                         f"{rules.span(*rules.NUMBERS['kcal_per_serving'][:2], 'kcal_per_serving')}"
                                         " kcal."),
    ("saved_food", "grams_per_serving"): ("Give the grams in one serving as a plain number, such as 40, from "
                                          f"{rules.span(*rules.NUMBERS['grams_per_serving'][:2], 'grams')} g, "
                                          "or leave it empty."),
}
# The same lines for a field a form draws in lb or mi, keyed by the name it is drawn under (form_field): the range
# is the service's own, moved inward into that unit, as its refusals say it (rules.inward, body.lb_range).
_MILES = rules.inward(rules.NUMBERS["distance_km"][:2], formatting.MI, "km")
_MPH = rules.inward(rules.NUMBERS["speed_kmh"][:2], formatting.MI, "speed")
FIELD_HELP_IN_UNITS = {
    ("bodyweight", "lb"): "That weight was not saved: give it in lb, from {} to {}.".format(*body.lb_range()),
    ("cardio_entry", "distance_mi"): f"Give the distance in miles, from {_MILES[0]} to {_MILES[1]}, or leave it "
                                     "empty.",
    ("cardio_entry", "speed_mph"): f"Give the speed in mph, from {_MPH[0]} to {_MPH[1]}, or leave it empty.",
}
FIRST_FIELD = {"bodyweight": "kg", "measurement": "value", "lift_session": "notes", "food_entry": "description",
               "cardio_entry": "minutes", "saved_food": "name"}
FIELDS_OF = {**EDIT_FIELDS, "saved_food": FOOD_FIELDS}


# The switch's words, the person's only (section L, Settings): its label, then what each of the two settings lets the
# person's assistant do, in one line each, which does not repeat the label drawn right above it. The default comes
# first (models.CLAUDE_CAN): its line says in short what mcp_server.NEEDS lets it call, and the other's says what it takes
# away, deleting, and what a second log still replaces, a kind of measurement with one value a day (measure.py), a log
# the switch does not stop: tests/test_web_account.py holds the two side by side. The stored values never change. No
# text a connected model reads comes from these tables.
CLAUDE_CAN_LINES = {
    "log_delete": "Your assistant can add, change and delete what is in your record, and change settings such as your "
                  "time zone, units and targets. Most deletes need your yes first. Undo brings a deleted entry back.",
    "log": "Everything above except deleting. A new waist or sleep figure still replaces that day's earlier one.",
}
CLAUDE_CAN_LABELS = {"log_delete": "Read, log and delete", "log": "Read and log"}


# Settings (section L): each of its three forms posts to its own card's anchor, and every redirect that answers one
# names that anchor itself, so the person lands on the card that says it was saved. The automatic zone save
# (base.html's #auto-time-zone) is not one of them: it posts to /settings too, with `next` only when its page was
# drawn without an error, so the Time zone card's form carries a field of its own (ZONE_CARD_FIELD, its value the
# card's id) and only a post that carries it lands on the card. (the mark's kind, its card's id)
SETTINGS_CARDS = {"time_zone": "zone", "claude_can": "assistant", "units": "units",
                  # BACKLOG DELETE-LINK: where a delete is confirmed, a second form in the assistant's card.
                  "delete_in_chat": "assistant",
                  "questions": "questions",  # whether Spotter may suggest one
                  "answers": "answers",  # the questions a person is asked once
                  # Your choices (consent-and-policy.md, K4): the choices page and both take-backs land on it.
                  "choices": "choices", "stop_assistant": "choices", "stop_health": "choices"}
ZONE_CARD_FIELD = "card"
# Each card's saved line, by the mark's kind: one at most on a page, in its own card.
SETTINGS_SAVED = {"time_zone": "Time zone saved.",
                  "claude_can": "Your assistant's access saved.", "units": "Units saved.",
                  "delete_in_chat": "Where you confirm a delete saved.",
                  "questions": "Your choice about questions saved.",
                  "answers": "Your answers saved.",
                  "stop_assistant": "Sending to your assistant stopped. It can no longer read or log for you.",
                  "stop_health": "Your health log is erased."}
# Settings restricted (box 1, not box 2): the choices card says so once (appendix D, changed 2026-12-05).
LOGGING_OFF = "Logging is off until you agree to keeping your health data."
# Stop keeping my health data when its erase failed after the take-back: the choices card says so (K4).
NOT_ERASED = "Your health log was not erased. Press Stop keeping my health data again."
# The Your choices card: each box by its label, in consent.BOXES' order (consent-and-policy.md, K4 Settings).
CHOICE_LABELS = {"terms": "Terms", "health": "Your health data", "assistant": "Sending to your assistant"}
# The Units card (contract units.md R16): its two choices, each (the setting, its label, [(value, words)]), the values
# update_settings' own. It posts to /settings with ZONE_CARD_FIELD set to its card's id, so the one Settings route
# that stores a zone stores the units too (units_post).
UNIT_CHOICES = (("weight_unit", "Weights", (("kg", "kg"), ("lb", "lb"))),
                ("distance_unit", "Distances", (("km", "km"), ("mi", "miles"))))
UNITS_ERROR_GENERAL = "The units were not saved. Choose one of each and try again."
# The Questions card (contract figures-phase-1.md, 1n), as the Units card posts (questions_post).
QUESTIONS_ERROR = "Your choice about questions was not saved. Tick the box or leave it empty, then save again."
# The questions of app/wants.py, on Settings' card (contract first-time-set-up.md, piece 5): the line for a
# refusal, a value no choice gives, and what a question already asked is offered beside its choices, to take an answer back.
ANSWERS_ERROR = "Your answers were not saved. Choose from the answers shown, then save again."
NOT_SET = "Not set"
# Each question as a row of Settings: (its name, a choice's words where the question's own are too long for a row).
ANSWER_ROWS = {"next_step": ("Next steps in training", {"no": "Only my numbers", "program": "From my program",
                                                        "when_asked": "When I ask", "always": "Without waiting"}),
               "detail": ("How detailed", {"key_numbers": "Key numbers"}), "missed": ("A missed target", {})}
# What the cards say for a refusal, in the page's own words, by the refusal's code (update_settings and
# set_claude_can give no field). Any other code takes its card's general line. The time zone and the switch say it
# in the card, the targets under each field: their ranges are update_settings' own (rules.NUMBERS).
ZONE_ERROR_WORDS = {code: "That time zone was not recognised, so nothing was changed. Choose your time zone from the "
                          "list." for code in ("unknown_time_zone", "invalid_field")}
# A zone refusal of a post that chose nothing (the list's "Choose your time zone", whose value is empty): the person
# chose no zone, so the line says to choose one, not that their choice was not recognised.
ZONE_ERROR_EMPTY = "Choose your time zone from the list."
ZONE_ERROR_GENERAL = "The time zone was not saved. Choose yours from the list and try again."
SWITCH_ERROR_WORDS = {"invalid_field": "Choose one of the two settings below."}
SWITCH_ERROR_GENERAL = "What your assistant may do was not saved. Choose one of the two and try again."
# Where a delete through the assistant is confirmed (BACKLOG DELETE-LINK): the choice's legend, its two choices as
# (the form's value, its label, its line), the page first as the default, and the warning beside the chat choice.
# Most entries: a note of theirs or an event goes at the first call (memory.delete, entries.delete_entry).
# set_delete_in_chat takes the two values. No text a connected model reads comes from these.
DELETE_CONFIRM_LEGEND = "Where you confirm a delete"
DELETE_CONFIRM_CHOICES = (
    ("page", "On a Spotter page", "For most entries, your assistant gives you a link. You press Delete there."),
    ("chat", "In the chat", "For most entries, your assistant asks, then deletes when you say yes."),
)
DELETE_CONFIRM_WARNING = ('With "In the chat", an assistant running on its own could delete with nobody watching.')
DELETE_CONFIRM_ERROR = "Where you confirm a delete was not saved. Choose one of the two and try again."


def _target_span(field: str) -> str:
    lo, hi, _ = rules.NUMBERS[field]
    return rules.span(lo, hi, TARGET_QUANTITIES[field])


# The calorie and cardio lines answer a typed comma ("2,000") as well as the range: update_settings takes a plain
# whole number.
TARGET_ERROR_WORDS = {
    ("invalid_field", "calorie_target_kcal"): ("Give the calories as a whole number with no comma, from "
                                               f"{_target_span('calorie_target_kcal')} kcal, or leave it empty."),
    **{("invalid_field", f"{m}_target_g"): (f"Give the {m} as a whole number of grams with no comma, from "
                                            f"{_target_span(f'{m}_target_g')} g, or leave it empty.")
       for m in ("protein", "carbs", "fat")},
    ("invalid_field", "target_sessions_per_week"): ("Give lift sessions a week as a whole number from "
                                                    f"{_target_span('target_sessions_per_week')}, or leave it empty."),
    ("invalid_field", "target_cardio_minutes_per_week"): ("Give cardio minutes a week as a plain whole number, such "
                                                          "as 150, from "
                                                          f"{_target_span('target_cardio_minutes_per_week')}, or leave "
                                                          "it empty."),
}
TARGETS_ERROR_GENERAL = "The targets were not saved. Check each field and try again."

# Goals (section L, Set a goal). The form shows one kind at a time, chosen by four segments, each a link to
# /goals?kind={kind}#set-goal. The kind in the address and in the form's hidden field is set_goal's own word for
# it. (kind, the segment's words), in the segments' order.
GOAL_KINDS = (("bodyweight", "Body weight"), ("lift", "Lift"), ("cardio_best", "Cardio time"),
              ("measurement", "Measurement"), ("reps", "Reps"), ("distance", "Distance"), ("climb", "Climb"),
              ("times_weight", "Times body weight"))
GOAL_KIND_FIRST = "bodyweight"  # current when the address names no kind, or one the page does not know
GOAL_MEASUREMENTS = ("waist", "hips", "chest", "arm", "thigh", "resting_hr")  # decision 2: states, not daily amounts
GOAL_FIELDS = ("kind", "exercise", "measurement_kind", "distance_km", "target_value", "target_date", "start_value",
               "text", "distance_mi", "weight_unit", "at_weight", "scale", "grade")
# With weights in lb the form carries weight_unit lb as a hidden field, so its targets are read in lb; set_goal reads
# a bare value from the web as kg, so a kg form carries none and is as it was. With distances in miles its distance
# is drawn and posted as distance_mi (form_field).
GOAL_WEIGHT_UNIT = "weight_unit"
# Each kind's fields, in the form's order. No start is asked for: with nothing logged the goal
# starts from its first entry. One that was typed (start_value) is drawn before the target, with its own line.
GOAL_KIND_FIELDS = {"bodyweight": ("target_value", "target_date", "text"),
                    "lift": ("exercise", "target_value", "target_date", "text"),
                    "cardio_best": ("exercise", "distance_km", "target_value", "target_date", "text"),
                    "measurement": ("measurement_kind", "target_value", "target_date", "text"),
                    "reps": ("exercise", "at_weight", "target_value", "target_date", "text"),
                    "distance": ("exercise", "distance_km", "target_date", "text"),
                    "climb": ("scale", "grade", "target_date", "text"),
                    "times_weight": ("exercise", "target_value", "target_date", "text")}
# What the form says for each set_goal refusal a person can reach from it, in the page's own words, keyed by the
# refusal's error code and its field: never by its message. A line that differs by kind is a {kind: line} table.
# A measurement's range line names the measurement chosen: {what}, {unit}, {span} and {whole} are filled from
# rules.MEASUREMENTS. A cardio time's {minutes} is the range for the distance on the form (goals.time_limits: 1 to 600
# with none). The ranges are the service's own (rules, services.goals), never typed here.
_BODYWEIGHT_SPAN = rules.span(*rules.BODYWEIGHT_KG, "goal_target")
_LIFT_MOST = formatting.show(goal_rules.TARGETS["lift"][1], "goal_target", unit=False)
_DISTANCE_SPAN = rules.span(*goal_rules.DISTANCE_KM, "goal_target")
_KIND_LINE = f"Choose a kind of goal above: {rules.either(words for _, words in GOAL_KINDS)}."
_EXERCISE_LINE = {kind: {"lift": "Choose a lift from the list.", "cardio": "Choose an activity from the list."}[row.exercise]
                  for kind, row in goal_rules.KINDS.items() if row.exercise}
_SPANS = {"reps": "Give reps as a whole number, 1 to 100.", "times_weight": "Give how many times your body weight, more than 0 and at most 10."}
_MEASUREMENT_LINE = "Choose a measurement from the list."
_DAILY = [measurements.kind_word(k).lower() for k in goal_rules.DAILY_AMOUNTS]  # steps, sleep, water: amounts the form does not set
_DAILY_WORDS = ", ".join(_DAILY[:-1]) + " or " + _DAILY[-1]
GOAL_ERROR_WORDS: dict[tuple[str, str], str | dict[str, str]] = {
    ("missing_field", "kind"): _KIND_LINE,
    ("invalid_field", "kind"): _KIND_LINE,
    ("missing_field", "exercise"): _EXERCISE_LINE,
    ("unknown_exercise", "exercise"): _EXERCISE_LINE,
    ("invalid_field", "exercise"): _EXERCISE_LINE,
    ("missing_field", "distance_km"): {"cardio_best": "Give the distance the time is for, in km.", "distance": "Give the distance you aim for, in km."},
    ("invalid_field", "distance_km"): f"Give the distance in km, from {_DISTANCE_SPAN}.",
    ("missing_field", "measurement_kind"): _MEASUREMENT_LINE,
    ("invalid_kind", "measurement_kind"): _MEASUREMENT_LINE,
    ("missing_field", "target_value"): {
        "bodyweight": "Give the weight you aim for, in kg.",
        "lift": "Give the estimated max you aim for, in kg.",
        "cardio_best": "Give the time you aim for, in minutes.",
        "measurement": "Give a target for your {what}, in {unit}.", **_SPANS},
    ("invalid_field", "target_value"): {
        "bodyweight": f"Give the weight you aim for in kg, from {_BODYWEIGHT_SPAN}.",
        "lift": f"Give the estimated max you aim for in kg, more than 0 and at most {_LIFT_MOST}.",
        "cardio_best": "Give the time you aim for in minutes, from {minutes}.",
        "measurement": "Give a target for your {what} in {unit}, from {span}{whole}.", **_SPANS},
    # A new body weight or measurement goal takes its direction from the target, so only a lift or a cardio time
    # can point the wrong way from the form. Each line holds with the start inside its range and at its end, where
    # no target the other side can be set, so it tells no one to do what cannot be done.
    ("wrong_direction", "target_value"): {
        "lift": "A lift goal aims above your estimated max now, and this target is not above it.",
        "cardio_best": "A cardio time goal aims below your time now, and this target is not below it.",
        "reps": "A reps goal aims above the most you do now, and this target is not above it.",
        "distance": "A distance goal aims above your longest session now, and this target is not above it.",
        "times_weight": "This goal aims above where you are now, and this target is not above it."},
    ("missing_field", "scale"): "Choose a scale from the list.", ("invalid_field", "scale"): "Choose a scale from the list.",
    ("missing_field", "grade"): "Give the grade you aim for, such as V6 or 6c+.",
    ("invalid_field", "grade"): "That is not a grade of this scale: give it as the scale writes it.",
    ("missing_field", "at_weight"): "Give the weight the reps are at.",
    ("invalid_field", "at_weight"): "Give a weight this lift takes, or leave it empty for a lift done with none added.",
    ("target_is_start", "target_value"): "That target is where you are now: give one above or below it.",
    ("invalid_date", "target_date"): "That is not a day: choose one after today.",
    ("date_not_in_future", "target_date"): "Choose a day after today.",
    ("date_too_far", "target_date"): f"Choose a day at most {rules.GOAL_YEARS} years from today.",
    ("invalid_field", "start_value"): {
        "bodyweight": f"Give your weight now in kg, from {_BODYWEIGHT_SPAN}.",
        "lift": f"Give your estimated max now in kg, more than 0 and at most {_LIFT_MOST}.",
        "cardio_best": "Give your time now in minutes, from {minutes}.",
        "measurement": "Give your {what} measurement now, in {unit}, from {span}{whole}.", **_SPANS,
        "distance": "Give the longest you can go now, as a distance."},
    # D37: a new goal past the cap on open goals; a reopen past it gets the same line on its own page (goal_status_page)
    ("too_many_goals", None): f"{goal_rules.GOALS_OPEN} goals are open, the most an account keeps: mark one hit or "
                              "dropped, then set this one.",
    ("invalid_field", "text"): f"Keep the notes to {formatting.show(rules.TEXT_MAX, 'count')} characters or fewer, "
                               "in plain text.",
    # A distance sent in miles (units.md R12): the form draws distance_mi with distances in miles. Its range is
    # set_goal's own, moved inward into miles as its refusal says it.
    ("invalid_field", "distance_mi"): "Give the distance in miles, from {} to {}.".format(
        *rules.inward(goal_rules.DISTANCE_KM, formatting.MI, "km")),
}
# The lines that name a unit, in lb and in miles (units.md R15): what the form says in place of GOAL_ERROR_WORDS'
# line for the same refusal, with weights in lb or distances in miles. The ranges are set_goal's own, moved inward
# into lb as its refusals say them (rules.inward). A line of a kind not named here is GOAL_ERROR_WORDS' own.
_LB_BODYWEIGHT_SPAN = " to ".join(rules.inward(rules.BODYWEIGHT_KG, formatting.LB, "weight_target"))
_LB_LIFT_MOST = rules.inward(goal_rules.TARGETS["lift"], formatting.LB, "weight_target")[1]
GOAL_ERROR_WORDS_IN = {
    "lb": {
        ("missing_field", "target_value"): {"bodyweight": "Give the weight you aim for, in lb.",
                                            "lift": "Give the estimated max you aim for, in lb."},
        ("invalid_field", "target_value"): {
            "bodyweight": f"Give the weight you aim for in lb, from {_LB_BODYWEIGHT_SPAN}.",
            "lift": f"Give the estimated max you aim for in lb, more than 0 and at most {_LB_LIFT_MOST}."},
        ("invalid_field", "start_value"): {
            "bodyweight": f"Give your weight now in lb, from {_LB_BODYWEIGHT_SPAN}.",
            "lift": f"Give your estimated max now in lb, more than 0 and at most {_LB_LIFT_MOST}."},
    },
    "mi": {("missing_field", "distance_km"): {"cardio_best": "Give the distance the time is for, in miles.",
                                              "distance": "Give the distance you aim for, in miles."}},
}
# A line that names the measurement, when none the page knows is chosen: by (code, field). A line with none here
# then shows the general line at the top.
GOAL_ERROR_UNNAMED = {("missing_field", "target_value"): "Give the target you aim for."}
# A refusal the table does not know, by its code or its field: still something true, at the top of the form.
GOAL_ERROR_GENERAL = "That goal was not set. Check each field and try again."
GOAL_SAVED = {"goal": "Goal set.", "hit": "Goal marked as hit.", "dropped": "Goal dropped.", "open": "Goal reopened.",
              "targets": "Targets saved."}
TARGETS_CARD = "targets"  # the daily and weekly amounts' own place on Goals, where their form stands
# The fragment every redirect that answers a form low on its page ends in, Goals' Set a goal, Foods' Save a food and
# the day page's fold-outs:
# the id base.html gives body. Without one, the address after the redirect keeps the post's own fragment
# (#set-goal, #save-food) and lands on the form, out of sight of the strip. The status posts (Hit, Drop, Reopen), a
# saved food's edit page, Delete and Undo carry no fragment, so their redirects carry none.
POST_LANDS = "#top"
GOAL_POST_LANDS = POST_LANDS  # goals.html names it
# set_goal's warnings, said in the page's own words. A saved goal's warnings travel across the redirect as
# these codes (as the day page carries its undo): (code, how the warning starts, what the page says).
GOAL_NOTES = (
    ("twice", "This goal was already set", "This goal was already set, so it was not set twice."),
    ("duplicate", "There is already an open goal",
     "You already had an open goal like this one. Both are kept: drop the one you no longer want."),
    ("start", "start_value was ignored",
     "The goal starts from what you have logged, not from the number you typed for where you are now."),
    ("past_date", "Reopened, but its target date",
     "Its date has passed, so there is nothing to aim at: set a new goal with a later date."),
    ("ignored", None, "Fields this kind of goal does not use were left out."),
)
GOAL_NOTE_TEXT = {code: text for code, _, text in GOAL_NOTES}
CLOSED_WORDS = {"hit": "Reached", "dropped": "Dropped"}  # a closed goal's tag (section L, Closed goals)

# What Delete my account says goes, by count: the one table of its words (a cardio entry is a "Cardio session", as
# PAGE_WORDS spells it). Deleted rows count: they go too.
DELETE_COUNTS = ((fitness_store.ActivitySession, "Lift sessions"), (weight_store.Weight, "Weigh-ins"),
                 (measure_store.Event, "Measurements"), (fitness_store.FoodLog, "Food entries"),
                 (fitness_store.ActivityCardio, "Cardio sessions"), (fitness_store.FoodSaved, "Saved foods"),
                 (fitness_store.PlanRoutine, "Routines"), (fitness_store.PlanProgram, "Programs"),
                 (fitness_store.PlanGoal, "Goals"))

ISO_DAY = rules.ISO_DAY  # YYYY-MM-DD in ASCII digits: the one date pattern, chat's and the addresses' (inputs.md D7)

PAGE_HEADERS = {
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
                               "font-src 'self'; base-uri 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
}
# The 4 pages behind the tabs may ask Spotter's own address too, for one another (the owner's yes, 2026-12-28): only an answer
# that loads ahead (loads_ahead) carries it. No address outside is ever allowed, and every other page keeps the line above.
AHEAD_POLICY = PAGE_HEADERS["Content-Security-Policy"] + "; connect-src 'self'"
AHEAD_HEADER = "Spotter-Ahead"  # "1" on a request the page's script makes for another tab
AHEAD_PAGES = frozenset({"day.html", "progress.html", "goals.html", "settings.html"})
HSTS = {"Strict-Transport-Security": "max-age=31536000"}  # https sites only
# What every answer of the MCP app gains, each only when it set none of its own (security-edge.md, decision 5): the
# metadata keeps the library's cache line. No page policy or frame header there: those are a page's.
MCP_HEADERS = {"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"}
# /static only: an hour in the browser's cache, so the page cross-fade finds the stylesheet there. The
# stylesheet's address carries its version, so a deploy is never hidden behind a cached copy.
STATIC_CACHE = "public, max-age=3600"
# A file asked for under its own version: its bytes never change at that address, so it is kept a year and never asked for again.
VERSIONED_CACHE = "public, max-age=31536000, immutable"


# ---------------------------------------------------------------- set-up

def problem(settings: Settings) -> str | None:
    """Why web sign-in is off, or None when it is on. Names settings, never their values."""
    if settings.problem is not None:
        return "The server's sign-in settings (AUTHKIT_DOMAIN, MCP_RESOURCE_URL) are missing or invalid."
    if not settings.web_sign_in_configured:
        return "WORKOS_CLIENT_ID and WORKOS_API_KEY are not both set."
    if settings.session_secret is not None and len(settings.session_secret) < MIN_SESSION_SECRET:
        return f"SESSION_SECRET is too short: use at least {MIN_SESSION_SECRET} random characters."
    if not settings.session_secret and public_site(settings):
        # Else the cookie key would be derived from WORKOS_API_KEY, and whoever holds that key could sign a
        # session for any account (security-edge.md, decision 1).
        return (f"SESSION_SECRET is not set. A public site signs its session cookie with its own secret: set it to at "
                f"least {MIN_SESSION_SECRET} random characters.")
    if settings.site_origin is None or settings.session_key is None:
        return "There is no key to sign the session cookie with."
    return None


def public_site(settings: Settings) -> bool:
    """True when the site is served over https from a host that is not this machine, read as
    Settings.database_problem reads it."""
    parsed = urlsplit(settings.site_origin or "")
    return parsed.scheme == "https" and (parsed.hostname or "") not in LOCAL_HOSTS


def headers_for(settings: Settings, static: bool = False) -> dict[str, str]:
    """The fixed headers for web responses; HSTS only when the site is served over https. /static is
    the same but for its cache line: pages are never stored, static files for an hour (a year under their own version: Static)."""
    values = dict(PAGE_HEADERS)
    if static:
        values["Cache-Control"] = STATIC_CACHE
    if (settings.site_origin or "").startswith("https://"):
        values.update(HSTS)
    return values


class Static(StaticFiles):
    """/static: a file asked for under its own version, as a page's head names a sheet or a script, is kept a year. Under none, or
    under another file's or an older one, it has the hour every static file has (headers_for)."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        asked = QueryParams(scope["query_string"]).get("v")
        if asked is not None and response.status_code in (200, 206, 304) and asked == _version_at(self.lookup_path(path)[0]):
            response.headers["Cache-Control"] = VERSIONED_CACHE
        return response


@lru_cache(maxsize=256)
def _version_at(full_path: str) -> str | None:
    return style_version(Path(full_path)) if full_path else None


class SecurityHeaders:
    """Adds fixed headers to every response of the route it wraps, unless the response set its own."""

    def __init__(self, app: ASGIApp, headers: dict[str, str]) -> None:
        self.app = app
        self.headers = [(k.lower().encode(), v.encode()) for k, v in headers.items()]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                present = {name.lower() for name, _ in message.get("headers", [])}
                message["headers"] = list(message.get("headers", [])) + [
                    (k, v) for k, v in self.headers if k not in present]
            await send(message)

        await self.app(scope, receive, send_with_headers)


class PageErrors:
    """A crash in a page route answers with the designed 500 page, then the error is raised again, so it
    is still logged and a test client that raises on server errors still raises. The page uses the
    signed-out frame, since the failure may be in the session itself. It sits inside SecurityHeaders, so
    the page carries the page header, and outside the session, so no cookie is set on the way out and the
    session survives. An HTTPException passes untouched: a malformed form is a 400, not a 500. Nothing is
    sent once a response has started."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def watch(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, watch)
        except HTTPException:
            raise
        except Exception:
            if not started:
                await self.send_page(scope, receive, send)
            raise

    @staticmethod
    async def send_page(scope: Scope, receive: Receive, send: Send) -> None:
        # The request without its session and its state: the signed-out frame.
        bare = {key: value for key, value in scope.items() if key not in ("session", "state")}
        try:
            response = server_error_page(Request(bare, receive))
        except Exception as exc:  # noqa: BLE001 - the page could not be drawn: the plain 500 stands
            log.warning("The 500 page could not be drawn: %s", type(exc).__name__)
            return
        try:
            await response(bare, receive, send)
        except Exception as exc:  # noqa: BLE001 - the crash is what is raised, never the failed send
            log.warning("The 500 page could not be sent: %s", type(exc).__name__)


# ---------------------------------------------------------------- helpers

class DatabaseUnavailable(Exception):
    """The database is not there (not configured, or not reachable). Shown as the plain not-set-up page."""


# Only these mean "the database is not there", or too busy to answer: no free pooled connection in its wait
# (PoolTimeout), a statement or lock wait cancelled by its limit (an OperationalError), or a transaction left
# idle past its limit (an InternalError). The same set as MCP's. Any other error is a bug and surfaces as a 500.
# The engine hides bound values, so a logged statement never carries a person's data.
DATABASE_DOWN = (OperationalError, InterfaceError, InternalError, PoolTimeout, db.DatabaseNotConfigured)


async def _db(function, *args):
    """Run a synchronous database call in a worker thread."""
    try:
        return await run_in_threadpool(function, *args)
    except DATABASE_DOWN as exc:
        # Its type and frames, never its message: a statement's error can carry stored values (security-edge.md, 2).
        log.warning("Web page could not use the database: %s", calllog.crash_text(exc))
        raise DatabaseUnavailable from exc


def _load_user(user_id: int) -> User | None:
    with db.session_scope() as session:
        return session.get(User, user_id)


def _fresh(at: object) -> bool:
    """True when the time is a real time less than SESSION_DAYS ago (a minute's grace for a clock step, never further
    in the future)."""
    if not isinstance(at, int) or isinstance(at, bool):
        return False
    age = time.time() - at
    return -60 <= age < SESSION_SECONDS


def _real_time(at: object) -> bool:
    """True when the time is whole seconds and not more than a minute ahead of the clock, however old."""
    return isinstance(at, int) and not isinstance(at, bool) and at - time.time() <= 60


def last_visit(session: dict) -> object:
    """The time the session is judged by: the last renewal's, or the sign-in time before the first."""
    return session[LAST_VISIT] if LAST_VISIT in session else session.get(SIGNED_IN_AT)


def old_kept(session: dict) -> bool:
    """True for a session that may be a kept sign-in from before 2026-12-15 (OLD_KEPT_SECONDS): no KEPT, no LAST_VISIT
    and a sign-in younger than its old Max-Age. It is not renewed, so its cookie keeps the Max-Age it was given."""
    return (KEPT not in session and LAST_VISIT not in session
            and time.time() - session.get(SIGNED_IN_AT, 0) < OLD_KEPT_SECONDS)


def signed_out_since(user: User, signed_in_at: object) -> bool:
    """True when the person signed out (on any device) at or after this session's sign-in time (decision: Sign-out
    ends the pages on every device). The sign-in time is whole seconds, so a session made in the same second as a
    sign-out counts as made before it: it is refused, failing closed."""
    out = user.signed_out_at
    return out is not None and isinstance(signed_in_at, int) and signed_in_at <= out.timestamp()


def sign_in_time(user: User | None, held_at: int | None = None) -> int:
    """The sign-in time a new session stores: now in whole seconds, or held_at, the time the callback held a new person
    (D31: box 1 keeps it), and always after the person's last sign-out, so a sign-in in the same second as a sign-out is
    not refused by it (signed_out_since). At most a second ahead of the clock, inside _fresh's minute of grace."""
    at = int(time.time()) if held_at is None else held_at
    out = user.signed_out_at if user is not None else None
    return at if out is None else max(at, math.floor(out.timestamp()) + 1)


async def current_user(request: Request) -> User | None:
    """The signed-in person, looked up once per request. A session with no visit for SESSION_DAYS, with no usable
    sign-in time or last visit, that names a user that no longer exists, or that was made before the person last signed
    out is cleared. A good session last renewed RENEW_SECONDS or more ago is renewed: LAST_VISIT moves to now, so the
    cookie is written again, with a fresh Max-Age when kept (SessionCookie); not by a tab loaded ahead, which is no visit
    (page_limited). Without web sign-in there is no session
    and nobody is signed in. The person's choices are read with the row (request.state.choices), so every page and
    every gate knows them."""
    if "session" not in request.scope:
        return None
    if hasattr(request.state, "user"):
        return request.state.user
    user_id = request.session.get(USER)
    user = None
    if (isinstance(user_id, int) and not isinstance(user_id, bool)
            and _real_time(request.session.get(SIGNED_IN_AT)) and _fresh(last_visit(request.session))):
        user = await _db(_load_user, user_id)
        if user is not None and signed_out_since(user, request.session.get(SIGNED_IN_AT)):
            user = None
    if user is None and user_id is not None:
        request.session.clear()
    if (user is not None and time.time() - last_visit(request.session) >= RENEW_SECONDS
            and not old_kept(request.session) and not getattr(request.state, "ahead", False)):
        request.session[LAST_VISIT] = int(time.time())
    request.state.choices = await _db(consent.state, user.id) if user is not None else None
    request.state.user = user
    return user


def choices_of(request: Request) -> dict:
    """The signed-in person's choices as current_user read them: {box: when given, or None}. Nothing given when no
    one is signed in."""
    return getattr(request.state, "choices", None) or {box: None for box in consent.BOXES}


def logging_on(request: Request) -> bool:
    """Boxes 1 and 2 given: Spotter may keep this person's health data (consent.can_log, on the request's read)."""
    given = choices_of(request)
    return given["terms"] is not None and given["health"] is not None


SIGNED_AT = "spotter.session_signed_at"  # the scope key SessionCookie puts the sent cookie's signing time under (D17)


class SessionCookie(SessionMiddleware):
    """Starlette's session, with Max-Age sent only for a kept sign-in (contract consent-and-policy.md, decision 4):
    one whose session holds KEPT. Otherwise the cookie is a browser-session cookie: it ends when the browser closes.
    The signature's own SESSION_DAYS, from the cookie's last writing, and _fresh, from the last visit, still bound
    both. A view that stamps a kept sign-in calls keep_signed_in; it does so once, at the callback for an account or at
    the box 1 post for a new person. Starlette writes the cookie only when the session changes, as at sign-in and at
    a renewal (current_user, at most once a RENEW_SECONDS); a kept session's cookie carries a fresh Max-Age each time.
    D17: when the cookie sent was signed goes in the request's scope (SIGNED_AT), for the callback's look at the
    sign-in state's age; Starlette's own check still decides whether the cookie is good."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await super().__call__(scope, receive, send)
            return
        prefix = f"{self.session_cookie}=".encode("latin-1")
        scope.pop(SIGNED_AT, None)
        sent = HTTPConnection(scope).cookies.get(self.session_cookie)
        if sent:
            try:
                scope[SIGNED_AT] = self.signer.unsign(sent.encode("utf-8"), max_age=self.max_age,
                                                      return_timestamp=True)[1].timestamp()
            except BadSignature:
                pass
        max_age = f"Max-Age={self.max_age}; ".encode("latin-1")

        async def stamped(message: Message) -> None:
            if message["type"] == "http.response.start":
                kept = (scope.get("session") or {}).get(KEPT) is True
                message["headers"] = [
                    (name, value.replace(max_age, b"", 1)
                     if name.lower() == b"set-cookie" and value.startswith(prefix) and not kept else value)
                    for name, value in message.get("headers", [])]
            await send(message)

        await super().__call__(scope, receive, stamped)


def keep_signed_in(request: Request) -> None:
    """The session is marked kept, so this response's session cookie and each renewal's carry Max-Age: the person
    ticked Keep me signed in."""
    request.session[KEPT] = True


# The page frame (section L, Navigation and Hooks). The four tabs, in order: (tab, path, label).
TABS = (("today", "/today", "Today"), ("progress", "/progress", "Progress"), ("goals", "/goals", "Goals"),
        ("settings", "/settings", "Settings"))
# Each template's hooks on main.page: (page class, width class, current tab). A view can pass page_class,
# width_class or current_tab itself to override its row. A template not listed gets none of the three.
FRAMES = {
    "home.html": ("landing", None, None),
    "hi.html": (None, "privacy-page", None),  # the stylesheet's one-column 720 px width, no tab
    "day.html": ("today", None, "today"),
    "edit.html": (None, "form-page", "today"),
    "progress.html": ("progress", None, "progress"),
    "progress_lift.html": ("lift-page", None, "progress"),
    "goals.html": ("goals-page", None, "goals"),
    "foods.html": ("foods-page", None, "settings"),
    "food_edit.html": (None, "form-page", "settings"),
    "routines.html": ("foods-page", None, "settings"),
    "settings.html": ("settings-page", None, "settings"),
    "delete_account.html": (None, "notice-page", "settings"),
    "message.html": (None, "notice-page", None),
    "suspended.html": (None, "notice-page", None),
    # consent-and-policy.md, K4: the three policy pages one column wide, as hi.html; the sign-in and choices forms;
    # the erase under Settings.
    "privacy.html": (None, "privacy-page", None),
    "health_data.html": (None, "privacy-page", None),
    "terms.html": (None, "privacy-page", None),
    "sign_in.html": (None, "notice-page", None),
    "consent.html": (None, "form-page", None),
    "stop_health.html": (None, "notice-page", "settings"),
    "delete_entry.html": (None, "notice-page", "today"),  # the view names the tab: Settings for a food or routine
}
# The address marks of a page after a write (section L, The calm page): any of these, whatever its value,
# makes the page calm, and so does a form sent back with its error.
CALM_MARKS = ("saved", "deleted", "restored", "notes", "kind", "add")


def is_calm(request: Request, status_code: int) -> bool:
    """True on a page after a write: a POST answered with its form error (400), or an address mark."""
    if request.method == "POST" and status_code == 400:
        return True
    return any(mark in request.query_params for mark in CALM_MARKS)


def frame(request: Request, name: str, status_code: int, signed_in: bool, context: dict) -> dict:
    """The frame's context keys: main_class for main.page, current_tab for aria-current, calm for the body."""
    page_class, width_class, tab = FRAMES.get(name, (None, None, None))
    page_class = context.pop("page_class", page_class)
    width_class = context.pop("width_class", width_class)
    tab = context.pop("current_tab", tab)
    calm = context.pop("calm", is_calm(request, status_code))
    classes = ["page", page_class]
    # A past day, or a day after today: the Today card spans both columns on a laptop.
    if (page_class == "today" and context.get("on") is not None and context.get("today") is not None
            and context["on"] != context["today"]):
        classes.append("past")
    classes += [width_class, None if signed_in else "out"]
    return {"main_class": " ".join(c for c in classes if c), "current_tab": tab if signed_in else None,
            "tabs": TABS, "calm": calm}


def loads_ahead(request: Request, name: str, status_code: int) -> bool:
    """Whether the page asks for the other tabs once it is there: one of the 4, opened and not the answer to a form, by a person
    whose time zone is saved and whose choices let the other 3 open."""
    user = getattr(request.state, "user", None)
    return (name in AHEAD_PAGES and request.method in PAGE_METHODS and status_code == 200 and user is not None
            and bool(user.time_zone) and logging_on(request))


def page(request: Request, name: str, status_code: int = 200, **context) -> Response:
    settings = get_settings()
    user = getattr(request.state, "user", None)
    shown, ahead = frame(request, name, status_code, user is not None, context), loads_ahead(request, name, status_code)
    values = {
        **shown,
        "ahead": ahead,
        "signed_in": user is not None,
        "web_ready": problem(settings) is None,
        "mcp_url": settings.mcp_resource_url if settings.configured else None,
        "origin": settings.site_origin,
        "csrf_token": csrf.token(request) if user is not None else "",
        # Signed in with no zone yet: the page carries the hidden form and the script that saves the
        # browser's own zone, once. Never for a suspended account: Settings, where it posts, is closed to it
        # (owner-accounts.md decision 15), and the form would take the person off an open page such as Delete.
        # Nor for an account marked for delete: every page refuses it (consent-and-policy.md, decision 18).
        # And off while logging is off (consent-and-policy.md, the route table): Settings refuses the post then.
        # And never on a message, such as an address no page has: the save brings the person back to a page, and it is none.
        "time_zone_missing": (name != "message.html" and user is not None and not user.time_zone and user.status != owner_service.SUSPENDED
                              and user.delete_started_at is None and logging_on(request)),
        # Where the automatic zone save brings the person back to. Never set on an error page, so a
        # 404 never repeats the address it was given.
        "next_path": request.url.path if status_code < 400 else None,
        # Rule 15: the one footer line naming the Compendium, on a page that shows a cardio estimate only.
        "attribution": ATTRIBUTION if context.pop("shows_estimate", False) else None,
        # The person's own date, for the date filters. A view passes the date its read was worked out on.
        "today": users.today_for(user) if user is not None and "today" not in context else None,
        # The person's units (contract units.md R15): every figure the show filter writes, and every unit word.
        "units": users.units_for(user) if user is not None else formatting.KG_KM,
        # The site footer, on every page (consent-and-policy.md, K4 Footer).
        "site_foot": site_foot(),
        **context,
    }
    return templates.TemplateResponse(request, name, values, status_code=status_code,
                                      headers={"Content-Security-Policy": AHEAD_POLICY} if ahead else None)


def today_is(user: User) -> tuple[str, int]:
    """(the address of the person's own today, the seconds it still lasts). /today redirects there, one more trip to the
    server: a page that is open can go at once, for as long as it is still that day."""
    now = users.now_for(user)
    ends = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), now.tzinfo)
    return links.page("day", date=now.date()), int((ends.astimezone(timezone.utc) - now.astimezone(timezone.utc)).total_seconds())


def message(request: Request, title: str, text: str, fix: str | None = None, status_code: int = 200,
            home_only: bool = False, sign_out: bool = False, back_href: str | None = None) -> Response:
    """Every message the web sends, in one template: the title, the message, the fix, and the links (Today
    signed in; Home, and Sign in when web sign-in is set up, signed out; Home alone with home_only). sign_out: the
    card's own Sign out form too, drawn only to a person signed in. back_href: the page the person came from (Exits),
    its link in the place of Today's."""
    return page(request, "message.html", status_code=status_code, title=title, message=text, fix=fix,
                home_only=home_only, sign_out=sign_out, back_href=back_href)


def redirect(address: str) -> Response:
    return RedirectResponse(address, status_code=303)


# The mark a post that changed nothing carries: the page after it is calm, and no page has words for it, so
# nothing says a thing was saved (section L, The calm page).
UNCHANGED = ("saved", "unchanged")
# The marks /today passes on to the day address.
DAY_MARKS = ("saved", "deleted", "restored")


def marked(address: str, mark: str, value: str) -> str:
    """The address with one mark added to its query, before any fragment. Every web write's redirect
    carries a mark, so the page after it is calm."""
    parts = urlsplit(address)
    query = "&".join(q for q in (parts.query, urlencode({mark: value}, safe=":,")) if q)
    return urlunsplit(parts._replace(query=query))


def sign_in_failed(request: Request) -> Response:
    return message(request, "Sign-in failed", "Spotter could not finish signing you in.",
                   "Try again from the sign-in page.", status_code=400)


def not_set_up(request: Request, reason: str | None = None) -> Response:
    return message(request, "Not set up yet", "Sign-in on the web is not set up on this server yet.",
                   reason or "The server needs its settings completed. MCP is unaffected.", status_code=503)


async def refuse(request: Request) -> Response:
    """The 403 for a form whose token did not match. The person is looked up first, so a signed-in person
    keeps the signed-in frame."""
    await current_user(request)
    return message(request, "Form expired", "This form could not be checked, so nothing was changed.",
                   "Go back, reload the page and try again.", status_code=403)


def not_found_page(request: Request) -> Response:
    """The one 404: it never says whether the thing exists for someone else, or repeats the address. Each is sent to the
    page its first button opens."""
    signed_in = getattr(request.state, "user", None) is not None
    return message(request, "Page not found", "There is nothing here.",
                   f"Go back to {'Today' if signed_in else 'Home'} and start from there.", status_code=404)


def server_error_page(request: Request) -> Response:
    """The designed 500, sent by PageErrors on a crash, in the signed-out frame."""
    return message(request, "Something went wrong",
                   "Spotter could not finish this. If you were saving something, it may not be saved.",
                   "Check the page and try again.", status_code=500, home_only=True)


async def unrouted(request: Request) -> Response:
    """A path no route answers: the 404 page, in the frame of whoever is signed in."""
    await current_user(request)
    return not_found_page(request)


# /mcp and /.well-known, and anything under either, are the MCP app's: never a page.
MCP_PATHS = ("/mcp", "/.well-known")


def mcp_path(path: str) -> bool:
    return any(path == p or path.startswith(p + "/") for p in MCP_PATHS)


def route_path(scope: Scope) -> str:
    """The path as the router reads it: without the root_path prefix the app is served under. A path that
    only looks alike ("/xy/mcp" under "/x") keeps its prefix."""
    path, root = scope["path"], scope.get("root_path", "")
    if not root or not path.startswith(root):
        return path
    if path == root:
        return ""
    return path[len(root):] if path[len(root)] == "/" else path


def mcp_headers_for(settings: Settings) -> dict[str, str]:
    """The headers every MCP answer gains: MCP_HEADERS, and HSTS when the site is served over https."""
    values = dict(MCP_HEADERS)
    if (settings.site_origin or "").startswith("https://"):
        values.update(HSTS)
    return values


def session_cookie(settings: Settings) -> dict:
    """What SessionCookie is built with, for every page that knows who is signed in."""
    https = settings.site_origin.startswith("https://")
    return {"secret_key": settings.session_key, "session_cookie": SESSION_COOKIE if https else LOCAL_SESSION_COOKIE,  # D21
            "max_age": SESSION_SECONDS, "same_site": "lax", "https_only": https}


def fallback(settings: Settings, mcp_app: ASGIApp) -> ASGIApp:
    """Mounted at "/", last: /mcp, /.well-known and anything under them go to mcp_app, whose answers gain
    mcp_headers_for's headers where they set none of their own and are otherwise untouched. Every other path no
    route answered, by any method, gets the designed 404 with the page header."""
    answer = request_response(unrouted)
    if problem(settings) is None:
        answer = SessionCookie(answer, **session_cookie(settings))
    page_app = SecurityHeaders(PageErrors(answer), headers_for(settings))
    mcp_app = SecurityHeaders(mcp_app, mcp_headers_for(settings))

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        # The path as the router reads it, without any root_path prefix the app is served under.
        if scope["type"] == "http" and not mcp_path(route_path(scope)):
            await page_app(scope, receive, send)
        else:
            await mcp_app(scope, receive, send)

    return app


def too_many(request: Request, result: dict, back_href: str | None = None) -> Response:
    wait = result.get("wait_minutes")
    when = (f"in {formatting.show(wait, 'count')} minute{'s' if wait != 1 else ''}"
            if isinstance(wait, int) and wait > 0 else "in a few minutes")
    return message(request, "Too many changes", "There have been too many changes to this account in the last "
                   "10 minutes, so nothing was saved.", f"Try again {when}.", status_code=429, back_href=back_href)


# ---------------------------------------------------------------- the page limit

# More than PAGE_LIMIT page loads (GET, and HEAD, which is a GET without its body) of the signed-in pages by one
# person in PAGE_WINDOW_MINUTES is refused with the "Too many page loads" page. A page read writes no call-log
# row, so the count lives in memory: one PageLoads per app (routes() makes it), so per process, keyed by the
# person's id. The signed-out pages, / and /hi signed in or out, /health, /static and the MCP endpoint are never
# counted. A refused load is not counted, so the wait is until the oldest counted load leaves the window. Writes keep
# their write limit.
PAGE_LIMIT = 300
PAGE_WINDOW_MINUTES = 10
PAGE_METHODS = ("GET", "HEAD")
PAGE_SWEEP_AT = 1024  # people tracked before the ones with no load left in the window are forgotten


def page_clock() -> float:
    """The page limit's clock, in seconds. Tests replace it."""
    return time.monotonic()


class PageLoads:
    """Each signed-in person's page loads in the last PAGE_WINDOW_MINUTES, in this process's memory."""

    def __init__(self) -> None:
        self._loads: dict[int, deque[float]] = {}
        self._lock = threading.Lock()  # the pages run on one event loop today; the lock keeps it right if not

    def take(self, user_id: int) -> int | None:
        """Count one load and return None; or, when it would be more than PAGE_LIMIT, count nothing and return
        the minutes until the oldest counted load leaves the window, at least 1."""
        now = page_clock()
        window = PAGE_WINDOW_MINUTES * 60
        with self._lock:
            loads = self._loads.setdefault(user_id, deque())
            while loads and loads[0] <= now - window:
                loads.popleft()
            if len(loads) >= PAGE_LIMIT:
                return max(1, math.ceil((loads[0] + window - now) / 60))
            loads.append(now)
            if len(self._loads) > PAGE_SWEEP_AT:
                self._loads = {k: v for k, v in self._loads.items() if v and v[-1] > now - window}
            return None


def too_many_pages(request: Request, wait: int) -> Response:
    response = message(request, "Too many page loads",
                       f"There have been more than {formatting.show(PAGE_LIMIT, 'count')} page loads on this account "
                       f"in the last {PAGE_WINDOW_MINUTES} minutes.",
                       f"Wait {formatting.show(wait, 'count')} minute{'s' if wait != 1 else ''}, then reload.",
                       status_code=429)
    response.headers["Retry-After"] = str(wait * 60)
    return response


# ---------------------------------------------------------------- the export gate (contract hardening.md, D2)

# The export writes no call-log row, so, as the page limit, its count lives in memory: one ExportGate per app (routes()
# makes it), so per process. One export at a time per person, at most EXPORTS_AN_HOUR per person in
# EXPORT_WINDOW_MINUTES, counted at the start, and at most EXPORTS_AT_ONCE at once in the process. A refused export is
# not counted and builds nothing. Its 429 page says when to try again, in Retry-After too.
EXPORTS_AN_HOUR = 5
EXPORT_WINDOW_MINUTES = 60
EXPORTS_AT_ONCE = 2


def export_clock() -> float:
    """The export gate's clock, in seconds. Tests replace it."""
    return time.monotonic()


class ExportGate:
    """Each person's exports started in the last EXPORT_WINDOW_MINUTES, and the exports running, in this process's
    memory."""

    def __init__(self) -> None:
        self._started: dict[int, deque[float]] = {}
        self._running: set[int] = set()
        self._lock = threading.Lock()

    def take(self, user_id: int) -> tuple[str, int] | None:
        """Start one export and return None; or, refused, count nothing and return (why, minutes to wait): running
        (this person's export is under way), hour (EXPORTS_AN_HOUR in the window; the minutes until the oldest
        counted one leaves it, at least 1) or busy (EXPORTS_AT_ONCE running in the process). free() ends it."""
        now = export_clock()
        window = EXPORT_WINDOW_MINUTES * 60
        with self._lock:
            if user_id in self._running:
                return "running", 1
            started = self._started.setdefault(user_id, deque())
            while started and started[0] <= now - window:
                started.popleft()
            if len(started) >= EXPORTS_AN_HOUR:
                return "hour", max(1, math.ceil((started[0] + window - now) / 60))
            if len(self._running) >= EXPORTS_AT_ONCE:
                return "busy", 1
            started.append(now)
            self._running.add(user_id)
            if len(self._started) > PAGE_SWEEP_AT:
                self._started = {k: v for k, v in self._started.items() if v and v[-1] > now - window}
            return None

    def free(self, user_id: int) -> None:
        with self._lock:
            self._running.discard(user_id)


def export_refused(request: Request, why: str, wait: int) -> Response:
    """The gate's 429 page, in the contract's words, with Retry-After."""
    if why == "running":
        response = message(request, "Export under way", "An export of this account is being put together now.",
                           "Wait for it to download, then try again if you need another.", status_code=429)
    elif why == "hour":
        response = message(request, "Too many exports",
                           f"This account has been exported {formatting.show(EXPORTS_AN_HOUR, 'count')} times in the "
                           "last hour.",
                           f"Try again in {formatting.show(wait, 'count')} minute{'s' if wait != 1 else ''}.",
                           status_code=429)
    else:
        response = message(request, "Exports are busy", "Spotter is putting other exports together right now.",
                           "Try again in a minute.", status_code=429)
    response.headers["Retry-After"] = str(wait * 60)
    return response


def fresh_gated(endpoint, target: str, action: str):
    """D31: the endpoint behind a fresh sign-in (stale_sign_in). Put outside the export's own gate, so a stale press
    costs none of the hourly exports. A signed-out visitor goes straight through, to the sign-in."""
    async def run(request: Request) -> Response:
        if await current_user(request) is not None and (stale := stale_sign_in(request, target, action)) is not None:
            return stale
        return await endpoint(request)

    return kept_needs(run, endpoint)


def export_gated(endpoint, gate: ExportGate):
    """The export behind its gate: a signed-in person's export is taken from the gate first, refused past it, and
    freed when the zip is sent or the export fails. A signed-out visitor goes straight through, to the sign-in."""
    async def run(request: Request) -> Response:
        user = await current_user(request)
        if user is None:
            return await endpoint(request)
        refused = gate.take(user.id)
        if refused is not None:
            return export_refused(request, *refused)
        try:
            return await endpoint(request)
        finally:
            gate.free(user.id)

    return kept_needs(run, endpoint)


# The route's needs for the re-check under the lock (D6), as its own gates required them: guarded holds them for the
# request's writes (logged_write).
_NEEDS: ContextVar[common.Needs | None] = ContextVar("spotter_needs", default=None)


def admission_of(request: Request) -> common.Admission:
    """The app's Admission, which guarded put on the request. Missing is a wiring fault and raises: never a fresh one
    (D1)."""
    found = getattr(request.state, "admission", None)
    if found is None:
        raise LookupError(request.url.path)
    return found


def guarded(endpoint, admission: common.Admission | None, needs: common.Needs | None):
    """Every route: the app's Admission on the request and in the context (common.ADMISSION) for the services, and the
    route's needs for its writes' re-check (D6). Given back however the request ends. A route built with no Admission
    raises when it is asked (D1)."""
    async def run(request: Request) -> Response:
        if admission is None:
            raise LookupError(request.url.path)  # a wiring fault, never a fresh one
        request.state.admission = admission
        held = common.ADMISSION.set(admission)
        wanted = _NEEDS.set(needs)
        try:
            return await endpoint(request)
        finally:
            _NEEDS.reset(wanted)
            common.ADMISSION.reset(held)

    run.__name__ = endpoint.__name__
    return run


# D2: the page a post gets when no call slot came free in the wait. Nothing ran, so nothing was saved.
BUSY = ("Busy", "Spotter is handling too many requests right now, so nothing was saved.", "Try again in a minute.")
BUSY_RETRY_SECONDS = 60


def busy_page(request: Request) -> Response:
    """D2's refusal of a post: 503, the Busy words and Retry-After."""
    response = message(request, *BUSY, status_code=503)
    response.headers["Retry-After"] = str(BUSY_RETRY_SECONDS)
    return response


def admitted(endpoint):
    """A route that writes, inside the forgery check: a signed-in person's post takes one of the person's web slots
    first (D2), waiting up to the Admission's wait; with none free, the Busy page and the endpoint never runs. Keyed on
    the account id as the cookie holds it: no read, nothing cleared (the gates do that). A safe method takes no slot.
    A refusal writes no row: the Admission counts it."""
    async def run(request: Request) -> Response:
        admission = admission_of(request)
        who = request.session.get(USER) if request.method not in csrf.SAFE_METHODS else None
        if who is None:
            return await endpoint(request)
        key = ("web", who)
        if not await admission.slot(key):
            admission.refused_slot("web")
            return busy_page(request)
        try:
            return await endpoint(request)
        finally:
            admission.free(key)

    run.__name__ = endpoint.__name__
    return run


# P6: the import page's send holds up to 8 MiB of rows (import_parts.ROWS_BYTES) with 64 KiB of form around them.
# main.BodyLimit takes that much on this path, and csrf.valid reads a field that large when the gate below sets the
# scope's MAX_PART_SCOPE.
IMPORT_PATH = "/settings/import"
IMPORT_PART_BYTES = import_parts.ROWS_BYTES + 64 * 1024
LARGE_BODY_BYTES = 1024 * 1024  # a body past this (main.MAX_BODY_BYTES), or of no stated length, is a large send
LARGE_SENDS_AT_ONCE = 2  # large sends read at once in this process: each may hold 8 MiB as it is parsed
LARGE_SEND_WAIT_SECONDS = 60  # a third waits this long for one to end, then gets the Busy page
LARGE_SEND_POLL_SECONDS = 0.05


class LargeSends:
    """The large import sends being read in this process (P6, 6.9), in memory: at most LARGE_SENDS_AT_ONCE."""

    def __init__(self) -> None:
        self._running = 0
        self._lock = threading.Lock()

    def take(self) -> bool:
        with self._lock:
            if self._running >= LARGE_SENDS_AT_ONCE:
                return False
            self._running += 1
            return True

    def free(self) -> None:
        with self._lock:
            self._running = max(0, self._running - 1)

    async def wait(self) -> bool:
        """Take a place, waiting up to LARGE_SEND_WAIT_SECONDS for one to come free: False when none did."""
        ends = time.monotonic() + LARGE_SEND_WAIT_SECONDS
        while not self.take():
            if time.monotonic() >= ends:
                return False
            await asyncio.sleep(LARGE_SEND_POLL_SECONDS)
        return True


def _declared_length(request: Request) -> int | None:
    text = (request.headers.get("content-length") or "").strip()
    return int(text) if text.isascii() and text.isdigit() else None


def large_send_gated(endpoint, sends: LargeSends):
    """The import page's posts (P6, 6.9), outside the forgery check, so a body is parsed only inside it: each may hold a
    field of IMPORT_PART_BYTES (the scope's MAX_PART_SCOPE, which csrf.valid reads), and a signed-in person's body over
    LARGE_BODY_BYTES, or of no stated length, waits for one of LARGE_SENDS_AT_ONCE places first, up to
    LARGE_SEND_WAIT_SECONDS, then gets the Busy page with nothing read. For a safe method the endpoint runs as it is."""
    async def run(request: Request) -> Response:
        if request.method in csrf.SAFE_METHODS:
            return await endpoint(request)
        request.scope[csrf.MAX_PART_SCOPE] = IMPORT_PART_BYTES
        declared = _declared_length(request)
        signed_in = "session" in request.scope and request.session.get(USER) is not None
        if not signed_in or (declared is not None and declared <= LARGE_BODY_BYTES):
            return await endpoint(request)
        if not await sends.wait():
            return busy_page(request)
        try:
            return await endpoint(request)
        finally:
            sends.free()

    run.__name__ = endpoint.__name__
    return run


def kept_needs(run, endpoint, **more):
    """run, a gate's wrapper round endpoint, carrying what endpoint's gates require (needs, D6) with more added, and
    the endpoint the chain began with (origin). routes() reads them off the built handler."""
    run.__name__ = endpoint.__name__
    run.origin = getattr(endpoint, "origin", endpoint)
    inner = getattr(endpoint, "needs", None)
    run.needs = common.needing(inner, **more) if more else inner
    return run


def page_limited(endpoint, loads: PageLoads, early: PageLoads | None = None):
    """The endpoint behind the page limit: a signed-in person's GET is counted first, and refused past the limit.
    Anything else (a signed-out visitor, a POST) goes straight through. early: the count of the tabs loaded ahead, given for
    the 4 tabs alone, so on any other address the header says nothing. It has the same limit, and never uses up the person's."""
    async def run(request: Request) -> Response:
        if request.method in PAGE_METHODS:
            request.state.ahead = early is not None and request.headers.get(AHEAD_HEADER) == "1"
            user = await current_user(request)
            if user is not None:
                wait = (early if request.state.ahead else loads).take(user.id)
                if wait is not None:
                    return too_many_pages(request, wait)
        return await endpoint(request)

    return kept_needs(run, endpoint)


# ---------------------------------------------------------------- the sign-in gates (D18, D19, D20)

# Caps (security-part-2.md, "Caps"): none measured from real use yet; each revisited from the line named.
EXCHANGES_AT_ONCE = 8  # D18: code exchanges in flight in the process; revisited from the exchange-time line (D25)
EXCHANGES_A_MINUTE = 60  # D18: code exchanges started in the last minute, failed ones counted; from D18's warning
EXCHANGE_WINDOW = 60  # seconds: EXCHANGES_A_MINUTE's window
ADDRESS_LIMIT = 60  # D19: counted sign-in requests by one client address in ADDRESS_WINDOW; from D19's warning
ADDRESS_WINDOW = 10 * 60  # seconds
ADDRESSES_TRACKED = 10_000  # D19: addresses held before the oldest are forgotten (memory only)
REFUSAL_LOG_SECONDS = 60  # one warning line per gate a minute while it refuses: log volume, not a security cap


def gate_clock() -> float:
    """The sign-in gates' clock, in seconds. Tests replace it."""
    return time.monotonic()


def client_address(request: Request) -> str:
    """D19: the client's address as the platform's edge reports it, in X-Real-IP; else the socket's, counted by the
    same rule (counted_address). Which header the edge sets is held to the live check (security-part-2.md, "Exit
    check", point 6). Never logged or stored."""
    sent = counted_address(request.headers.get("x-real-ip", "").strip())
    if sent is not None:
        return sent
    if request.client is None:
        return "unknown"
    return counted_address(request.client.host) or request.client.host


def counted_address(value: str) -> str | None:
    """D19: an address as it is counted, or None when the value is not an address. An IPv4-mapped IPv6 address
    (::ffff:a.b.c.d) is its IPv4 address; any other IPv6 address counts by its /64, as one client can rotate the low
    bits for free."""
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return None
    if address.version == 4:
        return str(address)
    if address.ipv4_mapped is not None:
        return str(address.ipv4_mapped)
    return str(ipaddress.IPv6Network((int(address) >> 64 << 64, 64)))


class Exchanges:
    """D18: code exchanges in flight, and started in the last minute, in this process's memory."""

    def __init__(self) -> None:
        self._running = 0
        self._started: deque[float] = deque()
        self._lock = threading.Lock()

    def take(self) -> bool:
        """True and counted, or False with nothing counted when either cap is reached."""
        now = gate_clock()
        with self._lock:
            while self._started and self._started[0] <= now - EXCHANGE_WINDOW:
                self._started.popleft()
            if self._running >= EXCHANGES_AT_ONCE or len(self._started) >= EXCHANGES_A_MINUTE:
                return False
            self._running += 1
            self._started.append(now)
            return True

    def free(self) -> None:
        """An exchange taken has ended, however it ended. The minute's count keeps it."""
        with self._lock:
            self._running -= 1


class Addresses:
    """D19: counted sign-in requests by client address in the last ADDRESS_WINDOW, in this process's memory."""

    def __init__(self) -> None:
        self._seen: dict[str, deque[float]] = {}  # in the order of last use, the least recently used first
        self._swept_at: float | None = None
        self._warned_at: float | None = None
        self._lock = threading.Lock()

    def take(self, address: str) -> int | None:
        """None and counted; or, with ADDRESS_LIMIT in the window already, the minutes until the oldest leaves it
        (at least 1), with nothing counted. Either way the address is used, and moves to the end of the order. Past
        PAGE_SWEEP_AT addresses, the ones with nothing left in the window go, at most once a window. When more than
        ADDRESSES_TRACKED are held, the least recently used are forgotten, and one warning line a minute at most says
        so, naming none."""
        now = gate_clock()
        warn = False
        with self._lock:
            seen = self._seen.pop(address, None) or deque()
            self._seen[address] = seen
            while seen and seen[0] <= now - ADDRESS_WINDOW:
                seen.popleft()
            if len(seen) >= ADDRESS_LIMIT:
                return max(1, math.ceil((seen[0] + ADDRESS_WINDOW - now) / 60))
            seen.append(now)
            if len(self._seen) > PAGE_SWEEP_AT and (self._swept_at is None or now - self._swept_at >= ADDRESS_WINDOW):
                self._swept_at = now
                self._seen = {k: v for k, v in self._seen.items() if v and v[-1] > now - ADDRESS_WINDOW}
            if len(self._seen) > ADDRESSES_TRACKED:  # the most recently used kept, the map trimmed in place
                while len(self._seen) > ADDRESSES_TRACKED:
                    del self._seen[next(iter(self._seen))]
                if self._warned_at is None or now - self._warned_at >= REFUSAL_LOG_SECONDS:
                    self._warned_at, warn = now, True
        if warn:
            log.warning("Web sign-in address count forgot its oldest addresses (more than %s)", ADDRESSES_TRACKED)
        return None


class Signups:
    """D20, the sign-up book: every account this process made, as (id, created_at), one entry a creation, deleted ones
    included; and the lock that makes one sign-up at a time in the process (make_account). users.signups_closed counts
    the entries whose created_at falls on today's UTC day; older ones are dropped when the day turns."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self._day: date | None = None
        self._made: list[tuple] = []

    def today(self) -> tuple:
        return tuple(self._made)

    def add(self, user: User) -> None:
        day = db.utcnow().date()
        if self._day != day:  # none of an earlier day's creations is counted today
            self._day = day
            self._made = [made for made in self._made if made[1] is not None and users.utc_day(made[1]) >= day]
        self._made.append((user.id, user.created_at))


class SignInGates:
    """One app's sign-in gates and sign-up book, held on its one Admission (D1; create_app makes both)."""

    def __init__(self) -> None:
        self.exchanges, self.addresses, self.signups = Exchanges(), Addresses(), Signups()
        self._logged: dict[str, float] = {}
        self._lock = threading.Lock()

    def refused(self, gate: str) -> None:
        """One warning line per gate per REFUSAL_LOG_SECONDS, so a flood cannot flood the log. It names no one."""
        now = gate_clock()
        with self._lock:
            if now - self._logged.get(gate, -REFUSAL_LOG_SECONDS) < REFUSAL_LOG_SECONDS:
                return
            self._logged[gate] = now
        log.warning("Web sign-in refused by its %s gate", gate)

    def address(self, request: Request) -> Response | None:
        """D19: None and counted, or the refusal: 429 with the sign-in failed words and Retry-After."""
        wait = self.addresses.take(client_address(request))
        if wait is None:
            return None
        self.refused("address")
        response = sign_in_failed(request)
        response.status_code = 429
        response.headers["Retry-After"] = str(wait * 60)
        return response


def gates_of(request: Request) -> SignInGates:
    """The app's sign-in gates, on its Admission. Missing is a wiring fault and raises: never a fresh set (D1)."""
    gates = admission_of(request).gates
    if gates is None:
        raise LookupError(request.url.path)
    return gates


def failed(result: dict) -> bool:
    return "error" in result or "errors" in result


def codes(result: dict) -> set[str]:
    """Every error code in a service result, a combined one included."""
    found = {result["error"]} if isinstance(result.get("error"), str) else set()
    return found | {e.get("error") for e in result.get("errors") or [] if isinstance(e, dict)}


def web_sent(write, args: tuple) -> dict:
    """The service's arguments as an assistant's call would send them: the form's fields at the top level, beside
    the entry's kind and entry_id, each named by the service's own parameters. An argument handed over as the service
    has it anyway, None or its own default, was not sent, nor was a revision the form did not say (NO_REVISION). The user
    id, `by` and an edit form's drawn_at are left out."""
    try:
        signature = inspect.signature(write)
        bound = list(signature.bind(*args).arguments.items())[1:]
    except (TypeError, ValueError):  # not a service's signature: nothing to name
        return {}
    sent: dict = {}
    for name, value in bound:
        if name not in ("by", "drawn_at") and value is not None and value != signature.parameters[name].default:
            sent.update(value if isinstance(value, dict) else {name: value})
    if sent.get("revision") == NO_REVISION:
        del sent["revision"]
    return sent


# The posted form's key (the hidden field form_key() filled), held for the request's writes: with_form_key sets it,
# and logged_write reads its worker thread's copy.
_FORM_KEY: ContextVar[object] = ContextVar("spotter_form_key", default=None)


def with_form_key(endpoint):
    """The endpoint with its posted form's key held for the writes it makes. After the CSRF check, which has
    parsed the form."""
    async def run(request: Request) -> Response:
        posted = request.method not in csrf.SAFE_METHODS
        held = _FORM_KEY.set((await request.form()).get("key") if posted else None)
        try:
            return await endpoint(request)
        finally:
            _FORM_KEY.reset(held)

    run.__name__ = endpoint.__name__
    return run


def kept_text(result: dict) -> str | None:
    """A web write's result as the text kept under its key, the text MCP would send. None when it is not JSON."""
    try:
        return mcp_server._json_text(result)[0]
    except (TypeError, ValueError):
        return None


# The web writes whose claimed key is freed when the write fails part way: stop_health claims its key with the take-back,
# which commits, then erases in a transaction of its own. A failed erase is not done, so the same form sent again runs
# it again (both steps write nothing twice). Other writes are left as they were.
FREED_ON_FAULT = ("stop_health",)


def logged_write(user_id: int, function: str, write, *args, apart: bool = False):
    """Run a service write with its call-log row under `function`, the name MCP uses for the same write, and
    its trace (app/calllog.py). The row is stored (in progress) before the service runs, so the write limit
    counts this call while it runs, and completed afterwards. Runs in the worker thread with the write. A
    crash completes the row as internal_error, a lost database as database_unavailable, and is raised.

    A form's key makes the write a keyed one (services.common.keyed). The write's own key is worked out: the
    start of the SHA-256 of the form's key and the write's fingerprint. So the same form sent again with the
    same fields gets the first result back and its row reads repeat, a form sent again with a field changed is
    a new write, and two writes of one form have two keys. A missing or malformed form key: no key, as before.

    D3: with the app's Admission in the context, a write is first counted in the account's write window in memory,
    shared with MCP, before its row: over the limit, a keyed form is looked up, read only, for its kept answer, and
    otherwise the existing too_many_writes with a sparse row. D6: the write carries its route's needs (common.CALL),
    checked again under the lock; an account changed since its gates gets {error: account_suspended or
    consent_required} and nothing is written.

    B5 (Stage 11): a write keeps its change and its answer in one commit (weight.atomic), whether or not it counts
    against the limit. apart, said at the call with its reason, is a write that cannot: its answer is kept beside it
    (common.keyed)."""
    admission = common.ADMISSION.get()
    if admission is not None and function in common.WRITE_FUNCTIONS:
        over = admission.count("w", user_id, common.WRITE_LIMIT, common.WRITE_WINDOW_MINUTES * 60)
        if over is not None:
            return _over_the_limit(admission, user_id, function, write, args, common.too_many_writes(*over))
    needs = _NEEDS.get()  # the route's gates (D6); None outside a route or on an owner route: nothing re-checked
    called = common.CALL.set(None if needs is None else common.Call(function, "web", user_id, needs))
    try:
        return _logged_write(user_id, function, write, *args, apart=apart)
    finally:
        common.CALL.reset(called)


def _form_claim(function: str, write, args) -> tuple[dict, dict | None]:
    """(what the form sent, the write's claim when the form carries a key, else None): the write's own key is the
    start of the SHA-256 of the form's key and the write's fingerprint."""
    sent, form = web_sent(write, args), _FORM_KEY.get()
    if not common.is_key(form):
        return sent, None
    mark = common.fingerprint(function, sent)
    return sent, common.new_claim(function, hashlib.sha256(f"{form}:{mark}".encode()).hexdigest()[:40], mark)


def _over_the_limit(admission: common.Admission, user_id: int, function: str, write, args, refusal: dict) -> dict:
    """D3, as the MCP door does it: a keyed form over the limit is first looked up, read only, for its kept answer,
    which is sent again; else the refusal, with a sparse row: one a minute per account, function and error code."""
    _, claim = _form_claim(function, write, args)
    if claim is not None:
        answer = weight_service.atomic(user_id, function, claim["key"], claim, None, by="web", lookup_only=True)
        if answer is not None:
            return answer
    if admission.sparse("web", user_id, function, refusal["error"]):
        calllog.refused_row(function, db.utcnow(), refusal["error"], user_id)
    return refusal


def _logged_write(user_id: int, function: str, write, *args, apart: bool = False):
    started_at, start = db.utcnow(), time.monotonic()
    row_id = None
    notes = calllog.new_notes()
    repeat = False  # the first answer again, from either guard: nothing ran
    sent, claim = _form_claim(function, write, args)
    if claim is not None:
        sent = {**sent, "key": True}  # for tried: the row says a key was sent, and never holds its value
    try:
        row_id = calllog.start(function, started_at, user_id, "web", calllog.tried(function, sent, page=True))
    except Exception as exc:  # noqa: BLE001 - a lost log row never costs the person their write
        log.warning("Web %s: the call log could not be started: %s", function, type(exc).__name__)
    result, code, frame = None, "internal_error", None
    try:
        if not apart:
            call = common.CALL.get()  # with its route's needs, lock_user asks them again under the lock (D6)
            result = weight_service.atomic(user_id, function, claim["key"] if claim else None, claim or sent,
                                           lambda: write(*args), by="web", asked=call is not None)
            repeat = isinstance(result, weight_service.Kept) and not failed(result)
        elif claim is None:
            result = write(*args)
        else:
            result, kept = common.keyed(user_id, claim, lambda: write(*args))
            result, repeat = (json.loads(kept), True) if kept is not None else (result, False)
        return result
    except common.AccountChanged as exc:  # D6: changed since the route's gates: nothing was written
        result = {"error": exc.code}
        return result
    except BaseException as exc:
        code = "database_unavailable" if isinstance(exc, DATABASE_DOWN) else code
        frame = calllog.frame_of(exc)
        if isinstance(exc, Exception) and not isinstance(exc, DATABASE_DOWN):  # type and frames, never the message
            log.error("Web %s crashed: %s", function, calllog.crash_text(exc))
        if claim is not None and claim["row"] is not None and function in FREED_ON_FAULT:
            common.settle(user_id, claim, {"error": code}, None)  # an error result frees the key: the row is deleted
        raise
    finally:
        ms = int((time.monotonic() - start) * 1000)
        if result is None:
            ok, size = False, 0
        else:
            ok = not failed(result)
            code = None if ok else str(result.get("error") or "invalid")
            size = len(json.dumps(result, default=str).encode("utf-8"))
            if claim is not None and claim["row"] is not None:  # this write claimed its key: keep or free it
                common.settle(user_id, claim, result, kept_text(result))
        try:
            calllog.finish(row_id, ms, ok, code, size, calllog.outcome(result, True, repeat),
                           calllog.step(code), frame, notes)
        except Exception as exc:  # noqa: BLE001 - a lost log row never costs the person their write
            log.warning("Web %s: the call log could not be finished: %s", function, type(exc).__name__)


class AccountGone(Exception):
    """A write refused under the lock (D6): the account changed since its route's gates let the post in. The person
    is sent to Today, whose gates show what changed."""


class AlreadyDone(Exception):
    """A form sent again whose first send was done and whose result was not kept (already_done). Shown as its own
    page, whichever form it was."""


async def write(user: User, function: str, service, *args, apart: bool = False) -> dict:
    """A web write: its call-log row, the service, the row completed, in a worker thread. apart: logged_write."""
    result = await _db(partial(logged_write, apart=apart), user.id, function, service, *args)
    if result.get("error") == "already_done":
        raise AlreadyDone
    if result.get("error") in (common.SUSPENDED_CODE, "consent_required"):
        raise AccountGone
    return result


def local_path(value: object) -> str | None:
    """A path on this site to send someone back to: exactly one leading slash, no scheme, no host,
    no backslash and no control character. Anything else is None."""
    if not isinstance(value, str) or not value.startswith("/") or value.startswith("//") or len(value) > 512:
        return None
    if "\\" in value or any(ord(c) < 32 or ord(c) == 127 for c in value):
        return None
    parts = urlsplit(value)
    return value if not parts.scheme and not parts.netloc else None


# ---------------------------------------------------------------- the way back to a page of the record

def read_view(value: object, today: date | None = None) -> pieces.Ask | None:
    """What a link to /view asks for, from its whole path as anyone may have sent it, or None. The one reader of a kept
    link and of back. today None: nobody is signed in yet, so a day still to come is not known as one."""
    if not isinstance(value, str):
        return None
    path, _, query = value.partition("?")
    return pieces.read_link(query, today) if path == links.VIEW_PATH else None


def on_page(address: str) -> str:
    """One of Spotter's own addresses for a link or a field on a page: without the site's origin."""
    return urlunsplit(urlsplit(address)._replace(scheme="", netloc=""))


def view_path(ask: pieces.Ask) -> str:
    """The one path of what a link asks for, /view or /view?..., built from what was read and never from what was sent."""
    return on_page(links.view(pieces.query(ask)))


def kept_view(value: object, today: date | None = None) -> str | None:
    """A link to /view as a field, the session or an address carries it: its one path (view_path), or None when it cannot
    be read."""
    ask = read_view(value, today)
    return None if ask is None else view_path(ask)


def kept_link(value: object) -> str | None:
    """A link a chat gives, as the sign-in's address, form or session carries it: its one path, built from what was read, or
    None when it is none of them. A page of the record (kept_view), or the page that deletes one thing."""
    named = DELETE_LINK.fullmatch(value) if isinstance(value, str) else None
    if named is None:
        return kept_view(value)
    kind, entry_id = named.groups()
    return on_page(links.delete_page(kind, int(entry_id))) if kind in (*DELETE_PAGE_KINDS, NOTE) and plain_id(entry_id) else None


def to_sign_in(link: str) -> Response:
    """To the sign-in page, which carries the link on (kept_link)."""
    kept = kept_link(link)
    return redirect(links.page("sign_in") + ("" if kept is None else f"?{urlencode({VIEW_KEPT: kept})}"))


def signed_in_at(link: object) -> str:
    """Where a sign-in ends: the link it was started from, else Today."""
    return urljoin(links.page("today"), kept_link(link) or "")


def days_shown(ask: pieces.Ask, today: date | None) -> list[tuple[date | None, date | None]]:
    """The first and the last day of each thing the page of this ask draws; None where it has no such end."""
    asked = [want for want in ask.wants if not want.out]
    over = pieces.period(ask)
    if over is None and asked and asked[0].name == pieces.ONE_DAY:
        over = pieces.SPAN  # what else is on a day's page (pieces.period)
    if isinstance(over, str):
        days = pieces.PERIODS[over] if over in pieces.PERIODS else int(over.removesuffix("w")) * 7
        over = None if days is None or today is None else today - timedelta(days=days - 1)
    out = []
    for want in asked:
        if want.day is not None:
            out.append((want.day, want.day))
        elif ask.on is not None:
            out.append(ask.on)
        else:
            out.append((today if want.name == pieces.ONE_DAY else over, today))
    for question in ask.questions:
        page = ask.on or (over, today)  # a question with no day of its own takes the page's
        out.append(tuple(date.fromisoformat(question[end]) if end in question else other
                         for end, other in zip(("from_date", "to_date"), page)))
    return out


def shows_day(ask: pieces.Ask, on: date, today: date | None) -> bool:
    return any((first is None or first <= on) and (last is None or on <= last)
               for first, last in days_shown(ask, today))


def landing(back: str | None, on: date | None, mark: tuple[str, str] | None, *, today: date | None = None,
            place: str | None = None, other: str | None = None) -> str:
    """Where a person goes next: the one function that decides it, for every exit of an entry's pages.

    back: the link to /view they came from, as it was sent. on: the day of the entry a write left. mark: what the page
    after it says (marked). today: the person's own. place: the entry's id on the page (entry_place).

    Back that can be read: that link again, at the entry, unless the page does not show the day the entry is on now: then
    that day's page. With no back, or one that cannot be read: other, an address of the caller's own with its marks on it
    already, else the day's page, else Today."""
    ask = read_view(back, today)
    if ask is not None and (on is None or shows_day(ask, on, today)):
        address = links.view(pieces.query(ask)) + (f"#{place}" if place else "")
    elif ask is None and other is not None:
        return other
    else:
        address = links.page("today") if on is None else links.page("day", date=on)
    return address if mark is None else marked(address, *mark)


def entry_place(kind: str, entry_id: object) -> str | None:
    """The id an entry has on a page of the record, such as food-entry-12. None for an id that is no entry's."""
    return f"{kind.replace('_', '-')}-{entry_id}" if plain_id(str(entry_id)) else None


class Exits:
    """The exits of the pages one entry goes through, each by landing. sent: the back the page was opened or posted with.
    back: the link the page's form carries on, None when there is none to carry. href: the same link, at the entry, for a
    page that says why nothing was done. where: that page's name for the place to go back to."""

    def __init__(self, user: User, kind: str, entry_id: object, sent: object):
        self.today = users.today_for(user)
        self.back = kept_view(sent, self.today) if kind in PAGE_KINDS else None
        self.place = entry_place(kind, entry_id)
        self.href = on_page(self.address(None, None)) if self.back is not None else None
        self.where = "the day" if self.back is None else "the page"

    def address(self, on: date | str | None, mark: tuple[str, str] | None, other: str | None = None) -> str:
        on = date.fromisoformat(on) if isinstance(on, str) else on
        return landing(self.back, on, mark, today=self.today, place=self.place, other=other)

    def go(self, on: date | str | None, mark: tuple[str, str] | None, other: str | None = None) -> Response:
        return redirect(self.address(on, mark, other))


async def exits_of(request: Request, user: User, kind: str, entry_id: object) -> Exits:
    """The exits of a page as it was opened (its address holds back) or posted (its form does)."""
    sent = request.query_params if request.method in csrf.SAFE_METHODS else await request.form()
    return Exits(user, kind, entry_id, sent.get("back"))


def parse_day(text: str) -> date | None:
    """A date in a page address: exactly YYYY-MM-DD and a real day after the first one there is (that
    one has no day before it to link to), else None."""
    if not ISO_DAY.fullmatch(text or ""):
        return None
    try:
        on = date.fromisoformat(text)
    except ValueError:
        return None
    return on if on > date.min else None


# ---------------------------------------------------------------- the time-zone list

@lru_cache(maxsize=1)
def zone_groups() -> tuple[tuple[str, tuple[tuple[str, str], ...]], ...]:
    """The Settings list: (region, ((name, label), ...)), sorted by region then city, UTC last under
    Other. The names are users.current_zone_names(), the same data that checks and stores a zone, so
    the list, the browser's zone and Claude's can never disagree."""
    regions: dict[str, list[tuple[str, str]]] = {}
    for name in users.current_zone_names():
        region, _, city = name.partition("/")
        label = (city or region).replace("_", " ").replace("/", " / ")
        regions.setdefault(region if city else "Other", []).append((name, label))
    return tuple((region, tuple(sorted(regions[region], key=lambda item: item[1])))
                 for region in sorted(regions, key=lambda r: (r == "Other", r)))


def zone_names() -> tuple[str, ...]:
    """Every zone name the Settings list offers."""
    return tuple(name for _, zones in zone_groups() for name, _ in zones)


def zone_choices(current: str | None) -> tuple[tuple, str | None]:
    """The grouped list and the name to show as selected: the stored zone in its canonical form. A
    stored name the list lacks is offered on its own, selected."""
    groups = zone_groups()
    if not current:
        return groups, None
    selected = users.canonical_zone(current)
    if selected in set(zone_names()):
        return groups, selected
    return (("Saved", ((current, current.replace("_", " ")),)), *groups), current


def _db_safe(endpoint):
    async def run(request: Request) -> Response:
        try:
            return await endpoint(request)
        except DatabaseUnavailable:
            return not_set_up(request, "Spotter cannot reach its database right now.")
        except AccountGone:  # D6: the account changed under the post; Today's gates show what changed
            return redirect(links.page("today"))
        except AlreadyDone:
            return message(request, "Already done", "This form was already sent, and what it asked for was done then.",
                           "Nothing was done a second time. Go back and reload the page to see it.", status_code=409)

    run.__name__ = endpoint.__name__
    return run


# ---------------------------------------------------------------- pages

# The landing page (section L, Landing page). The one line and the second line: the first screen's words,
# and the page's description and link-preview text.
LANDING_LINES = ("A fitness log you keep by talking to your assistant.",
                 "Tell your assistant what you lifted, ate or weighed. Spotter stores it and works out your bests, "
                 "trends and goal pace in code, and your assistant quotes those numbers.")
# The link preview's own words, beside LANDING_LINES. No og:image: no platform documents an SVG as a preview picture.
LANDING_PREVIEW = {"title": "Spotter", "type": "website"}
# The README's "Your assistant" table, where each assistant's steps and plan limits live.
README_TABLE = links.REPOSITORY + "#your-assistant"
# The landing's list of assistants: the README table's rows, in its order (tests/test_web.py holds the two equal).
# The page never reads the README. The one place the page names products, so the one place it says Claude.
ASSISTANTS = ("Claude apps", "Claude Code", "ChatGPT", "Gemini app", "Grok", "Mistral", "Perplexity",
              "GitHub Copilot in VS Code", "Cursor")
# Each assistant's line on the landing: the README table's Status cell, word for word (tests/test_web.py holds them).
ASSISTANT_NOTES = {
    "Claude apps": "Tried on the web. Desktop: from its docs. The phone apps use it once it is added on the web or "
                   "desktop. Free plans get one custom connector. On Team and Enterprise an owner adds it.",
    "Claude Code": "Tried with Spotter.",
    "ChatGPT": "From its docs. Added on the web only. Full access needs Business, Enterprise or Edu.",
    "Gemini app": "From its docs. Added on the web only, then it works in the phone app too. US only, 18 or over, "
                  "personal account, English, History on.",
    "Grok": "From its docs.",
    "Mistral": "Tried with Spotter. On Free, Pro and Student plans the account owner adds it.",
    "Perplexity": "From its docs. In an organization, an admin must let members add connectors.",
    "GitHub Copilot in VS Code": "From its docs.",
    "Cursor": "From its docs.",
}

# The landing's Things to say first, which the hi there page says too: (what to say, what it does). Then the
# Everyday logging lines, a no-break space before each unit.
SAY_FIRST = (("Am I on track for my goals?", "Each goal against its plan line, and when you could reach it."),
             ("How am I doing?", "Your weight trend, calories a day, lift sessions, cardio and maintenance."),
             ("Lunch was two rotis and dal.",
              "Asks how much dal, then logs the meal. Each number is tagged: you said, saved food, USDA or estimate."))
SAY_EVERYDAY = ("Back squat, 3 sets of 5 at 60\u00a0kg", "I weighed 72.5\u00a0kg this morning",
                "30\u00a0minutes on the treadmill")
# The landing's Your data lines, which the hi there page's Your say draws too: (the bold words, the sentence). The
# switch's sentence names CLAUDE_CAN_LABELS in models.CLAUDE_CAN's order and the column's default, filled at each
# render by your_data().
YOUR_DATA = (("You decide what your assistant may do.",
              'A switch on Settings has two settings: "{0}" and "{1}". It starts at "{start}".'),
             ("Export.", "Settings gives you everything you have logged, as a zip of CSV files. Private notes go in when "
                        "you tick their box."),
             ("Undo.",
              "Right after a delete, Undo brings the entry back. Your assistant can restore an entry it deleted."),
             ("Delete your account.", "On Settings. It removes every entry and your sign-in, and it cannot be undone."))

# The homepage's line above Sign in to start (consent-and-policy.md, appendix D): (words, address or None), the last
# two words a link to /privacy. Drawn only where that button is.
PRIVACY_LINE = (("Spotter uses your Google name, email and sign-in id to make and protect your account. It shows them "
                 "to you and to the assistant you connect. ", None), ("Privacy policy", "/privacy"), (".", None))


def site_foot() -> dict[str, list[tuple[str, str]]]:
    """The site footer's links, in order (consent-and-policy.md, K4 Footer): the source, the three policy pages and
    the Nevada section of /privacy, and Contact, the address from CONTACT_EMAIL or else the issues page. Each
    (address, words)."""
    address = get_settings().contact_email
    return {"links": [(links.REPOSITORY, "Source code"), ("/privacy", "Privacy"),
                      ("/health-data", "Consumer health data privacy policy"), ("/privacy#nevada", "Nevada health data"),
                      ("/terms", "Terms"),
                      (f"mailto:{address}" if address else links.REPOSITORY + "/issues", "Contact")]}


def your_data() -> list[tuple[str, str]]:
    """YOUR_DATA with the switch's settings filled in, read at each render as the landing always read them."""
    labels = [CLAUDE_CAN_LABELS[value] for value in CLAUDE_CAN]
    start = CLAUDE_CAN_LABELS[User.__table__.c.claude_can.default.arg]
    return [(bold, line.format(*labels, start=start)) for bold, line in YOUR_DATA]


# The two counts read once, when the app starts (section L, Where the counts come from). The new-account cap is read
# at each render, from the settings.
CASES_FILE = ROOT / "evals" / "cases.json"


def eval_case_count(path: Path = CASES_FILE) -> int | None:
    """The number of cases in the eval cases file: a JSON list of cases, each an object. None when the file cannot be
    read or holds anything else: the page then leaves its line out, never a typed or a guessed number."""
    try:
        cases = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log.warning("The eval cases file could not be read, so the landing leaves its line out.")
        return None
    if not isinstance(cases, list) or not cases or not all(isinstance(case, dict) for case in cases):
        log.warning("The eval cases file is not a list of cases, so the landing leaves its line out.")
        return None
    return len(cases)


EVAL_CASES = eval_case_count()


def function_count() -> int:
    """The landing's count: the functions an app is given (short_list.LIST). An older name is not counted again."""
    return len(short_list.NAMES)


def on_this_server() -> dict:
    """What Home and Set up say of this server: how each app adds it, at its own address, and whether new accounts are open."""
    settings = get_settings()
    return {**site.apps(settings.mcp_resource_url if settings.configured else None), "signups_per_day": settings.signups_per_day}


async def home(request: Request) -> Response:
    await current_user(request)
    return page(request, "home.html", **on_this_server(), privacy_line=PRIVACY_LINE)


async def setup_page(request: Request) -> Response:
    """Set up: every app's steps, the same for everyone, and the rule a person can paste into their own AI."""
    await current_user(request)
    return page(request, "setup.html", **on_this_server(), setup_say=SETUP_SAY, paste_rule=agent_text.PASTE_RULE,
                places=rule_places())


async def questions_page(request: Request) -> Response:
    """Questions: 9 doubts and their answers, the same for everyone."""
    await current_user(request)
    return page(request, "faq.html")


def in_words(items) -> str:
    """A list in a sentence, "a, b and c", each word lowered where its source gives it a capital."""
    words = [str(item).lower() for item in items]
    return ", ".join(words[:-1]) + " and " + words[-1] if len(words) > 1 else "".join(words)


# The hi there page's What Spotter keeps (contract hi-there.md, section 3): each count and list read from the
# table that holds it. Its template types none of them.
HI_KEEPS = {"lifts": len(exercise_list.LIFTS), "cardio": len(exercise_list.CARDIO),
            "measurements": len(MEASUREMENT_KINDS),
            "measurement_words": in_words(measurements.kind_word(kind) for kind in MEASUREMENT_KINDS),
            "meals": in_words(MEALS), "goal_kinds": len(GOAL_KINDS),
            "goal_words": in_words(words for _, words in GOAL_KINDS),
            # What a person keeps to each day that is a measurement: steps, sleep and water.
            "day_words": in_words(measurements.kind_word(one.measured).lower() for one in amounts_kept.OF.values() if one.measured)}
# The function the feedback group asks the assistant to use, read from mcp_server.NEEDS at each render.
FEEDBACK_FUNCTION = "send_feedback"

# The hi there page's words (contract first-day.md, section 4). Each saying is here, a no-break space before each unit.
SETUP_SAY = "Set up Spotter with me, and use it for my diet and exercise in all our chats."
# Your first day: one item each, with the setup steps it stands for (account.SETUP_STEPS). An item is drawn while
# every one of its steps is on offer. does: the line under the saying, a saying of its own at every second piece.
FIRST_DAY = (
    {"title": "Where you stand.", "steps": ("weigh_in", "lift_session"),
     "say": "I weigh 82 kg. Yesterday I squatted 3 sets of 5 at 80 kg.",
     "does": ("Spotter keeps the weigh-in, and the session's best becomes the mark to beat.",)},
    {"title": "A goal with a date.", "steps": ("goal",), "say": "I want to weigh 78 kg by the end of March.",
     "does": ("Spotter keeps where you start, and works out the pace a week the goal needs.",)},
    {"title": "Your targets.", "steps": ("calorie_target", "sessions_target", "cardio_target"),
     "say": "2,200 kcal a day, 4 lift sessions a week, 150 minutes of cardio a week.",
     "does": ("Each day's food is shown against the calories, and each week against the other two.",)},
    {"title": "Foods you eat often.", "steps": ("saved_food",), "say": "Save roti: one roti is 120 kcal.",
     "does": ("After that, two rotis are logged from the saved food, not from a guess.",)},
    {"title": "Your fixed routines.", "steps": ("routine",),
     "say": "Save my push day: bench press 3 sets of 8 at 60 kg, then dips 3 sets of 10.",
     "does": ("After that,", "log my push day", "logs those sets.")},
    {"title": "Your old data.", "steps": ("import",), "say": "Here is the export file from my old app.",
     "does": ("Your assistant shows a preview first, and is told to write only when you say yes.",)},
)
# What you can say: (label, rows), each row (what to say, what comes back or None). The landing's sayings are its
# own objects. A group in SAY_GROUP_NEEDS is drawn only while its function is offered, read at each render.
SAY_GROUPS = (
    ("Log it", ((SAY_EVERYDAY[0], "Sets said one by one go into that day's session."), (SAY_EVERYDAY[1], None),
                SAY_FIRST[2], (SAY_EVERYDAY[2], "Its calories are estimated from your own body weight."))),
    ("Ask", (SAY_FIRST[0], SAY_FIRST[1],
             ("How is my bench press going?", "Its best each session, its new bests and its trend."),
             ("What did I do this week?", "Each day's lifts, food, weigh-in, measurements and cardio, up to "
              f"{formatting.show(mcp_server.LOG_DAYS[1], 'count')} days at a time."))),
    ("Fix or undo", (("That was 85 kg, not 80.", "The entry is changed where it stands."),
                     ("Undo that change.", "The entry's last change is put back, once."),
                     ("Delete yesterday's lunch.", "Your assistant shows you the entry and a link to "
                                                    "delete it, or asks first if you chose that on Settings."),
                     ("Bring back the lunch I deleted.", "A deleted entry is hidden, so Undo brings it back."))),
    ("Goals", (("I want to bench 100 kg by the end of June.", "A lift goal is an estimated one-rep max."),
               ("I hit my squat goal.", "The goal is closed as reached."))),
    ("Tell the maker", (("Send feedback: the weight chart confuses me.", "It reaches the person who runs Spotter."),)),
)
SAY_GROUP_NEEDS = {"Tell the maker": FEEDBACK_FUNCTION}
# The one line to say of each kind that First day shows at once: the others fold under their groups.
SAY_SHOWN = {"Log": SAY_EVERYDAY[0], "Ask": SAY_FIRST[0][0], "Fix": SAY_GROUPS[2][1][0][0]}
# What Spotter works out: each number read from the constant the code uses. Two have none: the Epley line's lower
# end, as metrics.epley gives a value from 1 rep, and the 2 days the fitted line needs its points on, as
# metrics.projection asks for 2 different dates. A test holds each against the function.
HI_WORKS = {"epley_min": 1, "epley_max": metrics.EPLEY_MAX_REPS, "recent_days": metrics.RECENT_BEST_DAYS,
            "average_days": metrics.BODYWEIGHT_AVG_DAYS, "pace_days": body.PACE_DAYS, "pace_weeks": body.PACE_WEEKS,
            "fit_weeks": metrics.PROJECTION_DAYS // 7, "fit_points": metrics.PROJECTION_MIN_POINTS, "fit_days": 2,
            "week_days": trend_rules.WEEK_DAYS, "window_days": trend_rules.WINDOW_DAYS, "maintenance_days": metrics.MAINTENANCE_DAYS,
            "maintenance_logged": metrics.MAINTENANCE_MIN_LOGGED, "maintenance_latest": metrics.BODYWEIGHT_AVG_DAYS,
            "maintenance_from": metrics.MAINTENANCE_DAYS,
            "maintenance_to": metrics.MAINTENANCE_DAYS + metrics.BODYWEIGHT_AVG_DAYS - 1}
# The numbers of its two lines on goals, from app.finish's own.
HI_AHEAD = {"most_weeks": finish.MOST_DAYS // 7, "entry_days": finish.ENTRY_DAYS,
            "over_weeks": finish.OVER_DAYS // 7, "young_weeks": finish.YOUNG_DAYS // 7,
            "held": finish.HELD[0], "of": finish.HELD[1], "behind": finish.BEHIND[0], "behind_of": finish.BEHIND[1]}


async def hi_there(request: Request) -> Response:
    """First day: the same words for everyone. A visitor with no session reads no database. A session naming a
    person who is gone costs one read and is cleared, as on the landing. It builds no link with links.page, so it
    draws with no site address too. The setup steps on offer, and so the first day's items and the Routines line, and
    the feedback group, are read from mcp_server.NEEDS at each render."""
    await current_user(request)
    steps = account_checks.setup_steps(mcp_server.NEEDS)
    groups = [(label, rows) for label, rows in SAY_GROUPS
              if label not in SAY_GROUP_NEEDS or SAY_GROUP_NEEDS[label] in mcp_server.NEEDS]
    laid_out = site.first_day([item for item in FIRST_DAY if all(step in steps for step in item["steps"])], groups, SAY_SHOWN,
                              capped=bool(get_settings().signups_per_day))
    return page(request, "hi.html", setup_say=SETUP_SAY, works=HI_WORKS, ahead=HI_AHEAD, keeps=HI_KEEPS,
                routines="routine" in steps, your_data=your_data(), **laid_out)


# Setting up the person's own AI (contract first-time-set-up.md, piece 5). Where the rule goes: (the app, the way there), as
# each maker's own help pages gave it on 26 December 2026. An app whose pages were not read is not named: the last row is
# for every other one. {rule} is the rule's own length.
RULE_PLACES = (
    ("Claude", 'Settings, then "Your Claude", then the box "Instructions". In an older layout: Settings, then "Account", '
               'then "Instructions for Claude".'),
    ("ChatGPT", "Settings, then Personalization, then Custom instructions. The free plan takes 1,500 characters there, and "
                "this rule is {rule}."),
    ("Any other app", "Look for custom instructions or personalization in its settings. If it has none, paste the rule as "
                      "your first message."),
)


def rule_places() -> list[tuple[str, str]]:
    """RULE_PLACES with the rule's own length written in."""
    length = formatting.show(len(agent_text.PASTE_RULE), "count")
    return [(app, way.format(rule=length)) for app, way in RULE_PLACES]


async def sign_in(request: Request) -> Response:
    """The sign-in page (decision 3): the unticked Keep me signed in box and the button, a GET form to /sign-in/go.
    It sets no cookie. Signed in: on to Today, unless ?to= names an action of FRESH_TARGETS (D31): then the same page
    as Sign in again, its form carrying the action on. Anyone else gets the plain page whatever ?to= says. An owner
    page's action is the owner's alone: for anyone else it is no action (owner_target). ?view= is a chat's link opened
    signed out (kept_link): its form carries it on, in its one form; someone signed in goes to it. An action comes first."""
    user = await current_user(request)
    signed_in = user is not None
    to = owner_target(fresh_target(request.query_params.get("to")), user)
    if signed_in and to is not None:
        return page(request, "sign_in.html", keep_words=KEEP_WORDS, privacy_line=PRIVACY_LINE, again=to)
    view = request.query_params.get(VIEW_KEPT)
    if signed_in:
        return redirect(signed_in_at(view))
    return page(request, "sign_in.html", keep_words=KEEP_WORDS, privacy_line=PRIVACY_LINE, view=kept_link(view))


def cookie_holds(session: dict) -> bool:
    """Whether a browser keeps the cookie of a session that holds this: SessionMiddleware writes its JSON in base64."""
    size = -(-len(json.dumps(session)) // 3) * 4
    return len(f"{SESSION_COOKIE}=") + size + COOKIE_REST <= COOKIE_MAX


def may_land(user: User | None, given: dict) -> bool:
    """The one place that decides whether a sign-in may use the link kept for it: a known account whose status is active,
    not marked for delete, with boxes 1 and 2 given. Each is asked by its name, so a line added to the callback, or a
    status added later, never lets a link through."""
    return (user is not None and user.status == owner_service.ACTIVE and user.delete_started_at is None
            and given["terms"] is not None and given["health"] is not None)


async def sign_in_go(request: Request) -> Response:
    """The sign-in button (decision 28): the state, with the keep tick riding in it (decision 4), then the provider.
    Signed in: on to Today, unless a fresh sign-in is asked for (D31: again=1 and an action of FRESH_TARGETS), which
    asks the provider with max_age=0, keeps its own start time (D17) and the asking account beside the state, and is
    counted by address like any start (D19). A fresh sign-in asked for by anyone not signed in is an ordinary one.
    D17, before the address count: a request from another site, and a HEAD, go to the sign-in page and write nothing,
    so a link cannot replace a sign-in under way. Then the address count (D19). With SIGN_IN_PKCE on (D26), a verifier
    is kept in the session beside the state and its S256 challenge is sent. An owner page's action is the owner's
    alone (owner_target). The provider's address (and the verifier) is built first, and the session written only once
    it is built: a start that fails there leaves the session as it was. A chat's link sent along is kept beside the
    state (VIEW_KEPT), never in it, so the provider is told nothing of it. A start with none, or with an action, takes an
    earlier one's out. Signed in with no action: on to the link."""
    if request.headers.get("sec-fetch-site") in ("cross-site", "same-site") or request.method == "HEAD":
        return redirect(links.page("sign_in"))
    asker = await current_user(request)
    to = fresh_target(request.query_params.get("to")) if request.query_params.get("again") == "1" else None
    to = owner_target(to, asker)
    if asker is None:
        to = None  # D31: only a signed-in person is asked again; anyone else signs in as usual
    elif to is None:
        return redirect(signed_in_at(request.query_params.get(VIEW_KEPT)))
    refused = gates_of(request).address(request)
    if refused is not None:
        return refused
    state = (secrets.token_urlsafe(32) + ("" if to is None else f"{TO_MARK}{to}")
             + (KEEP_MARK if request.query_params.get("keep") == "on" else ""))
    verifier = None
    try:
        if get_settings().sign_in_pkce:
            verifier, challenge = web_auth.pkce_pair()
            address = (web_auth.challenged_sign_in_url(state, challenge) if to is None
                       else web_auth.challenged_sign_in_url(state, challenge, fresh=True))
        else:
            address = web_auth.sign_in_url(state) if to is None else web_auth.fresh_sign_in_url(state)
    except Exception as exc:
        log.warning("Web sign-in could not start: %s", type(exc).__name__)
        return sign_in_failed(request)  # nothing written: the session is as it was
    request.session[STATE] = state
    if to is None:  # an earlier start's own time and asker go with its state
        request.session.pop(STATE_STARTED, None)
        request.session.pop(STATE_ASKER, None)
    else:
        request.session[STATE_STARTED] = int(time.time())  # D17: its age is its own, not the cookie's
        request.session[STATE_ASKER] = asker.id  # D31: the action is only for this account
    request.session.pop(PKCE_VERIFIER, None)  # an earlier start's verifier goes with its state
    if verifier is not None:
        request.session[PKCE_VERIFIER] = verifier
    request.session.pop(VIEW_KEPT, None)  # and so does its link
    view = kept_link(request.query_params.get(VIEW_KEPT)) if to is None else None
    # A cookie too long is dropped whole, the state with it: the link is never the reason a sign-in fails.
    if view is not None and cookie_holds({**request.session, VIEW_KEPT: view}):
        request.session[VIEW_KEPT] = view
    return redirect(address)


async def callback(request: Request) -> Response:
    """The provider sends the person back here. D17, before the address count: a request that is not a page load fails
    and leaves the pending state where it is, and a HEAD is answered without running. Then the address count (D19),
    then the state, used once. A state STATE_SECONDS old or more fails before any exchange (D17): its age is from the
    start time a signed-in start kept beside it, else from when its cookie was signed. An exchange past either of
    D18's caps is never started. D31: a fresh sign-in that comes back for the account that asked lands back on its
    action, whatever that account's boxes or status; back for another account, for a new person, or with no asking
    account kept, it is an ordinary sign-in and the action is dropped. The link kept beside the state goes with it,
    whatever happens next, and is where the sign-in lands in the place of Today, for an account may_land names."""
    gates = gates_of(request)
    dest = request.headers.get("sec-fetch-dest")
    if dest is not None and dest != "document":  # an image, a frame, a fetch: not a page load
        return sign_in_failed(request)
    if request.method == "HEAD":
        return redirect(links.page("sign_in"))
    refused = gates.address(request)
    if refused is not None:
        return refused
    expected = request.session.pop(STATE, None)  # single use, whatever happens next
    started_at = request.session.pop(STATE_STARTED, None)  # D17: goes when the state goes
    asker = request.session.pop(STATE_ASKER, None)  # D31: goes when the state goes
    verifier = request.session.pop(PKCE_VERIFIER, None)  # D26: goes when the state goes
    view = request.session.pop(VIEW_KEPT, None)  # goes when the state goes, before any session is filled
    params = request.query_params
    code = params.get("code")
    if "error" in params or not code or not csrf.same(params.get("state"), expected):
        return sign_in_failed(request)
    # D17: a signed-in start's own start time; else when /sign-in/go wrote the cookie (no signed-out request
    # rewrites it)
    signed = started_at if isinstance(started_at, int) and not isinstance(started_at, bool) \
        else request.scope.get(SIGNED_AT)
    age = None if signed is None else int(time.time() - signed)
    log.info("Web sign-in state age: %s seconds", age)  # D25
    if age is None or not -60 <= age < STATE_SECONDS:  # a minute's grace for a clock step, as _fresh
        return sign_in_failed(request)
    if not gates.exchanges.take():
        gates.refused("exchanges")
        return sign_in_failed(request)
    started = time.monotonic()
    try:
        # D26: the verifier only when the start sent a challenge; a start with none exchanges as before
        identity = await (web_auth.exchange(code) if verifier is None else web_auth.exchange(code, verifier))
    except Exception:  # web_auth has logged the reason by type
        return sign_in_failed(request)
    finally:
        gates.exchanges.free()
        log.info("Web sign-in exchange took %.1f seconds", time.monotonic() - started)  # D25
    keep = expected.endswith(KEEP_MARK)
    subject = identity.subject
    if not isinstance(subject, str) or not subject.strip() or len(subject.strip()) > users.SUBJECT_MAX:
        return sign_in_failed(request)  # no row can have it: nothing is held or made

    user = await _db(users.find_user, subject)
    to = owner_target(state_target(expected), user)  # an owner page's action is the owner's alone
    if to is not None and (user is None or not isinstance(asker, int) or isinstance(asker, bool) or asker != user.id):
        to = None  # D31: back for another account, a new person or no asker kept: an ordinary sign-in
    if user is not None:
        # D27: one claim on the account's delete, shared with the press and the retry, and the row read again under
        # it: a delete running now in this process is told so; a delete that stopped part way is finished now under
        # this claim (decision 18). Either way, never signed in to. Not marked: the claim is let go and the sign-in
        # goes on.
        claim = await sign_in_claim(user.id)
        if claim is not account_checks.NOT_MARKED:
            request.session.clear()
            if claim is account_checks.HELD:
                return being_deleted_page(request, sign_out=False)  # the session is ended already
            if claim is account_checks.BUSY:  # another sign-in's claim held it through the pool's wait: nothing ran
                return busy_page(request)
            if claim is account_checks.GONE or claim.get("error") != "not_finished":
                return message(request, "Your account is deleted",
                               "Everything you logged here is deleted, and so is your sign-in.",
                               "Signing in again starts a new, empty account.")
            return not_finished_page(request, 403)
        user = await _db(users.refresh_user, user, identity.email, identity.name)
        fill_session(request, user, identity.session_id)  # a fresh session: nothing carried over from before
        if keep:
            keep_signed_in(request)  # decision 4: stamped here for an account, once
        if to is not None:  # D31: back to the action, whatever the boxes or the status: that page's gates send on
            return redirect(FRESH_TARGETS[to])
        given = await _db(consent.state, user.id)
        if user.status != owner_service.SUSPENDED and (given["terms"] is None or given["health"] is None):
            return redirect(links.page("consent"))  # the boxes first (decision 7)
        # Decision 1: a person starts on Today, not Settings; or on the link they opened.
        return redirect(signed_in_at(view if may_land(user, given) else None))

    closed = await _db(users.signups_closed, None, gates.signups.today())  # decision 21, D20: before anything is held
    if closed is not None:
        log.info("Web sign-up refused by the daily cap")  # D20: one line, naming no one
        return message(request, "No new accounts today", closed["message"], closed["fix"], status_code=403)
    # Decision 2: no row yet. The identity waits in the signed session until box 1, in a cookie that ends with the
    # browser; decision 26: the keep tick goes on to the choices page, which stamps it at box 1.
    request.session.clear()
    request.session[NEW_SUBJECT] = subject
    if isinstance(identity.email, str) and identity.email:
        request.session[NEW_EMAIL] = identity.email
    if isinstance(identity.name, str) and identity.name:
        request.session[NEW_NAME] = identity.name
    if identity.session_id:
        request.session[PROVIDER_SESSION] = identity.session_id
    if keep:
        request.session[NEW_KEEP] = True  # D16: signed, so the form can drop it and cannot add it
    # D16: stamped later than a delete of this subject's account this process remembers, as a sign-in after a
    # sign-out is (sign_in_time), so the delete refuses only the holds made before it
    deleted = admission_of(request).deleted_at(subject.strip(), HELD_SECONDS)
    now = int(time.time())
    request.session[SIGNED_IN_AT] = now if deleted is None else max(now, math.floor(deleted) + 1)
    csrf.token(request)
    address = links.page("consent")
    return redirect(f"{address}?keep=1" if keep else address)


def mark_signed_out(user_id: int) -> None:
    """The sign-out time on the person's row, under its lock: every session made before it is refused
    (current_user)."""
    with db.session_scope() as s:
        user = common.lock_user(s, user_id)
        if user is not None:
            now, before = db.utcnow(), user.signed_out_at
            # D21: no earlier than a second after the last sign-out, so a session stamped (sign_in_time) between two
            # sign-outs in one second is refused too.
            user.signed_out_at = now if before is None else max(now, before + timedelta(seconds=1))


async def sign_out(request: Request) -> Response:
    """Ends the pages on every device (consent-and-policy.md, K4 Sign-out): the time on the row first, then this
    browser's session, then the provider's sign-out. The assistant is untouched."""
    user = await current_user(request)
    if user is not None:
        await _db(mark_signed_out, user.id)
    provider_session = request.session.get(PROVIDER_SESSION)
    request.session.clear()
    if isinstance(provider_session, str) and provider_session:
        try:
            return redirect(web_auth.sign_out_url(provider_session))
        except Exception as exc:
            log.warning("Provider sign-out address unavailable: %s", type(exc).__name__)
    return redirect(links.page("home"))


async def settings_page(request: Request) -> Response:
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    zone_error = None
    if request.method == "POST":
        form = await request.form()
        card = CARD_POSTS.get(form.get(ZONE_CARD_FIELD))
        if card is not None:
            return await card(request, user, form)
        sent = str(form.get("time_zone") or "")
        # The one path that stores a zone, the same one Claude uses; it locks the user row first.
        result = await write(user, "update_settings", services.update_settings, user.id, {"time_zone": sent}, "web")
        if "too_many_writes" in codes(result):
            return too_many(request, result)
        if not failed(result):  # changed: [] (the same zone again) is a success, marked as no change
            mark = UNCHANGED if result.get("changed") == [] else ("saved", "time_zone")
            if form.get(ZONE_CARD_FIELD) == SETTINGS_CARDS["time_zone"]:  # the Time zone card's own form
                return redirect(settings_landing("time_zone", mark))
            # The automatic save (base.html), as it always was: back to `next`, the page the person was on
            # (decision 1), else Settings with no anchor. A page drawn with an error sends no `next`.
            back = local_path(form.get("next"))
            if back is not None and urlsplit(back).path != "/settings":
                return redirect(marked(get_settings().site_origin + back, *mark))
            return redirect(marked(links.page("settings"), *mark))
        # The service's own text is written for Claude; the page says it in its own words. A post that chose
        # nothing is told to choose.
        zone_error = card_error(result, ZONE_ERROR_WORDS, ZONE_ERROR_GENERAL)
        if not sent.strip() and result.get("error") in ZONE_ERROR_WORDS:
            zone_error = ZONE_ERROR_EMPTY
    return await settings_view(request, user, zone_error=zone_error, status_code=400 if zone_error else 200)


async def units_post(request: Request, user: User, form) -> Response:
    """The Units card's post (contract units.md R16): weight_unit and distance_unit through update_settings, as Claude
    sets them. Both are sent, so saving the kg and km a person never chose records the choice and ends units_note.
    Back to the card: saved, or marked as no change when both were stored already. A refusal, a value no choice
    gives, keeps the stored units and says the card's general line."""
    data = {field: str(form.get(field) or "") for field, _, _ in UNIT_CHOICES}
    result = await write(user, "update_settings", services.update_settings, user.id, data, "web")
    if "too_many_writes" in codes(result):
        return too_many(request, result)
    if failed(result):
        return await settings_view(request, user, units_error=UNITS_ERROR_GENERAL, status_code=400)
    mark = UNCHANGED if result.get("changed") == [] else ("saved", "units")
    return redirect(settings_landing("units", mark))


def suggests_questions(user_id: int) -> bool:
    """Whether Spotter may suggest this person a question (asks.choice)."""
    with db.new_session() as s:
        return asks.choice(s, user_id)[0]


async def questions_post(request: Request, user: User, form) -> Response:
    """The Questions card's post (contract figures-phase-1.md, 1n): suggest_questions through update_settings, as the
    assistant sets it. A box that is not ticked sends nothing, which is off. A value the box never sends is refused, and
    the card says so. Back to the card: saved, or marked as no change."""
    data = {"suggest_questions": str(form.get("suggest_questions", "off"))}
    result = await write(user, "update_settings", services.update_settings, user.id, data, "web")
    if "too_many_writes" in codes(result):
        return too_many(request, result)
    if failed(result):
        return await settings_view(request, user, questions_error=QUESTIONS_ERROR, status_code=400)
    mark = UNCHANGED if result.get("changed") == [] else ("saved", "questions")
    return redirect(settings_landing("questions", mark))


def held_wants(user_id: int) -> kept_wants.Wants:
    with db.new_session() as s:
        return kept_wants.of(s, user_id)


def skipped_words(question: Question) -> str:
    """What Spotter goes by with no answer to this question, said beside the choice that takes one back."""
    return f'Spotter goes by "{question.of(question.skipped).words}".'


def answer_row(question: Question) -> tuple[str, dict]:
    """A question's name as a row and the choices said shorter there; one with no short name goes by what it asks."""
    return ANSWER_ROWS.get(question.name, (question.asks, {}))


def answer_words(question: Question, held: kept_wants.Wants) -> str:
    """What a question's row says it is set to: the answer kept, in a row's words, or that there is none."""
    kept = held.held.get(question.name)
    if kept is None:
        return NOT_SET
    return answer_row(question)[1].get(kept.value, kept.words)


def question_rows(held: kept_wants.Wants, typed: dict | None = None) -> list[dict]:
    """The questions as Settings draws them, a row each: its name, what it is set to, and its answer, the one kept, or what
    a refused form sent (typed, with refused). asked: it was asked before, so Not set stands beside its choices, chosen
    while there is none. One never asked has nothing chosen."""
    given = {name: choice and choice.value for name, choice in held.held.items()} | (typed or {})
    return [{"question": question, "given": given.get(question.name), "refused": question.name in (typed or {}), "asked": question.name in held.held,
             "name": answer_row(question)[0], "set_to": answer_words(question, held),
             "no_answer": NOT_SET, "skipped": skipped_words(question)} for question in QUESTIONS]


def answers_sent(form) -> dict[str, str | None]:
    """The answer to each question the form asked, as it was sent: None, a skip, for one left blank. asks names them, since a
    question with nothing chosen sends nothing; a form that names none asked them all."""
    asked = form.getlist("asks") or [question.name for question in QUESTIONS]
    return {question.name: str(form.get(question.name) or "") or None for question in QUESTIONS if question.name in asked}


def answers_mark(result: dict) -> tuple[str, str]:
    return UNCHANGED if result.get("changed") == [] else ("saved", "answers")


async def answers_post(request: Request, user: User, form) -> Response:
    """A question's own post, or several at once: the answers it asked for through update_settings. Back to
    the card: saved, or marked as no change. A refusal keeps what was chosen and says the card's line."""
    sent = answers_sent(form)
    result = await write(user, "update_settings", services.update_settings, user.id, sent, "web")
    if "too_many_writes" in codes(result):
        return too_many(request, result)
    if failed(result):
        return await settings_view(request, user, answers_refused=sent, status_code=400)
    return redirect(settings_landing("answers", answers_mark(result)))


# The posts to /settings that name their card (ZONE_CARD_FIELD), by the card's id. One that names none, or the Time zone
# card's, is a time zone.
CARD_POSTS = {SETTINGS_CARDS["units"]: units_post, SETTINGS_CARDS["questions"]: questions_post,
              SETTINGS_CARDS["answers"]: answers_post}


def page_path(name: str) -> str:
    """A named page's path for a link on a page: links.page's address without the site's origin."""
    return urlsplit(links.page(name)).path


def settings_landing(kind: str, mark: tuple[str, str]) -> str:
    """Where a Settings card's post lands: Settings with the post's mark, at that card's own anchor."""
    return marked(f"{links.page('settings')}#{SETTINGS_CARDS[kind]}", *mark)


def card_error(result: dict, words: dict[str, str], general: str) -> str:
    """The line a card with one field says for a refusal: by its code, else the card's general line. Never the
    service's message or fix."""
    return words.get(result.get("error"), general)


def target_errors(result: dict, sent: dict) -> tuple[dict[str, str], list[str]]:
    """{field: the page's own line} for a refused targets post, and the lines for the top of the form.
    update_settings names no field in a refusal. So each field the form sent goes through update_settings' own check
    for it (its row of account.SETTABLE): the fields it refuses, in the order sent, are the
    refusal's problems, in the order the service gives them. Each is placed by its code and that field, never by its
    message. When the two do not agree one for one, or a code has no line for its field, the general line goes at the
    top of the form."""
    problems = [e for e in result.get("errors") or [] if isinstance(e, dict)] or [result]
    refused = []
    for field, value in sent.items():
        row = account_checks.SETTABLE.get(field)
        _, err = row.check(value) if row is not None else (None, None)
        if err:
            refused.append((field, err.get("error")))
    if [code for _, code in refused] != [p.get("error") for p in problems] or \
            any((code, field) not in TARGET_ERROR_WORDS for field, code in refused):
        return {}, [TARGETS_ERROR_GENERAL]
    return {field: TARGET_ERROR_WORDS[(code, field)] for field, code in refused}, []


async def settings_view(request: Request, user: User, zone_error: str | None = None, switch_error: str | None = None,
                        units_error: str | None = None, choices_error: str | None = None, delete_confirm_error: str | None = None,
                        questions_error: str | None = None, answers_refused: dict | None = None,
                        status_code: int = 200) -> Response:
    """Settings: a row for each thing that is set, which opens on its form in place. A form sent back with its refusal keeps
    what was chosen (answers_refused, the answers) and shows no saved line. The Units rows show the units in use, kg and km
    while none is chosen (users.units_for). What you agreed to: each box with the date of its yes, the erase offered while
    anything it erases is there, and a failed erase's line. With the Terms given and not the health data, restricted: only
    those, the export, Sign out and Delete my account (consent-and-policy.md, decision 6)."""
    groups, selected = zone_choices(user.time_zone)
    given = choices_of(request)
    refused = bool(zone_error or switch_error or units_error or choices_error
                   or delete_confirm_error or questions_error or answers_refused is not None)
    # The erase is offered while box 2 is given, and after it while anything it erases is still there.
    health_held = given["health"] is not None or await _db(holds_health_data, user.id)
    in_use = users.units_for(user)
    saved = request.query_params.get("saved")
    saved_card = SETTINGS_CARDS[saved] if saved in SETTINGS_SAVED and not refused else None
    return page(request, "settings.html", status_code=status_code, user=user, cards=SETTINGS_CARDS,
                card_field=ZONE_CARD_FIELD,
                saved_card=saved_card, saved_words=SETTINGS_SAVED.get(saved) if saved_card else None,
                zone_error=zone_error, zone_groups=groups, selected_zone=selected,
                switch_error=switch_error,
                choices=[(value, CLAUDE_CAN_LABELS[value], line) for value, line in CLAUDE_CAN_LINES.items()],
                allowed_words=CLAUDE_CAN_LABELS.get(user.claude_can),
                confirm_words=next(label for value, label, _ in DELETE_CONFIRM_CHOICES
                                   if value == ("chat" if user.delete_in_chat else "page")),
                delete_confirm=("chat" if user.delete_in_chat else "page"), delete_confirm_choices=DELETE_CONFIRM_CHOICES,
                delete_confirm_legend=DELETE_CONFIRM_LEGEND, delete_confirm_warning=DELETE_CONFIRM_WARNING,
                delete_confirm_error=delete_confirm_error,
                questions_on=await _db(suggests_questions, user.id),
                questions_error=questions_error,
                asked_rows=question_rows(await _db(held_wants, user.id), answers_refused),
                answers_error=ANSWERS_ERROR if answers_refused is not None else None,
                unit_choices=UNIT_CHOICES, units_error=units_error,
                unit_values={"weight_unit": in_use.weight, "distance_unit": in_use.distance},
                foods_href=page_path("foods"), routines_href=page_path("routines"),
                consent_rows=[(box, CHOICE_LABELS[box], given[box]) for box in consent.BOXES],
                restricted=not logging_on(request), consent_href=page_path("consent"),
                stop_health_href="/settings/stop-health", health_held=health_held, choices_error=choices_error,
                logging_off=LOGGING_OFF)


async def delete_in_chat_page(request: Request) -> Response:
    """POST: where a delete through the assistant is confirmed (BACKLOG DELETE-LINK). Only the person sets it, here;
    update_settings refuses it. Back to the assistant's card, saved or marked as no change."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    form = await request.form()
    result = await write(user, "set_delete_in_chat", services.set_delete_in_chat, user.id,
                         str(form.get("delete_in_chat") or ""))
    if "too_many_writes" in codes(result):
        return too_many(request, result)
    if failed(result):
        return await settings_view(request, user, status_code=400, delete_confirm_error=DELETE_CONFIRM_ERROR)
    mark = UNCHANGED if result.get("changed") is False else ("saved", "delete_in_chat")
    return redirect(settings_landing("delete_in_chat", mark))


async def claude_can_page(request: Request) -> Response:
    """POST: the switch for what Claude may do. Only the person sets it, here; Claude is never offered it."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    form = await request.form()
    result = await write(user, "set_claude_can", services.set_claude_can, user.id, form.get("claude_can"))
    if "too_many_writes" in codes(result):
        return too_many(request, result)
    if failed(result):
        return await settings_view(request, user, status_code=400,
                                   switch_error=card_error(result, SWITCH_ERROR_WORDS, SWITCH_ERROR_GENERAL))
    # The switch already at that setting: changed is False, marked as no change.
    mark = UNCHANGED if result.get("changed") is False else ("saved", "claude_can")
    return redirect(settings_landing("claude_can", mark))


# ---------------------------------------------------------------- the policy pages, sign-in and the choices

# Each retention number the policy pages give, read from the constant the code keeps it by (consent-and-policy.md,
# K4 Policy pages). The templates type none of them.
POLICY_NUMBERS = {"call_log_days": calllog.CALL_LOG_DAYS, "versions_kept": common.VERSIONS_KEPT,
                  "version_days": calllog.VERSION_DAYS, "key_hours": calllog.KEY_HOURS,
                  "feedback_days": calllog.FEEDBACK_DAYS, "session_days": SESSION_DAYS}


def policy_view(name: str):
    """One of the three policy pages (appendices A to C), word for word, for everyone, signed in or out, with no page
    limit. Who runs Spotter from OPERATOR_NAME, OPERATOR_CITY and OPERATOR_STATE, the address from CONTACT_EMAIL, the
    date from consent.POLICY_DATE in the pages' long date form. Until all four settings are set, the not-set-up page,
    503 (decisions 20 and 34). A visitor with no session reads no database."""
    async def view(request: Request) -> Response:
        await current_user(request)
        settings = get_settings()
        if settings.policy_problem is not None:
            return not_set_up(request, settings.policy_problem)
        from app.services import asks, import_file, import_shapes
        imports = {"rows_hours": int(import_file.ROWS_LIFE.total_seconds() // 3600), "people": import_shapes.THRESHOLD,
                   "review_days": import_parts.REVIEW_DAYS}
        day = consent.POLICY_DATE
        return page(request, name, operator={"name": settings.operator_name, "city": settings.operator_city,
                                             "state": settings.operator_state},
                    contact=settings.contact_email, policy_iso=day.isoformat(),
                    policy_day=f"{formatting.day(day, day)} {day.year}", numbers=POLICY_NUMBERS,
                    food_search_days=usda.CACHE_DAYS, imports=imports,
                    asked={"days": asks.KEPT_DAYS, "kept": asks.SKIPS})  # D33: beside POLICY_NUMBERS, not in it

    view.__name__ = name.partition(".")[0] + "_page"
    return view


privacy_page, health_data_page, terms_page = (policy_view(name) for name in
                                               ("privacy.html", "health_data.html", "terms.html"))

# The choices page's three boxes (consent-and-policy.md, appendix D), in consent.BOXES' order. line: the box's words,
# (words, address or None); under: the line drawn under it; link: (address, words) drawn last.
CONSENT_BOXES = (
    {"name": "terms", "line": (("I am 18 or over and I agree to the ", None), ("Terms", "/terms"), (".", None)),
     "under": None, "link": None},
    {"name": "health",
     "line": (("I agree that Spotter keeps and uses the health data I log, and what I tell it about myself: aims and notes. With "
               "them it keeps my fitness log, shows it to me, works out my progress, makes answers fit me, stops double entries "
               "and fixes faults.", None),),
     "under": "This covers weight, measurements, steps, sleep, water, heart rate, food, lifts, cardio and climbs. It covers "
              "what I say of a day, of a workout and of what happened, and goals, targets, routines and a program. It also covers the results Spotter works out from "
              "them, and health details in my notes, imports and feedback. Spotter's hosting provider stores it for "
              "Spotter. Settings turns notes off. I can take this back on Settings, which erases my log.",
     "link": ("/health-data", "Consumer health data privacy policy")},
    {"name": "assistant",
     "line": (("I agree that Spotter sends my entries, goals, aims, notes, settings and what it works out to the AI "
               "assistant I connect, when it asks. I agree to this so the assistant can log, change and hide entries "
               "for me and answer me.", None),),
     "under": "When it asks who I am, it also gets my name, my email and my account's ids. Its maker handles what it "
              "receives under my own terms and settings with it. Some makers use chats to improve their AI unless I "
              "turn that off in their settings. I can take this back on Settings. The pages still show my log.",
     "link": ("/health-data", "Consumer health data privacy policy")},
)
# D35: sent without box 1 (400); changed 2026-12-05.
CONSENT_REFUSED = "Spotter needs the first box ticked for any account. Tick it to go on."
# Above the boxes, always; under them, when a box is drawn already given (appendix D, changed 2026-12-05). Settings
# has no take-back for box 1: the line under names the two it has.
CONSENT_ABOVE = ("Only the first box is needed for an account. Without the second, logging is off. "
                 "The third works only with the second.")
CONSENT_KEPT = "A box you already agreed to stays agreed here. Settings takes back the second and third."
CONSENT_STALE = "This page is out of date. Check your choices and save again."  # D24: a form drawn before a change
KEEP_WORDS = "Keep me signed in on this device."  # appendix D, the sign-in box; no number since 2026-12-15


def stale_sign_in(request: Request, target: str, action: str) -> Response | None:
    """D31: None when the session's sign-in (Spotter's own, SIGNED_IN_AT) is no older than FRESH_SIGN_IN_SECONDS.
    Otherwise one INFO line naming the action, and the redirect to Sign in again, which lands back on target, a page
    of FRESH_TARGETS. For a signed-in person only: the caller has found one."""
    at = request.session.get(SIGNED_IN_AT)
    if isinstance(at, int) and not isinstance(at, bool) and time.time() - at <= FRESH_SIGN_IN_SECONDS:
        return None
    log.info("Fresh sign-in asked for: %s", action)
    return redirect(f"{links.page('sign_in')}?to={FRESH_TARGETS.index(target)}")


def fresh_target(value: object) -> int | None:
    """D31: an index of FRESH_TARGETS as the address or the state writes it (plain digits, as f"{index}"), else None."""
    written = [str(index) for index in range(len(FRESH_TARGETS))]
    return written.index(value) if value in written else None


def owner_target(to: int | None, user: User | None) -> int | None:
    """D31: an index of FRESH_TARGETS, kept for the owner when it names an owner page (a path of OWNER_PAGES); for
    anyone else, signed in or not, an owner page's index is no action, as an index FRESH_TARGETS does not have. Other
    actions are kept."""
    if to is not None and any(FRESH_TARGETS[to] == path for path, _, _ in OWNER_PAGES) and not owner_signed_in(user):
        return None
    return to


def state_target(state: str) -> int | None:
    """D31: the action a fresh start put in its state, after TO_MARK and before any KEEP_MARK (the state's own part has
    no dot), else None: anything else is an ordinary sign-in."""
    head, mark, index = state.removesuffix(KEEP_MARK).rpartition(TO_MARK)
    return fresh_target(index) if mark and head and "." not in head else None


def held_identity(request: Request) -> tuple[str, str | None, str | None] | None:
    """The new person's identity the callback held (decision 2): (subject, email, name), or None."""
    subject = request.session.get(NEW_SUBJECT)
    if not isinstance(subject, str) or not subject or not _fresh(request.session.get(SIGNED_IN_AT)):
        return None
    email, name = request.session.get(NEW_EMAIL), request.session.get(NEW_NAME)
    return subject, email if isinstance(email, str) else None, name if isinstance(name, str) else None


def held_too_old(request: Request) -> bool:
    """D16: True once HELD_SECONDS have gone since the callback held the new person: the hold is used no more."""
    held_at = request.session.get(SIGNED_IN_AT)
    return not isinstance(held_at, int) or isinstance(held_at, bool) or time.time() - held_at >= HELD_SECONDS


def drawn_mark(newest: int | None) -> str:
    """D24: what a choices form is drawn against, as its hidden drawn field: the policy date and the account's newest
    consent event, the second empty when there is none (and for a new person, who has no account)."""
    return f"{consent.POLICY_DATE.isoformat()}:{'' if newest is None else newest}"


def drawn_parts(sent: object) -> tuple:
    """D24: a posted drawn field as (policy date, newest consent event id or None), as drawn_mark wrote it. A field it
    cannot read gives parts no current form has, so it is out of date."""
    text = sent if isinstance(sent, str) else ""
    day, mark, event = text.partition(":")
    if not mark:
        return ("", -1)
    if event == "":
        return (day, None)
    return (day, int(event)) if event.isascii() and event.isdigit() else ("", -1)


def fill_session(request: Request, user: User, provider_session: object, held_at: int | None = None) -> None:
    """A fresh session for this account: exactly the user id, the provider's session id, the sign-in time and the
    form token. Nothing carried over from before. held_at: at box 1, the time the callback held the new person, kept
    as the sign-in time (D31), never at or before the account's last sign-out (sign_in_time)."""
    request.session.clear()
    request.session[USER] = user.id
    if isinstance(provider_session, str) and provider_session:
        request.session[PROVIDER_SESSION] = provider_session
    request.session[SIGNED_IN_AT] = sign_in_time(user, held_at)
    csrf.token(request)


def consent_view(request: Request, ticked: set[str], given: dict, keep: bool, refused: str | None = None,
                 status_code: int = 200, *, drawn: str) -> Response:
    """The three boxes: each ticked when given or sent ticked, with the date of a yes given. To a person who already
    has an account, under the form, Settings' Export my data form and Delete my account link: the Terms say one who
    does not agree can download their data and delete their account (both open with no box given). drawn: the form's
    drawn field (drawn_mark, D24)."""
    user = getattr(request.state, "user", None)
    boxes = [{**box, "ticked": box["name"] in ticked or given.get(box["name"]) is not None,
              "given": given.get(box["name"])} for box in CONSENT_BOXES]
    return page(request, "consent.html", status_code=status_code, boxes=boxes, keep=keep, refused=refused,
                drawn=drawn, zone=user.time_zone if user is not None else None, csrf_token=csrf.token(request),
                has_account=user is not None, above=CONSENT_ABOVE,
                kept=CONSENT_KEPT if any(box["given"] is not None for box in boxes) else None)


# make_account's answer when the held sign-in may not reach the account its subject now has: the caller clears the
# session and sends the person to sign in again.
SIGN_IN_AGAIN = {"error": "sign_in_again"}


def held_too_late(user: User, held_at: object) -> bool:
    """True when a held sign-in may not reach this account: it is marked for delete, suspended, or was signed out (on
    any device) at or after the time the sign-in was held, or it is older than JOIN_SECONDS (D16: a held sign-in
    reaches only a row made a moment ago, a double post, never a settled account). A row made just now passes."""
    return (user.delete_started_at is not None or user.status == owner_service.SUSPENDED
            or signed_out_since(user, held_at)
            or user.created_at is None or db.utcnow() - user.created_at > timedelta(seconds=JOIN_SECONDS))


def make_account(subject: str, email: str | None, name: str | None, boxes: list[str],
                 held_at: object = None, *, book: Signups) -> User | dict:
    """Box 1's post for a new person, in the worker thread. D20: under the sign-up book's lock, one sign-up at a time
    in the process: find the person, count (every account this process made today, deleted or not, with the ones still
    there made by anything else), make, and the new account goes in the book. A refusal by the cap writes one INFO
    line; a row found writes its age (D25). The new row, or {error, message, fix}: see _make_account.

    D16: the hold is refused (SIGN_IN_AGAIN) when this process deleted the subject's account at or after the hold's
    sign-in time (held_at), looked at under the book's lock and again just before the account's own commit."""
    admission = common.ADMISSION.get()

    def hold_gone() -> bool:
        """D16: this process deleted the subject's account at or after the hold's sign-in time."""
        if admission is None or not isinstance(held_at, int) or isinstance(held_at, bool) \
                or not isinstance(subject, str):
            return False
        deleted = admission.deleted_at(subject.strip(), HELD_SECONDS)
        return deleted is not None and deleted >= held_at

    with book.lock:
        if hold_gone():
            return SIGN_IN_AGAIN
        found = users.find_user(subject)
        if found is None:
            refused = users.signups_closed(None, book.today())
            if refused is not None:
                log.info("Web sign-up refused by the daily cap")  # D20: one line, naming no one
                return refused
        elif found.created_at is not None:
            log.info("Web held sign-in found its row, %s seconds old",
                     int((db.utcnow() - found.created_at).total_seconds()))  # D25
        made = _make_account(subject, email, name, boxes, held_at, hold_gone)
        if found is None and not isinstance(made, dict):
            book.add(made)
        elif isinstance(made, dict) and made.get("error") == "signups_closed":
            log.info("Web sign-up refused by the daily cap")  # D20: one line, naming no one
        return made


class _HoldGone(Exception):
    """_make_account's own signal: a delete of the subject's account was remembered while the account was made, so
    its transaction rolls back (D16)."""


class _NotJoined(Exception):
    """_make_account's own signal: _join answered with something other than the row (SIGN_IN_AGAIN, or agree's
    refusal), so its transaction rolls back and the answer goes to the caller as it is (D16, D20)."""

    def __init__(self, answer: dict) -> None:
        super().__init__(answer.get("error"))
        self.answer = answer


def _make_account(subject: str, email: str | None, name: str | None, boxes: list[str],
                  held_at: object = None, hold_gone=None) -> User | dict:
    """The cap again (decision 21), then the account and its yeses in one transaction. Another request that made the
    same account a moment earlier wins: its row gets these yeses only when it has no box 1 yet; with box 1 this post
    only signs in (D16). held_at: the held sign-in's time. An account the subject already has that is marked for
    delete, suspended, signed out since then, or older than JOIN_SECONDS gets no yes: SIGN_IN_AGAIN. So does a hold a
    delete refuses (hold_gone, D16), looked at just before the commit. Both ways to the row, the insert that makes or
    finds it and the insert that meets another post's (IntegrityError), join it the same way, in one locked transaction
    (_join). Any answer of _join but the row leaves that transaction by rollback, so nothing of it is kept: a row the
    insert just made and the join refused is not left with no choices and out of the sign-up book (D16, D20). The new
    row, or {error, message, fix}; agree's refusal on the insert's way raises, as before."""
    try:
        with db.session_scope() as s:
            made = users.create_user(subject, email, name, s=s)
            if isinstance(made, dict):
                return made
            joined = _join(s, made.id, boxes, held_at, hold_gone)
            if isinstance(joined, dict) and joined is not SIGN_IN_AGAIN:
                raise RuntimeError(joined.get("error"))  # rolls the account back with its yeses
            if isinstance(joined, dict):
                raise _NotJoined(joined)  # SIGN_IN_AGAIN: the row the insert made, if it made one, rolls back
            return joined
    except _HoldGone:
        return SIGN_IN_AGAIN
    except _NotJoined as refused:
        return refused.answer
    except IntegrityError:
        found = users.find_user(subject)
        if found is None:
            raise
    try:
        with db.session_scope() as s:
            joined = _join(s, found.id, boxes, held_at, hold_gone)
            if isinstance(joined, dict):
                raise _NotJoined(joined)  # SIGN_IN_AGAIN or agree's refusal: rolled back, answered as it is
            return joined
    except _HoldGone:
        return SIGN_IN_AGAIN
    except _NotJoined as refused:
        return refused.answer


def _join(s, user_id: int, boxes: list[str], held_at: object, hold_gone) -> User | dict:
    """D16, a held post reaching its row, in the caller's transaction: the account's lock first, then the row read
    under it (common.lock_user), the hold's checks and box 1 read under the lock. The yeses only when box 1 is not
    given; with box 1 the post only signs in. The remembered deletes are looked at just before the commit (_HoldGone
    rolls the transaction back). A row gone before the lock is SIGN_IN_AGAIN, as a refused hold. The row, SIGN_IN_AGAIN,
    or agree's refusal."""
    user = common.lock_user(s, user_id)
    if user is None or held_too_late(user, held_at):
        return SIGN_IN_AGAIN
    if consent.state(user_id, s)["terms"] is None:
        result = consent.agree(user_id, boxes, s=s)
        if failed(result):
            return result
    if hold_gone is not None and hold_gone():
        raise _HoldGone  # D16: a delete was remembered while this ran: the transaction rolls back
    return user


def asked_on(given: dict) -> tuple[str, str]:
    """What leads a person to the questions, and its words: their own AI asks them, so Set up; with sending to it off,
    Settings' card, which asks them itself."""
    if given["assistant"] is not None:
        return page_path("setup"), "Set up your AI"
    return f"{page_path('settings')}#{SETTINGS_CARDS['answers']}", "Choose how Spotter answers you"


async def after_choices(user: User, given: dict) -> str:
    """Where a person goes once their choices are saved: with logging on, to Set up while their AI may ask the questions
    and one was never asked, else Today; with it off, Settings' choices card."""
    if given["terms"] is not None and given["health"] is not None:
        asks = given["assistant"] is not None and (await _db(held_wants, user.id)).unasked
        return links.page("setup" if asks else "today")
    return settings_landing("choices", UNCHANGED)


async def consent_page(request: Request) -> Response:
    """GET: the three boxes, for a new person the callback held (unticked) or a signed-in account (a given box ticked,
    with its date); anyone else goes to sign in. A HEAD writes nothing. POST: policy_gated refuses with 503 while any
    policy setting is missing (settings.policy_problem), before loading the account or touching the session. Otherwise
    box 1 is required, given now or before (400 with D35's words). For a new person: the cap again, then the account
    and the yeses in one transaction, then the held identity dropped and the session filled, with Max-Age when Keep me
    signed in rode along (decision 26). For an account: the boxes ticked now are given; nothing is taken back here.
    Then on, by after_choices. No form key: a new person has no account to key on yet, and a yes
    sent twice writes once.

    Security part 2: a hold is used for HELD_SECONDS only, and a held post is counted by address first (D16, D19).
    The keep tick comes from the sign-in, never from the form (D16). The form carries drawn (D24): a held person's
    form drawn with another policy date makes nothing and keeps the hold; an account's post whose ticked boxes are all
    given already redirects with no lock and no write (D12); any other account post is counted in a window of its own
    (D12) and compared under the lock, and one drawn before a change records nothing (409, CONSENT_STALE)."""
    user = await current_user(request)
    held = held_identity(request) if user is None else None
    if user is None and held is None:
        return redirect(links.page("sign_in"))
    keep = held is not None and request.session.get(NEW_KEEP) is True  # D16: from the sign-in itself
    # D24: the choices the form shows and what it is drawn against, read in one query
    given, newest = (await _db(consent.drawn_choices, user.id) if user is not None
                     else ({box: None for box in consent.BOXES}, None))
    drawn = drawn_mark(newest)
    if request.method != "POST":
        if held is not None and held_too_old(request):
            return redirect(links.page("sign_in"))
        return consent_view(request, set(), given, keep, drawn=drawn)
    if held is not None:  # D19's address count, then D16's age of the hold
        refused = gates_of(request).address(request)
        if refused is not None:
            return refused
        held_at = request.session.get(SIGNED_IN_AT)
        if isinstance(held_at, int) and not isinstance(held_at, bool):  # D25: before the age check, so the line sees
            log.info("Web held sign-in age at box 1: %s seconds", int(time.time()) - held_at)  # the ones past it too
        if held_too_old(request):
            return redirect(links.page("sign_in"))
    form = await request.form()
    ticked = [box for box in consent.BOXES if form.get(box) == "yes"]
    keep = keep and form.get("keep") == "1"  # D16: the form can drop the tick, never add it
    sent = form.get("drawn")
    if "terms" not in ticked and given["terms"] is None:
        return consent_view(request, set(ticked), given, keep, refused=CONSENT_REFUSED, status_code=400, drawn=drawn)
    if held is not None:
        # D24: a held new person's form drawn with another policy date: nothing made, the hold stays
        if sent is not None and drawn_parts(sent)[0] != consent.POLICY_DATE.isoformat():
            return consent_view(request, set(), given, keep, refused=CONSENT_STALE, status_code=409, drawn=drawn)
        subject, email, name = held
        held_at = request.session.get(SIGNED_IN_AT)  # a whole number: held_too_old has looked at it
        made = await _db(partial(make_account, book=gates_of(request).signups), subject, email, name, ticked, held_at)
        if isinstance(made, dict):
            request.session.clear()  # the held identity goes either way
            if made is SIGN_IN_AGAIN:
                return redirect(links.page("sign_in"))
            if made.get("error") == "signups_closed":
                return message(request, "No new accounts today", made["message"], made["fix"], status_code=403)
            return sign_in_failed(request)
        # D31: the session keeps the callback's sign-in time, so the fresh window runs from the provider, not box 1
        fill_session(request, made, request.session.get(PROVIDER_SESSION), held_at)
        if keep:
            keep_signed_in(request)
        return redirect(await after_choices(made, await _db(consent.state, made.id)))
    if all(given[box] is not None for box in ticked):  # D12: nothing new to give: no lock and no write
        return redirect(await after_choices(user, given))
    # D12: a post that would give a box, a stale one of D24 included, counted per account in a window of its own with
    # the write limit's numbers, and refused past it; nothing is read or written then
    over = admission_of(request).count("consent", user.id, common.WRITE_LIMIT, common.WRITE_WINDOW_MINUTES * 60)
    if over is not None:
        return too_many(request, common.too_many_writes(*over))
    if sent is None:  # D24: no drawn field, a form drawn before the deploy: taken as before
        result = await _db(consent.agree, user.id, ticked)
    else:  # D24: compared inside agree, after its lock
        result = await _db(partial(consent.agree, drawn=drawn_parts(sent)), user.id, ticked)
    if result is consent.STALE:
        given, newest = await _db(consent.drawn_choices, user.id)  # drawn again from what is given now
        return consent_view(request, set(), given, keep, refused=CONSENT_STALE, status_code=409,
                            drawn=drawn_mark(newest))
    if failed(result):
        return redirect(links.page("sign_in"))  # the row went between the read and the write
    return redirect(await after_choices(user, await _db(consent.state, user.id)))


def stop_health(user_id: int) -> dict:
    """Stop keeping my health data, in the worker thread: box 2 taken back first, which turns logging off, then the
    health log erased (account.purge), the account and its settings kept. Two transactions: the take-back is first so
    that a fault between them leaves logging off. {purged, rows, cleared, changed} or {error, message, fix}."""
    taken = consent.take_back(user_id, "health")
    if failed(taken):
        return taken
    held = account_checks.AFTER_TAKE_BACK.set(True)  # D7: box 2 given again by the erase's lock: nothing erased
    try:
        result = account_checks.purge(user_id)
    finally:
        account_checks.AFTER_TAKE_BACK.reset(held)
    return result if failed(result) else {**result, "changed": taken["changed"]}


def holds_health_data(user_id: int) -> bool:
    """True when health data purge erases is there: an entry of any kind, a version, a note, or a target. A form's
    write key is no health data: a person holding only keys is told nothing is there."""
    with db.new_session() as s:
        if any(s.scalar(select(model.user_id).where(model.user_id == user_id).limit(1)) is not None
               for model in account_checks.ERASED
               if model not in account_checks.NOT_HEALTH):
            return True
        user = s.get(User, user_id)
        return user is not None and any(value is not None for value in amounts_kept.settings(user).values())


async def stop_assistant_page(request: Request) -> Response:
    """POST from Settings: takes back box 3, sending to the assistant. It reads the choices first: with nothing to
    take back it writes nothing and lands on Settings marked unchanged. Keyed, as every Settings card's form."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    if choices_of(request)["assistant"] is None:
        return redirect(settings_landing("stop_assistant", UNCHANGED))
    result = await write(user, "stop_assistant", consent.take_back, user.id, "assistant")
    if failed(result):
        return redirect(links.page("sign_in"))  # the row went between the read and the write
    mark = UNCHANGED if not result.get("changed") else ("saved", "stop_assistant")
    return redirect(settings_landing("stop_assistant", mark))


async def stop_health_page(request: Request) -> Response:
    """GET: the export offer and the erase form. POST (only a POST erases; HEAD is a GET): box 2 taken back and the
    health log erased (stop_health). It reads first: with box 2 not given and nothing to erase, it writes nothing and
    lands on Settings marked unchanged. Its key goes with the person's keys, as Delete my account's does.

    Security part 2. D12: a post with box 2 not given is counted per account in a window of its own, the write limit's
    numbers, before that read, and past it gets the "Too many changes" page with nothing read or written; a post with
    box 2 given is never counted. D7: box 2 given again between the take-back and the erase erases nothing, and the
    person sees NOT_ERASED with a 409 on Settings. D28: open to a suspended person, who sees NOT_ERASED on the
    suspended page in Settings' place."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    if request.method != "POST":
        return page(request, "stop_health.html", settings_href=page_path("settings"))
    if choices_of(request)["health"] is None:
        over = admission_of(request).count("erase", user.id, common.WRITE_LIMIT, common.WRITE_WINDOW_MINUTES * 60)
        if over is not None:  # D12: past the limit, nothing read or written
            return too_many(request, common.too_many_writes(*over))
        if not await _db(holds_health_data, user.id):
            return redirect(settings_landing("stop_health", UNCHANGED))
    try:
        # apart: it commits twice on purpose. Logging is off from the first commit, even when the erase then fails; one
        # commit would undo the take-back with the erase.
        result = await write(user, "stop_health", stop_health, user.id, apart=True)
    except (AlreadyDone, AccountGone, DatabaseUnavailable, *DATABASE_DOWN):
        raise  # the already-done page, Today (D6), and the not-set-up page: Settings cannot draw without the database
    except Exception:  # noqa: BLE001 - logged_write logged it and ended its call-log row; the person is told
        # The take-back may have gone through while the erase did not: Settings as it is now, the line in its card.
        request.state.choices = await _db(consent.state, user.id)
        if user.status == owner_service.SUSPENDED:  # D28: Settings is closed to a suspended person: this page says it
            return await suspended_page(request, user, error=NOT_ERASED, status_code=500)
        return await settings_view(request, user, choices_error=NOT_ERASED, status_code=500)
    if result.get("error") == account_checks.GIVEN_AGAIN["error"]:  # D7: box 2 given again before the erase
        request.state.choices = await _db(consent.state, user.id)  # nothing erased: the existing words, 409
        if user.status == owner_service.SUSPENDED:  # D28: as above
            return await suspended_page(request, user, error=NOT_ERASED, status_code=409)
        return await settings_view(request, user, choices_error=NOT_ERASED, status_code=409)
    if failed(result):
        return redirect(links.page("sign_in"))  # the row went between the read and the write
    erased = result.get("changed") or any(result.get("rows", {}).values()) or result.get("cleared")
    return redirect(settings_landing("stop_health", ("saved", "stop_health") if erased else UNCHANGED))


# ---------------------------------------------------------------- Today and a day

async def today_page(request: Request) -> Response:
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    # Any mark on this address goes on to the day.
    address = links.page("day", date=users.today_for(user))
    for mark in DAY_MARKS:
        if mark in request.query_params:
            address = marked(address, mark, request.query_params[mark])
    return redirect(address)


def kind_with_unit(kind: str) -> str:
    """A measurement kind named for a choice: its word from measurements.kind_word, then its unit in brackets,
    "Resting heart rate (bpm)". A kind whose unit is its own word, such as steps, is named by the word alone."""
    word, unit = measurements.kind_word(kind), rules.MEASUREMENTS[kind][0]
    return word if unit.casefold() == word.casefold() else f"{word} ({unit})"


def measurement_kinds() -> list[tuple[str, str]]:
    """(kind, words) for the Add measurement fold-out's Kind, in the schema's order, each named by
    kind_with_unit."""
    return [(k, kind_with_unit(k)) for k in MEASUREMENT_KINDS]


# The quantity formatting.show takes for a measurement, by the unit rules.MEASUREMENTS gives its kind.
MEASUREMENT_QUANTITIES = {"cm": "cm", "h": "hours", "bpm": "bpm", "steps": "steps", "ml": "ml"}


def measurement_quantity(kind: str) -> str:
    """The quantity of a measurement kind's value: waist is cm, sleep_hours is hours."""
    return MEASUREMENT_QUANTITIES[rules.MEASUREMENTS[kind][0]]


def today_state(user_id: int) -> tuple[bool, int]:
    """What today's page asks of the account: whether it holds nothing yet, and how many questions of app/wants.py the person
    was never asked."""
    state = services.account_empty(user_id)
    return not failed(state) and state["empty"], len(held_wants(user_id).unasked)


def todays_log(user_id: int) -> tuple[dict, page_glance.Standing | None]:
    """get_log undated, and how the open goals stand, None with none, for Today's one line on them. One session answers both, so the lift history is worked out once."""
    with db.new_session() as s:
        log = services.get_log(user_id, None, 1, climbs=True, session=s)
        held = services.get_goals(user_id, session=s)
    return log, None if failed(held) else page_glance.standing([*held["goals"], *(held.get("undated") or [])], held.get("limits") or [])


async def day_page(request: Request, form_error: dict | None = None, status_code: int = 200,
                   typed: dict | None = None) -> Response:
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    on = parse_day(request.path_params["date"])
    if on is None:
        return not_found_page(request)
    today = users.today_for(user)
    later: list[date] = []  # days after today that hold an entry (left there by a change of time zone)
    if on >= today:
        # Today or later: get_log once, undated (hardening D6). It lists today and the days after it that hold an entry,
        # so a link to one never 404s and the days link to each other.
        result, standing = await _db(todays_log, user.id)
        if not failed(result):
            later = sorted(date.fromisoformat(d["date"]) for d in result["days"] if d["date"] > today.isoformat())
    else:
        # any day it can draw (inputs.md D8)
        standing, result = None, await _db(partial(services.get_log, user.id, on.isoformat(), 1, True, climbs=True))
    if failed(result):
        return not_found_page(request)
    day = next((d for d in result["days"] if d["date"] == on.isoformat()), None)
    import_note = result.get("import_note")  # P6: an import still being written for the days read
    if day is None and on <= today:
        # The person's midnight passed between the page's date and get_log's own: today is no longer get_log's today,
        # so it is read once more, dated, as an older day is. Only in this edge.
        again = await _db(partial(services.get_log, user.id, on.isoformat(), 1, True, climbs=True))
        if not failed(again):
            day = next((d for d in again["days"] if d["date"] == on.isoformat()), None)
            import_note = again.get("import_note")
    if day is None:
        return not_found_page(request)
    # Prev and next only ever name a day that has a page: up to today, every day; after it, only the
    # later days that hold an entry.
    if on > today:
        prev_day = max([today] + [d for d in later if d < on])
    else:
        prev_day = on - timedelta(days=1) if on - timedelta(days=1) > date.min else None
    next_day = on + timedelta(days=1) if on < today else next((d for d in later if d > on), None)
    activities = await cardio_names()
    cardio = day.get("cardio") or []
    food = day.get("food")
    # Both are for today's page alone, so no other day reads them.
    new_account, unasked = await _db(today_state, user.id) if on == today else (False, 0)
    asked_href, asked_words = asked_on(choices_of(request))
    said = {(row["about"], row["state"]) for row in day.get("kind_of_day") or ()}  # of the day, by the person
    # The glance block, on today's page only: "now" figures, which would mislead on a past day.
    glance = await glance_of(user.id, users.units_for(user)) if on == today else None
    weighed = await _db(_trend, user.id, today) if glance else {"bodyweight": None}  # as Progress reads it, without its goal
    return page(request, "day.html", status_code=status_code, day=day, on=on, today=today, import_note=import_note,
                said_label=lambda about: getattr(shapes.named(about), "label", about),  # what was said of the day
                glance=glance, eaten=signed_in_web.eaten(food),
                latest_weight=signed_in_web.latest_weight((glance or {}).get("trends"), weighed["bodyweight"], (glance or {}).get("days"),
                                                          users.units_for(user)),
                weight_line=signed_in_web.weight(weighed["bodyweight"] and {**weighed["bodyweight"], "goal": None}, "weight",
                                                 today, users.units_for(user)),
                lifts=[signed_in_web.lifts(session, users.units_for(user)) for session in day.get("sessions") or []],
                week=signed_in_web.day_blocks(glance["days"]["days"][-7:], today) if glance else [],
                standing=standing if on == today else None,
                sends=choices_of(request)["assistant"] is not None,
                # Which weeks a weekly average leaves out: beside the glance, whose reads come as they are.
                training_weeks=await _db(trend_rules.training_weeks, user.id, today) if glance else None,
                cardio_pace=cardio_pace,
                details_words=partial(said_details.words, units=users.units_for(user)),  # what was said beside the numbers
                prev_day=prev_day, next_day=next_day,
                strip=day_strip(request.query_params), form_error=form_error or {},
                meals=MEALS,
                source_line=lambda entry: " ".join(food_service.whose(entry, SOURCE_LINES)), measurement_quantity=measurement_quantity, peaks=page_glance.peaks(day["sessions"]),
                food=food, cardio=cardio,
                # The side cards: a measurement's name, the fold-outs' choices (each activity, each kind
                # with its unit), and whether any cardio row says No estimate, for the footnote.
                kind_word=measurements.kind_word, kind_choices=measurement_kinds(), mode_choices=MEASURE_MODES,
                mode_words=measure_mode_words(),
                activity_choices=[(name, name) for name in activities],
                lacks_estimate=any(not c.get("estimate") for c in cardio),
                # The Food card: each entry's lines, the estimates row's condition, the fold-out's choices,
                # what was typed into it before an error, and the marks that send it open (?add=food).
                food_name=food_name, food_note=food_note, serving_words=serving_words,
                has_estimate=any(e.get("estimated")
                                 for meal in ((food or {}).get("meals") or {}).values() for e in meal),
                # The macros (contract macros-and-asking.md): each entry's line, and Confirm.
                macro_line=macro_line, day_holds_macros=holds_macros(food),
                confirmable=confirmable, portion_limit=rules.TEXT_LIMITS["portion"],
                meal_choices=MEAL_CHOICES, typed=typed or {}, adding=request.query_params.getlist("add"),
                # The Today card's state: a new account (today's page, today_state), or the day's
                # food, by whether any meal holds an entry (a day can total 0 kcal with food logged).
                new_account=new_account, unasked=unasked, asked_words=asked_words,
                asked_href=asked_href,
                has_food=bool(food) and any((food.get("meals") or {}).values()),
                nothing_eaten=(days_.FOOD, day_rules.NOTHING) in said, no_details=(days_.TRAINING, days_.TRAINED) in said,
                shows_estimate=any(c.get("estimate") for c in cardio))


def exact_read(function, units=None):
    """A service read as a page takes it. For a person who keeps weights in lb, with exact, so its figures come
    unrounded, the ones its summary says, and a page never reads a step off Claude's (contract units.md, the U2
    review's note). In kg the result's rounded figure is already the summary's: the function itself, called as the
    assistant's read calls it."""
    return partial(function, exact=True) if units is not None and units.weight == "lb" else function


async def glance_of(user_id: int, units=None) -> dict | None:
    """What Today and Progress read of the last 28 days: get_trends and get_days as they come back. The web works out no figure. None when either read fails: the pages then draw
    none of it. units: the person's. get_trends is read as exact_read reads it (contract units.md R17).

    Each read takes the person's date from the clock. Read across their midnight, the two can name two dates,
    so both are read once more. If they still differ, the page draws none of it for that one render."""
    for _ in range(2):
        trends = await _db(exact_read(services.get_trends, units), user_id)
        days = await _db(services.get_days, user_id)
        if failed(trends) or failed(days):
            return None
        if trends["today"] == days["today"]:
            break
    else:
        return None
    today = date.fromisoformat(trends["today"])
    return {"trends": trends, "days": days}


def cardio_pace(entry: dict, units=None) -> str | None:
    """A cardio entry's pace as the day page shows it: get_log's own m:ss per km, or, with distances in miles, per
    mile, worked as cardio.summary works it (metrics.pace of the distance in miles), so the page and the summary
    say one pace. None with no distance."""
    if units is None or units.distance != "mi":
        return (entry.get("pace") or {}).get("min_per_km")
    if not entry.get("distance_km"):
        return None
    return metrics.pace(entry["distance_km"] / formatting.MI, entry["minutes"])


SIZE_WORDS = ("small", "medium", "large")
UNIT_WORDS = {"g", "kg", "mg", "ml", "l", "oz", "lb", "tbsp", "tsp", "pc", "pcs"}
IRREGULAR = {"child", "person", "man", "woman", "foot", "tooth", "mouse", "goose", "leaf", "loaf", "knife", "half",
             "fish", "sheep", "deer"}


def _plural(word: str) -> str | None:
    """The word with a plain -s, or None when -s would be wrong or a guess (units, -o, -y, -s and the like)."""
    w = word.casefold()
    if not w.isalpha() or len(w) < 2 or w in UNIT_WORDS or w in IRREGULAR or w in SIZE_WORDS:
        return None
    if w.endswith(("s", "x", "z", "ch", "sh", "y", "o", "f", "fe")):
        return None
    return word + "s"


def serving_text(servings, label, page: bool = False) -> str:
    """How much of a saved food was eaten, in the serving's own words (decision 14). Only "1 <word>" and
    "1 <size> <word>" are put in the plural, and only where a plain -s is right: 2 of "1 roti" is
    "2 rotis", of "1 medium apple" "2 medium apples". Anything else is counted: "2 × 100 g", "2 × 1 oz".
    One serving is the label itself; no label is the bare amount. page=True puts a no-break space between
    the amount and the plural words (section C)."""
    amount = formatting.show(servings, "servings")
    text = str(label or "").strip()
    if not text:
        return amount
    if float(servings) == 1:  # one serving is the label itself, whatever its shape
        return text
    found = re.fullmatch(r"1 (?:(small|medium|large) )?([^\s]+)", text, re.I)
    plural = _plural(found.group(2)) if found else None
    if plural is None:
        return f"{amount} × {text}"
    size = f"{found.group(1)} " if found.group(1) else ""
    return f"{amount}{NBSP if page else ' '}{size}{plural}"


def same_name(description: str | None, name: str | None) -> bool:
    """True when an entry's description only repeats its saved food's name, so the page shows it once."""
    return (description or "").strip().casefold() == (name or "").strip().casefold()


NBSP = " "


def food_name(entry: dict) -> str:
    """An entry's line one: the saved food's name, else the description, as written."""
    return entry.get("saved_food_name") or entry.get("description") or ""


def food_note(entry: dict) -> str | None:
    """A description that differs from its saved food's name, for its own grey line. None otherwise."""
    name, description = entry.get("saved_food_name"), entry.get("description")
    if not name or not description or same_name(description, name):
        return None
    return description


def serving_words(entry: dict) -> str:
    """How much was eaten, after the kcal on line two: a saved food's servings in its own words, a USDA
    food's grams. Servings whose saved food is gone (its link cleared) are counted:
    "3 servings", "1 serving". Nothing for a number stated or estimated."""
    if entry.get("saved_food_name") is not None and entry.get("servings"):
        return serving_text(entry["servings"], entry.get("serving_label"), page=True)
    if entry.get("servings"):
        amount = formatting.show(entry["servings"], "servings")
        return f"{amount}{NBSP}{'serving' if amount == '1' else 'servings'}"
    if entry.get("source") == "usda" and entry.get("grams"):
        return formatting.show(entry["grams"], "grams", page=True)
    return ""


def grams(value) -> str:
    """Grams as a page shows them: no needless decimals, a no-break space before the g. A real 0 is 0 g."""
    return formatting.show(value, "grams", page=True)


def holds_macros(food: dict | None) -> bool:
    """Whether any entry of the day holds a macro: Spotter's day's g, not a sum worked out here."""
    macros = (food or {}).get("macros") or {}
    return any((macros.get(key) or {}).get("g") is not None for key in DAY_MACRO_KEYS.values())


def macro_line(entry: dict, day_holds: bool) -> str | None:
    """An entry's protein, carbs and fat for its own line (contract macros-and-asking.md, decision 16): each held one
    in grams, each other "not logged", never 0 g; "Estimate: " first while the grams are the assistant's. An entry
    with none says so only on a day where another entry holds one; else there is no line, as before the macros."""
    if all(entry.get(m) is None for m, _ in MACRO_WORDS):
        return "Protein, carbs and fat not logged" if day_holds else None
    parts = [f"{word.lower()} {grams(entry[m])}" if entry.get(m) is not None else f"{word.lower()} not logged"
             for m, word in MACRO_WORDS]
    text = ", ".join(parts)
    if entry.get("macros_estimated") is True:
        return f"Estimate: {text}"
    return text[:1].upper() + text[1:]


def macro_rows(food: dict | None) -> list[tuple[str, str]]:
    """The day's macro rows under the kcal totals, from Spotter's own day (FoodDay.macros): each macro's grams, with
    "so far" while an entry has none of it, or "Not logged" when no entry holds it; and with a daily goal set, what is
    left of it, or how far over. No rows when the day has no macros block: a day with no macro shows as before."""
    macros = (food or {}).get("macros")
    if not macros:
        return []
    rows = []
    for field, word in MACRO_WORDS:
        held = macros.get(DAY_MACRO_KEYS[field]) or {}
        g = held.get("g")
        if g is None:
            rows.append((word, "Not logged"))
        else:
            rows.append((word, grams(g) + (" so far" if held.get("entries_without") else "")))
        if held.get("target_g") is not None and held.get("left_g") is not None:
            left, goal = held["left_g"], grams(held["target_g"])
            rows.append((f"{word} left", f"{grams(left)} of {goal}" if left >= 0 else f"{grams(-left)} over {goal}"))
    return rows


async def cardio_names() -> list[str]:
    """The cardio activities, every one, in the list's order."""
    result = await _db(services.all_exercises, "cardio")
    return [e["name"] for e in result.get("exercises", [])]


def written_strips(words: dict) -> dict:
    """The plain strip of each kind in words after a save, and after a restore."""
    return {(mark, kind): f"{word} {mark}." for mark in ("saved", "restored") for kind, word in words.items()}


# The day page's strips after a write, by mark and value (section L, the strips table). A mark with no row
# here shows no strip: saved=unchanged and saved=time_zone only make the page calm, and so does any value
# the table does not name. deleted={kind}:{id} is the Undo strip, read by undo_target.
DAY_STRIPS = {("saved", "confirmed"): "Estimate confirmed.", ("saved", "sets"): "Sets saved.",
              ("deleted", "sets"): "Those sets are not saved.", **written_strips(PAGE_WORDS)}


def page_words() -> dict[str, str]:
    """PAGE_WORDS, as app/view_web.py asks for them."""
    return PAGE_WORDS


def page_kinds() -> tuple[str, ...]:
    """Those of PAGE_KINDS that /view acts on."""
    return tuple(kind for kind, row in PAGE_KINDS.items() if row.view)


def revision_of(result: dict):
    """The revision a write's answer gives for the entry as it now stands, or None when it names none."""
    for name in ("after", "entry", "food", "weigh_in"):
        held = result.get(name)
        if isinstance(held, dict) and held.get("revision") is not None:
            return held["revision"]
    return result.get("revision")


def entry_mark(kind: str, result: dict) -> str:
    """A mark's value naming the entry a write changed: {kind}:{id}, and :{revision} when the entry has one, so the
    strip's Undo sends it back and an entry changed since then is left alone."""
    revision = revision_of(result)
    return f"{kind}:{result['id']}" + (f":{revision}" if revision is not None else "")


def saved_mark(kind: str, result: dict) -> tuple[str, str]:
    """The mark after an edit: one that changed the entry names it, so the strip offers Undo (edit_strip). An answer that
    names no one entry gives the kind alone."""
    return "saved", entry_mark(kind, result) if result.get("changed") and "id" in result else kind


def read_mark(value: object) -> tuple[str, str, str | None] | None:
    """(kind, id, revision or None) of a mark's value as entry_mark writes it; None for any other shape."""
    parts = str(value or "").split(":")
    if len(parts) not in (2, 3) or not all(plain_id(part) for part in parts[1:]):
        return None
    return parts[0], parts[1], parts[2] if len(parts) == 3 else None


def carried(revision) -> dict:
    """A strip's or a card's revision, only when there is one: an address may hold a mark with none."""
    return {} if revision is None else {"revision": revision}


NO_REVISION = -1  # the revision of nothing: a form that says none is refused as any other old form is


def sent_revision(form) -> int:
    """The revision a posted form was drawn with, for the service to hold to the entry's own under the lock. A form that
    says none sends NO_REVISION. A page never answers for a revision itself: every old form is refused in one place, and
    its row says so."""
    sent = str(form.get("revision") or "")
    return int(sent) if sent == "0" or plain_id(sent) else NO_REVISION  # 0: choices nobody has made yet


def edit_strip(params, words: dict) -> dict | None:
    """After an edit (contract edit-history.md, decision 9), from a mark whose value is {kind}:{id}: "{Kind} saved."
    with Undo, whose form posts undo_edit to the restore address. After its undo: the plain line "{Kind} edit
    undone.", with no button. Only for a kind `words` names and an id plain_id takes."""
    for mark, said in (("saved", "saved."), ("restored", "edit undone.")):
        kind, entry_id, revision = read_mark(params.get(mark)) or ("", "", None)
        if kind in words and plain_id(entry_id):
            line = {"words": f"{words[kind]} {said}", "undo": None}
            if mark != "saved":
                return line
            return {**line, "undo": (kind, entry_id), "fields": ("undo_edit",), **carried(revision)}
    return None


def undo_sent(form) -> bool:
    """Whether a strip's form asks restore_entry to undo the last edit, not to bring a deleted entry back."""
    return common.truthy(form.get("undo_edit"))


def undo_mark(kind: str, result: dict, undo: bool) -> tuple[str, str]:
    """The mark after restore_entry. A restore: restored. An edit's undo: restored, with the entry's id, which reads
    "{Kind} edit undone.". The same when the last edit was already undone (Undo pressed again from the saved page,
    by Back): nothing changed, and the line is true."""
    return "restored", (f"{kind}:{result['id']}" if undo else kind)  # no Undo follows: no revision to carry


# The page when an undo (True) or the web's restore (False) would land on a day that holds another entry: what it
# would have done, and what the person can do next. Only the page the button was pressed on offers it again, by
# Back, and pressed there again it is refused again while the other entry holds the day. No link reaches that
# page, so neither says to try again: each names what a link does reach.
DAY_TAKEN_WORDS = {
    True: ("move the entry", "Edit or delete the other one first. Then edit this entry and set its date by hand."),
    False: ("bring the entry back", "The deleted one stays deleted and the other one stays. To change that day, "
                                    "edit the entry that is there."),
}


def event_words(entry: dict) -> str | None:
    """What one water or steps event does to its day, on its edit page. None for any other kind."""
    if entry.get("kind") not in measure_store.ADDING:
        return None
    return "This entry adds to the day." if entry.get("mode") == "increment" else "This entry sets the day's total."


def changed_page(request: Request, what: str = "entry", where: str = "the day",
                 back_href: str | None = None) -> Response:
    """An edit form older than the entry's last change (entry_changed): nothing was saved."""
    return message(request, "Not saved", f"This {what} changed since this page was drawn, so nothing was saved.",
                   f"Go back to {where} and open it again.", status_code=409, back_href=back_href)


def day_strip(params) -> dict | None:
    """The one strip a day page shows after a write: {"words", "undo"}, where undo is the (kind, id) its Undo
    form restores, or None. The Undo strip first, then an edit's (edit_strip), then deleted, saved and restored.
    The words come from the tables, never from the address."""
    undo = undo_target(params.get("deleted"))
    if undo is not None:
        return {"words": f"{PAGE_WORDS[undo[0]]} deleted.", "undo": undo,
                **carried(read_mark(params.get("deleted"))[2])}
    edited = edit_strip(params, PAGE_WORDS)
    if edited is not None:
        return edited
    for mark in ("deleted", "saved", "restored"):
        words = DAY_STRIPS.get((mark, params.get(mark)))
        if words is not None:
            return {"words": words, "undo": None}
    return None


def undo_target(value: object) -> tuple[str, str] | None:
    """`deleted=<kind>:<id>` after a delete: what the Undo form restores. Only a known kind and an id of
    ASCII digits, 1 or more, with no leading zero: "²", "١٢" and "５" are digits to str.isdigit, never an id."""
    if not isinstance(value, str) or read_mark(value) is None:
        return None
    kind, entry_id, _ = read_mark(value)
    if kind not in PAGE_KINDS or not plain_id(entry_id):
        return None
    return kind, entry_id


def plain_id(text: str) -> bool:
    """An id as an address mark carries it: ASCII digits, 1 to 10 of them, with no leading zero."""
    return text.isascii() and text.isdigit() and len(text) <= 10 and not text.startswith("0")


def form_message(kind: str, field: str, measured: str | None = None, code: str | None = None) -> str:
    """What the page says beside a field the service refused, in its own words. code: the refusal's own."""
    if field == "date":  # a day is only taken where the service says so: one may hold several weigh-ins
        return ("That date cannot be used: choose a day up to today, from the last two years"
                + (", with nothing else on it." if code == "day_taken" else "."))
    if field == "kind":
        return "Choose a kind from the list."
    if kind == "bodyweight":
        return "That weight was not saved: give it in kg, from 20 to 400."
    if kind == "lift_session":
        return "Those notes were not saved: keep them to 2,000 characters or fewer."
    if measured in rules.MEASUREMENTS:
        unit, lo, hi, whole = rules.MEASUREMENTS[measured]
        in_unit = "" if unit == measured else f" in {unit}"
        quantity = measurement_quantity(measured)
        lowest, highest = formatting.show(lo, quantity, unit=False), formatting.show(hi, quantity, unit=False)
        return (f"That value was not saved: give {measurements.kind_word(measured).lower()}{in_unit}, from {lowest} to "
                f"{highest}" + (", as a whole number." if whole else "."))
    return "That value was not saved: give a number in the unit shown."


def error_field(kind: str, err: dict) -> str:
    """Which field a refusal is about. The services' errors carry a code, and their range and number
    messages start with the field's name ("kcal 6000 is outside ..."); anything else goes to the kind's
    first field."""
    code = err.get("error")
    if code in DATE_ERRORS:
        return "date"
    if kind == "measurement" and (
            str(err.get("message") or "").startswith("mode ") or "takes no increment" in str(err.get("message") or "")):
        return "mode"  # the day form's choice: a mode that is none, or an increment on a one-a-day kind
    if code == "invalid_kind" and kind == "measurement":
        return "kind"
    if code == "unknown_exercise" and kind == "cardio_entry":
        return "exercise"
    # A message about one entry of several starts "Entry 2: ..."; the field comes after that.
    words = re.sub(r"^[A-Z][a-z]+ \d+: ", "", str(err.get("message") or "")).split()
    first = words[0].strip("':,.").casefold() if words else ""
    first = STORED_NAME.get(first, first)  # a refusal of lb, distance_mi or speed_mph is about its stored field
    if first in FIELDS_OF[kind] or any(first == x.name for x in shapes.details_of(kind)):
        return first
    return FIRST_FIELD[kind]


def field_errors(kind: str, result: dict, measured: str | None = None, units=None) -> dict:
    """{field: the page's own message}, from a refused write: every error, a combined one included. Each is keyed
    by the name the form draws its field under in these units (form_field), with that unit's line."""
    found = [e for e in result.get("errors") or [] if isinstance(e, dict)] or [result]
    out = {}
    for err in found:
        field = error_field(kind, err)
        drawn = form_field(field, units)
        own = str(err.get("message") or "")
        if kind == "measurement" and own.startswith(MEASURE_DAY_REFUSALS):
            out[drawn] = own  # a refusal about the day's events, already in a person's words
            continue
        detail = next((x for x in shapes.details_of(kind) if x.name == field), None)
        out[drawn] = (FIELD_HELP_IN_UNITS.get((kind, drawn)) or FIELD_HELP.get((kind, field)) or (
            f"{detail.label} was not saved: give {said_details.limits(detail)}, and no more than the {detail.at_most}, or leave it "
            "empty." if detail else form_message(kind, field, measured, err.get("error"))))
    return out


# The service's refusals about a day of water or steps, which the range line of the value would misstate: an
# amount to add of 0, and a drink that takes the day past its range. The page shows them as the service words them.
MEASURE_DAY_REFUSALS = ("An amount to add must be more than 0.", "That takes the day's ")


# The fields each side card's fold-out keeps as typed after its error (the Food fold-out's are in log_on_day), by
# their stored names: each is kept under the name its form draws it (form_field).
# The day form's choice for water and steps, and what each takes when the person leaves it: water adds, steps
# set the day's total. A form that sends no mode at all is a total.
MEASURE_MODES = (("increment", "Add to the day"), ("total", "Set the day's total"))
MEASURE_MODE_LEFT = {"water_ml": "increment", "steps": "total"}


def measure_mode_words() -> dict:
    """The choice's label and its left-as-is option, each kind named by measurements.kind_word."""
    water, steps = (measurements.kind_word(kind) for kind in measure_store.ADDING)
    return {"label": f"{water} and {steps.lower()}", "left": f"{water} adds up. {steps} replace the total.",
            "only": f"This is only for {water.lower()} and {steps.lower()}."}
TYPED_FIELDS = {"bodyweight": ("kg",), "measurement": ("kind", "value"),
                "cardio_entry": ("exercise", "minutes", "distance_km")}


async def log_on_day(request: Request, kind: str) -> Response:
    """POST from the day page: a weigh-in, a measurement, a food or a cardio entry for that day. Each fold-out's form
    posts to its own id, so a refusal comes back at the form; every redirect that answers it ends in POST_LANDS."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in") + POST_LANDS)
    on = parse_day(request.path_params["date"])
    if on is None:
        return not_found_page(request)
    form = await request.form()
    units = users.units_for(user)  # each form posts its weight and distance under the name of the unit it shows
    if kind == "bodyweight":  # read by the name it posts (posted_names): the unit it was drawn in
        weight = {name: str(form.get(name) or "") for name in posted_names("kg", form, units)}
        result = await write(user, "log_bodyweight", services.log_bodyweight, user.id,
                             {**weight, "mode": str(form.get("mode") or weight_service.REPLACING), "date": on.isoformat()}, "web")
    elif kind == "measurement":
        measured = {"kind": str(form.get("kind") or ""), "value": str(form.get("value") or ""), "date": on.isoformat()}
        if form.get("mode") is not None:
            mode = str(form.get("mode")) or MEASURE_MODE_LEFT.get(measured["kind"])
            if mode:
                measured["mode"] = mode
        result = await write(user, "log_measurement", services.log_measurement, user.id, measured, "web")
    elif kind == "food_entry":
        result = await write(user, "log_food", services.log_food, user.id,
                             {"entries": [food_from_form(form)], "date": on.isoformat()}, "web")
    else:
        result = await write(user, "log_cardio", services.log_cardio, user.id,
                             {**cardio_from_form(form, units), "date": on.isoformat()}, "web")
    if "too_many_writes" in codes(result):
        return too_many(request, result)
    if failed(result):
        if result.get("proposal") and kind == "bodyweight":
            return show_weight_change(request, user, result)
        measured = str(form.get("kind") or "") if kind == "measurement" else None
        errors = field_errors(kind, result, measured, units)
        # What was typed stays in the Food fold-out, which the error sends open.
        typed = {kind: {k: str(form.get(k) or "") for k in FOOD_FORM_FIELDS}} if kind == "food_entry" else None
        # And in the cardio, weigh-in and measurement fold-outs, the same way.
        if kind in TYPED_FIELDS:
            drawn = [form_field(k, units) for k in TYPED_FIELDS[kind]]
            if kind == "measurement":
                drawn.append("mode")
            typed = {kind: {k: str(form.get(k) or "") for k in drawn}}
        shown = await day_page(request, form_error={kind: errors}, status_code=400, typed=typed)
        if shown.status_code == 404:  # a day that has no page (after today): say why, plainly
            return message(request, "Not saved", " ".join(errors.values()), status_code=400)
        return shown
    # A duplicate wrote nothing: it is marked, but never as saved.
    mark = UNCHANGED if result.get("duplicate") is True else ("saved", kind)
    return redirect(marked(links.page("day", date=on), *mark) + POST_LANDS)


def show_weight_change(request, user, result, back=None):
    """The page that asks about a far-off weigh-in. back: the link its entry's edit was opened from (Exits.back)."""
    change = result["change"]
    values = change.get("changes", change)
    proposal = dict(key=result["proposal"], date=change["date"], entry_id=change.get("entry_id"),
                    kg=values.get("kg", None if values.get("lb") else change.get("kg")), lb=values.get("lb"))
    return page(request, "athlete_weight_confirm.html", user=user, proposal=proposal, error=None, back=back)


async def log_weigh_in(request: Request) -> Response:
    return await log_on_day(request, "bodyweight")


async def answer_sets(request: Request) -> Response:
    """POST from the day page's card of the sets that wait: the person's yes or no (services/slips.py)."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    on = parse_day(request.path_params["date"])
    if on is None:
        return not_found_page(request)
    form = await request.form()
    action = str(form.get("action") or "")
    result = await write(user, "log_lifts", weight_service.resolve, user.id, str(form.get("proposal") or ""), action, "web",
                         "lifts")
    if "too_many_writes" in codes(result):
        return too_many(request, result)
    if slips.CLOSED & set(codes(result)):
        return message(request, "Not saved", "That was answered already, or its session was changed or deleted since.",
                       "The day shows what is logged.", status_code=409)
    if failed(result):
        return message(request, "Not saved", result["message"], "The question still waits on the day's page.", status_code=400)
    return redirect(marked(links.page("day", date=on), "deleted" if result.get("cancelled") else "saved", "sets"))


# The Add food fold-out's fields, kept as typed after its error.
FOOD_FORM_FIELDS = ("description", "kcal", "meal", "portion", *rules.MACROS)


def food_from_form(form) -> dict:
    """One food entry from the day page's form. No meal unless one was chosen: the server picks the slot
    from the person's clock (decision 3). No tag and no `estimated`: the server tags it you_said. The portion and
    each macro only when typed (contract macros-and-asking.md): grams the person typed on their own page are their
    own, so with any macro the mark goes as false."""
    entry = {"description": str(form.get("description") or ""), "kcal": str(form.get("kcal") or "")}
    for field in ("meal", "portion", *rules.MACROS):
        value = str(form.get(field) or "")
        if value.strip():
            entry[field] = value
    if any(m in entry for m in rules.MACROS):
        entry["macros_estimated"] = False
    return entry


def cardio_from_form(form, units=None) -> dict:
    """A cardio entry from the day page's form: activity, minutes, and the distance when one is given, under the
    name it was posted under (posted_names: distance_mi from a form drawn in miles); both names, both given."""
    data = {"exercise": str(form.get("exercise") or ""), "minutes": str(form.get("minutes") or "")}
    for name in posted_names("distance_km", form, units):
        distance = str(form.get(name) or "").strip()
        if distance:
            data[name] = distance
    return data


async def log_measurement(request: Request) -> Response:
    return await log_on_day(request, "measurement")


async def log_food_page(request: Request) -> Response:
    return await log_on_day(request, "food_entry")


async def log_cardio_page(request: Request) -> Response:
    return await log_on_day(request, "cardio_entry")


# ---------------------------------------------------------------- one entry: edit, delete, restore

async def edit_page(request: Request) -> Response:
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    kind, entry_id = request.path_params["kind"], request.path_params["entry_id"]
    if kind not in EDIT_FIELDS:
        return not_found_page(request)
    found = await _db(services.get_entry, user.id, kind, entry_id)
    if failed(found):
        return not_found_page(request)
    entry, errors, status = found["entry"], {}, 200
    exits = await exits_of(request, user, kind, found["id"])
    units = users.units_for(user)
    values, drawn_at = edit_values(kind, entry, units), found["updated_at"]
    revision = entry["revision"]  # sent back with the form
    if request.method == "POST":
        form = await posted_form(request)
        drawn_at = str(form.get("updated_at") or "")  # as the page that sent this form drew it
        changes = edit_changes(kind, entry, form, units)
        if not changes:  # nothing differs: nothing to write
            return exits.go(entry["date"], UNCHANGED)
        changes["revision"] = sent_revision(form)
        result = await write(user, "edit_entry", services.edit_entry, user.id, kind, entry_id, changes, "web",
                             drawn_at)
        if "too_many_writes" in codes(result):
            return too_many(request, result, exits.href)
        if "not_found" in codes(result):
            return not_found_page(request)
        if "entry_changed" in codes(result) or "stale_revision" in codes(result):
            return changed_page(request, where=exits.where, back_href=exits.href)
        if result.get("proposal") and kind == "bodyweight":
            return show_weight_change(request, user, result, exits.back)
        if not failed(result) or codes(result) == {"nothing_to_change"}:
            after = result.get("after") or entry
            return exits.go(after["date"], UNCHANGED if failed(result) else saved_mark(kind, result))
        errors, status = field_errors(kind, result, entry.get("kind") if kind == "measurement" else None, units), 400
        drawn = [*(form_field(f, units) for f in FIELDS_OF[kind]), *(x.name for x in bounded(kind, entry))]
        # What they typed, as typed. A form that drew no notes field shows the stored note, so the next save keeps it.
        values = {f: values[f] if f == "notes" and f not in form else str(form.get(f) or "") for f in drawn}
    activities = await cardio_names() if kind == "cardio_entry" else []
    # The day the entry is on, as stored: the back link and Cancel go there, whatever date was typed, or to the page the
    # person came from.
    on, today = date.fromisoformat(entry["date"]), users.today_for(user)
    estimate = entry.get("estimate") if kind == "cardio_entry" else None
    _, _, _, whole = rules.MEASUREMENTS[entry["kind"]] if kind == "measurement" else (None, None, None, False)
    return page(request, "edit.html", status_code=status, kind=kind, kind_name=KIND_NAMES[kind],
                entry_id=found["id"], entry=entry, values=values, errors=errors, updated_at=drawn_at,
                # A refusal about a field the form does not draw goes at the top of the form.
                loose=[words for field, words in errors.items() if field not in values], bounded=bounded(kind, entry),
                back=exits.back, day_href=exits.href or f"/day/{on.isoformat()}",
                day_words="Back" if exits.href else "Today" if on == today else formatting.day(on, today),
                # A measurement's line above its Value, and a whole-number kind's numeric keyboard.
                kind_with_unit=kind_with_unit,
                value_inputmode="numeric" if whole else "decimal",
                revision=revision, event_words=event_words(entry) if kind == "measurement" else None,
                meal_choices=MEAL_CHOICES,
                activity_choices=[(name, name) for name in activities],
                whose=food_service.whose, estimate_kcal=estimate["kcal"] if estimate else None,
                shows_estimate=estimate is not None, portion_limit=rules.TEXT_LIMITS["portion"],
                notes_box=NOTES_BOX)


# The fields a page draws as a textarea: the edit pages' notes, the Goals form's text. A browser sends a textarea's
# line breaks as CRLF.
TEXTAREAS = frozenset({"notes", "text"})


def line_breaks(text: str) -> str:
    """Each line break as one newline: CRLF and a lone CR become LF."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


async def posted_form(request: Request) -> dict:
    """The posted form, each textarea's line breaks read as LF, once, before anything compares or saves it.
    So a note posted as drawn is the note it was, and no line break is stored as CRLF."""
    form = await request.form()
    return {key: line_breaks(value) if key in TEXTAREAS and isinstance(value, str) else value
            for key, value in form.items()}


def bounded(kind: str, entry: dict) -> list[shapes.Detail]:
    """The details an entry has that can not pass a number of its form (Detail.at_most), as the time moving of a run: the form
    draws each beside that number, since a person who changes the one may have to change the other."""
    return [x for x in shapes.details_of(kind) if x.at_most and entry.get("details", {}).get(x.name) is not None]


def edit_values(kind: str, entry: dict, units=None) -> dict:
    """Each field's value in an edit form, as stored: a number at the decimals the store keeps, through
    formatting.field, other words as they are, nothing for a field with no value. A weight, distance or speed shown
    in lb or mi is keyed by its name in that unit (form_field) and filled at the shown step (decision 16)."""
    out = {}
    for field in FIELDS_OF[kind]:
        value, name = entry.get(field), form_field(field, units)
        if value is None:
            out[name] = ""
        elif field in NUMBER_FIELDS and isinstance(value, (int, float)) and not isinstance(value, bool):
            quantity = measurement_quantity(entry["kind"]) if field == "value" else FIELD_QUANTITIES[field]
            out[name] = formatting.field(value, quantity, units=units if name != field else None)
        else:
            out[name] = str(value)
    return out | {x.name: formatting.field(entry["details"][x.name], x.quantity) for x in bounded(kind, entry)}


def posted_fields(fields, form) -> tuple[str, ...]:
    """The fields a post is read for: each of NEWER_FIELDS only when the form carries it, so a page drawn before the
    field, or a post that leaves one out, never clears a stored one. date the same: a post that carries none leaves the
    entry on its day, and one that carries a blank is refused (rules.changed_date). Every other field as before."""
    return tuple(f for f in fields if (f not in NEWER_FIELDS and f != "date") or f in form)


def as_drawn(sent: str, drawn: str) -> bool:
    """Whether a posted number is the one its form drew: the same text, or the same number written another way (80 and
    80.0). A form draws a number at a fixed step, so the stored one (177 lb is 80.285 kg, drawn 80.29) is never what an
    untouched field sends back: only what was drawn says whether the person changed it."""
    sent = sent.strip()
    number = rules.to_float(sent) if sent and drawn else None
    return sent == drawn or (number is not None and number == rules.to_float(drawn))


def changed_fields(fields, current: dict, form, drawn: dict | None = None) -> dict:
    """Only the fields the person changed, as they typed them: the service checks and stores them. An
    optional number left empty where none is stored is no change; emptied where one is stored, it is
    sent empty, and the service decides. drawn: the text the form drew each number with (edit_values, food_values,
    target_values), which a posted number is compared with (as_drawn). None for a form that drew none, where the person
    typed every number: then with the stored one."""
    changes = {}
    for field in fields:
        sent = str(form.get(field) or "")
        now = current.get(field)
        if field in NUMBER_FIELDS and drawn is not None:
            same = as_drawn(sent, drawn[field])
        elif field in NUMBER_FIELDS:
            if not sent.strip():
                same = now is None
            else:
                number = rules.to_float(sent)
                same = number is not None and now is not None and number == float(now)
        elif field == "notes":  # a note stored with CRLF is the same note posted back with LF
            same = sent.strip() == line_breaks(now or "").strip()
        else:
            same = sent.strip() == str(now if now is not None else "")
        if not same:
            changes[field] = sent
    return changes


def edit_changes(kind: str, entry: dict, form, units=None) -> dict:
    """The fields of an edit form the person changed, in the form's order (changed_fields). Each field is read by
    the name it was posted under (posted_names), so a form drawn before a units switch is read in its own units. A
    number in either unit is compared with what the page fills it with in that unit (edit_values, as_drawn), never
    with the stored one: 80 kg fills as 176.35 lb, which is 79.99 kg sent back, and 177 lb fills as 80.29 kg, which is
    not 177 lb. So an untouched one is never sent (decision 16), and the entry keeps its value and its unit. A changed
    one is sent as typed, under its name in that unit, and the service converts it. Both names of a pair are both sent
    as posted, and the service refuses them: neither is dropped. A food entry whose macros are an estimate sends every
    macro it holds once one of them changed, so the three become the person's own."""
    # Each field's text as a form drew it, by the name it drew: the stored names, and those in lb and mi.
    filled = {**edit_values(kind, entry, formatting.Units("lb", "mi")), **edit_values(kind, entry)}
    changes = {}
    for field in posted_fields(FIELDS_OF[kind], form):
        names = posted_names(field, form, units)
        if len(names) > 1:
            changes.update({name: str(form.get(name) or "") for name in names})
        elif names[0] == field:
            changes.update(changed_fields((field,), entry, form, filled))
        elif not as_drawn(str(form.get(names[0]) or ""), filled[names[0]]):
            changes[names[0]] = str(form.get(names[0]) or "")
    said = {x.name: str(form.get(x.name) or "") for x in bounded(kind, entry)
            if x.name in form and not as_drawn(str(form.get(x.name) or ""), filled[x.name])}
    if said:  # one left empty is taken out
        changes["details"] = said
    if entry.get("macros_estimated") is True and set(rules.MACROS) & set(changes):
        # One mark covers the three macros, and edit_entry makes them the person's own only when every one held is
        # sent: the person saw them all on the form, so the others go too, at the values the form shows.
        changes.update({m: str(form.get(m) or "") for m in rules.MACROS
                        if m not in changes and m in form and entry.get(m) is not None})
    return changes


def confirmable(entry: dict) -> bool:
    """Whether a food entry offers Confirm: its kcal is an estimate, or its macros are (macros-and-asking.md,
    decision 4: a label's kcal with the assistant's protein)."""
    return bool(entry.get("estimated")) or entry.get("macros_estimated") is True


def confirmed_changes(entry: dict) -> dict:
    """What Confirm sends edit_entry: the kcal, only when it is an estimate, and each macro the entry holds, at its own value, so the mark becomes false: the
    person confirmed the line they saw."""
    changes = {"kcal": entry["kcal"]} if entry.get("estimated") else {}
    if entry.get("macros_estimated") is True:
        changes.update({m: entry[m] for m in rules.MACROS if entry.get(m) is not None})
    return changes


async def confirm_page(request: Request) -> Response:
    """POST: the person confirms Claude's estimate for a food entry. "Yes, that's right" is the same
    number, stated (decision 1): the entry's own kcal goes to edit_entry explicitly, and the service
    makes it you_said. Estimated macros go the same way, and their mark becomes false. Back to the day."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    entry_id = request.path_params["entry_id"]
    found = await _db(services.get_entry, user.id, "food_entry", entry_id)
    if failed(found):
        return not_found_page(request)
    entry = found["entry"]
    exits = await exits_of(request, user, "food_entry", found["id"])
    if not confirmable(entry):  # nothing to confirm: already the person's or the app's numbers
        return exits.go(entry["date"], UNCHANGED)
    changes = {**confirmed_changes(entry), "revision": sent_revision(await request.form())}
    result = await write(user, "edit_entry", services.edit_entry, user.id, "food_entry", entry_id, changes, "web")
    if "stale_revision" in codes(result):
        return changed_page(request, where=exits.where, back_href=exits.href)
    if "too_many_writes" in codes(result):
        return too_many(request, result, exits.href)
    if "not_found" in codes(result):
        return not_found_page(request)
    if failed(result):
        return message(request, "Not confirmed", "That estimate could not be confirmed, so nothing was changed.",
                       f"Go back to {exits.where} and try again, or edit the entry.", status_code=400,
                       back_href=exits.href)
    return exits.go((result.get("after") or entry)["date"], ("saved", "confirmed"))


async def delete_page(request: Request) -> Response:
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    kind, entry_id = request.path_params["kind"], request.path_params["entry_id"]
    if kind == NOTE:  # a note's link page posts here too
        from app.context_web import delete_note
        return await delete_note(request, user, entry_id)
    if kind not in PAGE_KINDS:
        return not_found_page(request)
    exits = await exits_of(request, user, kind, entry_id)
    result = await write(user, "delete_entry", services.delete_entry, user.id, kind, entry_id, "web", None, None,
                         sent_revision(await request.form()))
    if "stale_revision" in codes(result):
        return changed_page(request, where=exits.where, back_href=exits.href)
    if "too_many_writes" in codes(result):
        return too_many(request, result, exits.href)
    if failed(result):
        return not_found_page(request)
    return exits.go(result["entry"]["date"], ("deleted", entry_mark(kind, result)),
                    marked(CLIMBING_PAGE, "deleted", "1") if kind == CLIMB else None)


async def restore_page(request: Request) -> Response:
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    kind, entry_id = request.path_params["kind"], request.path_params["entry_id"]
    if kind not in PAGE_KINDS:
        return not_found_page(request)
    exits = await exits_of(request, user, kind, entry_id)
    form = await request.form()
    undo = undo_sent(form)
    # An entry comes back, or loses its last edit, only as the strip that offered it saw it.
    result = await write(user, "restore_entry", services.restore_entry, user.id, kind, entry_id, "web", undo,
                         sent_revision(form))
    if "stale_revision" in codes(result):
        return changed_page(request, where=exits.where, back_href=exits.href)
    if "too_many_writes" in codes(result):
        return too_many(request, result, exits.href)
    if "not_deleted" in codes(result):
        return message(request, "Already back", "That entry is not deleted, so there was nothing to undo.",
                       f"Go back to {exits.where} to see it.", status_code=409, back_href=exits.href)
    if "nothing_to_undo" in codes(result):
        return message(request, "Nothing to undo", "That entry has no earlier values kept, so nothing was changed.",
                       f"Go back to {exits.where} to see it.", status_code=409, back_href=exits.href)
    if "day_taken" in codes(result):  # neither an undo nor the web's restore ever replaces another entry
        how, then = DAY_TAKEN_WORDS[undo]
        return message(request, "Nothing changed", f"That would {how} onto a day that has another one, so nothing "
                       "was changed.", then, status_code=409, back_href=exits.href)
    if failed(result):
        return not_found_page(request)
    mark = undo_mark(kind, result, undo)
    return exits.go(result["entry"]["date"], mark, marked(CLIMBING_PAGE, *mark) if kind == CLIMB else None)


# ---------------------------------------------------------------- Foods

# The kind save_food, delete_entry and restore_entry name a saved food by, and its one spelling on the page.
SAVED_FOOD = "saved_food"
SAVED_FOOD_WORDS = "Saved food"
# Foods' strips after a write, by mark and value (section L, Foods). A mark with no row here shows no strip:
# saved=unchanged only makes the page calm, and so does any value the table does not name. deleted=saved_food:{id}
# is the Undo strip, read by food_strip.
FOOD_STRIPS = {("saved", SAVED_FOOD): f"{SAVED_FOOD_WORDS} saved.",
               ("restored", SAVED_FOOD): f"{SAVED_FOOD_WORDS} restored."}
# A refusal of a field the form does not draw, or of none, sits at the top of the form in these words.
FOOD_ERROR_GENERAL = "That food was not saved. Check each field and try again."
# The fields the edit page draws: the name stays.
FOOD_EDIT_FIELDS = FOOD_FIELDS[1:]
# A saved food's macros a serving (contract macros-and-asking.md). The page's forms draw none of them: a save from
# the page sends the stored ones back as they are (kept_macros).
PER_SERVING = tuple(f"{m}_per_serving" for m in rules.MACROS)
# A saved meal (one with items) is changed through the assistant only: save_food refuses a save of its name with no
# items, and a meal's numbers are the sums of its foods. The page offers it no edit and refuses a save of its name.
MEAL_NAME_TAKEN = "That name is a saved meal. Give another name, or change the meal through your assistant."


def food_form(form) -> dict:
    """The fields of a food's form as typed. An empty grams field is sent as "", so save_food clears the grams: one
    left out would be kept."""
    data = {f: str(form.get(f) or "") for f in FOOD_FIELDS}
    if not data["grams_per_serving"].strip():
        data["grams_per_serving"] = ""
    return data


def kept_macros(food: dict | None) -> dict:
    """The stored macros a serving of the food a save from Foods updates, sent back as they are, since no form draws
    them. save_food would keep one left out too; the page does not lean on it."""
    return {f: food[f] for f in PER_SERVING if (food or {}).get(f) is not None}


def is_meal(food: dict | None) -> bool:
    """A saved meal: a saved food with items."""
    return bool((food or {}).get("items"))


def meal_item_words(item: dict) -> str:
    """One food of a saved meal on Foods: its name, its kcal in the meal, then how much, as an entry's line says it:
    a saved food's servings, a USDA food's grams."""
    words = f"{item.get('description') or ''}, {formatting.show(item.get('kcal'), 'kcal', page=True)}"
    if item.get("servings") is not None:
        amount = formatting.show(item["servings"], "servings")
        words += f", {amount}{NBSP}{'serving' if amount == '1' else 'servings'}"
    elif item.get("grams") is not None:
        words += f", {formatting.show(item['grams'], 'grams', page=True)}"
    elif item.get("portion"):
        words += f", {item['portion']}"
    return words + (f", {SOURCE_WORDS['claude_estimate']}" if item.get("estimated") else "")


def food_key(name: object) -> str:
    """A saved food's name as save_food matches it (its name_key): its words, one space apart, casefolded."""
    return " ".join(str(name or "").split()).casefold()


def same_food(before: dict | None, result: dict) -> bool:
    """Whether a save left the food as it was: the live food save_food answered with (by its id) held the same name,
    serving, kcal and grams before as save_food's own food after. save_food answers such a save as a success, so
    the web read the food first."""
    after = result.get("food") or {}
    return before is not None and all(before.get(f) == after.get(f) for f in FOOD_FIELDS)


def food_errors(result: dict, drawn) -> tuple[dict[str, str], list[str]]:
    """A refused save in the page's own words, never save_food's: {field: line} for each refused field the form
    draws (its message starts with the field's name, as save_food's checks write it), and the one general line at
    the top for any other refusal. Every problem of a combined refusal is placed."""
    errors, loose = {}, []
    for err in [e for e in result.get("errors") or [] if isinstance(e, dict)] or [result]:
        words = str(err.get("message") or "").split()
        field = words[0] if words else ""
        if field in drawn:
            errors[field] = FIELD_HELP[(SAVED_FOOD, field)]
        elif FOOD_ERROR_GENERAL not in loose:
            loose.append(FOOD_ERROR_GENERAL)
    return errors, loose


def food_values(food: dict) -> dict:
    """A saved food's edit fields as stored: the serving as written, the kcal and grams at the decimals the store
    keeps (formatting.field), nothing for no grams."""
    out = {"serving_label": str(food.get("serving_label") or "")}
    for field in ("kcal_per_serving", "grams_per_serving"):
        value = food.get(field)
        out[field] = "" if value is None else formatting.field(value, FIELD_QUANTITIES[field])
    return out


def food_edited(food: dict, form) -> dict:
    """What a saved food's edit form sends save_food, which takes every field: a number the person left as drawn goes
    at its stored value, never at the text's rounded one, and every other field as typed."""
    kept = {f: food[f] for f, text in food_values(food).items()
            if f in NUMBER_FIELDS and food.get(f) is not None and as_drawn(str(form.get(f) or ""), text)}
    return {**food_form(form), **kept, **kept_macros(food), "name": food["name"]}


def food_strip(params) -> dict | None:
    """The one strip Foods shows after a write: {"words", "undo"}, where undo is the id of the food its Undo form
    restores, or None. The Undo strip first, then saved and restored. The words come from the table, never from the
    address."""
    kind, food_id, revision = read_mark(params.get("deleted")) or ("", "", None)
    if kind == SAVED_FOOD and plain_id(food_id):
        return {"words": f"{SAVED_FOOD_WORDS} deleted.", "undo": food_id, **carried(revision)}
    edited = edit_strip(params, {SAVED_FOOD: SAVED_FOOD_WORDS})  # after a food's edit, and after its undo
    if edited is not None:
        return {**edited, "undo": edited["undo"] and edited["undo"][1]}
    for mark in ("saved", "restored"):
        words = FOOD_STRIPS.get((mark, params.get(mark)))
        if words is not None:
            return {"words": words, "undo": None}
    return None


async def live_foods(user: User) -> list[dict]:
    """The person's live saved foods, by name, with times logged: list_saved_foods (decision 15), the
    same numbers find_food gives. Deleted ones are left off the page."""
    result = await _db(services.list_saved_foods, user.id)
    return [f for f in result.get("foods", []) if f.get("deleted_at") is None]


async def foods_view(request: Request, user: User, errors: dict | None = None, loose: list | None = None,
                     typed: dict | None = None, status_code: int = 200) -> Response:
    """Foods: the Saved foods card and the Save a food fold-out. After a refusal, each line under its field or at
    the top (loose), what was typed kept, and the fold-out open. The strip only on a page after a write."""
    saved = await live_foods(user)
    return page(request, "foods.html", status_code=status_code, foods=saved, errors=errors or {}, loose=loose or [],
                typed=typed or {}, limits=rules.TEXT_LIMITS, is_meal=is_meal, meal_item_words=meal_item_words,
                # A macro's column only when a food holds it, as the Grams column is drawn.
                macro_columns=[(f"{m}_per_serving", f"{word} (g)") for m, word in MACRO_WORDS
                               if any(f.get(f"{m}_per_serving") is not None for f in saved)],
                strip=food_strip(request.query_params) if status_code == 200 else None)


async def foods_page(request: Request) -> Response:
    """GET: the saved foods. POST: save one; the same name updates it (save_food's rule). A save that would change
    nothing writes nothing, and one save_food finds unchanged is marked so: neither says a food was saved. The Save a
    food form posts to /foods#save-food, so a refusal comes back at the form. Every redirect that answers the post
    ends in POST_LANDS, so the strip is in view."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in") + (POST_LANDS if request.method == "POST" else ""))
    if request.method != "POST":  # HEAD too: only a POST writes
        return await foods_view(request, user)
    form = await request.form()
    live = await live_foods(user)
    known = next((f for f in live if food_key(f["name"]) == food_key(str(form.get("name") or ""))), None)
    if is_meal(known):  # a meal's name: never saved over from here, so its foods are kept
        return await foods_view(request, user, errors={"name": MEAL_NAME_TAKEN},
                                typed={f: str(form.get(f) or "") for f in FOOD_FIELDS}, status_code=400)
    data = {**food_form(form), **kept_macros(known)}
    if known is not None and not changed_fields(FOOD_FIELDS, known, form):
        return redirect(marked(links.page("foods"), *UNCHANGED) + POST_LANDS)
    result = await write(user, "save_food", services.save_food, user.id, data, "web")
    if "too_many_writes" in codes(result):
        return too_many(request, result)
    if failed(result):
        errors, loose = food_errors(result, FOOD_FIELDS)
        return await foods_view(request, user, errors=errors, loose=loose,
                                typed={f: str(form.get(f) or "") for f in FOOD_FIELDS}, status_code=400)
    before = next((f for f in live if f["id"] == result.get("id")), None)
    # A live food this save changed is named, so the strip offers Undo (edit_strip): a new one has nothing to undo.
    saved = entry_mark(SAVED_FOOD, result) if before else SAVED_FOOD
    mark = UNCHANGED if same_food(before, result) else ("saved", saved)
    return redirect(marked(links.page("foods"), *mark) + POST_LANDS)


async def food_edit_page(request: Request) -> Response:
    """One saved food: change its serving, kcal or grams. Its name stays: save_food finds it by its id here. An edit
    that changes nothing writes nothing and says nothing was saved."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    food_id = request.path_params["food_id"]
    # The food's updated_at, for the form's hidden field: list_saved_foods does not give it. It is read before the
    # values, so a save that lands between the two reads can only make the form older than what it shows, and the
    # worst that comes of it is a refusal the person did not need. A POST carries the stamp its page drew. A GET
    # that finds no stamp (the food was deleted, or brought back between the reads) is the 404: a form with no
    # stamp is never drawn by a GET. A POST that carries none and has a refused field draws its form again with
    # none, as an entry's does: a missing stamp runs the write as it always ran.
    posted = request.method == "POST"
    drawn_at = None if posted else (await _db(services.get_entry, user.id, SAVED_FOOD, food_id)).get("updated_at")
    food = next((f for f in await live_foods(user) if str(f["id"]) == food_id), None)
    if food is None or not (posted or drawn_at):
        return not_found_page(request)
    if is_meal(food):  # its numbers are its foods' sums: changed through the assistant, never saved plain here
        return message(request, "Changed through your assistant", "A saved meal's numbers come from its foods, so it "
                       "is not edited here.", "Ask your assistant to change the meal, or go back to Foods.",
                       status_code=409 if posted else 200)
    errors, loose, status, values = {}, [], 200, food_values(food)
    if posted:
        form = await request.form()
        drawn_at = str(form.get("updated_at") or "")  # as the page that sent this form drew it
        if not changed_fields(FOOD_EDIT_FIELDS, food, form, values):
            return redirect(marked(links.page("foods"), *UNCHANGED))
        # The page sends the food's id and revision: a form drawn before its last change saves nothing, and one of a
        # food deleted since finds none.
        saved = await write(user, "save_food", services.save_food, user.id, food_edited(food, form), "web", drawn_at,
                            food_id, sent_revision(form))
        if "too_many_writes" in codes(saved):
            return too_many(request, saved)
        if "not_found" in codes(saved):
            return not_found_page(request)
        if codes(saved) & {"entry_changed", "stale_revision"}:
            return changed_page(request, "food", "Foods")
        if not failed(saved):
            mark = UNCHANGED if same_food(food, saved) else ("saved", entry_mark(SAVED_FOOD, saved))
            return redirect(marked(links.page("foods"), *mark))
        (errors, loose), status = food_errors(saved, FOOD_EDIT_FIELDS), 400
        values = {f: str(form.get(f) or "") for f in FOOD_EDIT_FIELDS}  # what they typed, as typed
    return page(request, "food_edit.html", status_code=status, food=food, values=values, errors=errors, loose=loose,
                limits=rules.TEXT_LIMITS, updated_at=drawn_at, revision=food.get("revision"))


async def food_delete_page(request: Request) -> Response:
    """POST: delete a saved food (soft), back to Foods with Undo. Entries logged with it keep their kcal."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    result = await write(user, "delete_entry", services.delete_entry, user.id, SAVED_FOOD,
                         request.path_params["food_id"], "web", None, None, sent_revision(await request.form()))
    if "stale_revision" in codes(result):
        return changed_page(request, "food", "Foods")
    if "too_many_writes" in codes(result):
        return too_many(request, result)
    if failed(result):
        return not_found_page(request)
    return redirect(marked(links.page("foods"), "deleted", entry_mark(SAVED_FOOD, result)))


async def food_restore_page(request: Request) -> Response:
    """POST: Undo after a delete, back to Foods, which says the food is restored. With undo_edit: Undo after an
    edit, as an entry's (restore_page)."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    form = await request.form()
    undo = undo_sent(form)
    result = await write(user, "restore_entry", services.restore_entry, user.id, SAVED_FOOD,
                         request.path_params["food_id"], "web", undo, sent_revision(form))
    if "stale_revision" in codes(result):
        return changed_page(request, "food", "Foods")
    if "too_many_writes" in codes(result):
        return too_many(request, result)
    if "not_deleted" in codes(result):
        return message(request, "Already back", "That food is not deleted, so there was nothing to undo.",
                       "Go back to Foods to see it.", status_code=409)
    if "nothing_to_undo" in codes(result):
        return message(request, "Nothing to undo", "That food has no earlier values kept, so nothing was changed.",
                       "Go back to Foods to see it.", status_code=409)
    if failed(result):
        return not_found_page(request)
    return redirect(marked(links.page("foods"), *undo_mark(SAVED_FOOD, result, undo)))


# ---------------------------------------------------------------- Routines

# The kind delete_entry and restore_entry name a routine by, and its one spelling on the page (contract routines.md).
ROUTINE = "routine"
ROUTINE_WORDS = "Routine"
# The program's kind and spelling, as the routine's (routines-and-programs.md decision 19): the page's Delete deletes
# at once, with Undo.
PROGRAM = "program"
PROGRAM_WORDS = "Program"
# The strips after a write, by mark and value, as Foods' are: deleted=routine:{id} and deleted=program:{id} are the
# Undo strips (routine_strip), and any other mark or value shows none. The words never come from the address.
ROUTINE_STRIPS = {("restored", ROUTINE): f"{ROUTINE_WORDS} restored.",
                  ("restored", PROGRAM): f"{PROGRAM_WORDS} restored."}
# Each kind's Undo address under /routines/, with the id: /routines/{id}/restore, /routines/program/{id}/restore.
STRIP_KINDS = {ROUTINE: (ROUTINE_WORDS, ""), PROGRAM: (PROGRAM_WORDS, f"{PROGRAM}/")}


def routine_strip(params) -> dict | None:
    """The one strip Routines shows after a write: {"words", "undo"}, where undo is the address under /routines/ its
    Undo form restores: the routine's id, or program/ and the program's id. The mark carries the revision the delete
    left (entry_mark), and the strip sends it back."""
    kind, entry_id, revision = read_mark(params.get("deleted")) or ("", "", None)
    if kind in STRIP_KINDS and plain_id(entry_id):
        words, under = STRIP_KINDS[kind]
        return {"words": f"{words} deleted.", "undo": f"{under}{entry_id}", **carried(revision)}
    words = ROUTINE_STRIPS.get(("restored", params.get("restored")))
    return {"words": words, "undo": None} if words else None


# The program card's words of its own (routines-and-programs.md, the page): the contract gives the running card's;
# a not-started or ended program says get_routines' own words for it.
PROGRAM_REST = "Rest day"
PROGRAM_NONE_LEFT = "No routine day is left after today."


def program_card(program: dict | None, live_names: list[str], today) -> dict | None:
    """The program card (routines-and-programs.md, the page, decision 14), from get_routines' program as it is
    (programs.program_read): every week, date, state and routine is the service's, never worked out here. Running:
    "Week 3 of 8, from Mon 2 Nov.", this week's days (the day, the routine or "Rest day", today's row marked) and
    "Next: Push day on Mon 23 Nov." (or that no routine day is left). Not started or ended: get_routines' words. A
    routine of this week or the next that is not live is said under the table in get_routines' words, "Pull day is
    not saved now.", by its name key as save_routine folds it (programs.name_key)."""
    if program is None:
        return None
    card = {"id": program["id"], "name": program["name"], "running": program["state"] == "running",
            **carried(program.get("revision"))}  # for Delete
    if not card["running"]:
        return {**card, "lines": [program["words"]], "days": [], "after": []}
    start = formatting.day(program["start_on"], today)
    head = f"Week {formatting.show(program['week'], 'count')} of {formatting.show(program['weeks'], 'count')}, " \
           f"from {start}."
    days = [{"day": formatting.day(d["date"], today), "routine": d["routine"] or PROGRAM_REST,
             "today": d["date"] == today.isoformat()} for d in program["this_week"]]
    upcoming = program["next"]
    after = (f"Next: {upcoming['routine']} on {formatting.day(upcoming['date'], today)}." if upcoming
             else PROGRAM_NONE_LEFT)
    live = {programs.name_key(name) for name in live_names}
    named = [d["routine"] for d in program["this_week"] if d["routine"]] + ([upcoming["routine"]] if upcoming else [])
    gone = [f"{name} is not saved now." for name in dict.fromkeys(named) if programs.name_key(name) not in live]
    return {**card, "lines": [head], "days": days, "after": [after, *gone]}


ROUTINE_NEVER = "Not logged yet."


def routine_rows(lifts_: list[dict], plans: list[str], today) -> list[dict]:
    """A routine card's rows (routines-and-programs.md, the page): Item, the plan with the weight to log in the
    person's unit, as get_routines' words say it (routines.page_read's plans, one an item: "4 × 5 at 92.5 kg", "3 ×
    60 s", "10 min, heart rate 140 bpm"), and last time with its day ("Wed 11 Nov: 92.5 kg × 5, 92.5 kg × 5", "Wed 11
    Nov: 10 min, 2.2 km, pace 4:33 per km"), or "Not logged yet.". Every number is get_routines' own, through
    app.formatting."""
    out = []
    for x, plan in zip(lifts_, plans):
        last = x.get("last")
        when = f"{formatting.day(last['date'], today)}: {last['words']}" if last else ROUTINE_NEVER
        out.append({"item": x["exercise"], "plan": plan, "last": when})
    return out


async def routines_page(request: Request) -> Response:
    """GET: the person's routines, a card each, each item with the plan, the weight to log and last time that
    get_routines gives, from its own read (routines.page_read), so the page's numbers are the assistant's. An item the
    read leaves out shows its line under the card's table, in the page's words (no function or field named). No form
    saves or logs one: Delete on each card, and Undo after it."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    result, left_out, plans = await _db(routine_page_read, user.id)  # the plans in the person's units
    today = users.today_for(user)
    cards = [{"id": r["id"], "name": r["name"], "rows": routine_rows(r["lifts"], plans.get(r["id"], []), today),
              "left_out": left_out.get(r["id"], []), **carried(r.get("revision"))} for r in result.get("routines", [])]
    program = program_card(result.get("program"), [r["name"] for r in result.get("routines", [])], today)
    return page(request, "routines.html", routines=cards, program=program, strip=routine_strip(request.query_params))


async def routine_delete_page(request: Request) -> Response:
    """POST: delete a routine (soft) at once, as Foods' Delete does, back to Routines with Undo, with the routine's
    revision as Routines drew it."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    result = await write(user, "delete_entry", services.delete_entry, user.id, ROUTINE,
                         request.path_params["routine_id"], "web", None, None, sent_revision(await request.form()))
    if "stale_revision" in codes(result):
        return changed_page(request, ROUTINE, "Routines")
    if "too_many_writes" in codes(result):
        return too_many(request, result)
    if failed(result):
        return not_found_page(request)
    return redirect(marked(links.page("routines"), "deleted", entry_mark(ROUTINE, result)))


async def routine_restore_page(request: Request) -> Response:
    """POST: Undo after a delete, back to Routines, which says the routine is restored. A stale strip can meet two
    refusals: the routine is live already, or 20 others are. It sends the revision the strip carries."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    result = await write(user, "restore_entry", services.restore_entry, user.id, ROUTINE,
                         request.path_params["routine_id"], "web", False, sent_revision(await request.form()))
    if "stale_revision" in codes(result):
        return changed_page(request, ROUTINE, "Routines")
    if "too_many_writes" in codes(result):
        return too_many(request, result)
    if "not_deleted" in codes(result):
        return message(request, "Already back", "That routine is not deleted, so there was nothing to undo.",
                       "Go back to Routines to see it.", status_code=409)
    if "too_many_routines" in codes(result):
        return message(request, "Too many routines", result["message"],
                       "Delete one on Routines first, then undo again.", status_code=409)
    if failed(result):
        return not_found_page(request)
    return redirect(marked(links.page("routines"), "restored", ROUTINE))


async def program_delete_page(request: Request) -> Response:
    """POST: delete the program (soft) at once, as a routine's Delete does, back to Routines with Undo (decision 19).
    The person's own click: the switch is not read, as for a routine. It sends the program's revision as Routines drew
    it."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    result = await write(user, "delete_entry", services.delete_entry, user.id, PROGRAM,
                         request.path_params["program_id"], "web", None, None, sent_revision(await request.form()))
    if "stale_revision" in codes(result):
        return changed_page(request, PROGRAM, "Routines")
    if "too_many_writes" in codes(result):
        return too_many(request, result)
    if failed(result):
        return not_found_page(request)
    return redirect(marked(links.page("routines"), "deleted", entry_mark(PROGRAM, result)))


async def program_restore_page(request: Request) -> Response:
    """POST: Undo after the program's delete, back to Routines, which says the program is restored. A stale strip
    meets one refusal: the program is live already (a save since brought it back). One a person, so no cap. It sends the
    revision the strip carries."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    result = await write(user, "restore_entry", services.restore_entry, user.id, PROGRAM,
                         request.path_params["program_id"], "web", False, sent_revision(await request.form()))
    if "stale_revision" in codes(result):
        return changed_page(request, PROGRAM, "Routines")
    if "too_many_writes" in codes(result):
        return too_many(request, result)
    if "not_deleted" in codes(result):
        return message(request, "Already back", "That program is not deleted, so there was nothing to undo.",
                       "Go back to Routines to see it.", status_code=409)
    if failed(result):
        return not_found_page(request)
    return redirect(marked(links.page("routines"), "restored", PROGRAM))


# ---------------------------------------------------------------- the delete page (BACKLOG DELETE-LINK)

# A climb's link page and its delete go back to the climbing page, which has no Undo strip, so its note names the assistant.
CLIMB = "climb"
CLIMBING_PAGE = "/settings/climbing"
CLIMB_DELETE_NOTE = "Delete hides it. Your assistant can bring it back."
# The page a delete through the assistant links to (links.delete_page): one entry, saved food, routine or program,
# and a Delete button. Its form posts to that kind's own Delete, so the delete, its token, its key, its redirect and the
# Undo strip after it are the ones the day page, Foods and Routines already have. Each kind by its table word: (its
# name inside a line, where Keep it goes back to). The page only reads: a GET or HEAD never deletes.
DELETE_PAGE_KINDS = {**{kind: (name, "day") for kind, name in KIND_NAMES.items()}, CLIMB: (KIND_NAMES[CLIMB], CLIMBING_PAGE),
                     SAVED_FOOD: (SAVED_FOOD_WORDS.lower(), "foods"), ROUTINE: (ROUTINE_WORDS.lower(), "routines"),
                     PROGRAM: (PROGRAM_WORDS.lower(), "routines")}
DELETE_PAGE_NOTE = "Delete hides it. Undo on the next page brings it back."
# A private note: its link page and its delete are the notes page's own
# (context_web.note_delete_page and delete_note), and go back to it.
NOTE = "context"
DELETE_LINK = re.compile(re.escape(links.DELETE_PATH).replace(r"\{kind\}", "([a-z_]+)").replace(r"\{entry_id\}", "([0-9]+)"))


def delete_line(kind: str, found: dict, today, units) -> tuple[str, list[str]]:
    """The entry as (its line, the lines listed under it): a session's or a cardio entry's lines from the service,
    one a lift or one a part; else delete_entry's own summary where the kind has one; else the page's words for a
    measurement, a food entry or a saved food, every number through formatting.show."""
    if found.get("lines"):
        return found["lines"][0], found["lines"][1:]
    return delete_words(kind, found, today, units), []


def delete_words(kind: str, found: dict, today, units) -> str:
    """delete_line's one line, for a kind the service gives no lines for."""
    if found.get("summary"):
        return found["summary"]
    entry = found["entry"]
    if kind == CLIMB:
        return climb_words(entry, today)
    if kind == "measurement":
        return (f"{measurements.kind_word(entry['kind'])} "
                f"{formatting.show(entry['value'], measurement_quantity(entry['kind']), units=units)} on "
                f"{formatting.day(entry['date'], today)}.")
    if kind == "food_entry":
        meal = f", {entry['meal']}" if entry.get("meal") else ""
        return (f"{entry['description']}, {formatting.show(entry['kcal'], 'kcal')}{meal}, on "
                f"{formatting.day(entry['date'], today)}.")
    return f"{entry['name']}, {entry['serving_label']}: {formatting.show(entry['kcal_per_serving'], 'kcal')}."


climb_words = context_activity.climb_words


async def delete_entry_page(request: Request) -> Response:
    """GET: one of the person's own live entries, saved foods, routines or their program, with Delete and Keep it.
    Signed out: sign in first, and back here. Any other kind, an id that is not plain, another person's entry or a deleted one: the
    one 404, as the edit and Foods pages answer."""
    user = await current_user(request)
    kind, entry_id = request.path_params["kind"], request.path_params["entry_id"]
    if user is None:
        return to_sign_in(links.DELETE_PATH.format(kind=kind, entry_id=entry_id))
    if kind == NOTE:
        from app.context_web import note_delete_page
        return await note_delete_page(request, user, entry_id)
    if kind not in DELETE_PAGE_KINDS or not plain_id(entry_id):
        return not_found_page(request)
    found = await _db(services.entry_to_delete, user.id, kind, entry_id)
    if failed(found):
        return not_found_page(request)
    name, back = DELETE_PAGE_KINDS[kind]
    today = users.today_for(user)
    line, items = delete_line(kind, found, today, users.units_for(user))
    exits = await exits_of(request, user, kind, found["id"])
    back_href = exits.href or (back if back == CLIMBING_PAGE else page_path(back) if back != "day"
                               else f"/day/{found['entry']['date']}")
    return page(request, "delete_entry.html", kind=kind, entry_id=found["id"], kind_name=name,
                line=line, items=items, note=CLIMB_DELETE_NOTE if kind == CLIMB else DELETE_PAGE_NOTE,
                revision=found["entry"].get("revision"),
                back=exits.back, back_href=back_href, current_tab="today" if back == "day" else "settings")


# ---------------------------------------------------------------- the daily and weekly amounts, on Goals

def _amounts(user_id: int) -> dict[str, float]:
    """Every amount a person keeps to, by targets.now: those the form does not set too."""
    with db.session_scope() as session:
        return amounts_kept.now(session, session.get(User, user_id))


def _wishes(user_id: int, today: date) -> list[str]:
    """What the person works towards in words, with no number: their live notes of the kind aim."""
    return [note["text"] for note in memory.own_notes(user_id, today)["active"] if note["kind"] == "aim"]


def target_values(user: User) -> dict:
    """Each target as Goals' form of the amounts draws it: the stored one through formatting.field, nothing for one not set."""
    stored = amounts_kept.settings(user)
    return {f: "" if stored[f] is None else formatting.field(stored[f], TARGET_QUANTITIES[f]) for f in TARGET_FIELDS}


def targets_drawn(user: User, form=None) -> dict:
    """{field: what the amounts' form was drawn with}, the add-back switch too ("on" or ""): as the form says it (DRAWN), else as
    stored. A form sends every field, so without this an amount changed since the page was opened, by the assistant or on another
    device, would be put back by a save that never touched it."""
    stored = target_values(user) | {"add_back_exercise_kcal": "on" if user.add_back_exercise_kcal else ""}
    return {f: str(form[DRAWN + f]) if form is not None and DRAWN + f in form else value for f, value in stored.items()}


def targets_differ(form, user: User, drawn: dict) -> dict:
    """The targets and the add-back switch that the form sends otherwise than drawn holds them."""
    data = changed_fields(posted_fields(TARGET_FIELDS, form), amounts_kept.settings(user), form, drawn)
    add_back = form.get("add_back_exercise_kcal") == "on"
    if add_back != (drawn["add_back_exercise_kcal"] == "on"):
        data["add_back_exercise_kcal"] = add_back
    return data


def targets_from_form(form, user: User) -> dict:
    """What the person changed on the form (targets_drawn) and does not stand so already: a form sent twice changes nothing."""
    stands = targets_differ(form, user, targets_drawn(user))
    return {field: value for field, value in targets_differ(form, user, targets_drawn(user, form)).items() if field in stands}


def targets_drawn_right(form) -> bool:
    """Whether every hidden field that says what the form was drawn with holds what a form can draw: a number, nothing, or
    the switch's "on"."""
    numbers = [str(form.get(DRAWN + field) or "") for field in TARGET_FIELDS]
    return str(form.get(DRAWN + "add_back_exercise_kcal") or "") in ("", "on") \
        and all(not text or rules.to_float(text) is not None for text in numbers)


def targets_landing(mark: tuple[str, str]) -> str:
    """Where the amounts' post lands: the top of Goals with the post's mark, where its saved line is in view."""
    return marked(links.page("goals") + GOAL_POST_LANDS, *mark)


async def targets_page(request: Request) -> Response:
    """POST from Goals: the calorie target, weekly sessions, weekly cardio minutes and add-back."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    form = await request.form()
    typed = {f: str(form.get(f) or "") for f in TARGET_FIELDS}  # what they typed, as typed
    refused = partial(goals_view, request, user, targets_typed=typed, add_back=form.get("add_back_exercise_kcal") == "on", status_code=400)
    if not targets_drawn_right(form):
        return await refused(targets_loose=[TARGETS_ERROR_GENERAL])
    data = targets_from_form(form, user)
    if not data:  # nothing differs: marked, but never as saved
        return redirect(targets_landing(UNCHANGED))
    result = await write(user, "update_settings", services.update_settings, user.id, data, "web")
    if "too_many_writes" in codes(result):
        return too_many(request, result)
    if failed(result):
        errors, loose = target_errors(result, data)
        return await refused(targets_refused=errors, targets_loose=loose, drawn=targets_drawn(user, form))
    # Every value already stored (changed: []): marked as no change, as the zone and the switch are.
    mark = UNCHANGED if result.get("changed") == [] else ("saved", "targets")
    return redirect(targets_landing(mark))


# ---------------------------------------------------------------- Progress

def _trend(user_id: int, today: date | None = None) -> dict:
    """What /progress shows beyond the reads it shares with Today: the body weight chart, progress.bodyweight_view's
    {bodyweight: chart or None}. Each lift's best set and most reps come from get_progress' own history (its
    for_page, hardening D6), so the page works the history out once. Nothing is written, and no figure is worked
    out here: the card's counts and callouts come from get_trends and get_days.

    today: the date the page's other reads name (get_trends' today), so the chart's 28 days are theirs.
    Without it, the person's own date."""
    return progress_data.bodyweight_view(user_id, today)


# The time frames a chart takes (contract time-frames.md), in their order: the key the address names, the label on
# its link, its days ending on the page's today, today included (None: every entry), and the words an empty frame is
# named by (All has none: with the control drawn it is never empty). Body weight opens on 1M, the 28 days its chart
# drew before frames; a lift's chart on All, every session. A default frame's link is the bare address. (FRAMES,
# above, is the page frame's own table.)
TIME_FRAMES = tuple({"key": key, "label": label, "days": days, "words": words} for key, label, days, words in (
    ("1w", "1W", 7, f"the last {formatting.show(7, 'count')} days"),
    ("1m", "1M", 28, f"the last {formatting.show(28, 'count')} days"),
    ("3m", "3M", 91, f"the last {formatting.show(13, 'count')} weeks"),
    ("1y", "1Y", 365, "the last year"),
    ("all", "All", None, None)))
WEIGHT_FRAME, LIFT_FRAME = "1m", "all"


def chart_frame(value: object, default: str) -> dict:
    """The time frame an address names, by its key. A value the page does not know (missing, empty, upper case, any
    other word) is the default, as goal_kind does for Goals; the value itself is never written into the page.
    Starlette's query_params gives the last of a parameter sent twice."""
    by_key = {f["key"]: f for f in TIME_FRAMES}
    return by_key[value] if isinstance(value, str) and value in by_key else by_key[default]


def frame_links(path: str, name: str, fragment: str, span: dict, default: str) -> list[dict]:
    """The time frame control's links, in TIME_FRAMES' order: {label, href, current}. Each address is the page's
    path with its frame named (the default's bare) and the card's fragment, so the card is back in view. span: the
    frame drawn."""
    return [{"label": f["label"], "current": f["key"] == span["key"],
             "href": path + ("" if f["key"] == default else f"?{name}={f['key']}") + f"#{fragment}"}
            for f in TIME_FRAMES]


def _lift_points(lift: dict) -> dict:
    """get_progress's lift as the history shape lift_chart reads: {points: {lift: [(date, value)]}, breaks: {lift: [date]}}."""
    points = [(date.fromisoformat(p["date"]), p["estimated_max_kg"]) for p in lift["estimated_max_over_time"]]
    return {"points": {lift["exercise"]: points} if points else {}, "breaks": {lift["exercise"]: lift.get("breaks", [])}}


def every_lift(user_id: int, units) -> tuple[dict, dict]:
    """get_progress of every lift, and each lift's estimated maxes for the line drawn beside its name. One session answers
    both, so the lift history is worked out once."""
    with db.new_session() as s:
        result = exact_read(services.get_progress, units)(user_id, for_page=True, session=s)
        return result, {} if failed(result) else progress_data.drawn_points(s, user_id, date.fromisoformat(result["today"]))


async def progress_page(request: Request) -> Response:
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    units = users.units_for(user)
    result, points = await _db(every_lift, user.id, units)
    if failed(result):
        return not_found_page(request)
    # The weight, the food and the training read what Today reads (glance_of), so the two pages say the same. None when a read
    # fails: the page then draws none of them. With no glance it reads get_trends itself, for what that read alone gives. The
    # Cardio rows are get_cardio's, one for every activity; a failed read draws none. get_cardio takes the person's date
    # from the clock, so read across their midnight it can count another 28 days than the page's: then it is read
    # once more, as glance_of does, and if it still names another day the rows are not drawn for that one render.
    glance = await glance_of(user.id, units)
    today = date.fromisoformat(glance["trends"]["today"] if glance else result["today"])
    # The Body weight card's time frame (contract time-frames.md). The default, 1M, reads _trend as before and the
    # card words itself by get_trends' 28-day count; any other frame reads progress.bodyweight_frame, whose count and
    # High, Latest and Low the card then says (framed). The control is drawn only with a weigh-in (the card's bw).
    span = chart_frame(request.query_params.get("weight"), WEIGHT_FRAME)
    if span["key"] == WEIGHT_FRAME:
        trend, framed = await _db(_trend, user.id, today), None
    else:
        framed = await _db(progress_data.bodyweight_frame, user.id, today, span["days"])
        trend = framed
    trends = glance["trends"] if glance else await _db(exact_read(services.get_trends, units), user.id)
    cardio = await _db(services.get_cardio, user.id)
    if not failed(cardio) and cardio["today"] != today.isoformat():
        cardio = await _db(services.get_cardio, user.id)
    activities = None if failed(cardio) or cardio["today"] != today.isoformat() else cardio["activities"]
    going_on = await _db(spells.happened, user.id, today)
    return page(request, "progress.html", lifts=result["lifts"], best_sets=result.get("best_sets") or {},
                reps_only=result.get("reps_only") or {}, records=result.get("records") or {},
                record_words=record_words, no_estimate=lifts.NO_ESTIMATE,
                glance=glance, points=points, spark=drawn.spark,
                estimated=partial(formatting.show, quantity="estimated_max", page=True, units=units), reach=drawn.reach(points.values()), slug=links.slug,
                latest_weight=signed_in_web.latest_weight(trends, trend["bodyweight"], (glance or {}).get("days"), units),
                chart=signed_in_web.weight(trend["bodyweight"], "body-weight-line", today, units, height=124, spells=going_on),
                rate_words=page_glance.rate,
                food_days=signed_in_web.food_days(glance["days"], ((trends.get("calories") or {}).get("target_kcal")
                                                                   if not failed(trends) else None), today) if glance else None,
                blocks=signed_in_web.day_blocks(glance["days"]["days"], today) if glance else [],
                time_frame=span, framed=framed,
                weight_frames=frame_links("/progress", "weight", "body-weight", span, WEIGHT_FRAME),
                today=today, trends=None if failed(trends) else trends, activities=activities,
                training_weeks=await _db(trend_rules.training_weeks, user.id, today),
                fastest=fastest_in_miles(activities, units))


def fastest_in_miles(activities: list | None, units) -> dict[str, str]:
    """{activity: its fastest pace per mile} for the Cardio card, with distances in miles; {} otherwise, and the
    card says get_cardio's own m:ss per km. Each row of the every-activity read carries its fastest pace's number
    (fastest_min_per_km, minutes a km), shown per mile by formatting.show; no other read is made. A row with no
    fastest pace leaves its cell empty."""
    if units.distance != "mi" or not activities:
        return {}
    return {row["exercise"]: formatting.show(row["fastest_min_per_km"], "pace", units=units)
            for row in activities if row.get("fastest_min_per_km") is not None}


templates.env.globals["today_is"] = today_is  # asked by signed_in.html alone


async def lift_names(user_id: int | None = None) -> dict[str, str]:
    """Every lift's page slug, a retired lift's too (exercise-list.md R8): a lift that left the list keeps its page.
    With an account, that person's own lifts too, hidden ones as well, each at its own slug: one Spotter's list already
    holds keeps Spotter's lift. Never another person's."""
    result = await _db(services.all_exercises, "lift", True)
    names = {links.slug(e["name"]): e["name"] for e in result.get("exercises", [])}
    if user_id is not None:
        from app.services import exercises_own
        for name in await _db(exercises_own.own_lift_names, user_id):
            names.setdefault(links.slug(name), name)
    return names


def lift_named(address: str, names: dict[str, str]) -> list[str]:
    """The lifts an address may stand for, of lift_names: the one it is the address of, else, for a link given out while
    a lift's address was its bare words (links.bare), every lift with those words. More than one is for the person to
    pick from: a link never opens another lift's page."""
    if address in names:
        return [names[address]]
    return [name for name in names.values() if links.bare(name) == address]


async def progress_lift_page(request: Request) -> Response:
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    found = lift_named(request.path_params["lift"], await lift_names(user.id))
    if len(found) > 1:
        return redirect(links.page("progress"))
    name = found[0] if found else None
    if name is None:
        return not_found_page(request)
    units = users.units_for(user)
    result = await _db(partial(exact_read(services.get_progress, units), for_page=True), user.id, name)
    if failed(result):
        return not_found_page(request)
    # The page's one date is get_progress' today, and its reps_only comes from the same read (hardening D6): {reps,
    # date} for a lift never done above 0 kg, else None. record: lifts.records' best set of a lift of another kind
    # than standard (a hold, a carry, a band, help), from the same read, else None.
    lift = result["lift"]
    today = date.fromisoformat(result["today"])
    bare = (result.get("reps_only") or {}).get(lift["exercise"])
    record = (result.get("records") or {}).get(lift["exercise"])
    # The chart's time frame (contract time-frames.md): All, the default, is every session, as before; another frame
    # draws the sessions of its days from the one history read. The control is drawn when the lift has a chart point
    # at any time; a frame with none says so in the chart's place.
    span = chart_frame(request.query_params.get("range"), LIFT_FRAME)
    if span["key"] == LIFT_FRAME:
        chart = progress_data.lift_chart(_lift_points(lift), lift["goals"], lift["exercise"])
    else:
        chart = progress_data.lift_chart(_lift_points(lift), lift["goals"], lift["exercise"],
                                         since=today - timedelta(days=span["days"] - 1), today=today)
    chart_frames = {"links": frame_links(f"/progress/{links.slug(name)}", "range", "max-title", span, LIFT_FRAME),
                    "empty": None if chart or span["words"] is None else f"No sessions in {span['words']}."} \
        if lift["estimated_max_over_time"] else None
    going_on = await _db(spells.happened, user.id, today) if chart else ()
    return page(request, "progress_lift.html", lift=lift, chart=charts.chart_svg(chart, today=today, units=units, spells=going_on),
                chart_frames=chart_frames, food_without=result.get("food_without"), weighed=result.get("weighed"),
                today=today, bare=bare, sessions=list(reversed(lift["estimated_max_over_time"])),
                record=record, record_tile=record_tile(lift["exercise"], record, units) if record else None,
                best_words=(result.get("best_words") or {}).get(lift["exercise"]),
                record_words=record_words, best_widened=lambda best: best_widened(best, units),
                best_labels=lifts.BEST_LABELS, best_quantities=lifts.BEST_QUANTITIES, moved_blocks=MOVED_BLOCKS,
                moved_best_words=MOVED_BEST_WORDS,
                moved_value=lambda value, measure, word=True: moved_value(value, measure, units, word=word),
                moved_change=lambda change, pct, measure: moved_change(change, pct, measure, units),
                signed_change=lambda value, quantity: signed_change(value, quantity, units))


# The How it has moved card on a lift's page (contract plateau-read.md, P2), by moved's measure: its heading and the
# line under it. Each heading names its measure apart from the record tile beside it: the reps and the hold count
# only sets with no added weight, while a tile's record can be a weighted set. Words only: every figure is
# get_progress' own, through moved_value and moved_change.
MOVED_BLOCKS = {
    "estimated_max_kg": ("Estimated max", "From sets of 1 to 10 reps with added weight. Now, 12 weeks ago and a "
                                          "year ago are each the best of 28 days."),
    "reps": ("Most reps with no added weight", "From sets with no added weight. Now, 12 weeks ago and a year ago "
                                               "are each the most of 28 days."),
    "time_s": ("Longest hold with no added weight", "From holds with no added weight. Now, 12 weeks ago and a year "
                                                    "ago are each the longest of 28 days."),
}
# moved's measure -> the quantity its figures are shown at, and the words before its best, progress.MEASURES' own:
# "Best estimated max", "Most reps", "Longest hold".
MOVED_QUANTITIES = {measure: quantity for measure, _, quantity, _ in progress_data.MEASURES}
MOVED_BEST_WORDS = {measure: words for measure, _, _, words in progress_data.MEASURES}


def moved_value(value, measure: str, units=None, *, word: bool = True) -> str:
    """One of moved's figures for a lift's page, in the person's units, a no-break space before its unit: '116.7 kg',
    '6 reps', '90 s'. reps take their word, as the summary's do, except after "Most reps" (word=False): "Most reps
    6"."""
    quantity = MOVED_QUANTITIES[measure]
    text = formatting.show(value, quantity, page=True, units=units)
    if quantity == "reps" and word:
        text += NBSP + ("rep" if text == "1" else "reps")
    return text


def signed_change(value, quantity: str, units=None) -> str:
    """A change for a page with its sign, as the summary says it: '+2.5 kg', '-1.1 kg', '+2%', and '0 kg' with no
    sign when it shows as 0 (formatting.is_zero, in the shown unit)."""
    text = formatting.show(value, quantity, page=True, units=units)
    return text if value < 0 or formatting.is_zero(value, quantity, units=units) else "+" + text


def moved_change(change, pct, measure: str, units=None) -> str:
    """A moved change and its percent for a lift's page: '+2.5 kg (+2%)', '+2 reps (+40%)', '-30 s'. The percent
    is shown whole; with none, the change alone."""
    quantity = MOVED_QUANTITIES[measure]
    text = signed_change(change, quantity, units)
    if quantity == "reps":
        text += NBSP + ("rep" if formatting.show(abs(change), "reps") == "1" else "reps")
    return text + (f" ({signed_change(pct, 'percent')})" if pct is not None else "")


def record_words(lift: str, record: dict, units=None) -> str:
    """A record's set in words for a page, a no-break space before each unit (lifts.record_words)."""
    return lifts.record_words(lift, record, units, page=True)


def record_tile(lift: str, record: dict, units=None) -> tuple[str, str, str | None]:
    """A lift page's first tile for a lift of another kind than standard: (its name for a screen reader, the number,
    the words after it). "Longest hold: ", "90", "s, longest hold". A pair's weight says each, as the Best set tile
    does; no help on an assisted lift is said as such."""
    kind, weight = record["kind"], formatting.unit_word("weight", units)
    if kind == "band":
        return "Most reps: ", formatting.show(record["reps"], "reps"), "reps, most reps"
    if kind == "hold":
        return "Longest hold: ", formatting.show(record["time_s"], "seconds", unit=False), "s, longest hold"
    if kind == "help" and record["weight_kg"] == 0:
        return "Least help: ", "No help", None
    number = formatting.show(abs(record["weight_kg"]), "weight_kg", unit=False, units=units)
    if kind == "help":
        return "Least help: ", number, f"{weight}, least help"
    row = exercise_list.BY_NAME.get(lift)
    each = " each" if row is not None and row.load_type == "per_hand" else ""
    return "Heaviest load: ", number, f"{weight}{each}, heaviest load"


def best_widened(best: dict, units=None) -> bool:
    """Whether a best and the one it beat show widened, together: a pair that prints the same at the shown step
    (D5), judged in the shown unit (decision 10), as lifts.best_text judges it. In kg only an estimated max can: a
    heaviest weight is shown at its stored 2 dp. In lb a heaviest weight can too: 102.06 and 102.05 kg are both
    225 lb."""
    previous, kind = best.get("previous"), best.get("kind")
    if previous is None or (kind != "estimated_max" and (units is None or units.weight != "lb")):
        return False
    quantity = lifts.BEST_QUANTITIES.get(kind, "weight_kg")  # most reps and a hold's seconds are whole: never widen
    return formatting.show(best["value"], quantity, units=units) == formatting.show(previous, quantity, units=units)


# ---------------------------------------------------------------- Goals

def goal_quantity(goal: dict) -> str:
    """The quantity of a goal's start, now and plan figures: the service's own, goals.goal_quantity of the goal's
    kind and unit (section C of the stage 6 contract). Every open goal carries its unit; one the service does not
    know raises, as get_goals does."""
    return goal_rules.goal_quantity(goal.get("kind"), goal.get("unit"))


# A goal card's words (section L, Goals), each keyed by goal_charts' own fields. What the now figure is, by the
# goal's kind and its now_basis: a cardio time names its distance, a measurement its kind's word, lowered.
NOW_WORDS = {
    ("bodyweight", "latest_weigh_in"): "now, the latest weigh-in",
    ("lift", "best_28d"): "now, the best estimated max in 28 days",
    ("lift", "latest"): "now, the latest session's estimated max",
    ("cardio_best", "best_28d"): "now, the best {distance} time in 28 days",
    ("cardio_best", "latest"): "now, the latest {distance} time",
    ("measurement", "latest"): "now, the latest {measurement}",
    ("reps", "best_28d"): "now, the most in one set in 28 days",
    ("reps", "latest"): "now, the most in one set of the latest session",
    ("distance", "best_28d"): "now, the longest session in 28 days",
    ("distance", "latest"): "now, the latest session",
    ("climb", "best_28d"): "now, the hardest done in 28 days",
    ("climb", "latest"): "now, the hardest done on the latest day",
    ("times_weight", "best_28d"): "now, the best estimated max in 28 days over your weight",
    ("times_weight", "latest"): "now, the latest session's estimated max over your weight",
}
# By projection: what each status means. The likely dates stand beside it as a fact (signed_in_web.likely).
STATUS_MEANS = {"reached": "You reached this target.", "on track": "You are likely to reach it by this date.",
                "behind": "You are not likely to reach it by this date.", "not enough data": "It is too early to say when you will reach it."}
# On track says that the target can still be reached by the date. Where the middle of the days given is later than that, or
# no day is given, the page says no more than that.
STILL_MEANS = "You can still reach it by this date."


def now_words(goal: dict, units=None) -> str | None:
    """What a goal's now figure is, in grey words after it: NOW_WORDS by its kind and now_basis. None with nothing
    logged (now_basis null). A cardio time's distance goes through show, in the person's units, a measurement's
    word is kind_word's."""
    words = NOW_WORDS.get((goal.get("kind"), goal.get("now_basis")))
    if words is None:
        return None
    distance = (formatting.show(goal["distance_km"], "km", page=True, units=units)
                if goal.get("distance_km") is not None else "")
    kind = goal.get("measurement_kind")
    return words.format(distance=distance, measurement=measurements.kind_word(kind).lower() if kind else "")


def now_widened(goal: dict, units=None) -> bool:
    """Close-call rule 2 on the page: the now figure widens exactly when plan_line's does, by formatting.widen on
    goal_charts' unrounded latest and should_be_today, judged in the shown unit as plan_line judges it, so the
    card's now and plan_line's print the same figure."""
    latest, should = goal.get("latest"), goal.get("should_be_today")
    return latest is not None and should is not None and formatting.widen([latest, should], goal_quantity(goal),
                                                                          units=units)


def goal_words(goal: dict, units=None) -> dict:
    """One open goal's words and its now figure's widening, from goal_charts' own fields: the now words and what its status
    means. The page builds no comparison and never works out whether the line has ended: vs_plan and line_ended say both."""
    return {"now": now_words(goal, units), "widened": now_widened(goal, units), "means": status_means(goal)}


def status_means(goal: dict) -> str | None:
    """What a goal's tag means, in one line."""
    status, middle = goal.get("status"), goal.get("projected_date")
    if status == "on track" and not (middle and middle <= goal["target_date"]):
        return STILL_MEANS
    if status == "behind" and goal.get("line_ended"):
        return signed_in_web.PAST
    return STATUS_MEANS.get(status)


# The goal path chart's legend (section L, Goals): each item with the key the stylesheet draws for it, named only
# when the chart draws its mark. Actual is a line with two points or more, a ringed dot alone with one.
GOAL_LEGEND = (
    (('<line class="plan" ',), "key line plan", "Plan line"),
    (('<polyline class="series" ',), "key line", "Actual"),
    (('<circle class="dot is-latest" ', '<circle class="dot" '), "key dot-key", "Actual"),
    (('<line class="projection" ',), "key line projection", "Projection"),
    (('<line class="today-line" ',), "key line today", "Today"),
)


# A limit's card: what its tag says, by kept, and the side it is past, in its own words. Never reached, and never behind.
LIMIT_TAGS = {"kept": ("Kept", "tag-good"), "past": ("Not kept", "tag-behind"), "coming": ("On the way", "tag-nodata"),
              "not known": ("Not known", "tag-nodata")}
LIMIT_LEGEND = (
    (('<polyline class="series" ', '<circle class="dot is-latest" '), "key line", "Actual"),
    (('<line class="goal" ',), "key line goal", "Limit"),
)


def limit_words(limit: dict, units=None) -> dict:
    """One card's words for a goal with limits, from goal_charts' own fields (stands is how it stands in one word): the now words, its tag and the tag's class, and
    its line without the label, which is the card's title."""
    tag, tag_class = LIMIT_TAGS[limit["stands"]]
    stands = limit["line"].removeprefix(limit["label"]).lstrip(":. ")
    return {"now": now_words(limit, units), "tag": tag, "tag_class": tag_class, "stands": f"{stands[:1].upper()}{stands[1:]}"}


def limit_chart(limit: dict, today, units=None) -> dict:
    """One limit's chart and its legend, as goal_chart gives a goal's."""
    svg = charts.limit_svg(limit, today, units=units)
    return {"svg": svg, "legend": [(key, words) for marks, key, words in LIMIT_LEGEND if any(m in str(svg) for m in marks)]}


def goal_chart(goal: dict, today, units=None) -> dict:
    """One open goal's path chart and its legend. The chart is charts.goal_svg of goal_charts' own goal, unrounded,
    drawn on the page's one today, in the person's units. Its desc says plan_line word for word and never widens its
    own figures (charts.py). The legend names what the drawing holds, read from the drawing itself: the page decides
    nothing the chart does. No plan (a stand-in read): no chart, no legend."""
    svg = charts.goal_svg(goal, today, units=units)
    drawn, legend = str(svg), []
    for marks, key, words in GOAL_LEGEND:
        if any(m in drawn for m in marks) and words not in (w for _, w in legend):
            legend.append((key, words))
    return {"svg": svg, "legend": legend if drawn else []}


def goal_unit(goal: dict, units=None) -> str:
    """The unit word after a goal's now figure: the person's weight unit for a lift or body weight goal (its stored
    unit stays kg), else the goal's own (cm, bpm)."""
    return goal_rules.unit_word(goal.get("unit"), units)


def goal_from_form(form) -> dict:
    """The new-goal form as set_goal's data: every field the person filled in, as typed. Empty fields
    are left out, so a body weight goal sends no exercise. The service checks everything."""
    data = {}
    for field in GOAL_FIELDS:
        value = str(form.get(field) or "").strip()
        if value:
            data[field] = value
    return data


def goal_kind(value: object) -> str:
    """The kind the Set a goal form shows: set_goal's word for it, from the address or the posted form. A kind the
    page does not know, or none, is Body weight."""
    return value if isinstance(value, str) and value in dict(GOAL_KINDS) else GOAL_KIND_FIRST


def goal_error_words(err: dict, kind: str, measured: str = "", units=None,
                     distance_km: float | None = None) -> str | None:
    """The page's own line for one set_goal refusal, found by its error code and its field, never by its message:
    the kind's own line where the line differs by kind, a measurement's line named for the one chosen, or its
    GOAL_ERROR_UNNAMED line when none is. None for a refusal the table does not know. With weights in lb or
    distances in miles, a line that names the unit is GOAL_ERROR_WORDS_IN's. distance_km: a cardio time goal's
    distance on the form, when set_goal takes it, for the minutes its time takes (goals.time_limits)."""
    key = (err.get("error"), err.get("field"))
    words = GOAL_ERROR_WORDS.get(key)
    for unit in ((units.weight, units.distance) if units is not None else ()):
        shown = GOAL_ERROR_WORDS_IN.get(unit, {}).get(key)
        if isinstance(shown, dict) and isinstance(words, dict):
            words = {**words, **shown}
        elif shown is not None:
            words = shown
    if isinstance(words, dict):
        words = words.get(kind)
    if words is None or "{" not in words:
        return words
    if "{minutes}" in words:
        return words.format(minutes=rules.span(*goal_rules.time_limits(distance_km), "goal_target"))
    if measured not in rules.MEASUREMENTS:
        return GOAL_ERROR_UNNAMED.get(key)
    unit, lo, hi, whole = rules.MEASUREMENTS[measured]
    return words.format(what=measurements.kind_word(measured).lower(), unit=unit,
                        span=rules.span(lo, hi, "goal_target"), whole=", as a whole number" if whole else "")


def typed_distance(typed: dict) -> float | None:
    """The distance typed on the Set a goal form, in km, when set_goal takes it (goals.DISTANCE_KM): distance_km, or
    distance_mi converted. None for none, or for one it refuses: the time's line then says 1 to 600."""
    for field, factor in (("distance_km", 1.0), ("distance_mi", formatting.MI)):
        number = rules.to_float(typed.get(field))
        if number is not None:
            km = number * factor
            lo, hi = goal_rules.DISTANCE_KM
            return km if lo <= km <= hi else None
    return None


def goal_errors(result: dict, kind: str, typed: dict, units=None) -> tuple[dict[str, str], list[str]]:
    """A set_goal refusal on the form of `kind`: ({field: its line}, [the lines at the top of the form]). Each
    problem goes under its own field, by the field it names, when the form draws that field (Where you are now is
    drawn for its own error). A problem about a field the form does not draw, such as the hidden kind, goes at the
    top, and so does one the table does not know, as the one general line. With distances in miles the form draws
    distance_mi, and a refusal that names distance_km (none was sent) goes under it."""
    found = [e for e in result.get("errors") or [] if isinstance(e, dict)] or [result]
    drawn = [form_field(f, units) for f in (*GOAL_KIND_FIELDS[kind], "start_value")]
    under: dict[str, list[str]] = {}
    top: list[str] = []
    for err in found:
        words = goal_error_words(err, kind, typed.get("measurement_kind") or "", units, typed_distance(typed))
        field = form_field(err["field"], units) if err.get("field") == "distance_km" else err.get("field")
        if words is None:
            top.append(GOAL_ERROR_GENERAL)
        elif field in drawn:
            under.setdefault(field, []).append(words)
        else:
            top.append(words)
    return {field: " ".join(dict.fromkeys(lines)) for field, lines in under.items()}, list(dict.fromkeys(top))


def goal_note_codes(warnings) -> list[str]:
    """The codes of a set_goal result's warnings, in GOAL_NOTES order, each once. A warning that a field
    "was ignored" (exercise, measurement_kind, distance_km) is "ignored"."""
    found = set()
    for text in warnings or []:
        text = str(text)
        code = next((c for c, start, _ in GOAL_NOTES if start and text.startswith(start)), None)
        if code is None and "was ignored" in text:
            code = "ignored"
        if code:
            found.add(code)
    return [c for c, _, _ in GOAL_NOTES if c in found]


def goal_notes_shown(value: object) -> list[str]:
    """`notes=a,b` after a save: the page's own text for each known code. Anything else shows nothing."""
    codes = str(value or "").split(",") if isinstance(value, str) and len(value) <= 64 else []
    return [GOAL_NOTE_TEXT[c] for c in dict.fromkeys(codes) if c in GOAL_NOTE_TEXT]


def saved_address(saved: str, result: dict) -> str:
    codes = goal_note_codes(result.get("warnings"))
    return links.page("goals") + f"?saved={saved}" + (f"&notes={','.join(codes)}" if codes else "")


async def exercise_names(kind: str) -> list[str]:
    """Every name of a kind, as the Goals page's form lists them."""
    result = await _db(services.all_exercises, kind)
    return [e["name"] for e in result.get("exercises", [])]


async def goal_reads(user_id: int, units=None) -> dict:
    """The Goals page's one read (hardening D6): goal_charts, the open goals unrounded, worded in units, the
    person's, as get_goals words them, the closed goals as get_goals' include_closed gives them, and the page's one
    date. One read, so one date and one lift history. Its failure comes back as it is."""
    return await _db(services.goal_charts, user_id, units)


async def goals_view(request: Request, user: User, kind: str = GOAL_KIND_FIRST, errors: dict | None = None,
                     loose: list | None = None, typed: dict | None = None, targets_refused: dict | None = None,
                     targets_loose: list | None = None, targets_typed: dict | None = None, add_back: bool | None = None,
                     drawn: dict | None = None, status_code: int = 200) -> Response:
    """The Goals page: a row for each open goal, the amounts of a day and a week with the form that sets them, and the closed
    goals. The Set a goal form is drawn only when it is asked for (?kind=), or came back refused: with `kind`'s fields, each
    line under its field or at the top (loose), and what was typed kept. The amounts' form keeps its own the same way
    (targets_refused, targets_loose, targets_typed, add_back), with what it was first drawn with (drawn)."""
    units = users.units_for(user)
    charted = await goal_reads(user.id, units)
    if failed(charted):
        return not_found_page(request)
    saved = GOAL_SAVED.get(request.query_params.get("saved") or "") if status_code == 200 else None
    notes = goal_notes_shown(request.query_params.get("notes")) if saved else []
    goals, limits, today = [*(charted.get("goals") or []), *(charted.get("undated") or [])], charted.get("limits") or [], date.fromisoformat(charted["today"])
    words = {g["goal_id"]: goal_words(g, units) for g in goals} | {n["goal_id"]: limit_words(n, units) for n in limits}
    trends, held = await _db(services.get_trends, user.id), await _db(_amounts, user.id)
    return page(request, "goals.html", status_code=status_code, notes=notes,
                rows_of=[signed_in_web.goal(g, today, units, words[g["goal_id"]]) for g in goals]
                + [signed_in_web.limit(n, today, units, words[n["goal_id"]]) for n in limits],
                standing=page_glance.standing(goals, limits), wishes=await _db(_wishes, user.id, today), notes_page=links.NOTES_PATH, weight_unit=GOAL_WEIGHT_UNIT,
                amounts=signed_in_web.amounts(held), by_chat=_DAILY_WORDS,
                week=[] if failed(trends) else signed_in_web.week_targets(trends),
                target_card=TARGETS_CARD, targets=targets_typed if targets_typed is not None else target_values(user),
                drawn=targets_drawn(user) if drawn is None else drawn, DRAWN=DRAWN,
                target_errors=targets_refused or {}, targets_loose=targets_loose or [],
                targets_open=bool(targets_refused or targets_loose),
                add_back=bool(user.add_back_exercise_kcal) if add_back is None else add_back,
                asked=status_code == 200 and "kind" in request.query_params or errors is not None or loose is not None,
                sends=choices_of(request)["assistant"] is not None,
                closed=charted.get("closed") or [], errors=errors or {}, loose=loose or [], typed=typed or {},
                saved=saved, kinds=GOAL_KINDS, kind=kind,
                shows_start="start_value" in (errors or {}) or bool((typed or {}).get("start_value")),
                lift_choices=[(n, n) for n in await exercise_names("lift") if set(goal_rules.KINDS[kind].measures)
                              <= set(rules.measures_of(n)) and (kind == "reps" or rules.takes_lift_goal(n))]
                if goal_rules.KINDS[kind].exercise == "lift" else [],  # only the lifts set_goal takes (exercise-list.md, note (bo))
                activity_choices=[(n, n) for n in await cardio_names()]
                if goal_rules.KINDS[kind].exercise == "cardio" else [],
                scale_choices=[(x, x) for x in grades.SCALES] if kind == "climb" else [],
                measurement_choices=[(k, kind_with_unit(k)) for k in GOAL_MEASUREMENTS],
                closed_words=CLOSED_WORDS,
                today=today, zone=user.time_zone)


async def goals_page(request: Request) -> Response:
    """GET: every goal, the form showing the kind ?kind= names. POST: a new goal of the form's kind, through
    set_goal as Claude sets one. A refusal sends the page back with the posted kind and what was typed, at the
    form (its action ends in #set-goal). Every redirect that answers the post ends in GOAL_POST_LANDS."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in") + (GOAL_POST_LANDS if request.method == "POST" else ""))
    if request.method != "POST":  # HEAD too: only a POST writes
        return await goals_view(request, user, kind=goal_kind(request.query_params.get("kind")))
    form = await posted_form(request)  # the Notes' line breaks as LF
    result = await write(user, "set_goal", services.set_goal, user.id, goal_from_form(form), "web")
    if "too_many_writes" in codes(result):
        return too_many(request, result)
    if failed(result):
        typed = {f: str(form.get(f) or "") for f in GOAL_FIELDS}
        kind = goal_kind(typed["kind"])
        errors, loose = goal_errors(result, kind, typed, users.units_for(user))
        return await goals_view(request, user, kind=kind, errors=errors, loose=loose, typed=typed, status_code=400)
    return redirect(saved_address("goal", result) + GOAL_POST_LANDS)


async def goal_status_now(user_id: int, goal_id: str) -> str | None:
    """The status one goal of this person has now, read by its id through get_entry: one owned row, its id parsed as
    set_goal parses it. "open", "hit" or "dropped"; None for no goal of theirs by that id, or a failed read (the
    write then goes ahead, and set_goal answers it)."""
    found = await _db(services.get_entry, user_id, "goal", goal_id)
    if failed(found):
        return None
    return (found.get("entry") or {}).get("status")


async def goal_status_page(request: Request) -> Response:
    """POST from Goals: Hit, Drop or Reopen one goal, through set_goal with its id and the status."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    form = await request.form()
    status = str(form.get("status") or "")
    goal_id = request.path_params["goal_id"]
    data = {"goal_id": goal_id, "status": status, "revision": sent_revision(form)}  # as Goals drew it
    # A goal set to the status it already has: nothing to change, so nothing is written and the page says nothing
    # was saved. set_goal answers such a post as a success, so the web reads the status first.
    if status and await goal_status_now(user.id, goal_id) == status:
        return redirect(marked(links.page("goals"), *UNCHANGED))
    result = await write(user, "set_goal", services.set_goal, user.id, data, "web")
    if "stale_revision" in codes(result):
        return changed_page(request, "goal", "Goals")
    if "too_many_writes" in codes(result):
        return too_many(request, result)
    if "not_found" in codes(result):
        return not_found_page(request)
    if "too_many_goals" in codes(result):  # D37: a reopen past the cap on open goals, in the Goals page's own line
        return message(request, "Not changed", GOAL_ERROR_WORDS[("too_many_goals", None)], status_code=400)
    if failed(result):
        return message(request, "Not changed", "That goal was not changed.",
                       "Go back to Goals and use Hit, Drop or Reopen.", status_code=400)
    return redirect(saved_address(status, result))


# ---------------------------------------------------------------- Settings: export, delete

def export_zip(files: dict) -> bytes:
    """The CSV texts as one zip, built in memory. Each file keeps only its own name."""
    buffer = io.BytesIO()
    _zip_files(files, buffer)
    return buffer.getvalue()


def _zip_files(files: dict, target) -> None:
    """The CSV texts as one zip written to target, a path or a binary file. Each file keeps only its own name."""
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in files.items():
            archive.writestr(PurePosixPath(str(name).replace("\\", "/")).name or "file.txt", text)


# D11: the export's zip is written into a folder of the app's own and sent from there. The file is removed when the
# sending ends, fails or the reader goes away, and on every other path after it is made; anything left in the folder
# is removed at start (clear_exports). Only the server's own user can read the folder (0700, set each time) and its
# files (each made new with 0600), where the platform has modes.
EXPORT_DIR = Path(tempfile.gettempdir()) / "spotter-exports"
EXPORT_CHUNK = 64 * 1024  # bytes read from the file and sent at a time
EXPORT_DIR_MODE, EXPORT_FILE_MODE = 0o700, 0o600


def export_dir() -> Path:
    """The one export folder, made if missing, its mode set to EXPORT_DIR_MODE each time: a folder made earlier with
    another mode is narrowed."""
    EXPORT_DIR.mkdir(mode=EXPORT_DIR_MODE, parents=True, exist_ok=True)
    os.chmod(EXPORT_DIR, EXPORT_DIR_MODE)
    return EXPORT_DIR


def clear_exports() -> None:
    """At start: the folder made private, and every file a process that stopped mid-send left in it removed."""
    with contextlib.suppress(OSError):
        export_dir()
    if EXPORT_DIR.is_dir():
        for left in EXPORT_DIR.iterdir():
            with contextlib.suppress(OSError):
                left.unlink()


def new_export_file() -> Path:
    """A new, empty file in the export folder, made with EXPORT_FILE_MODE, never one that is there already."""
    path = export_dir() / f"{secrets.token_hex(16)}.zip"
    os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), EXPORT_FILE_MODE))
    return path


def export_size(path: Path) -> int:
    return os.stat(path).st_size


def _remove(path: Path) -> None:
    with contextlib.suppress(OSError):
        path.unlink()


class ExportFile(StreamingResponse):
    """D11: the zip sent from disk EXPORT_CHUNK bytes at a time, then removed however the sending ends."""

    def __init__(self, path: Path, **kwargs) -> None:
        self.path = path
        super().__init__(self._chunks(), **kwargs)

    async def _chunks(self):
        with open(self.path, "rb") as file:
            while chunk := await run_in_threadpool(file.read, EXPORT_CHUNK):
                yield chunk

    async def __call__(self, scope, receive, send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            with contextlib.suppress(Exception):
                await self.body_iterator.aclose()  # the file closed first: Windows cannot remove an open file
            _remove(self.path)


async def export_page(request: Request) -> Response:
    """POST from Settings: everything the person owns, as a zip of CSVs (decision 10). A read: nothing changes.
    D11: the zip is written to a new file of the export folder as the rows are read (export_service.SINK), then sent
    from disk (ExportFile); the file is removed on every path once it is made."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    form = await request.form()
    asked = {"notes": True} if form.get("include_notes") == "yes" else {}  # Include my private notes, ticked
    name = f"spotter-export-{users.today_for(user).isoformat()}.zip"
    path = await run_in_threadpool(new_export_file)
    try:  # from here the file is removed on every path but the one that hands it to ExportFile, which removes it
        # export_data writes the zip there as it reads: the worker thread runs in a copy of this context.
        sink = export_service.SINK.set(path)
        try:
            result = await _db(partial(services.export_data, user.id, **asked))
            if not failed(result) and "files" in result:  # an answer of texts: written to the same file
                await run_in_threadpool(_zip_files, result["files"], path)
        finally:
            export_service.SINK.reset(sink)
        if failed(result):
            _remove(path)
            return message(request, "Not exported", "Spotter could not put your data together this time.",
                           "Go back to Settings and try again.", status_code=500)
        size = await run_in_threadpool(export_size, path)
        return ExportFile(path, media_type="application/zip", headers={
            "Content-Disposition": f'attachment; filename="{name}"', "Content-Length": str(size)})
    except BaseException:
        _remove(path)
        raise


EXTRA_DELETE_LABELS = {
    "weight_revision": "Weigh-in revisions", "measurement_revision": "Measurement revisions",
    "weight_proposal": "Pending approvals", "fitness_receipt": "Write receipts",
    "activity_climb": "Climbs", "day_fact": "What you said of a day, events and numbers",
    # The activity, food and plan stores: what is no kind of its own.
    "fitness_revision": "Activity, food and plan revisions", "plan_change": "Goal and program changes",
    "memory_note": "Saved notes", "memory_revision": "Note revisions", "memory_choice": "Memory choices",
    "person_order": "The order of your goals and notes",
}


def _delete_labels() -> dict[str, str]:
    """{table: what the delete page calls its rows}."""
    return {model.__tablename__: label for model, label in DELETE_COUNTS} | EXTRA_DELETE_LABELS


def _delete_counts(user_id: int) -> list[tuple[str, int]]:
    """(what, how many) of everything Delete my account removes, deleted rows included, each under its label
    (_delete_labels). A read only."""
    with db.new_session() as s:
        extra = account_checks._extra_counts(s, user_id, closure=True)
        extra.pop(fitness_store.parts.name, None)  # a session's sets go with it
        labels = _delete_labels()
        counts = {label: 0 for _, label in DELETE_COUNTS}  # listed first, and with none too
        counts |= {labels[name]: count for name, count in extra.items()}
        # An amount to keep to each day is no goal, though it is a row beside them: it has a line of its own.
        goals = s.scalar(select(func.count()).select_from(fitness_store.PlanGoal).where(*fitness_store.goals_of(user_id)))
        kept, counts[labels[fitness_store.PlanGoal.__tablename__]] = extra.get(fitness_store.PlanGoal.__tablename__, 0), goals
        return list((counts | ({f"Amounts of {HI_KEEPS['day_words']}": kept - goals} if kept > goals else {})).items())


# Delete my account when a fault stops it, and every page of an account marked for delete (consent-and-policy.md,
# appendix D): the fixed words.
NOT_FINISHED_TITLE = "Not finished"
NOT_FINISHED_YET = ("Not finished yet. Your account is closed to every use now, and Spotter finishes deleting it at its "
                    "next try.")


# D27: while this account's delete runs in this process, a second press, the delete gate and a sign-in get these words.
BEING_DELETED = ("Being deleted", "Your account is being deleted now.",
                 "Nothing more to do here. Once it is done, everything you logged is gone.")


def being_deleted_page(request: Request, sign_out: bool = True) -> Response:
    """D27: 409 with BEING_DELETED and Home. Nothing runs. Sign out in the card where there is a session to end;
    sign_out False at a sign-in, which has ended the session already."""
    return message(request, *BEING_DELETED, status_code=409, home_only=True, sign_out=sign_out)


def not_finished_page(request: Request, status_code: int) -> Response:
    """The fixed words of a delete that has not finished. The one link is Home: every signed-in page refuses the
    account until the delete finishes. To a person still signed in, Sign out in the card (sign-out is behind no
    gate)."""
    return message(request, NOT_FINISHED_TITLE, NOT_FINISHED_YET, status_code=status_code, home_only=True,
                   sign_out=True)


async def delete_account_page(request: Request) -> Response:
    """GET: what goes. POST (consent-and-policy.md, decision 18): the mark first (delete_started_at, committed), so
    the account is refused everywhere from then on; then the sign-in at the provider; then every row here through
    delete_account, in one transaction; then the session. A fault after the mark leaves it set and answers the fixed
    words: the delete is finished at the next start, the daily clean-up or the person's next sign-in
    (account.finish_deletes). A marked account never reaches this page: delete_gated answers first.

    D27: the delete hold is test-and-set. A second press while the first runs, before its mark, gets Being deleted
    (409) and leaves the first press's hold alone; after the mark, delete_gated answers it the same way. A press that
    meets a sign-in's claim waits for it (press_hold), then deletes; past the pool's wait it gets the Busy page (503)
    and nothing ran.

    D31: a sign-in older than FRESH_SIGN_IN_SECONDS is sent to sign in again, when the page is opened and when it is
    posted, after the hold's answers (D27), so a second press is told Being deleted whatever its sign-in's age, and
    inside the press's hold, so every way out lets it go."""
    user = await current_user(request)
    if user is None:
        return redirect(links.page("sign_in"))
    if request.method != "POST":  # HEAD too: only a POST deletes
        if account_checks.deleting_now(user.id):  # D27: the hold before the fresh sign-in check
            return being_deleted_page(request)
        if (stale := stale_sign_in(request, "/settings/delete", "delete")) is not None:
            return stale
        return page(request, "delete_account.html", counts=await _db(_delete_counts, user.id),
                    settings_href=page_path("settings"))
    first = await press_hold(user.id)  # no retry runs this delete under the page's own steps
    if first is None:  # D27: a sign-in's claim held it through the pool's wait: nothing ran
        return busy_page(request)
    if not first:  # D27: another press, the retry or a sign-in finishing a delete holds it now: that block keeps it
        return being_deleted_page(request)
    try:
        if (stale := stale_sign_in(request, "/settings/delete", "delete")) is not None:
            return stale  # D31: nothing marked; the finally lets the hold go
        if failed(await _db(account_checks.mark_delete, user.id)):  # the row went between the read and the mark
            return redirect(links.page("sign_in"))
        try:
            await web_auth.delete_identity(user.subject)
        except Exception:  # web_auth has logged the reason by type
            return not_finished_page(request, 502)
        try:
            # apart: it removes the account's row, which a kept answer would hang on.
            result = await write(user, "delete_account", services.delete_account, user.id, apart=True)
        except Exception as exc:  # the database or a bug: the sign-in is gone, the rows are not
            log.warning("Web delete_account failed after the sign-in was deleted: %s", type(exc).__name__)
            result = None
    finally:
        account_checks.let_go(user.id)  # only this press took it
    if result is None or failed(result):
        return not_finished_page(request, 500)
    request.session.clear()  # as sign-out does; there is no provider sign-out: the provider user is gone
    request.state.user = None
    return message(request, "Your account is deleted", "Everything you logged here is deleted, and so is your sign-in.",
                   "Signing in again starts a new, empty account.")


async def press_hold(user_id: int, sign_in: bool = False) -> bool | None:
    """D27: a Delete press's try at the account's hold (a sign-in's claim with sign_in), as account.take_hold answers:
    True taken (the caller lets it go with account.let_go), False a delete holds it. A sign-in's claim is waited for
    on the event loop, looked at again every common.SLOT_POLL up to the pool's wait (db.POOL_TIMEOUT); None when it
    still held it then."""
    until = time.monotonic() + db.POOL_TIMEOUT
    while (first := account_checks.take_hold(user_id, sign_in)) is None and time.monotonic() < until:
        await anyio.sleep(common.SLOT_POLL)
    return first


async def sign_in_claim(user_id: int) -> dict:
    """D27 with D2: a sign-in's one claim on the account, as account.finish_at_sign_in answers. The claim is taken on
    the event loop, and another sign-in's claim waited for there as a press waits (press_hold), so no worker thread is
    held while it waits: past the pool's wait BUSY, a delete holding it HELD, both with no worker run. Taken, it is
    handed to finish_at_sign_in in the worker thread, which reads the row again under it and lets it go; a claim no
    worker took over is taken back and let go here (account.took_back), in one step against the worker's take-over, so
    a worker that starts after this request ended (a native cancel returns at once) finds it gone and does nothing."""
    first = await press_hold(user_id, sign_in=True)
    if first is None:
        return account_checks.BUSY
    if not first:
        return account_checks.HELD
    handed = [user_id]
    token = account_checks.CLAIMED_FOR_SIGN_IN.set(handed)
    try:
        return await _db(account_checks.finish_at_sign_in, user_id)
    finally:
        account_checks.CLAIMED_FOR_SIGN_IN.reset(token)
        if account_checks.took_back(user_id, handed):  # never taken over: the worker did not run, or not yet
            account_checks.let_go(user_id)


# D6: Delete my account's own post sets the mark, so its gate's "no delete started" is not checked again for its writes.
delete_account_page.marks_delete = True


async def placeholder(request: Request) -> Response:
    """A page that is not built yet. Never repeats any part of the address."""
    if await current_user(request) is None:
        return redirect(links.page("sign_in"))
    return message(request, "Not built yet", "This page is not built yet. What you logged is saved.",
                   "Meanwhile, ask your assistant to read your numbers back.")


# ---------------------------------------------------------------- the owner's accounts (contract owner-accounts.md)

# The links under each owner page's heading (owner-pages.md, the pages' words): (the words, the page).
OWNER_LINKS = (("Accounts", "/owner/accounts"), ("Calls", "/owner/calls"), ("Feedback", "/owner/feedback"))


def owner_signed_in(user: User | None) -> bool:
    """True when the signed-in row's subject is OWNER_USER_ID (decision 3). Unset, nobody is. Every owner page checks
    it first (owner-pages.md)."""
    owner = get_settings().owner_user_id
    return bool(owner) and user is not None and user.subject == owner


# The one line the page shows after its form: the redirect's mark -> the words. Never the address's own text.
OWNER_DONE = {
    "suspended": "Account suspended.",
    "lifted": "Suspension lifted.",
    "already_suspended": "That account is already suspended, so nothing changed.",
    "already_active": "That account is not suspended, so nothing changed.",
    "no_reason": f"Nothing changed. A reason is at most {owner_service.REASON_MAX} characters, and a suspend needs "
                 "one.",
    "owner_account": "Nothing changed. Your own account cannot be suspended.",
    "not_found": "Nothing changed. No account has that id.",
    "invalid": "Nothing changed. Check the form and try again.",
    "stale": "Nothing changed. That account was suspended or lifted after this page was drawn. Check it below.",
}
OWNER_DONE_OK = ("suspended", "lifted")  # the two that changed something; the rest are drawn as a refusal
OWNER_FORM_FIELDS = ("account_id", "action", "reason", "drawn")


async def owner_accounts_page(request: Request) -> Response:
    """GET: the newest accounts (owner_service.ACCOUNTS_SHOWN), with what each has logged and its status (decisions 1
    and 5), its dates in the owner's own time zone, and the record; the totals count every account. ?account=N: that
    account alone, with its form (D30). Each form carries drawn (D29). Anyone but the owner, signed in or not, gets the
    one 404, which never says the page is here (decision 3)."""
    user = await current_user(request)
    if not owner_signed_in(user):
        return not_found_page(request)
    if (stale := stale_sign_in(request, "/owner/accounts", "owner accounts")) is not None:  # D31
        return stale
    one = address_id(request, "account")
    found, mark = await _db(services.owner_accounts, one), request.query_params.get("saved", "")
    from app.services import import_shapes

    # Stage 9, P5: the file shapes the import page did not recognise, brought by 3 accounts or more; none on the page of
    # one account
    shapes = await _db(import_shapes.listing) if one is None else None
    return page(request, "owner_accounts.html", **found, one=one, zone=user.time_zone, owner_id=user.id,
                done=OWNER_DONE.get(mark), done_ok=mark in OWNER_DONE_OK, reason_max=owner_service.REASON_MAX,
                actions=OWNER_ACTION_WORDS, owner_links=OWNER_LINKS, owner_here=OWNER_LINKS[0][1], shapes=shapes,
                shape_accounts=import_shapes.THRESHOLD)


# A record row's action, in the page's words: models.OWNER_RECORDS (security part 2, D35 adds the last two).
OWNER_ACTION_WORDS = {owner_service.SUSPEND: "Suspended", owner_service.LIFT: "Lifted", "close": "Closed",
                      feedback_service.DELETED_NOTE: "Note deleted"}


def owner_outcome(result: dict) -> str:
    """The mark of a suspend or lift's answer: a key of OWNER_DONE."""
    if not failed(result):
        if result.get("stale"):
            return "stale"
        if result["changed"]:
            return "suspended" if result["status"] == owner_service.SUSPENDED else "lifted"
        return "already_suspended" if result["status"] == owner_service.SUSPENDED else "already_active"
    found = codes(result)
    if "reason" in {e.get("field") for e in result.get("errors") or [result]}:
        return "no_reason"
    return next((code for code in ("owner_account", "not_found") if code in found), "invalid")


async def owner_status_page(request: Request) -> Response:
    """POST: the owner's suspend or lift of one account (decisions 2, 9 to 12 and 22), then back to the page with a
    one-line outcome. CSRF-checked as every form is, and owner only by decision 3: anyone else gets the 404 and
    nothing changes. It does not go through write(): its one trace is the owner_action row. D30: a form drawn on
    ?account=N carries one=N and comes back to ?account=N; anything else comes back to the page with no number."""
    user = await current_user(request)
    if not owner_signed_in(user):
        return not_found_page(request)
    if (stale := stale_sign_in(request, "/owner/accounts", "owner suspend or lift")) is not None:  # D31
        return stale
    form = await request.form()
    result = await _db(services.set_account_status, user, {name: form.get(name) for name in OWNER_FORM_FIELDS})
    one = common.entry_id(form.get("one"))
    back = OWNER_PAGES[0][0] if one is None else marked(OWNER_PAGES[0][0], "account", str(one))
    return redirect(marked(back, "saved", owner_outcome(result)))


# ---------------------------------------------------------------- the owner's calls and feedback (owner-pages.md)

# A call's outcome (calllog.outcome), in the calls table's words. None: still running, or the process stopped under it.
OWNER_OUTCOME_WORDS = {"read": "Read", "written": "Written", "duplicate": "Duplicate", "preview": "Preview",
                       "repeat": "Repeat", "refused": "Refused", "failed": "Failed", None: "Not finished"}
# The one line the feedback page shows after a delete: the redirect's mark -> the words.
FEEDBACK_DONE = {"deleted": "Note deleted.", "gone": "That note was already gone, so nothing changed."}


def address_id(request: Request, name: str) -> int | None:
    """An address value as an id: a whole number common.entry_id takes. Anything else is taken as left out (None)."""
    value = request.query_params.get(name)
    return None if value is None else common.entry_id(value)


async def owner_calls_page(request: Request) -> Response:
    """GET: the call log, in the service's default window (owner_service.HOURS). With no address value, one line per
    account with calls and the line for the calls with no account; ?account=ID, that account's calls; ?no_account=1,
    the calls with no account, which goes first, as the service orders them. Up to owner_service.LIMIT's highest.
    Anyone but the owner gets the one 404. It writes nothing: no call-log row."""
    user = await current_user(request)
    if not owner_signed_in(user):
        return not_found_page(request)
    if (stale := stale_sign_in(request, "/owner/calls", "owner calls")) is not None:  # D31
        return stale
    account_id, no_account = address_id(request, "account"), address_id(request, "no_account") is not None
    sent = {"limit": owner_service.LIMIT[1]}
    if no_account:
        sent["no_account"] = True
    elif account_id is not None:
        sent["account_id"] = account_id
    found = await _db(services.owner_calls, sent)
    view = "no_account" if no_account else "lines" if account_id is None else "account"
    apps = await _db(owner_service.calls_by_app) if view == "lines" else []
    return page(request, "owner_calls.html", **found, apps=apps, view=view, account_id=account_id, zone=user.time_zone,
                outcomes=OWNER_OUTCOME_WORDS, owner_links=OWNER_LINKS, owner_here=OWNER_LINKS[1][1])


async def owner_feedback_page(request: Request) -> Response:
    """GET: the newest notes (feedback_service.LIMIT_SHOWN's highest), or one account's with ?account=ID, each with
    the calls around it. ?confirm=ID draws that note alone with the confirm step, when it is among them; otherwise the
    list. Anyone but the owner gets the one 404. It writes nothing."""
    user = await current_user(request)
    if not owner_signed_in(user):
        return not_found_page(request)
    if (stale := stale_sign_in(request, "/owner/feedback", "owner feedback")) is not None:  # D31
        return stale
    account_id = address_id(request, "account")
    sent = {"limit": feedback_service.LIMIT_SHOWN[1]}
    if account_id is not None:
        sent["account_id"] = account_id
    found, mark = await _db(services.owner_feedback, sent), request.query_params.get("saved", "")
    asked = address_id(request, "confirm")
    confirm = next((note for note in found["notes"] if note["id"] == asked), None)
    return page(request, "owner_feedback.html", total=found["total"], notes=found["notes"], confirm=confirm,
                account_id=account_id, zone=user.time_zone, done=FEEDBACK_DONE.get(mark), outcomes=OWNER_OUTCOME_WORDS,
                owner_links=OWNER_LINKS, owner_here=OWNER_LINKS[2][1])


async def owner_feedback_delete_page(request: Request) -> Response:
    """POST: the owner's delete of one note for good, from the confirm step. The owner check first: anyone else gets
    the 404 and nothing is deleted. CSRF-checked as every form is; no key, and no trace (owner-pages.md C4). An id that
    is no note, or not a whole number, deletes nothing: the page says the note was already gone. A note deleted leaves
    one row on the owner's record (security part 2, D35), written after the fresh sign-in check, with the delete."""
    user = await current_user(request)
    if not owner_signed_in(user):
        return not_found_page(request)
    if (stale := stale_sign_in(request, "/owner/feedback", "owner feedback delete")) is not None:  # D31
        return stale
    form = await request.form()
    note_id = common.entry_id(form.get("ids"))
    deleted = []
    if note_id is not None:
        # D35: the delete leaves one record row a note, with the owner's account on it
        deleted = (await _db(services.owner_delete_feedback, {"ids": [note_id]}, user.id))["deleted"]
    return redirect(marked(OWNER_LINKS[2][1], "saved", "deleted" if deleted else "gone"))


# ---------------------------------------------------------------- a suspended account (owner-accounts.md)

# The take-backs' saved lines the suspended page draws: a take-back lands on Settings, which a suspended person gets as
# this page (D28).
SUSPENDED_SAVED = ("stop_assistant", "stop_health")


async def suspended_page(request: Request, user: User, error: str | None = None, status_code: int = 403) -> Response:
    """The one page a suspended person gets for every gated page (decision 15): 403, with Export, the two take-backs
    (D28: Stop sending to my assistant while box 3 is given, Stop keeping my health data while box 2 is given or
    anything it erases is there), a link to Delete my account, and Sign out. A take-back's saved line, or error (a
    failed or skipped erase, D7) with its own status. The owner's reason is never shown (decision 18). No time zone
    form (page())."""
    given = choices_of(request)
    mark = request.query_params.get("saved")
    return page(request, "suspended.html", status_code=status_code,
                saved_words=SETTINGS_SAVED[mark] if mark in SUSPENDED_SAVED else None, choices_error=error,
                stop_assistant=given["assistant"] is not None,
                health_held=given["health"] is not None or await _db(holds_health_data, user.id))


def status_gated(endpoint):
    """The endpoint behind the status: a signed-in person whose row is suspended gets the suspended page, and the
    endpoint never runs. Anyone else goes straight through (decision 17: read from the row on every request)."""
    async def run(request: Request) -> Response:
        user = await current_user(request)
        if user is not None and user.status == owner_service.SUSPENDED:
            return await suspended_page(request, user)
        return await endpoint(request)

    return kept_needs(run, endpoint, active=True)


# ---------------------------------------------------------------- routes

def _off(reason: str):
    async def off(request: Request) -> Response:
        return not_set_up(request, reason)

    return off


# A refused targets or switch post leaves its own address in the bar. A GET of it goes to that card, on Goals or Settings,
# which signs a signed-out visitor in first: (the address, its card's kind in SETTINGS_CARDS).
CARD_ADDRESSES = (("/settings/targets", "targets"), ("/settings/claude-can", "claude_can"),
                  ("/settings/delete-confirm", "delete_in_chat"))


def to_card(kind: str):
    async def back(request: Request) -> Response:
        page_name, card = ("goals", TARGETS_CARD) if kind == "targets" else ("settings", SETTINGS_CARDS[kind])
        return redirect(f"{links.page(page_name)}#{card}")

    return back


# ---------------------------------------------------------------- the page a link draws

async def draw_view(request: Request, user: User, ask: pieces.Ask, today: date) -> Response:
    """The page of what a link asks for, view_web's: a person every gate has let through, and a link that was read. today is
    the person's own as the link was read on it; the page says the day its record was read. next_path: the zone form brings
    a person with no zone back to the whole link."""
    from app import view_web

    shown = await _db(view_web.view, user.id, ask)
    if "error" in shown:  # the account went between the two
        return message(request, "Nothing to show", shown["message"], shown["fix"], status_code=404)
    return page(request, "view.html", page_class="view", strip=day_strip(request.query_params), next_path=view_path(ask),
                **shown)


async def view_page(request: Request) -> Response:
    """/view: the person's own record, as the link asks. Signed out: to the sign-in page, which carries the link on. The
    link is read again here with the person's own today, which nobody knew before the sign-in. One that cannot be read
    says so, 404, and never draws today in its place."""
    user = await current_user(request)
    sent = f"{links.VIEW_PATH}?{request.scope['query_string'].decode('latin-1')}"
    if user is None:
        return to_sign_in(sent)
    today = users.today_for(user)
    ask = read_view(sent, today)
    if ask is None:
        return message(request, "This link cannot be read", "It names nothing Spotter can show.",
                       "Go to Today and start from there.", status_code=404)
    return await draw_view(request, user, ask, today)


# The page of the record and its form, as PAGES' rows: apart, because robots.txt lists /view last (closed_paths).
VIEW_PAGES = [(links.VIEW_PATH, view_page, ["GET"]), ("/day/{date}/sets", answer_sets, ["POST"])]


# Every signed-in page: (path, endpoint, methods). Each one redirects a signed-out visitor to sign-in.
PAGES = [
    ("/settings", settings_page, ["GET", "POST"]),
    ("/settings/claude-can", claude_can_page, ["POST"]),
    ("/settings/delete-confirm", delete_in_chat_page, ["POST"]),  # BACKLOG DELETE-LINK
    ("/today", today_page, ["GET"]),
    ("/day/{date}", day_page, ["GET"]),
    ("/day/{date}/weigh-in", log_weigh_in, ["POST"]),
    ("/day/{date}/measurement", log_measurement, ["POST"]),
    ("/day/{date}/food", log_food_page, ["POST"]),
    ("/day/{date}/cardio", log_cardio_page, ["POST"]),
    ("/foods", foods_page, ["GET", "POST"]),
    ("/foods/{food_id}/edit", food_edit_page, ["GET", "POST"]),
    ("/foods/{food_id}/delete", food_delete_page, ["POST"]),
    ("/foods/{food_id}/restore", food_restore_page, ["POST"]),
    ("/routines", routines_page, ["GET"]),
    ("/routines/{routine_id}/delete", routine_delete_page, ["POST"]),
    ("/routines/{routine_id}/restore", routine_restore_page, ["POST"]),
    ("/routines/program/{program_id}/delete", program_delete_page, ["POST"]),  # routines-and-programs.md decision 19
    ("/routines/program/{program_id}/restore", program_restore_page, ["POST"]),
    ("/settings/targets", targets_page, ["POST"]),
    ("/entries/{kind}/{entry_id}/edit", edit_page, ["GET", "POST"]),
    ("/entries/food_entry/{entry_id}/confirm", confirm_page, ["POST"]),
    ("/entries/{kind}/{entry_id}/delete", delete_page, ["POST"]),
    ("/entries/{kind}/{entry_id}/delete", delete_entry_page, ["GET"]),  # BACKLOG DELETE-LINK: the link's page
    ("/entries/{kind}/{entry_id}/restore", restore_page, ["POST"]),
    ("/progress", progress_page, ["GET"]),
    ("/progress/{lift}", progress_lift_page, ["GET"]),
    ("/goals", goals_page, ["GET", "POST"]),
    ("/goals/{goal_id}/status", goal_status_page, ["POST"]),
    ("/settings/export", export_page, ["POST"]),
    ("/settings/stop-assistant", stop_assistant_page, ["POST"]),  # consent-and-policy.md, the route table
    ("/settings/stop-health", stop_health_page, ["GET", "POST"]),
    ("/settings/delete", delete_account_page, ["GET", "POST"]),
]

# The owner's pages (owner-accounts.md decision 4, owner-pages.md): not in PAGES, which is every person's page, and
# named by no link a person or an assistant is sent from: only each other. routes() puts their rows straight after
# PAGES', behind the page limit and box 1, and off when web sign-in is not set up. Each GET row is GET alone and each
# POST row POST alone, so a HEAD never reaches a write.
OWNER_PAGES = [
    ("/owner/accounts", owner_accounts_page, ["GET"]),
    ("/owner/accounts/status", owner_status_page, ["POST"]),
    ("/owner/calls", owner_calls_page, ["GET"]),
    ("/owner/feedback", owner_feedback_page, ["GET"]),
    ("/owner/feedback/delete", owner_feedback_delete_page, ["POST"]),
]
# The rows of PAGES a suspended person keeps (decision 16): what Settings promises everyone, and the two take-backs
# (security part 2, D28).
TAB_ENDPOINTS = (day_page, progress_page, goals_page, settings_page)  # what an open tab may ask for ahead (page_limited)
OPEN_WHEN_SUSPENDED = (export_page, delete_account_page, stop_assistant_page, stop_health_page)


def owner_gated(endpoint):
    """D31: an owner route's first check, before the mark and the consent gates: anyone but the owner, signed in or
    not, gets the one 404 (owner-accounts.md, decision 3), whatever their boxes or their account's state. The owner
    goes on to those gates, then to the route, which asks for a fresh sign-in."""
    async def run(request: Request) -> Response:
        if not owner_signed_in(await current_user(request)):
            return not_found_page(request)
        return await endpoint(request)

    return kept_needs(run, endpoint)


def delete_gated(endpoint):
    """The endpoint behind the mark (consent-and-policy.md, decision 18): a signed-in person whose row is marked for
    delete gets the fixed words, 403, and the endpoint never runs, export and delete included. Before every other
    gate. Anyone else goes straight through. D27: while the account's delete runs in this process, Being deleted
    (409) in place of the fixed words."""
    async def run(request: Request) -> Response:
        user = await current_user(request)
        if user is not None and user.delete_started_at is not None:
            if account_checks.deleting_now(user.id):
                return being_deleted_page(request)
            return not_finished_page(request, 403)
        return await endpoint(request)

    # The delete's own write is the one that set the mark (marks_delete): it is not refused by its own doing.
    origin = getattr(endpoint, "origin", endpoint)
    return kept_needs(run, endpoint, no_delete=not getattr(origin, "marks_delete", False))


# The person's choices (consent-and-policy.md, the route table's gates). With no box 1 at the current version, only
# these rows of PAGES open (and /consent and sign out, outside PAGES); every other row sends to /consent.
OPEN_WITHOUT_TERMS = (export_page, delete_account_page)
# With box 1 and no box 2: Settings restricted (its GET only), export, delete and both take-backs.
OPEN_WITHOUT_HEALTH = (settings_page, export_page, delete_account_page, stop_assistant_page, stop_health_page)


def consent_gated(endpoint, terms_only: bool = False):
    """The endpoint behind the person's choices, read on every request (current_user): no box 1, the rows of
    OPEN_WITHOUT_TERMS only; box 1 and no box 2, the rows of OPEN_WITHOUT_HEALTH only, Settings by GET; every other
    row goes to /consent with a 303. terms_only (the owner's pages): box 1 is enough. Anyone signed out goes straight
    through, to the endpoint's own sign-in redirect."""
    async def run(request: Request) -> Response:
        user = await current_user(request)
        if user is not None:
            given = choices_of(request)
            if given["terms"] is None:
                if endpoint not in OPEN_WITHOUT_TERMS:
                    return redirect(links.page("consent"))
            elif given["health"] is None and not terms_only:
                if endpoint not in OPEN_WITHOUT_HEALTH or (endpoint is settings_page
                                                           and request.method not in csrf.SAFE_METHODS):
                    return redirect(links.page("consent"))
        return await endpoint(request)

    # What this gate requires of a post (D6), from the same lists it reads above.
    if terms_only:
        boxes = consent.BOXES[:1]
    elif endpoint in OPEN_WITHOUT_TERMS:
        boxes = ()
    elif endpoint in OPEN_WITHOUT_HEALTH and endpoint is not settings_page:
        boxes = consent.BOXES[:1]
    else:
        boxes = consent.BOXES[:2]
    return kept_needs(run, endpoint, boxes=boxes) if boxes else kept_needs(run, endpoint)


def policy_gated(endpoint):
    """Refuses a POST while any policy setting is missing (settings.policy_problem), before loading the account,
    touching the session or running the endpoint."""
    async def run(request: Request) -> Response:
        if request.method == "POST" and (reason := get_settings().policy_problem) is not None:
            return not_set_up(request, reason)
        return await endpoint(request)

    return kept_needs(run, endpoint)


def gated(endpoint):
    """A row of PAGES behind the mark, then the status gate unless it is one of OPEN_WHEN_SUSPENDED, then the person's
    choices."""
    chosen = consent_gated(endpoint)
    return delete_gated(chosen if endpoint in OPEN_WHEN_SUSPENDED else status_gated(chosen))


# The posts that take no call slot (D2): the take-backs, the delete, the choices, sign-out, the export (it has its own
# gate) and every owner route (a person who is not the owner keeps getting the 404), so the in-flight limit never
# refuses them. Each stays bounded by its own rules. Compared as the routes table's original endpoints, never a
# wrapped one.
ADMISSION_FREE = (stop_assistant_page, stop_health_page, delete_account_page, consent_page, sign_out, export_page,
                  *(endpoint for _, endpoint, _ in OWNER_PAGES))


def routes(settings: Settings, admission: common.Admission | None = None) -> list[BaseRoute]:
    """The web routes. Each carries its own middleware, so /mcp and /.well-known never see the cookie. admission:
    create_app's one Admission (D1); a route built with none raises when it is asked (guarded)."""
    reason = problem(settings)
    from app.context_web import climbing_page, import_page, notes_page, own_exercises_page, weight_page
    pages = [*PAGES, ("/settings/context", notes_page, ["GET", "POST"]),
             ("/settings/climbing", climbing_page, ["GET", "POST"]),
             ("/settings/import", import_page, ["GET", "POST"]),
             ("/settings/exercises", own_exercises_page, ["GET", "POST"]),
             ("/settings/weigh-in-confirm", weight_page, ["GET", "POST"]), *VIEW_PAGES]
    stack = [Middleware(SecurityHeaders, headers=headers_for(settings)), Middleware(PageErrors)]
    # The three policy pages, straight after /faq, in both arms, never behind the page limit (the route table).
    policies = [("/privacy", privacy_page, ["GET"]), ("/health-data", health_data_page, ["GET"]),
                ("/terms", terms_page, ["GET"])]
    if reason is None:
        stack.append(Middleware(SessionCookie, **session_cookie(settings)))
        loads = PageLoads()  # this app's page-load count: one app a process, so one count
        early = PageLoads()  # and its count of the tabs loaded ahead
        exports = ExportGate()  # and its export count, the same way
        table = [("/", home, ["GET"]),
                 ("/setup", setup_page, ["GET"]),
                 ("/hi", hi_there, ["GET"]),
                 ("/faq", questions_page, ["GET"]),
                 *policies,
                 ("/sign-in", sign_in, ["GET"]),
                 ("/sign-in/go", sign_in_go, ["GET"]),
                 ("/auth/callback", callback, ["GET"]),
                 # The choices: POST refused while policy settings are missing; behind the page limit, mark and status.
                 ("/consent", policy_gated(page_limited(delete_gated(status_gated(consent_page)), loads)),
                  ["GET", "POST"]),
                 ("/sign-out", sign_out, ["POST"])]
        # Each row from here on: (path, handler, methods, the original endpoint, its needs for D6). A row's needs are
        # read off its built handler: what the gates wrapped round it require (kept_needs).
        table = [(*row, consent_page if row[0] == "/consent" else row[1], getattr(row[1], "needs", None))
                 for row in table]
        # The signed-in pages, behind the page limit, the mark and the status gate; the export behind the mark and its
        # own gate instead. The owner's page behind the mark too.
        # D31: the export behind a fresh sign-in, outside its own gate.
        built_pages = [(path, page_limited(delete_gated(fresh_gated(export_gated(endpoint, exports), FRESH_TARGETS[0],
                                                                    "export"))
                                           if endpoint is export_page else gated(endpoint), loads,
                                           early if endpoint in TAB_ENDPOINTS else None), methods, endpoint)
                       for path, endpoint, methods in pages]
        table += [(*row, row[1].needs) for row in built_pages]
        # The owner's routes are out of the re-check (D6): they lock the account acted on, not the owner's. D31: the
        # owner check first, before the mark and the consent gates.
        table += [(path, page_limited(owner_gated(delete_gated(consent_gated(endpoint, terms_only=True))), loads),
                   methods, endpoint, None) for path, endpoint, methods in OWNER_PAGES]
        table += [(path, to_card(kind), ["GET"], None, None) for path, kind in CARD_ADDRESSES]
        table += [(path, page_limited(status_gated(placeholder), loads), ["GET"], placeholder, None)
                  for path in PLACEHOLDERS.values()]
    else:
        off = _off(reason)
        table = [("/", home, ["GET"]),
                 ("/setup", setup_page, ["GET"]),
                 ("/hi", hi_there, ["GET"]),
                 ("/faq", questions_page, ["GET"]),
                 *policies,
                 ("/sign-in", off, ["GET"]),
                 ("/sign-in/go", off, ["GET"]),
                 ("/auth/callback", off, ["GET"]),
                 ("/consent", off, ["GET", "POST"]),
                 ("/sign-out", off, ["POST"])]
        table += [(path, off, methods) for path, _, methods in pages]
        table += [(path, off, methods) for path, _, methods in OWNER_PAGES]
        table += [(path, off, ["GET"]) for path, _ in CARD_ADDRESSES]
        table += [(path, off, ["GET"]) for path in PLACEHOLDERS.values()]
        table = [(*row, off, None) for row in table]

    built: list[BaseRoute] = []
    sends = LargeSends()  # this app's large import sends (P6), one count a process as the export's
    for path, endpoint, methods, original, needs in table:
        handler = endpoint
        if any(m not in csrf.SAFE_METHODS for m in methods):
            # D2: the slot inside the forgery check, only with web sign-in on (the session is there), never for the
            # routes of ADMISSION_FREE.
            inner = admitted(handler) if reason is None and original not in ADMISSION_FREE else handler
            handler = csrf.protect(with_form_key(inner), refuse)
            if reason is None and original is import_page:
                handler = large_send_gated(handler, sends)  # outside the forgery check: nothing parsed before it
        handler = guarded(handler, admission, needs)
        # Outermost, so a database outage while refusing a form is the not-set-up page, not a 500.
        handler = _db_safe(handler)
        handler.needs = needs  # D6: what the route's gates require, for a look from outside (the routes walk)
        built.append(Route(path, handler, methods=methods, middleware=stack))
    static = [Middleware(SecurityHeaders, headers=headers_for(settings, static=True))]
    # The icon at the site's root too, where favicon crawlers look (icon-addresses.md): static's headers, no
    # session, no database, no page limit, in both arms.
    built.append(Route("/favicon.ico", root_favicon, methods=["GET"], middleware=static))
    built.append(Mount("/static", app=Static(directory=str(HERE / "static")), name="static", middleware=static))
    return built


async def root_favicon(request: Request) -> FileResponse:
    """/favicon.ico: the bytes of /static/favicon.ico, with its content type, as StaticFiles sends them."""
    return FileResponse(HERE / "static" / "favicon.ico")


# ---------------------------------------------------------------- the listing: robots.txt and sitemap.xml

# The pages anyone may read with no sign-in, in the sitemap's order. Every crawler may read them, search and AI bots
# alike (the owner's pick, 2026-12-15).
PUBLIC_PAGES = ("/", "/setup", "/hi", "/faq", "/privacy", "/health-data", "/terms")
# The sign-in steps: no page worth listing, and /sign-in/go writes the sign-in state into the session.
SIGN_IN_PATHS = ("/sign-in", "/sign-in/go", "/auth/callback", "/consent", "/sign-out")
SITEMAP_NAMESPACE = "http://www.sitemaps.org/schemas/sitemap/0.9"


def first_part(path: str) -> str:
    """"/day/{date}/food" gives "/day": what a robots.txt line closes, everything under it included."""
    return "/" + path.lstrip("/").split("/", 1)[0]


def closed_paths() -> tuple[str, ...]:
    """What robots.txt disallows, in this order: MCP_PATHS, the sign-in steps, then the first part of every row of
    PAGES, OWNER_PAGES, CARD_ADDRESSES, PLACEHOLDERS and VIEW_PAGES, each once. Read off those lists, so a new
    signed-in page is closed with no edit here."""
    paths = (*MCP_PATHS, *SIGN_IN_PATHS, *(path for path, _, _ in PAGES), *(path for path, _, _ in OWNER_PAGES),
             *(path for path, _ in CARD_ADDRESSES), *PLACEHOLDERS.values(), *(path for path, _, _ in VIEW_PAGES))
    return tuple(dict.fromkeys(first_part(path) for path in paths))


def robots_text(origin: str | None) -> str:
    """robots.txt: one group for every crawler, closing closed_paths(), and the sitemap's address from the site
    address. With no site address there is no sitemap, so no Sitemap line."""
    lines = ["User-agent: *", *(f"Disallow: {path}" for path in closed_paths())]
    if origin is not None:
        lines += ["", f"Sitemap: {origin}/sitemap.xml"]
    return "\n".join(lines) + "\n"


def sitemap_text(origin: str) -> str:
    """sitemap.xml: a sitemaps.org urlset of PUBLIC_PAGES, each as the site address and its path. No lastmod."""
    rows = "".join(f"  <url><loc>{xml_escape(origin + path)}</loc></url>\n" for path in PUBLIC_PAGES)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="{SITEMAP_NAMESPACE}">\n{rows}</urlset>\n'


def listing_routes(settings: Settings) -> list[Route]:
    """/robots.txt always, and /sitemap.xml when there is a site address (without one, the fallback's 404). Both are
    built once from settings.site_origin, never from the request's host. The page header, no session, no database,
    no page limit, in every arm of main.create_app. Not in routes(): its rows are pinned (test_hi_there.py)."""
    origin = settings.site_origin
    header = [Middleware(SecurityHeaders, headers=headers_for(settings))]
    robots = robots_text(origin)

    async def robots_page(request: Request) -> Response:
        return Response(robots, media_type="text/plain")

    built = [Route("/robots.txt", robots_page, methods=["GET"], middleware=header)]
    if origin is not None:
        sitemap = sitemap_text(origin)

        async def sitemap_page(request: Request) -> Response:
            return Response(sitemap, media_type="application/xml")

        built.append(Route("/sitemap.xml", sitemap_page, methods=["GET"], middleware=header))
    return built
