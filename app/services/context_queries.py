"""Bounded, typed batches over the existing Spotter read planner."""

import json

from app import db, rules, users
from app.models import User
from app.services import common, consent, data, log

MAX_QUERIES = 5
MAX_ROWS = 300
MAX_BYTES = 30_000
MAX_INPUT_BYTES = 12_000
MAX_DAYS = 366
FIELDS = (*data.TAKES, "view")  # each field of a single get_data call
_ROOM = 2_000  # bytes kept free beside a batched read of notes, for its own count, cursor and summary


def _size(value) -> int:
    """The bytes the reply sends (mcp_server._json_text), compact JSON in UTF-8 with
    nothing escaped, as memory.relevant measures each note it pages. A lone surrogate counts as 3 bytes here; the
    reply itself refuses one."""
    return len(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
               .encode("utf-8", "surrogatepass"))


def _snapshot(session):
    bind = session.get_bind()
    if bind.dialect.name == "postgresql":
        connection = session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        connection.exec_driver_sql("SET TRANSACTION READ ONLY")
    elif bind.dialect.name == "sqlite":
        connection = session.connection()
        if not connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql("BEGIN")


def _asked(session, user, query, today, units):
    """One query checked, before any is read: its plan, its refusal, or None for area context, which memory.read checks."""
    from app.services import memory
    if isinstance(query, dict) and memory.is_context(query.get("area")):
        return None
    wrong = None
    if not isinstance(query, dict):
        wrong = f"A query must be an object of named fields, not {data.as_sent(query)}."
    elif unknown := next((name for name in query if name not in FIELDS), None):
        wrong = f"{data.as_sent(unknown)} is not a field of a query."
    if wrong:
        return rules.error("invalid_query", wrong, f"A query takes: {', '.join(FIELDS)}.")
    plan = data._plan(query, today, log.oldest_day(user, session), units)
    if isinstance(plan, dict):
        return plan
    if (plan.query.end - plan.query.start).days >= MAX_DAYS:
        return rules.error("batch_range_too_long", "A batched read covers at most 366 days per query.",
                           "Use a shorter range or the single-query get_data function.")
    return plan


def _read(session, user, query, plan, units, limit, room):
    """One query's entry: {"result": its answer} or its refusal. plan: _asked's answer for it. limit: the rows it may have.
    room: the bytes of notes this entry may send. A query of area context is memory.read's own, in this snapshot: its gate
    first, so with share off it is the one fixed not_allowed whatever else it holds, as a single get_data call of area
    context is."""
    from app.services import memory
    if plan is None:
        answer = memory.read(user.id, query, session=session, budget=room)
        return answer if "error" in answer else {"result": answer}
    if isinstance(plan, dict):
        return plan
    plan.limit = min(plan.limit, limit)
    return {"result": data._answer(session, user, plan, units)}


def _may_share(session, user_id):
    user = session.get(User, user_id)
    if user is None or user.delete_started_at is not None or user.status == "suspended":
        return None
    return user if consent.can_share(user, session) else None


def get_data_batch(user_id: int, queries: list[dict]) -> dict:
    """Read up to five ordered queries for one account in a single database snapshot.

    A query may be area context, read in the same snapshot through memory's own gate, with what room the answer has
    left; and when the reply is ready, the choices are read again, so with share off by then each such entry is the one
    fixed not_allowed (keep and share on at delivery). The MCP wrapper's own check of the choices' authority still runs
    on the whole reply. Every size is the bytes sent (_size), the one measure the notes' own pages use, so a note past
    ASCII fits a batch as it fits a single read."""
    if not isinstance(queries, list) or not 1 <= len(queries) <= MAX_QUERIES:
        return rules.error("invalid_batch", "Send one to five queries.", "Use a list of get_data requests.")
    try:
        valid_size = _size(queries) <= MAX_INPUT_BYTES
    except (TypeError, ValueError, RecursionError, OverflowError):
        valid_size = False
    if not valid_size:
        return rules.error("invalid_batch", "The queries are too large or not valid JSON.",
                           "Use shorter field and filter lists.")
    with db.new_session() as session:
        _snapshot(session)
        user = _may_share(session, user_id)
        if user is None:
            return rules.error("sharing_not_allowed", "This account cannot share records.", "Check sharing in Settings.")
        today = users.today_for(user)
        units = users.units_for(user)
        common.own(session, user.id)  # the person's own exercises and names, for every query (rules.OWN)
        results = []
        remaining = MAX_ROWS
        plans = [_asked(session, user, query, today, units) for query in queries]
        for index, (query, plan) in enumerate(zip(queries, plans)):
            room = MAX_BYTES - _size({"results": results}) - _ROOM
            sharing = sum(isinstance(each, data.Plan) for each in plans[index:])  # a refused query takes no share of the rows
            result = _read(session, user, query, plan, units, remaining // max(1, sharing), room)
            remaining -= len(result.get("result", {}).get("rows", ()))
            results.append(result)
            if _size({"results": results}) > MAX_BYTES:
                return rules.error("batch_too_large", "The combined response exceeds 30,000 bytes.",
                                   "Request fewer fields or rows, or split the batch.")
    with db.new_session() as session:
        if _may_share(session, user_id) is None:
            return rules.error("sharing_not_allowed", "This account cannot share records.", "Check sharing in Settings.")
        from app.services import memory
        asked = [i for i, query in enumerate(queries) if isinstance(query, dict) and memory.is_context(query.get("area"))]
        if asked and memory.gate(session, user_id, "read") is not None:
            results = [memory.not_allowed() if i in asked else result for i, result in enumerate(results)]
    return {"results": results}
