from dataclasses import dataclass
from secrets import token_urlsafe
from threading import Lock
from time import monotonic

from app.config import get_settings
from app.services import body, lifts


@dataclass(frozen=True, slots=True)
class PendingWeight:
    key: str
    expiry: float
    payload: dict
    proof: str


_pending = {}
_lock = Lock()


def _expired():
    now = monotonic()
    for user_id in tuple(_pending):
        if _pending[user_id].expiry <= now:
            del _pending[user_id]


def discard(user_id):
    with _lock:
        _pending.pop(user_id, None)


def record(user_id, *, kind, on, exercise=None, session_id=None, set_number=None, reps=None,
           kg=None, lb=None):
    data = {"date": on}
    if kind in ("ambiguous", "bodyweight"):
        data.update(intent="unclear" if kind == "ambiguous" else "bodyweight", kg=kg, lb=lb)
        from app import weight_store
        if weight_store.active():
            data["mode"] = "reading"
        result = body.log_bodyweight(user_id, data, "claude")
        proof = result.pop("confirmation", None)
        if proof:
            with _lock:
                _expired()
                if len(_pending) >= 1024 and user_id not in _pending:
                    return {"error": "busy", "message": "Spotter could not stage a weigh-in. Try again."}
                _pending[user_id] = PendingWeight(token_urlsafe(21), monotonic() + 300, data, proof)
            result["links"] = {"confirm": get_settings().site_origin + "/settings/weigh-in-confirm"}
        return result
    if not exercise or session_id is None or set_number is None or reps is None:
        return {"error": "missing_set_reference", "message": "Name the lift, session, set number and reps."}
    row = {"exercise": exercise, "set_number": set_number, "reps": reps}
    if kg is not None:
        row["weight_kg"] = kg
    if lb is not None:
        row["weight_lb"] = lb
    data.update(session_id=session_id, sets=[row])
    return lifts.log_lifts(user_id, data, "claude")


def pending(user_id):
    with _lock:
        _expired()
        waiting = _pending.get(user_id)
        if waiting is None:
            return None
        return {"key": waiting.key, **waiting.payload}


def confirm(user_id, key):
    with _lock:
        _expired()
        waiting = _pending.get(user_id)
        if waiting is None or waiting.key != key:
            return {"error": "no_proposal", "message": "This weigh-in proposal expired or changed."}
        del _pending[user_id]
    return body.confirm_bodyweight(user_id, waiting.payload, waiting.proof)
