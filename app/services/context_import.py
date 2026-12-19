import csv
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from hmac import compare_digest
from io import StringIO
from secrets import token_urlsafe
from threading import Lock
from time import monotonic

from sqlalchemy import delete

from app import db, weight_store
from app.models import User
from app.services import common, consent, imports, weight


MAX_UPLOAD_BYTES = 1_048_576
MAX_SOURCE_ROWS = 1_000
MAX_COLUMNS = 160
MAX_CELL_LENGTH = 4_096
TTL_SECONDS = 30 * 60
MAX_PREVIEWS = 32
SOURCES = ("generic", "hevy", "strava", "myfitnesspal", "cronometer")

_MEAL = {"breakfast": "breakfast", "lunch": "lunch", "dinner": "dinner",
         "snack": "snack", "snacks": "snack"}
_CARDIO = {"run": "Outdoor Run", "walk": "Outdoor Walk", "ride": "Outdoor Cycling",
           "swim": "Swimming", "hike": "Hiking", "elliptical": "Elliptical"}
_GENERIC = {
    "lift_session": ("exercise", "weight", "reps"),
    "bodyweight": ("weight",),
    "measurement": ("measurement_kind", "value"),
    "food_entry": ("description", "kcal", "meal"),
    "cardio_entry": ("exercise", "minutes", "distance"),
}
_NOTES = {
    "hevy": "Only weighted or bodyweight rep sets with supplied weight and reps are imported. Warm-ups, RPE, supersets, set notes and timed or distance sets are not carried over.",
    "strava": "Use activities.csv, not the ZIP. Activity IDs, tracks, elevation and provider metadata are not retained by the existing importer. Select the distance unit shown in the file.",
    "myfitnesspal": "Imports per-meal totals, not individual foods. Macros and fiber are not retained by the existing importer.",
    "cronometer": "Only identifiable foods with a standard meal and energy are imported. Macros, serving quantities and other fields are not retained by the existing importer.",
}
_CACHE_LOCK = Lock()
_DRAFTS = OrderedDict()


class UploadError(ValueError):
    pass


@dataclass
class _Draft:
    token: str
    expires: float
    payload: dict | None
    lock: Lock = field(default_factory=Lock)
    receipt: dict | None = None
    proposal: str | None = None  # a file with weigh-ins, in the new weight store: it holds the rows, payload is None


def _fail(code, message):
    return {"error": code, "message": message}


def _key(s):
    return " ".join(s.strip().casefold().split())


def _read(content):
    if not isinstance(content, bytes) or not 0 < len(content) <= MAX_UPLOAD_BYTES:
        raise UploadError("Use a non-empty CSV file no larger than 1 MiB.")
    try:
        text = content.decode("utf-8-sig")
        if any(ord(c) < 32 and c not in "\t\n\r" for c in text):
            raise UploadError("The file contains non-text data.")
        reader = csv.reader(StringIO(text, newline=""), strict=True)
        header = tuple(_key(h) for h in next(reader, ()))
        if not header or len(header) > MAX_COLUMNS or not all(header):
            raise UploadError("Use a CSV with a valid header.")
        dup = {h for h in header if header.count(h) > 1}
        result = []
        for n, row in enumerate(reader, 2):
            if n > MAX_SOURCE_ROWS + 1:
                raise UploadError(f"Use at most {MAX_SOURCE_ROWS} CSV rows.")
            if not row or not any(v.strip() for v in row):
                continue
            if len(row) != len(header) or any(len(v) > MAX_CELL_LENGTH for v in row):
                raise UploadError(f"CSV row {n} does not match the header or has an oversized value.")
            result.append((n, {k: v.strip() for k, v in zip(header, row) if k not in dup}))
        if not result:
            raise UploadError("The CSV has no data rows.")
        return set(header) - dup, result, dup
    except (UnicodeDecodeError, csv.Error) as e:
        raise UploadError("Use a valid UTF-8 CSV file.") from e


def _required(header, dup, fields):
    for field in fields:
        if field in dup:
            raise UploadError(f"The {field} column appears more than once. Keep only the column to import.")
        if field not in header:
            raise UploadError(f"Missing required column: {field}.")


def _value(row, key):
    val = row.get(key, "")
    if not val:
        raise UploadError(f"Missing {key}.")
    return val


def _date(value, *, local_allowed=False):
    if len(value) == 10:
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    try:
        dt = datetime.fromisoformat(value)
        if dt.utcoffset() is not None:
            return dt.isoformat()
        if local_allowed:
            return dt.date().isoformat()
    except ValueError:
        if local_allowed:
            for fmt in ("%d %b %Y, %H:%M", "%b %d, %Y, %I:%M:%S %p"):
                try:
                    return datetime.strptime(value, fmt).date().isoformat()
                except ValueError:
                    continue
    raise UploadError("Use an ISO date or timestamp with its offset.")


def _number(value, field):
    try:
        if len(value) > 30:
            raise InvalidOperation
        number = Decimal(value)
        if not number.is_finite() or abs(number) > Decimal("1000000000"):
            raise InvalidOperation
        return number
    except (InvalidOperation, ValueError) as e:
        raise UploadError(f"Invalid {field} number.") from e


def _meal(value):
    meal = _MEAL.get(_key(value))
    if meal is None:
        raise UploadError("Use a standard meal: breakfast, lunch, dinner or snack.")
    return meal


def _hevy(row, weight_key):
    if _key(row.get("set_type", "")) in {"warmup", "warm-up"}:
        raise UploadError("Warm-ups are not imported as working sets.")
    start = _value(row, "start_time")
    group = (row.get("title", ""), start)
    value = {"kind": "lift_session", "date": _date(start, local_allowed=True), "sets": [{
        "exercise": _value(row, "exercise_title"), "weight": _value(row, weight_key), "reps": _value(row, "reps")
    }]}
    return value, group


def _strava(row, distance_unit):
    activity = _CARDIO.get(_key(_value(row, "activity type")))
    if not activity:
        raise UploadError("This activity type is not supported.")
    seconds = _number(_value(row, "elapsed time"), "elapsed time")
    distance = row.get("distance", "")
    value = {"kind": "cardio_entry", "date": _date(_value(row, "activity date"), local_allowed=True),
             "exercise": activity, "minutes": float(seconds / 60)}
    if distance:
        value["distance"] = (float(_number(distance, "distance") / 1000) if distance_unit == "m" else distance)
    return value, None


def _food(row, source):
    if source == "myfitnesspal":
        day, meal, desc, kcal = _value(row, "date"), _value(row, "meal"), "MyFitnessPal meal total", _value(row, "calories")
    else:
        day, meal, desc, kcal = (_value(row, "day"), _value(row, "group"), _value(row, "food name"),
                                _value(row, "energy (kcal)"))
    return {"kind": "food_entry", "date": _date(day),
            "entries": [{"description": desc, "kcal": kcal, "meal": _meal(meal)}]}, None


def _generic(row):
    kind = _key(_value(row, "kind"))
    if kind not in _GENERIC:
        raise UploadError("This row kind is not supported.")
    result = {"kind": kind, "date": _date(_value(row, "date"))}
    fields = {k: row[k] for k in _GENERIC[kind] if row.get(k)}
    if kind == "lift_session":
        result["sets"] = [fields]
    elif kind == "food_entry":
        if "meal" in fields:
            fields["meal"] = _meal(fields["meal"])
        result["entries"] = [fields]
    else:
        result.update(fields)
    return result, None


def parse_csv(content, *, source="generic", distance_unit=None, weight_unit=None, length_unit=None, columns=None):
    if source not in SOURCES:
        raise UploadError("Choose a supported CSV source.")
    if distance_unit not in (None, "km", "mi", "m") or weight_unit not in (None, "kg", "lb") or length_unit not in (None, "cm", "in"):
        raise UploadError("Choose supported weight, distance and length units.")
    header, input_rows, duplicate_headers = _read(content)
    issues, output, group_rows, invalid_hevy = [], [], {}, set()
    weight_key = None
    if source == "hevy":
        _required(header, duplicate_headers, ("start_time", "reps", "exercise_title"))
        weight_columns = {"weight_kg", "weight_lbs"} & (header | duplicate_headers)
        if len(weight_columns) != 1:
            raise UploadError("Hevy requires exactly one weight_kg or weight_lbs column.")
        weight_key = next(iter(weight_columns))
        _required(header, duplicate_headers, (weight_key,))
        weight_unit = "kg" if weight_key == "weight_kg" else "lb"
    elif source == "strava":
        _required(header, duplicate_headers, ("activity date", "activity type", "elapsed time"))
        if "distance" in duplicate_headers:
            raise UploadError("The distance column appears twice. Keep only the column you want to import.")
        if any(row.get("distance") for _, row in input_rows) and not distance_unit:
            raise UploadError("Choose the units used in the Strava distance column.")
    elif source == "myfitnesspal":
        _required(header, duplicate_headers, ("date", "meal", "calories"))
    elif source == "cronometer":
        _required(header, duplicate_headers, ("day", "group", "food name", "energy (kcal)"))
    else:
        if columns is not None:
            allowed = {k for fs in _GENERIC.values() for k in fs} | {"date", "kind"}
            if not isinstance(columns, dict) or len(columns) > len(allowed) or any(
                k not in allowed or not isinstance(v, str) or _key(v) not in header for k, v in columns.items()
            ) or len({_key(v) for v in columns.values()}) != len(columns):
                raise UploadError("Map each field to a distinct column in the CSV header.")
            input_rows = [(n, {**r, **{k: r[_key(v)] for k, v in columns.items()}}) for n, r in input_rows]
            header |= columns.keys()
            duplicate_headers -= columns.keys()
        _required(header, duplicate_headers, ("date", "kind"))

    warnings = [_NOTES[source]] if source in _NOTES else []
    for n, row in input_rows:
        try:
            if source == "hevy":
                value, group = _hevy(row, weight_key)
            elif source == "strava":
                value, group = _strava(row, distance_unit)
            elif source in {"myfitnesspal", "cronometer"}:
                value, group = _food(row, source)
            else:
                value, group = _generic(row)
                if distance_unit == "m" and value.get("distance"):
                    value["distance"] = float(_number(value["distance"], "distance") / 1_000)
        except UploadError as e:
            if source == "hevy" and _key(row.get("set_type", "")) not in {"warmup", "warm-up"}:
                invalid_hevy.add((row.get("title", ""), row.get("start_time", "")))
            if len(issues) < 50:
                issues.append({"row": n, "message": str(e)})
            continue
        if group is None:
            output.append(value)
        elif group in group_rows:
            group_rows[group]["sets"].extend(value["sets"])
        else:
            group_rows[group] = value
            output.append(value)

    if invalid_hevy:
        omitted = {id(group_rows[k]) for k in invalid_hevy if k in group_rows}
        output = [row for row in output if id(row) not in omitted]
        if omitted:
            warnings.append("Hevy sessions with a missing required set field are skipped in full.")
    if not 1 <= len(output) <= imports.ROWS[1]:
        message = "The CSV had no supported rows." if not output else f"Use at most {imports.ROWS[1]} import records per file."
        raise UploadError(message)
    payload = {"rows": output}
    for name, value in (("weight_unit", weight_unit), ("distance_unit", "km" if distance_unit == "m" else distance_unit),
                        ("length_unit", length_unit)):
        if value:
            payload[name] = value
    if issues:
        warnings.append("Rows with mapping errors are skipped. The preview checks the remaining records against Spotter's rules.")
    return payload, warnings, issues


def _allowed(user_id):
    with db.session_scope() as s:
        user = s.get(User, user_id)
        return bool(user and user.status != common.SUSPENDED_STATUS and user.delete_started_at is None and consent.can_log(user, s))


def _as_web(user_id, work):
    need = common.Needs(True, True, ("terms", "health"))
    call = common.CALL.get()
    token = common.CALL.set(common.Call("import_csv", "web", user_id, common.needing(call.needs if call else None, *need)))
    try:
        return work()
    except common.AccountChanged:
        return _fail("consent_required", "You no longer have permission to import health data.")
    finally:
        common.CALL.reset(token)


def _run(user_id, payload, *, dry_run, **review):
    return _as_web(user_id, lambda: imports.import_entries(user_id, {**payload, "dry_run": dry_run}, "web", **review))


def _drop(user_id, draft):
    """Clears the rows waiting under a preview that can no longer be confirmed. Never refused: it saves nothing."""
    if draft.proposal is not None:
        with db.session_scope() as s:
            s.execute(delete(weight_store.pending).where(weight_store.pending.c.user_id == user_id,
                                                         weight_store.pending.c.token == draft.proposal))


def _clear_expired():
    now = monotonic()
    for user_id in tuple(_DRAFTS):
        if _DRAFTS[user_id].expires <= now:
            _DRAFTS.pop(user_id)


def _find(user_id, token):
    if not isinstance(token, str) or not token.isascii() or not 1 <= len(token) <= 128:
        return None
    with _CACHE_LOCK:
        _clear_expired()
        draft = _DRAFTS.get(user_id)
        return draft if draft and compare_digest(draft.token, token) else None


def preview(user_id, content, **options):
    if not _allowed(user_id):
        return _fail("consent_required", "Health-data consent is required to import.")
    try:
        payload, warnings, issues = parse_csv(content, **options)
    except UploadError as e:
        return _fail("invalid_csv", str(e))
    # A file with weigh-ins is bound to one proposal, outliers or not: confirming it approves exactly these rows.
    reviewed = weight_store.active() and any(row["kind"] == "bodyweight" for row in payload["rows"])
    result = _run(user_id, payload, dry_run=True,
                  **({"hold_for": timedelta(seconds=TTL_SECONDS)} if reviewed else {}))
    if "error" in result:
        return result
    draft = _Draft(token_urlsafe(24), monotonic() + TTL_SECONDS, None if reviewed else payload)
    if reviewed:
        draft.proposal = result["proposal"]
        result = {k: v for k, v in result.items() if k not in ("proposal", "expires_at")}
    gone = []
    with _CACHE_LOCK:
        _clear_expired()
        if user_id in _DRAFTS:
            gone.append((user_id, _DRAFTS[user_id]))
        _DRAFTS[user_id] = draft
        _DRAFTS.move_to_end(user_id)
        while len(_DRAFTS) > MAX_PREVIEWS:
            gone.append(_DRAFTS.popitem(last=False))
    for owner, old in gone:
        _drop(owner, old)
    return {"token": draft.token, "expires_in": TTL_SECONDS, "warnings": warnings, "issues": issues, "report": result}


def confirm(user_id, token):
    if not _allowed(user_id):
        discard(user_id)
        return _fail("consent_required", "Health-data consent is required to import.")
    draft = _find(user_id, token)
    if draft is None:
        return _fail("invalid_preview", "Preview this CSV again before saving.")
    with draft.lock:
        if _find(user_id, token) is not draft:
            return _fail("invalid_preview", "Preview this CSV again before saving.")
        if not _allowed(user_id):
            discard(user_id)
            return _fail("consent_required", "Health-data consent is required to import.")
        if draft.receipt is not None:
            return {**draft.receipt, "counts": dict(draft.receipt["counts"])}
        if draft.proposal is None:
            result = _run(user_id, draft.payload, dry_run=False)
        else:
            result = _as_web(user_id, lambda: weight.resolve(user_id, draft.proposal, "confirm", "web"))
            if result.get("error") in ("proposal_expired", "too_many_imported"):  # the proposal is spent
                _forget(user_id, draft)
            if result.get("error") == "proposal_expired":
                return _fail("invalid_preview", "Something changed since this preview, or its time ran out. Nothing "
                                                "was saved. Preview this CSV again before saving.")
        if "error" in result:
            return result
        draft.payload = None
        draft.receipt = {"kind": "import", "dry_run": False, "counts": dict(result["counts"]), "summary": result["summary"]}
        return {**draft.receipt, "counts": dict(draft.receipt["counts"])}


def cancel(user_id, token):
    draft = _find(user_id, token)
    if draft is None:
        return False
    with draft.lock:
        if draft.receipt is not None or not _forget(user_id, draft):
            return False
        _drop(user_id, draft)
        return True


def _forget(user_id, draft):
    """Takes this draft out, unless a newer one has its place. True when it was there."""
    with _CACHE_LOCK:
        if _DRAFTS.get(user_id) is not draft:
            return False
        _DRAFTS.pop(user_id)
        return True


def discard(user_id):
    with _CACHE_LOCK:
        _DRAFTS.pop(user_id, None)

