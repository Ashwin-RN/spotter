"""USDA FoodData Central: a food's energy, protein, carbs and fat per 100 g, looked up by name or by id, and cached.

search(query) -> (results [{fdc_id, description, data_type, kcal_per_100g, protein_g_per_100g, carbs_g_per_100g,
                  fat_g_per_100g}], None) or (None, error)
food(fdc_id)  -> ({fdc_id, description, data_type, kcal_per_100g, protein_g_per_100g, carbs_g_per_100g,
                  fat_g_per_100g}, None) or (None, error)

- Off without USDA_API_KEY (config.usda_api_key): every call is usda_off.
- The search is a POST to /foods/search, its query, data types and page size in a JSON body and the
  address the path alone; the food by id is a GET of /food/{id}. Through the standard library (urllib),
  with a 5-second timeout on each try, on the opener from app.auth that refuses every redirect: following
  one would carry the key to another host. The key goes in the X-Api-Key header, never in the address,
  and never into an error, a log line or a result.
- Tries: a try that fails with bad_request, no_answer or a status from 500 to 599 is tried again at
  once, TRIES (3) in all, and none is begun once TRIES_SECONDS (8) have gone since the first began, by
  clock(). Any other reason ends the lookup at its first try.
- Never call these while holding the user lock: a lookup is a network call, and on a cache miss it
  writes the cache in a session of its own. log_food resolves its USDA ids before it locks, and stops
  at the first that fails.
- Data types: Foundation, SR Legacy and Survey (FNDDS). Energy: nutrient 1008 (Energy, kcal), by its
  id or by its number, 208; a food with no kcal value is left out of a search and is an error by id.
- The macros (contract macros-and-asking.md, decision 12), each in g, by id or by number: protein 1003 or 203, fat
  1004 or 204, carbohydrate by difference 1005 or 205, kept at 2 dp as kcal is. A food with energy but no value for
  one keeps null for it: never a fallback to another nutrient.
- Two shared caches, which hold no user id: usda_search (the normalised query -> the fdc ids it found)
  and usda_food (one row per food). A cached answer is used while it is younger than CACHE_DAYS and its
  macros were read (macros_read, set by every store since 0015); an older one, or one cached before 0015, is
  fetched again.
- Every failure is usda_unavailable, with a fix pointing at a saved food or the person's own number. Its
  reason is the last try's, one word of REASONS, from the HTTP status or the kind of failure: it goes to
  the call's row (calllog.note, usda=reason) and picks the message (MESSAGES, else "USDA did not
  answer."). Each failed try is one warning line, its reason and its number. A lookup of more than one
  try, failed or not, notes usda_tries=N beside it: in a call of several lookups, the most any one
  took. Nothing else about a failure is passed on: it could carry the address, the key or the query.
- The cache is best effort. Rows are written with an upsert, so two first searches for one query at
  once both land; if a store fails anyway, the answer is still returned.
- Budgets (security part 2, D9). With the app's Admission in the context (a call or a page), each try is counted
  before it is sent: PROCESS_BUDGET an hour for the process, then ACCOUNT_BUDGET an hour for the call's account
  (common.CALL), both looked at and counted in one step under the Admission's one lock. The process's is looked at
  first, so its refusal spends nothing of the account's, and an account's refusal counts nothing of the process's:
  no request was sent. Over either, no request is made and the try fails
  as rate_limited, so a write answers the existing usda_unavailable ("USDA is over its limit for now.") and
  find_food its existing note; the call's row notes usda_budget=process or account. A direct call (no Admission)
  has no budget.
- The clean-up (security part 2, D32, calllog.sweep) deletes a search or a food fetched more than CACHE_DAYS ago, a
  food only while no entry names it. A food write holds a share lock on each cached food it uses until it commits
  (hold_foods), so the clean-up, which skips locked rows, leaves it; a food gone under that lock raises FoodGone, and
  the write rolls back, fetches it again outside the lock (a second request, counted in both budgets as any try) and
  runs once more.
- A reply is read up to READ_MOST bytes; a longer one is bad_reply. Each reply read gives one INFO line of its
  size, "over cap" past READ_MOST, on its own logger, spotter.usda.size, never on the call's row. A reply that is
  an error status has no body read and no line.
"""

import http.client
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import SQLAlchemyError

from app import calllog, db
from app.auth import build_opener
from app.config import get_settings
from app.models import UsdaFood, UsdaSearch
from app.rules import error
from app.services import common

BASE = "https://api.nal.usda.gov/fdc/v1"
TIMEOUT_SECONDS = 5
CACHE_DAYS = 30
DATA_TYPES = ("Foundation", "SR Legacy", "Survey (FNDDS)")
ENERGY_ID, ENERGY_NUMBER = 1008, "208"
# Each macro's column a 100 g, by (nutrient id, nutrient number), unit g.
MACRO_NUTRIENTS = {"protein_g_per_100g": (1003, "203"), "fat_g_per_100g": (1004, "204"),
                   "carbs_g_per_100g": (1005, "205")}
MACRO_COLUMNS = ("protein_g_per_100g", "carbs_g_per_100g", "fat_g_per_100g")
PAGE_SIZE = 25
QUERY_MAX = 128   # usda_search.query_key
DESCRIPTION_MAX = 255
# Why a lookup failed: http_NNN for any status not named here.
REASONS = ("key_refused", "rate_limited", "bad_request", "redirect", "no_answer", "bad_reply", "no_energy")
STATUS_REASONS = {400: "bad_request", 401: "key_refused", 403: "key_refused", 429: "rate_limited"}
MESSAGES = {"key_refused": "USDA refused Spotter's key.", "rate_limited": "USDA is over its limit for now."}
AGAIN = ("bad_request", "no_answer")  # tried again, as is a status from 500 to 599 (http_5NN)
TRIES, TRIES_SECONDS = 3, 8
# D9. The most bytes of one reply read: the size of Spotter's own largest request; a test reply is about 6 KB. Revisited
# from the size lines.
READ_MOST = 1024 * 1024
# D9. Requests in BUDGET_SECONDS, counted before each try. The process: USDA's own limit per key is 1,000 an hour, the
# rest is headroom below it. One account: one largest food write, 30 foods, 3 tries each. Revisited from the
# usda_budget notes.
PROCESS_BUDGET = 950
ACCOUNT_BUDGET = 90
BUDGET_SECONDS = 3600

log = logging.getLogger("spotter.usda")
size_log = logging.getLogger("spotter.usda.size")  # D9: the reply-size lines, apart from a lookup's warnings
urlopen = build_opener().open  # refuses redirects (app.auth); tests replace this, nothing else does


def off() -> dict:
    return error("usda_off", "USDA lookup is off: no key is set.",
                 "Log it with the person's own number (kcal), or as a saved food.")


def unavailable(reason: str | None = None) -> dict:
    return error("usda_unavailable", MESSAGES.get(reason, "USDA did not answer."),
                 "Use a saved food (find_food lists them) or the person's own number (kcal).")


def normalise(query: str) -> str:
    return " ".join(query.split()).casefold()[:QUERY_MAX]


def clock() -> float:
    """The tries' clock, in seconds. Tests replace it."""
    return time.monotonic()


def _get(path: str, params: dict, key: str):
    """One GET, its params in the address: _open's answer."""
    # Measured 2026-11-14: a search with its dataType filter in the address got a 400 at random, with spaces as
    # %20 as with "+"; with no dataType, 20 of 20 answered. So the search is a POST (_post); the food by id a GET.
    query = urllib.parse.urlencode(params, doseq=True, quote_via=urllib.parse.quote)
    address = f"{BASE}{path}?{query}" if query else f"{BASE}{path}"
    return _open(urllib.request.Request(address, headers={"X-Api-Key": key, "Accept": "application/json"}))


def _post(path: str, body: dict, key: str):
    """One POST of body as JSON, the address the path alone: _open's answer."""
    return _open(urllib.request.Request(f"{BASE}{path}", json.dumps(body).encode(), method="POST", headers={
        "X-Api-Key": key, "Accept": "application/json", "Content-Type": "application/json"}))


def _spent() -> str | None:
    """D9: None when one more request fits the process's budget and the account's, both then counted; else which ran
    out, process or account, and neither is counted. Both are looked at and counted in one step under the Admission's
    one lock (count_both), the process's first, so a refusal by it spends nothing of the account's and a refusal by
    the account's never holds a place of the process's. A call with no account (none in the context) has the process's
    budget alone. With no Admission in the context (a direct call), None."""
    admission = common.ADMISSION.get()
    if admission is None:
        return None
    call = common.CALL.get()
    if call is None:
        return "process" if admission.count("usda", "process", PROCESS_BUDGET, BUDGET_SECONDS) is not None else None
    full = admission.count_both("usda", "process", PROCESS_BUDGET, call.account_id, ACCOUNT_BUDGET, BUDGET_SECONDS)
    return {None: None, "first": "process", "second": "account"}[full]


def _open(request):
    """(the decoded JSON of one try, None), or (None, why it failed: one of REASONS or http_NNN). Over a budget
    (_spent): rate_limited, with no request made. A reply longer than READ_MOST: bad_reply (D9)."""
    spent = _spent()
    if spent is not None:
        calllog.note("usda_budget", spent)
        return None, "rate_limited"
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read(READ_MOST + 1)
            if len(body) > READ_MOST:
                size_log.info("USDA reply size: over cap")  # D9: an INFO line only, never on the call's row
                return None, "bad_reply"
            size_log.info("USDA reply size: %d bytes", len(body))
            return json.loads(body.decode("utf-8")), None
    except urllib.error.HTTPError as exc:  # a status, or a redirect the opener refused (app.auth)
        return None, "redirect" if 300 <= exc.code < 400 else STATUS_REASONS.get(exc.code, f"http_{exc.code}")
    except ValueError:  # not UTF-8, or not JSON
        return None, "bad_reply"
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError):
        return None, "no_answer"


def _lookup(send, check):
    """(the reply, None) or (None, the last try's reason). A try is send(); it fails on send's reason or on
    check(reply)'s. A failed try is tried again when its reason is in AGAIN or a status from 500 to 599: TRIES in
    all, none begun once TRIES_SECONDS have gone since the first began. One warning line for each failed try;
    the call's row gets usda=reason when the lookup failed, and usda_tries=N when it took more than one and
    more than any earlier lookup of the call."""
    began = clock()
    for tries in range(1, TRIES + 1):
        reply, reason = send()
        reason = reason or check(reply)
        if reason is None:
            break
        log.warning("USDA lookup failed: %s (try %d)", reason, tries)
        if not (reason in AGAIN or reason.startswith("http_5")) or clock() - began >= TRIES_SECONDS:
            break
    if reason is not None:
        calllog.note("usda", reason)
    most = calllog.noted("usda_tries") or ""  # the most tries of any lookup in the call so far
    if tries > (int(most) if most.isdigit() else 1):
        calllog.note("usda_tries", str(tries))
    return (reply, None) if reason is None else (None, reason)


def _nutrient(nutrients, nutrient_id: int, nutrient_number: str, unit_name: str, places: int) -> float | None:
    """One nutrient's amount per 100 g from a food's nutrient list, in either of the two shapes FoodData Central uses:
    found by its id or its number, in unit_name. None when the list holds no such value."""
    if not isinstance(nutrients, list):
        return None
    for n in nutrients:
        if not isinstance(n, dict):
            continue
        inner = n.get("nutrient") if isinstance(n.get("nutrient"), dict) else n
        nid = inner.get("id", inner.get("nutrientId"))
        number = str(inner.get("number", inner.get("nutrientNumber", "")))
        unit = str(inner.get("unitName", "")).casefold()
        value = n.get("amount", n.get("value"))
        if (nid == nutrient_id or number == nutrient_number) and unit == unit_name and isinstance(value, (int, float)):
            return round(float(value), places)
    return None


def _energy(nutrients) -> float | None:
    """kcal per 100 g from a food's nutrient list."""
    return _nutrient(nutrients, ENERGY_ID, ENERGY_NUMBER, "kcal", 2)


def _parsed(item) -> dict | None:
    """One food from a reply, or None when it lacks an id, a known data type or an energy value."""
    if not isinstance(item, dict):
        return None
    fdc_id, data_type = item.get("fdcId"), item.get("dataType")
    kcal = _energy(item.get("foodNutrients"))
    if not isinstance(fdc_id, int) or isinstance(fdc_id, bool) or data_type not in DATA_TYPES or kcal is None:
        return None
    # At 2 dp, as kcal is: an entry's grams are rounded to 1 dp only after the scaling (food.times).
    macros = {column: _nutrient(item.get("foodNutrients"), nid, number, "g", 2)
              for column, (nid, number) in MACRO_NUTRIENTS.items()}
    return {"fdc_id": fdc_id, "description": str(item.get("description") or "")[:DESCRIPTION_MAX],
            "data_type": data_type, "kcal_per_100g": kcal, **{column: macros[column] for column in MACRO_COLUMNS}}


def _fresh(row: UsdaFood | UsdaSearch) -> bool:
    """A cached row young enough to use; a food's also needs its macros read (a row from before 0015 has not)."""
    if isinstance(row, UsdaFood) and not row.macros_read:
        return False
    return row.fetched_at is not None and row.fetched_at >= db.utcnow() - timedelta(days=CACHE_DAYS)


def _upsert(s, model, key: str, values: dict) -> None:
    """Insert the row, or update it when another writer got there first: no race on the key."""
    insert = (postgresql if s.get_bind().dialect.name == "postgresql" else sqlite).insert
    statement = insert(model).values(**values)
    s.execute(statement.on_conflict_do_update(
        index_elements=[key], set_={k: statement.excluded[k] for k in values if k != key}))


def _cache(found: list[dict], query_key: str | None = None) -> None:
    """Store foods (and the search that found them) in the cache. Best effort: a failure here never
    costs the caller its answer. D32: the food rows are written in fdc_id order, the order hold_statement locks them
    in, so a search storing foods and a write holding the same ones never wait on each other in a circle on Postgres;
    the search's own list keeps the order USDA gave (relevance)."""
    now = db.utcnow()
    try:
        with db.session_scope() as s:
            for f in sorted(found, key=lambda f: f["fdc_id"]):
                _upsert(s, UsdaFood, "fdc_id", {**f, "fetched_at": now, "macros_read": True})
            if query_key is not None:
                _upsert(s, UsdaSearch, "query_key", {"query_key": query_key, "fetched_at": now,
                                                     "fdc_ids": json.dumps([f["fdc_id"] for f in found])})
    except SQLAlchemyError:
        pass


class FoodGone(Exception):
    """D32: a cached food a write uses went between the write's read and its lock. The write rolls back, fetches the
    food again outside the lock, and runs once more."""


def hold_statement(ids: list[int]):
    """D32: the cached foods of these ids, share-locked until the transaction ends (FOR SHARE on Postgres; SQLite has
    no row locks and ignores it), in fdc_id order, the order _cache writes them in."""
    return (select(UsdaFood.fdc_id).where(UsdaFood.fdc_id.in_(ids)).order_by(UsdaFood.fdc_id)
            .with_for_update(read=True))


def hold_foods(s, resolved: dict, again: bool = True) -> None:
    """D32: in a food write's own transaction, after its lock, a share lock on each cached food it uses, held until it
    commits, so the clean-up cannot delete one under it. resolved: {fdc_id: (the food as read, None) or (None, its
    refusal)}. With again, a food gone since the write read it raises FoodGone; with again False (the write's second
    run) it goes on with what its second fetch gave."""
    ids = [fdc_id for fdc_id, (found, _) in resolved.items() if found is not None]
    if not ids:
        return
    held = set(s.scalars(hold_statement(ids)))
    if again and any(fdc_id not in held for fdc_id in ids):
        raise FoodGone


def _as_dict(row: UsdaFood) -> dict:
    return {"fdc_id": row.fdc_id, "description": row.description, "data_type": row.data_type,
            "kcal_per_100g": row.kcal_per_100g, **{column: getattr(row, column) for column in MACRO_COLUMNS}}


def search(query: str) -> tuple[list[dict] | None, dict | None]:
    key = get_settings().usda_api_key
    if not key:
        return None, off()
    query_key = normalise(query)
    with db.session_scope() as s:
        cached = s.get(UsdaSearch, query_key)
        if cached is not None and _fresh(cached):
            try:
                ids = [int(i) for i in json.loads(cached.fdc_ids)]
            except (ValueError, TypeError):
                ids = None
            rows = {r.fdc_id: r for r in s.scalars(select(UsdaFood).where(UsdaFood.fdc_id.in_(ids or [])))}
            if ids is not None and all(i in rows and rows[i].macros_read for i in ids):
                return [_as_dict(rows[i]) for i in ids], None
    reply, reason = _lookup(
        lambda: _post("/foods/search", {"query": query_key, "dataType": list(DATA_TYPES), "pageSize": PAGE_SIZE}, key),
        lambda r: None if isinstance(r, dict) and isinstance(r.get("foods"), list) else "bad_reply")
    if reason is not None:
        return None, unavailable(reason)
    found = [f for f in (_parsed(item) for item in reply["foods"]) if f is not None]
    _cache(found, query_key)
    return found, None


def food(fdc_id: int) -> tuple[dict | None, dict | None]:
    key = get_settings().usda_api_key
    if not key:
        return None, off()
    with db.new_session() as s:
        row = s.get(UsdaFood, fdc_id)
        if row is not None and _fresh(row):
            return _as_dict(row), None

    def check(reply) -> str | None:
        found = _parsed(reply)
        if found is not None and found["fdc_id"] == fdc_id:
            return None
        # The food asked for, with no energy value; anything else is not the reply expected.
        asked = isinstance(reply, dict) and reply.get("fdcId") == fdc_id
        return "no_energy" if asked and _energy(reply.get("foodNutrients")) is None else "bad_reply"

    reply, reason = _lookup(lambda: _get(f"/food/{int(fdc_id)}", {}, key), check)
    if reason is not None:
        return None, unavailable(reason)
    found = _parsed(reply)
    _cache([found])
    return found, None
