"""The model slot for files the import page does not recognise (Stage 9, package P5): built, and OFF.

The order a file's columns are read in stays: known signatures first (app/static/import.js, SHAPES), then the code's
guesses from each column's name and its values' shapes, then the person, who confirms every column. A model would come
after the code's guesses and before the person, only on the person's press, and the code would check what it proposed.
It is not built past this seam: no network, no key, no model call, no package. config.Settings.import_model is off,
and nothing reads it to any effect yet. docs/rebirth.md says what switching it on would need.

column_shapes(headers, rows) -> [{name, date, number, text, empty}]
    What a model would be sent for a file: each column's name and, of its values, how many look like a date, a
    number, text, or are empty. Counts only: never a value.
propose(columns) -> {available: False, reason}
    The seam. Given column_shapes' list, a proposed mapping, once there is an implementation. Its only one today
    answers "not available", whatever the setting says. A list that is not column_shapes' shape is refused, so a value
    cannot ride in beside the counts.
"""

import re

LOOKS = ("date", "number", "text", "empty")
COLUMNS = 200  # import_file.HEADERS
NAME_CHARACTERS = 200  # import_file.HEADER_CHARACTERS
NOT_AVAILABLE = {"available": False, "reason": "not_available"}
_DATE = re.compile(r"\d{4}-\d{1,2}-\d{1,2}([ T].*)?|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}( .*)?"
                   r"|\d{1,2} [A-Za-z]{3,9},? \d{4}(,? .*)?|[A-Za-z]{3,9} \d{1,2},? \d{4}(,? .*)?")
_NUMBER = re.compile(r"[+-]?(\d+([.,]\d+)?|[.,]\d+)")


def look(value) -> str:
    """Which of LOOKS one value looks like."""
    text = "" if value is None else str(value).strip()
    if not text:
        return "empty"
    if _NUMBER.fullmatch(text):
        return "number"
    if _DATE.fullmatch(text):
        return "date"
    return "text"


def column_shapes(headers: list[str], rows: list[list]) -> list[dict]:
    """See the module notes. A row shorter than the header counts its missing cells as empty."""
    out = []
    for k, name in enumerate(headers[:COLUMNS]):
        counts = dict.fromkeys(LOOKS, 0)
        for row in rows:
            counts[look(row[k] if k < len(row) else None)] += 1
        out.append({"name": str(name)[:NAME_CHARACTERS], **counts})
    return out


def _shaped(columns) -> bool:
    return isinstance(columns, list) and 0 < len(columns) <= COLUMNS and all(
        isinstance(c, dict) and set(c) == {"name", *LOOKS} and isinstance(c["name"], str)
        and len(c["name"]) <= NAME_CHARACTERS
        and all(type(c[k]) is int and c[k] >= 0 for k in LOOKS) for c in columns)


def propose(columns) -> dict:
    """See the module notes."""
    if not _shaped(columns):
        return {"available": False, "reason": "not_column_shapes"}
    return dict(NOT_AVAILABLE)
