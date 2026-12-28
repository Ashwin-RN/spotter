"""The person's choices: the three boxes, and what each allows (contract consent-and-policy.md).

The boxes, in order (BOXES): terms (box 1, the Terms: an account is made only with it), health (box 2, keeping health
data) and assistant (box 3, sending it to the person's assistant). Each yes and each take-back is one consent_event
row: the box, the action, the date of the pages it was given against (POLICY_DATE) and when. One row a box a change:
a yes for a box already given at the current version writes nothing, and so does a take-back of a box not given.

POLICY_DATE is the date the policy pages show and each yes stores as its version (decisions 5, 27 and 31).
ASK_AGAIN_BEFORE is the second date: a yes stored against an older version is asked again, as if never given. They
were the same date at the release; a wording fix has moved the first since. A wording fix moves POLICY_DATE only;
a change that needs a new yes moves both.

state(user)
    Each box's yes at the current version, or None: for each box the latest row decides, by id. A take-back after a
    yes reads not given; a yes stored against a version older than ASK_AGAIN_BEFORE reads not given. A read: no lock.

can_log(user), can_share(user)
    Boxes 1 and 2 given; boxes 1, 2 and 3 given.

notes(events)
    What boxes 2 and 3 say of the person's notes (contract first-chat.md, A10): {keep, share}. The boxes name notes since
    NOTES_SINCE, so a yes stored against an older version says nothing of them. memory.choices goes by it until the person
    chooses on Settings.

agree(user_id, boxes, s=None), take_back(user_id, box, s=None)
    The two writes. Each locks the person's row first (common.lock_user), then reads the state and writes a row only
    for a box that changes. Never the write limit: the person must always be able to say yes and to take a yes back,
    as with set_claude_can. Neither touches the user row's columns. Given a session, the write runs in the caller's
    transaction (a new account and its yeses in one transaction); otherwise in its own. agree takes the form's drawn
    (D24): a form that would give a box and was drawn against another policy date or another newest choice writes
    nothing and answers STALE.

drawn_choices(user_id), newest_event(user_id)
    What a choices form shows and the newest choice it is drawn against, read in one query (D24); the newest alone.

stopped(s, user_id)
    When the person last took box 2 back, and whether it still is: what decides whether a call's row in the call log
    may hold the account's number (calllog._account_of).

Nothing here reads an IP address or a browser's name, and nothing is exported.
"""

from contextlib import contextmanager
from datetime import date, datetime
from typing import Iterator

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import weight_store as store
from app import db
from app.models import CONSENT_ACTIONS, CONSENT_BOXES, ConsentEvent, User
from app.rules import error, quote
from app.services.common import lock_user, no_account

POLICY_DATE = date(2026, 12, 29)  # the day of the last wording change (a change is told by email)
ASK_AGAIN_BEFORE = date(2026, 12, 5)  # a yes stored against a version older than this is asked again (D27)
NOTES_SINCE = date(2026, 12, 28)  # the boxes name what the person tells of themselves since this version
BOXES = CONSENT_BOXES  # terms, health, assistant: boxes 1, 2 and 3
YES, TAKE_BACK = CONSENT_ACTIONS


def _id(user: User | int) -> int:
    return user if isinstance(user, int) else user.id


@contextmanager
def _session(s: Session | None) -> Iterator[Session]:
    """The caller's session as it is, or a unit of work of its own."""
    if s is not None:
        yield s
    else:
        with db.session_scope() as own:
            yield own


def _events(s: Session, user_id: int) -> list[ConsentEvent]:
    return list(s.scalars(select(ConsentEvent).where(ConsentEvent.user_id == user_id).order_by(ConsentEvent.id)))


def _given(events: list[ConsentEvent], since: date | None = None) -> dict[str, datetime | None]:
    latest: dict[str, ConsentEvent] = {row.box: row for row in events}  # by id: the latest row a box decides
    return {box: (row.at if (row := latest.get(box)) is not None and row.action == YES
                  and row.policy_version >= (since or ASK_AGAIN_BEFORE) else None)
            for box in BOXES}


def _state(s: Session, user_id: int) -> dict[str, datetime | None]:
    return _given(_events(s, user_id))


def drawn_choices(user_id: int, s: Session | None = None) -> tuple[dict[str, datetime | None], int | None]:
    """D24: (the choices a form shows, the id of the newest consent event or None), read in one query, so the two
    cannot come from two moments. A read: no lock."""
    if s is None:
        with db.new_session() as own:
            return drawn_choices(user_id, own)
    events = _events(s, user_id)
    return _given(events), (events[-1].id if events else None)


def stopped(s: Session, user_id: int) -> tuple[datetime | None, bool]:
    """(when box 2, keeping health data, was last taken back, or None; whether it still is). A yes that only an older
    version of the pages holds is no take-back. The caller holds the person's row (calllog._account_of)."""
    rows = [row for row in _events(s, user_id) if row.box == "health"]
    back = [row for row in rows if row.action == TAKE_BACK]
    return (back[-1].at, rows[-1] is back[-1]) if back else (None, False)


def newest_event(user_id: int, s: Session | None = None) -> int | None:
    """The id of this person's newest consent event, or None: what a choices form is drawn against (D24)."""
    if s is not None:
        return s.scalar(select(func.max(ConsentEvent.id)).where(ConsentEvent.user_id == user_id))
    with db.new_session() as own:
        return newest_event(user_id, own)


def state(user: User | int, s: Session | None = None) -> dict[str, datetime | None]:
    """{terms, health, assistant}: when each box's yes at the current version was given, or None. See the module
    notes."""
    if s is not None:
        return _state(s, _id(user))
    with db.new_session() as own:
        return _state(own, _id(user))


def can_log(user: User | int, s: Session | None = None) -> bool:
    """Boxes 1 and 2 given: Spotter may keep this person's health data."""
    given = state(user, s)
    return given["terms"] is not None and given["health"] is not None


def can_share(user: User | int, s: Session | None = None) -> bool:
    """Boxes 1, 2 and 3 given: Spotter may also send it to the person's assistant."""
    return all(at is not None for at in state(user, s).values())


def notes(events: list[ConsentEvent]) -> dict[str, bool]:
    """{keep, share}: whether the boxes given say yes to notes, kept and sent, by the person's events in order. See the module
    notes."""
    named = _given(events, NOTES_SINCE)
    keep = _given(events)["terms"] is not None and named["health"] is not None
    return {"keep": keep, "share": keep and named["assistant"] is not None}


def _unknown(box) -> dict:
    return error("invalid_field", f"'{quote(box)}' is not one of the boxes.", f"Use one of: {', '.join(BOXES)}.")


def _write(s: Session, user_id: int, box: str, action: str) -> None:
    store.revoke(s, user_id)
    s.add(ConsentEvent(user_id=user_id, box=box, action=action, policy_version=POLICY_DATE, at=db.utcnow()))


STALE = {"error": "stale"}  # agree's answer to a form drawn before the pages or the person's choices changed (D24)
_ANY = object()  # no drawn sent: taken as before


def agree(user_id: int, boxes, s: Session | None = None, drawn: object = _ANY) -> dict:
    """Records a yes for each of boxes not given at the current version. Returns {changed: [the boxes given now, in
    BOXES' order]} or {error, message, fix}, or STALE. See the module notes. drawn (D24): (the policy date as ISO
    text, the newest consent event's id or None) the form was drawn with. Compared under the lock: a form whose boxes
    are all given already is never stale ({changed: []}); otherwise a form drawn with another policy date or another
    newest event is STALE, and nothing is written."""
    wanted = list(boxes)
    for box in wanted:
        if box not in BOXES:
            return _unknown(box)
    with _session(s) as session:
        if lock_user(session, user_id) is None:
            return no_account()
        given = _state(session, user_id)
        changed = [box for box in BOXES if box in wanted and given[box] is None]
        if changed and drawn is not _ANY and drawn != (POLICY_DATE.isoformat(), newest_event(user_id, session)):
            return STALE
        for box in changed:
            _write(session, user_id, box, YES)
        session.flush()
        return {"changed": changed}


def take_back(user_id: int, box: str, s: Session | None = None) -> dict:
    """Records a take-back of box when its yes is given. Returns {changed: [box] or []} or {error, message, fix}.
    See the module notes."""
    if box not in BOXES:
        return _unknown(box)
    with _session(s) as session:
        if lock_user(session, user_id) is None:
            return no_account()
        if _state(session, user_id)[box] is None:
            return {"changed": []}
        _write(session, user_id, box, TAKE_BACK)
        session.flush()
        return {"changed": [box]}
