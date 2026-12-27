from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from app import lifting


@dataclass(frozen=True, slots=True)
class Climb:
    date: date
    scale: str
    grade: str
    attempts: int | None  # None where nobody said how many
    completed: bool

    def __post_init__(self):
        if not isinstance(self.scale, str) or not self.scale.strip():
            raise ValueError("A climb needs a grading scale.")
        if not isinstance(self.grade, str) or not self.grade.strip():
            raise ValueError("A climb needs a grade.")
        if self.attempts is not None and (type(self.attempts) is not int or self.attempts < 1):
            raise ValueError("Attempts must be a positive integer, or none.")
        if type(self.completed) is not bool:
            raise ValueError("Completion must be true or false.")


def climbing_progress(
    records: Iterable[Climb], *, start: date, end: date, scale: str | None = None
) -> dict:
    if start > end:
        raise ValueError("Start must not be after end.")
    groups = {}
    for record in records:
        if not start <= record.date <= end or (scale is not None and scale != record.scale):
            continue
        groups.setdefault((record.scale, record.grade), []).append(record)
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "scale": scale,
        "groups": [
            {"scale": system, "grade": grade, **_counts(some)}
            for (system, grade), some in sorted(groups.items(), key=lambda group: group[0])
        ],
        "comparison": "Compare within the same grading scale and grade. No grade conversion is applied.",
    }


def _counts(climbs: list[Climb]) -> dict:
    """attempts_given_for: there only when the tries were given for some of the climbs and not for all."""
    tries, given = lifting.tries(climbs)
    out = {"climbs": len(climbs), "attempts": tries, "completed": sum(x.completed for x in climbs),
           "first_attempt_completions": lifting.first_tries(climbs) if given else None}
    return {**out, "attempts_given_for": given} if 0 < given < len(climbs) else out


def _number(value: Decimal | None, *, zero: bool) -> bool:
    return isinstance(value, Decimal) and value.is_finite() and (value >= 0 if zero else value > 0)


@dataclass(frozen=True, slots=True)
class FoodLog:
    date: date
    food_id: str
    name: str
    venue: str | None
    basis_amount: Decimal
    basis_unit: str
    kcal: Decimal
    source: str
    estimated: bool

    def __post_init__(self):
        if not all(isinstance(v, str) and v.strip() for v in (self.food_id, self.name, self.basis_unit, self.source)):
            raise ValueError("A food log needs a confirmed food identity, name, unit and source.")
        if not _number(self.basis_amount, zero=False) or not _number(self.kcal, zero=True):
            raise ValueError("A food log needs a positive serving basis and non-negative calories.")
        if type(self.estimated) is not bool:
            raise ValueError("The estimate flag must be true or false.")


def _normalized(value: str | None) -> str:
    return " ".join((value or "").casefold().split())


def repeat_food(
    records: Iterable[FoodLog],
    *,
    name: str,
    venue: str | None = None,
    confirmed_food_id: str | None = None,
    amount: Decimal | None = None,
    unit: str | None = None,
) -> dict:
    name_key, venue_key = _normalized(name), _normalized(venue)
    matched = [
        row for row in records if name_key and _normalized(row.name) == name_key
        and (venue is None or _normalized(row.venue) == venue_key)
    ]
    if not matched:
        return {"status": "no_match", "question": "Do you have serving or nutrition details for that item?"}

    if confirmed_food_id is None:
        by_id = {}
        for row in sorted(matched, key=lambda item: item.date, reverse=True):
            by_id.setdefault(row.food_id, row)
        options = [
            {"food_id": row.food_id, "name": row.name, "venue": row.venue}
            for row in sorted(by_id.values(), key=lambda row: row.food_id)
        ]
        question = "Is this the same item you logged before?" if len(options) == 1 else "Which previous item is this?"
        return {"status": "confirm_match", "options": options, "question": question}

    matching_id = [row for row in matched if row.food_id == confirmed_food_id]
    if not matching_id:
        return {"status": "invalid_match", "question": "Which previously logged item did you mean?"}
    newest_date = max(row.date for row in matching_id)
    latest = {row for row in matching_id if row.date == newest_date}
    if len({(r.basis_amount, r.basis_unit, r.kcal, r.source, r.estimated) for r in latest}) > 1:
        return {"status": "ambiguous_basis", "question": "Which serving details apply this time?"}

    row = min(latest, key=lambda r: (r.name, r.venue or ""))
    out = {
        "food_id": row.food_id,
        "confirmed_logs": len(matching_id),
        "basis_amount": str(row.basis_amount),
        "basis_unit": row.basis_unit,
        "basis_date": row.date.isoformat(),
        "source": row.source,
        "estimated": row.estimated,
    }
    if not _number(amount, zero=False) or _normalized(unit) != _normalized(row.basis_unit):
        return {**out, "status": "needs_portion", "question": f"How much did you have, in {row.basis_unit}?"}

    kcal = (amount * row.kcal / row.basis_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {**out, "status": "ready", "kcal": str(kcal)}
