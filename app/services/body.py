"""Bodyweight: one live weigh-in per day.

log_bodyweight(user_id, data, by)
    data: kg (20 to 400) or lb (44.1 to 881.84, kept in kg at 2 dp), never both; date (YYYY-MM-DD; blank =
    the person's today; never after today; at most two years back), allow_repeat (optional).
    The summary says the weigh-in in the person's units (contract units.md R14); a weight sent in lb while the
    person has not chosen carries units_note.

    - The same weight on the same date as a live weigh-in logged in the last 10 minutes is a
      duplicate: that weigh-in comes back with duplicate true, and nothing is written.
    - Any other weigh-in on a date that already has a live one replaces it, whether the weight
      differs or the same weight comes again later (or with allow_repeat). The old row is
      soft-deleted, so it is kept and can be brought back, and the result names it under "replaced".

    The schema allows one live row per person and date (a partial unique index). The old row is
    soft-deleted and flushed on its own before the new one is added, so the order is explicit.

    The trend's now_avg and then_avg come back at 1 dp (D4), on a copy; change_kg and every weigh-in's
    own kg as they are.

weigh_ins(s, user_id, today)
    Every live weigh-in, whatever its date, in the one order (effective date, then id; see
    metrics.on_or_before). today orders; it never drops a row.

Every write here locks the user row first (common.lock_user), then checks the write limit
(common.check_write_limit: 120 writes in 10 minutes), before any other read or work.
"""

from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from hmac import compare_digest, digest

from app.config import get_settings

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import import_store
from app import weight_store as store
from app.services import weight
from app import db, formatting, links, metrics, rules, users
from app.models import Bodyweight
from app.services import consent
from app.services.common import (
    check_by, check_data, check_write_limit, dedupe_key, duplicate_note, find_duplicate, in_range, lock_user,
    no_account, pair, row_dict, sent, truthy, with_units_note,
)

KIND = "bodyweight"
RECENT_WEIGH_INS = 5
CONFIRM_SECONDS = 300
HOW = ("7-day average = mean of the weigh-ins in the 7 days ending on a date. The trend compares the average "
       "ending today with the one ending 4 weeks ago; without both, it is the simple change from the first "
       "weigh-in to the latest. Quote these numbers; do not work out your own.")


def weigh_ins(s: Session, user_id: int, today: date) -> list[Bodyweight]:
    model = store.model()
    rows = s.scalars(select(model).where(model.user_id == user_id, model.deleted_at.is_(None)))
    return sorted(rows, key=lambda row: reading_order(row, today))


def reading_order(row, today):
    instant = getattr(row, "occurred_at", None)
    return metrics.order_key(row.date, 0, today), instant is None, instant, row.id


def series(points, today):
    """Weigh-ins as one point a day, the mean of the day's, once weight has switched. today: with every store switched, a
    weigh-in dated after it is one of today's here too (metrics.on_or_before), as on every other count of a day. It is
    never left out: two callers that count a day differently show two averages."""
    if not store.active():
        return points
    if import_store.folded():
        points = [(metrics.on_or_before(d, today), kg) for d, kg in points]
    return weight.daily(points)


def counted(points, today) -> dict:
    """{day: how many weigh-ins its point in series stands for}: more than 1 is a day whose figure is their average, so
    no reader calls it a weigh-in or counts it as one."""
    folded = store.active() and import_store.folded()
    return Counter(metrics.on_or_before(d, today) if folded else d for d, _ in points)


def sent_kg(kg: float | None) -> float | None:
    """A body weight as an assistant is given it, at the weigh-in's step, 0.01 kg. The switched store keeps a lb weigh-in's
    exact kg (150.3 lb is 68.17493321100001) and a day's mean may not end: neither is a number to quote."""
    return None if kg is None else formatting.rounded(kg, "weigh_in")


def current(points, today):
    """The seven-day basis used for goals and calorie estimates, with latest fallback."""
    if store.active() and points:
        avg = metrics.bodyweight_average(series(points, today), today)
        return points[-1][1] if avg is None else avg
    return metrics.bodyweight_now(points, today)


def check_kg(value) -> tuple[float | None, dict | None]:
    """A body weight in kg, BODYWEIGHT_KG, 2 dp. Logging, editing and the import use it."""
    lo, hi = rules.BODYWEIGHT_KG
    fix = f"Give the body weight in kg, {lo} to {hi}."
    if value in (None, ""):
        return None, rules.error("missing_field", "kg is missing.", fix)
    return in_range(value, "kg", lo, hi, fix)


def stored_kg(value) -> tuple[float | None, dict | None]:
    """check_kg, and the weight as the store in use keeps it: as it was said, or at 2 dp in the table before."""
    kg, err = check_kg(value)
    return (rules.to_float(value) if store.active() and not err else kg), err


def lb_range() -> tuple[str, str]:
    """BODYWEIGHT_KG in lb, each bound moved inward: 44.1 and 881.84."""
    return rules.inward(rules.BODYWEIGHT_KG, formatting.LB, "weigh_in")


def check_weight(data: dict, needed: bool = True) -> tuple[float | None, dict | None]:
    """kg or lb (decision 4), checked by stored_kg, a lb one said in lb with the range moved inward. Neither, when
    needed, is "kg or lb is missing."."""
    lo, hi = rules.BODYWEIGHT_KG
    lb_lo, lb_hi = lb_range()
    field, value, err = rules.one_of(data, "kg", "lb", needed=needed,
                                     missing_fix=f"Give the body weight in kg, {lo} to {hi}, or in lb, {lb_lo} to "
                                                 f"{lb_hi}.")
    if err or field is None:
        return None, err
    kg, err = stored_kg(value)
    if err and field == "lb":
        err = rules.in_unit(err, "lb", data["lb"], rules.BODYWEIGHT_KG, "weigh_in")
    return kg, err


def weigh_in_text(kg: float, on: date, today: date, units=None) -> str:
    """'Weigh-in 185 lb on Sun 15 Nov.': log_bodyweight's summary and delete_entry's."""
    return f"Weigh-in {formatting.show(kg, 'weigh_in', units=units)} on {formatting.day(on, today)}."


def weigh_in_key(on: date, kg: float) -> str:
    """What makes two weigh-ins the same: the date and the weight."""
    return dedupe_key(on, kg)


def _trend(points: list, today: date) -> dict | None:
    """metrics.bodyweight_trend, with its two 7-day averages at 1 dp for the result."""
    trend = metrics.bodyweight_trend(series(points, today), today)
    if trend is None:
        return None
    if store.active():  # several weigh-ins a day: the readings are quoted as logged, and a simple change is theirs
        first, latest = (sent_kg(points[n][1]) for n in (0, -1))
        trend.update(weigh_ins=len(points), first={"date": points[0][0].isoformat(), "kg": first},
                     latest={"date": points[-1][0].isoformat(), "kg": latest},
                     now_avg=metrics.bodyweight_average(series(points, today), today))
        if trend["then_avg"] is None and len(points) > 1:
            trend.update(method="simple change", change_kg=round(latest - first, 2) + 0.0)
    return {**trend, **{k: None if trend[k] is None else formatting.rounded(trend[k], "bodyweight_derived")
                        for k in ("now_avg", "then_avg")}}


def _check(data: dict, today: date) -> tuple[date | None, float | None, dict | None]:
    errors = []
    on, err = rules.entry_date(data.get("date"), today, "weigh-ins")
    if err:
        errors.append(err)
    kg, err = check_weight(data)
    if err:
        errors.append(err)
    if errors:
        return None, None, rules.combine(errors)
    return on, kg, None


def _baseline(s: Session, user_id: int, on: date) -> list[tuple[int, date, float]]:
    rows = s.execute(select(Bodyweight.id, Bodyweight.date, Bodyweight.kg).where(
        Bodyweight.user_id == user_id, Bodyweight.deleted_at.is_(None),
        Bodyweight.date >= on - timedelta(days=6), Bodyweight.date <= on
    ).order_by(Bodyweight.date, Bodyweight.id)).all()
    return list({d: (i, d, kg) for i, d, kg in rows}.values())


def _confirmation(secret: str, user_id: int, on: date, kg: float, rows: list, timestamp: int) -> str:
    evidence = [(i, d.isoformat(), w) for i, d, w in rows]
    message = repr(("bodyweight-confirm", user_id, on.isoformat(), kg, evidence, timestamp)).encode()
    signature = digest(secret.encode(), message, "sha256").hex()
    return f"{timestamp}.{signature}"


def _check_confirmation(token, secret, user_id: int, on: date, kg: float, rows: list, now: int) -> bool:
    if not secret or not isinstance(token, str) or len(token) > 88 or not token.isascii():
        return False
    stamp, dot, signature = token.partition(".")
    if not dot or not stamp.isdigit() or len(signature) != 64:
        return False
    timestamp = int(stamp)
    return 0 <= now - timestamp <= CONFIRM_SECONDS and compare_digest(
        token, _confirmation(secret, user_id, on, kg, rows, timestamp))


def confirm_bodyweight(user_id: int, data: dict, token: str) -> dict:
    return log_bodyweight(user_id, data, "web", _trusted_confirmation=token)


def log_bodyweight(user_id: int, data: dict | None, by: str, *, _trusted_confirmation: str | None = None) -> dict:
    """Record a weigh-in and return the trend.

    Returns {kind, id, duplicate, weigh_in, replaced, recent [{date, kg}] (newest first), trend, how,
    summary, links[, note][, units_note]} or {error, message, fix}. replaced: the weigh-in this one replaced, or
    None. The summary's 7-day average is the trend's now_avg, so it is there when the trend's is.
    """
    data, err = check_data(data)
    err = err or check_by(by)
    if err:
        return err
    if data.get("intent") == "unclear":
        return rules.error("ambiguous_log_intent", "This could be a lift or a weigh-in.",
                           "Ask whether the person meant a lift or their body weight before logging.")
    if store.active() and (data.get("action") or data.get("proposal")):
        if any(v is not None and k not in ("action", "proposal", "key") for k, v in data.items()):
            return rules.error("invalid_confirmation", "Confirmation cannot change the proposal.",
                               "Send only its action and proposal.")
        return weight.resolve(user_id, data.get("proposal"), data.get("action"), by)
    with db.session_scope() as s:
        user = lock_user(s, user_id)
        if user is None:
            return no_account()
        limited = check_write_limit(s, user.id)
        if limited:
            return limited
        if store.active():
            if _trusted_confirmation is not None:
                return rules.error("invalid_confirmation", "The old confirmation has expired.", "Review it again.")
            return weight.record(s, user, data, by)
        today = users.today_for(user)
        units = users.units_for(user)
        on, kg, err = _check(data, today)
        if err:
            return err
        if _trusted_confirmation is not None or (by == "claude" and data.get("intent") == "bodyweight"):
            baseline = _baseline(s, user.id, on)
            secret = get_settings().session_key
            now = int(db.utcnow().timestamp())
            previous = sum(Decimal(str(w)) for _, _, w in baseline) / len(baseline) if baseline else None
            if _trusted_confirmation is not None:
                if (by != "web" or not consent.can_log(user.id, s) or truthy(data.get("allow_repeat"))
                        or not _check_confirmation(_trusted_confirmation, secret, user.id, on, kg, baseline, now)):
                    return rules.error("invalid_confirmation", "This confirmation is no longer valid.",
                                       "Review the current weigh-in and confirm the exact value again.")
            elif previous is not None and abs(Decimal(str(kg)) - previous) > previous * Decimal("0.03"):
                out = rules.error("ask_first", "This body weight differs from the recent average by more than 3%.",
                                  "Ask the person to confirm it on Spotter before logging.")
                out["links"] = {"day": links.page("day", date=on)}
                if secret:
                    out["confirmation"] = _confirmation(secret, user.id, on, kg, baseline, now)
                return out
        key = weigh_in_key(on, kg)

        first = None if truthy(data.get("allow_repeat")) else find_duplicate(s, Bodyweight, user.id, on, key)
        was = None
        if first is not None:
            row, replaced, note = first, None, duplicate_note("weigh-in")
        else:
            live = s.scalar(select(Bodyweight).where(Bodyweight.user_id == user.id, Bodyweight.date == on,
                                                     Bodyweight.deleted_at.is_(None)))
            replaced = note = None
            if live is not None:
                live.deleted_at = db.utcnow()
                # Its own flush, so the old row is out of the one-live-per-day index before the new
                # row exists, by construction rather than by the order SQLAlchemy picks within a flush.
                s.flush()
                replaced = row_dict(live)
                was = pair(live.kg, kg, "weigh_in", units=units)
                note = (f"Replaced the {formatting.day(on, today)} weigh-in of {was[0]}: "
                        "one weigh-in a day. The earlier weigh-in is kept, not erased, and can be brought back later. "
                        "Its id is under replaced.")
            row = Bodyweight(user_id=user.id, date=on, kg=kg, logged_by=by, dedupe_key=key)
            s.add(row)
            s.flush()

        points = [(b.date, b.kg) for b in weigh_ins(s, user.id, today)]  # in the one order
        out = {
            "kind": KIND, "id": row.id, "duplicate": first is not None, "weigh_in": row_dict(row),
            "replaced": replaced,
            "recent": [{"date": d.isoformat(), "kg": w} for d, w in reversed(points[-RECENT_WEIGH_INS:])],
            "trend": _trend(points, today), "how": HOW,
            "summary": _summary(row, first is not None, was, points, today, units),
            "links": {"progress": links.page("progress")},
        }
        if note:
            out["note"] = note
        return with_units_note(out, user, sent(data.get("lb")), False)


def _summary(row: Bodyweight, duplicate: bool, was: tuple[str, str] | None, points: list, today: date,
             units) -> str:
    """The weigh-in in one line (R14), in the person's units. A replace names the one replaced, the pair widened
    together (common.pair), and the trend's 7-day average follows when the trend has one."""
    if duplicate:
        return (f"Already logged: {formatting.show(row.kg, 'weigh_in', units=units)} on "
                f"{formatting.day(row.date, today)}. Nothing new was written.")
    if was is None:
        text = weigh_in_text(row.kg, row.date, today, units)
    else:
        text = f"Weigh-in {was[1]} on {formatting.day(row.date, today)}. It replaces {was[0]}, kept, not erased."
    trend = metrics.bodyweight_trend(series(points, today), today)
    if trend is not None and trend["now_avg"] is not None:
        text += f" 7-day average {formatting.show(trend['now_avg'], 'bodyweight_derived', units=units)}."
    return text
