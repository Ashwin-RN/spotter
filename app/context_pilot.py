from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path
from typing import Literal

from app.services import consent, progress


_CONTRACT = Path(__file__).resolve().parent.parent / "playbooks" / "plateau.md"
_JOB = "progress.plateau"


def guide_bytes(path: Path) -> bytes:
    """A guide file's bytes with every line ending as LF: the one way a guide file is read (the plateau review here,
    guide's topics in mcp_server, the guide's version in services/progress). A checkout can give the same file CRLF
    line endings (git on Windows): the guide's text and its version are the file's, never the checkout's. Only a line
    ending is changed; a carriage return that ends no line stays."""
    return path.read_bytes().replace(b"\r\n", b"\n")
_KINDS = {"constraint", "schedule", "aim", "intention", "coverage", "source"}
_GENERAL = {"schedule", "coverage"}


@dataclass(frozen=True)
class ContextRecord:
    account_id: int
    kind: str
    scope: str
    text: str
    confirmed_on: date | None
    expires_on: date | None = None
    source_domain: str | None = None


@dataclass(frozen=True)
class PlanCoverage:
    account_id: int
    exercise: str
    start: date
    end: date
    planned: int
    done: int

    def __post_init__(self):
        if (self.start > self.end or type(self.planned) is not int or self.planned < 0
                or type(self.done) is not int or self.done < 0):
            raise ValueError("invalid plan coverage")


def plateau(
    account_id: int,
    exercise: str,
    *,
    records: tuple[ContextRecord, ...] = (),
    plan: PlanCoverage | None = None,
    gap: Literal["sleep"] | None = None,
    has_sleep_data: bool = False,
    expected_version: str | None = None,
    session=None,
) -> dict:
    if not consent.can_share(account_id, session):
        return {"error": "sharing_not_allowed"}
    try:
        contract = guide_bytes(_CONTRACT)
    except OSError:
        return {"error": "playbook_unavailable"}
    version = sha256(contract).hexdigest()
    if expected_version is not None and version != expected_version:
        return {"error": "playbook_changed"}
    result = progress.get_progress(account_id, exercise, session=session)
    if "error" in result:
        return result
    if "lift" not in result:
        return {"error": "select_one_strength_exercise"}

    lift = result["lift"]
    exercise = lift["exercise"]
    today = date.fromisoformat(result["today"])
    present = tuple(
        row for row in records
        if row.account_id == account_id and row.kind in _KINDS and row.confirmed_on is not None
        and row.confirmed_on <= today and (row.expires_on is None or today <= row.expires_on)
        and bool(row.text.strip())
    )
    latest = sorted(present, key=lambda row: row.confirmed_on, reverse=True)
    relevant = [
        {"kind": row.kind, "text": row.text[:160], "confirmed_on": row.confirmed_on.isoformat()}
        for row in latest
        if row.kind != "source" and (row.scope == exercise or (row.scope == "all" and row.kind in _GENERAL))
    ][:6]
    points = lift["estimated_max_over_time"]
    start = points[0]["date"] if points else None
    end = points[-1]["date"] if points else None
    matched_plan = None
    if (plan is not None and start is not None and plan.account_id == account_id
            and plan.exercise == exercise and plan.start.isoformat() == start and plan.end.isoformat() == end):
        matched_plan = {"start": start, "end": end, "planned": plan.planned, "done": plan.done}
    app = None  # the sleep app the person named, read only when the question would be about sleep
    if lift["sessions"] >= 2 and gap == "sleep" and not has_sleep_data:
        app = next((row.text[:80] for row in latest if row.kind == "source" and row.source_domain == "sleep"
                    and row.scope in ("all", exercise)), None)
    follow_up = progress.plateau_question(exercise, lift["sessions"], gap, has_sleep_data, app)
    if session is None and not consent.can_share(account_id):
        return {"error": "sharing_not_allowed"}
    return {
        "job": _JOB,
        "playbook_version": version,
        "exercise": exercise,
        "evidence": {
            "source": "get_progress",
            "observed_start": start,
            "observed_end": end,
            "sessions": lift["sessions"],
            "estimated_max_kg": lift["current_estimated_max_kg"],
            "best_set": lift["best_set"],
            "trend": lift["trend"],
            "method": result["how"],
            "movement": lift["moved"],
            "same_weeks": lift["same_weeks"],
            "plan": matched_plan,
        },
        "context": relevant,
        "follow_up": follow_up,
        "limit": "These observations do not establish a cause.",
    }
