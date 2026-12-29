"""Who a signed-in person is, and what day it is for them.

Both sign-in paths end here. A user is keyed on (provider, subject). The provider comes from the settings, never
from a token, so a different issuer can never split one person into two accounts.

Since consent-and-policy.md an account is made only on Spotter's own page, with the person's yes, so finding and
making are apart (K2):
    find_user(subject)                       the row, or None. No insert, no refresh: a read
    refresh_user(user, email, name, issuer)  what changed, and last_seen_at, as user_for_identity refreshes a row
    signups_closed()                         the cap's refusal for a new account today, or None
    create_user(subject, email, name, issuer, s)  the cap, then the insert; with s, in the caller's transaction
user_for_identity() still finds or creates in one step (decision 30): it stays, unchanged, until a later tidy.

"Today" for a person is the date in their own time zone. Until they set one, it is UTC.

The person's units (contract units.md): units_for(user) gives formatting.Units(weight, distance), kg and km while a
column is null, for every text a service or a page writes; units_set(user) says whether each was chosen, for
common.units_note. Every stored number stays in kg and km.
"""

import importlib.resources
import unicodedata
import zoneinfo
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo, available_timezones

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db, formatting
from app.config import get_settings
from app.models import User

LAST_SEEN_EVERY = timedelta(minutes=1)
SUBJECT_MAX, EMAIL_MAX, NAME_MAX, ISSUER_MAX = 255, 320, 128, 255  # the column lengths
# D23: the direction and invisible marks _clean takes out of what the provider sends, by code point, with every control
# character. U+200C and U+200D (the zero-width non-joiner and joiner) stay: real names use them.
HIDDEN = frozenset({0x061C, 0x200B, 0x200E, 0x200F, *range(0x202A, 0x202F), 0x2060, *range(0x2066, 0x206A), 0xFEFF})


def error(code: str, message: str, fix: str) -> dict:
    return {"error": code, "message": message, "fix": fix}


def _clean(value: object, limit: int, cut: bool) -> str | None:
    """A usable new value, or None, with the control characters and HIDDEN's marks taken out first (D23). Too long:
    cut to fit (email, name) or dropped (issuer)."""
    if not isinstance(value, str):
        return None
    value = "".join(ch for ch in value if ord(ch) not in HIDDEN and unicodedata.category(ch) != "Cc").strip()
    if not value:
        return None
    if len(value) > limit:
        return value[:limit] if cut else None
    return value


def _find(session: Session, provider: str, subject: str) -> User | None:
    return session.scalar(select(User).where(User.provider == provider, User.subject == subject))


def utc_day(at: datetime) -> date:
    """D20: the UTC day of a creation time (a time with no zone is taken as UTC, as the database gives it)."""
    return (at.astimezone(timezone.utc) if at.tzinfo is not None else at).date()


def _signups_today(session: Session, now: datetime) -> int:
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return session.scalar(select(func.count()).select_from(User).where(User.created_at >= midnight)) or 0


def _no_more(now: datetime, cap: int) -> dict:
    """The refusal once a day's new accounts are made. The day they are counted by is UTC's, which is nobody's own, so it says
    how long that day still is, in whole hours and never too few, and names no time. A cap of 0 is no day's: it is closed."""
    if not cap:
        return error("signups_closed", "Spotter is not taking new accounts right now.", "Try again another day.")
    left = 24 - now.hour
    return error("signups_closed", "Spotter is not taking any more new accounts today.",
                 f"Try again in {left} hour{'s' if left != 1 else ''}.")


def _refresh(session: Session, user: User, email: str | None, name: str | None, issuer: str | None) -> None:
    """Update what changed. A missing value never erases one the other sign-in path supplied."""
    now = db.utcnow()
    edited = False
    for field, value in (("email", email), ("name", name), ("issuer", issuer)):
        if value is not None and value != getattr(user, field):
            setattr(user, field, value)
            edited = True
    if edited:
        user.updated_at = now
    if edited or user.last_seen_at is None or now - user.last_seen_at >= LAST_SEEN_EVERY:
        user.last_seen_at = now
    if session.dirty:
        session.commit()


def user_for_identity(subject: str | None, email: str | None, name: str | None,
                      issuer: str | None = None) -> User | dict:
    """The user row for this person, created on their first sign-in, or {error, message, fix}.

    With no daily signup cap set (SIGNUPS_PER_DAY unset or blank), every first sign-in gets an account
    and today's accounts are not counted. A cap set is a soft limit: it counts today's accounts, then
    inserts, without a lock. Simultaneous first sign-ins can each see room under the cap, so it can be
    passed by at most the number of first sign-ins in flight at that moment. That is acceptable for a
    rate limit. A cap of 0 takes no new accounts.
    """
    if not isinstance(subject, str) or not subject.strip():
        return error("no_subject", "The sign-in did not say who this is.",
                     "Sign in again. If it keeps happening, the sign-in provider is not sending a user id.")
    subject = subject.strip()
    if len(subject) > SUBJECT_MAX:
        return error("no_subject", f"The sign-in's user id is longer than {SUBJECT_MAX} characters.",
                     "Sign in again. If it keeps happening, the sign-in provider is sending an id Spotter "
                     "cannot store.")
    email, name = _clean(email, EMAIL_MAX, cut=True), _clean(name, NAME_MAX, cut=True)
    issuer = _clean(issuer, ISSUER_MAX, cut=False)
    settings = get_settings()
    provider = settings.auth_provider

    with db.new_session() as session:
        user = _find(session, provider, subject)
        if user is not None:
            _refresh(session, user, email, name, issuer)
            return user

        now = db.utcnow()
        cap = settings.signups_per_day
        if cap is not None and _signups_today(session, now) >= cap:
            return _no_more(now, cap)
        user = User(provider=provider, subject=subject, email=email, name=name, issuer=issuer,
                    created_at=now, updated_at=now, last_seen_at=now)
        session.add(user)
        try:
            session.commit()
            return user
        except IntegrityError:
            # Another first sign-in for the same person won the race. Use its row.
            session.rollback()
            user = _find(session, provider, subject)
            if user is None:
                raise
            _refresh(session, user, email, name, issuer)
            return user


# ---------------------------------------------------------------- find and create apart (consent-and-policy.md, K2)

def _subject(subject: object) -> str | dict:
    """The subject as stored, or the no_subject error: the same checks as user_for_identity's."""
    if not isinstance(subject, str) or not subject.strip():
        return error("no_subject", "The sign-in did not say who this is.",
                     "Sign in again. If it keeps happening, the sign-in provider is not sending a user id.")
    subject = subject.strip()
    if len(subject) > SUBJECT_MAX:
        return error("no_subject", f"The sign-in's user id is longer than {SUBJECT_MAX} characters.",
                     "Sign in again. If it keeps happening, the sign-in provider is sending an id Spotter "
                     "cannot store.")
    return subject


def find_user(subject: str | None) -> User | None:
    """The user row of this subject under the running provider, or None: none made yet, or a subject no row can
    have (missing, blank or too long). Inserts nothing and refreshes nothing."""
    subject = _subject(subject)
    if isinstance(subject, dict):
        return None
    with db.new_session() as session:
        return _find(session, get_settings().auth_provider, subject)


def refresh_user(user: User, email: str | None, name: str | None, issuer: str | None = None) -> User:
    """The row with what changed written (a missing value never erases one) and last_seen_at touched at most once a
    minute, as user_for_identity refreshes a row it finds. The row as it is now; the given row when it is gone."""
    email, name = _clean(email, EMAIL_MAX, cut=True), _clean(name, NAME_MAX, cut=True)
    issuer = _clean(issuer, ISSUER_MAX, cut=False)
    with db.new_session() as session:
        found = session.get(User, user.id)
        if found is None:
            return user
        _refresh(session, found, email, name, issuer)
        return found


def signups_closed(session: Session | None = None, made_here: tuple = ()) -> dict | None:
    """The refusal of a new account today when SIGNUPS_PER_DAY is set and today's accounts reach it, else None. With
    no cap set, nothing is counted. A soft limit, as user_for_identity's.

    made_here (D20): (id, created_at) of every account this process made, one a creation, deleted ones included (the
    web's sign-up book). Today's count is each of them whose created_at falls on today's UTC day, plus the rows still
    there made today by anything else. A row is matched to a creation by its number and creation time together, so a
    make, delete, make counts twice even when a number is reused, and a delete cannot lower the count."""
    cap = get_settings().signups_per_day
    if cap is None:
        return None
    if session is None:
        with db.new_session() as own:
            return signups_closed(own, made_here)
    now = db.utcnow()
    mine = {made for made in made_here if made[1] is not None and utc_day(made[1]) == now.date()}
    # Today's rows first, then the book's still there: a delete committed between the two reads counts its account
    # twice, never in neither, so the count fails safe (D20)
    today = _signups_today(session, now)
    still_there = ({(row.id, row.created_at) for row in session.execute(
        select(User.id, User.created_at).where(User.id.in_([number for number, _ in mine])))} & mine) if mine else set()
    if len(mine) + today - len(still_there) >= cap:
        return _no_more(now, cap)
    return None


def create_user(subject: str | None, email: str | None, name: str | None, issuer: str | None = None,
                s: Session | None = None) -> User | dict:
    """The new user row for this subject, or {error, message, fix}: no_subject, or signups_closed (the cap first).
    A row the subject already has is returned as it is, so a form sent twice makes one account.

    With s, the insert runs in the caller's transaction and is flushed, not committed, so the caller's yeses go in
    with it (K4); a row another request inserts at the same moment then raises IntegrityError to the caller, whose
    whole transaction rolls back. Without s, it commits on its own, and a row that won such a race is returned."""
    subject = _subject(subject)
    if isinstance(subject, dict):
        return subject
    email, name = _clean(email, EMAIL_MAX, cut=True), _clean(name, NAME_MAX, cut=True)
    issuer = _clean(issuer, ISSUER_MAX, cut=False)
    provider = get_settings().auth_provider
    if s is not None:
        return _create(s, provider, subject, email, name, issuer)
    with db.new_session() as session:
        try:
            made = _create(session, provider, subject, email, name, issuer)
            if not isinstance(made, dict):
                session.commit()
            return made
        except IntegrityError:
            session.rollback()  # another first sign-in for the same person won the race: its row
            user = _find(session, provider, subject)
            if user is None:
                raise
            return user


def _create(session: Session, provider: str, subject: str, email: str | None, name: str | None,
            issuer: str | None) -> User | dict:
    """The row found, the cap's refusal, or a new row added and flushed in this session."""
    user = _find(session, provider, subject)
    if user is not None:
        return user
    refused = signups_closed(session)
    if refused is not None:
        return refused
    now = db.utcnow()
    user = User(provider=provider, subject=subject, email=email, name=name, issuer=issuer,
                created_at=now, updated_at=now, last_seen_at=now)
    session.add(user)
    session.flush()
    return user


# ---------------------------------------------------------------- time zones and "today"

@lru_cache(maxsize=1)
def _zone_names() -> frozenset[str]:
    """Every name the zone database holds, aliases and abbreviations included."""
    return frozenset(available_timezones())


def _tz_file(name: str) -> str | None:
    """A file from the tz database, found where zoneinfo finds its data: the system folders first,
    then the tzdata package. None when neither has it."""
    for folder in zoneinfo.TZPATH:
        candidate = Path(folder) / name
        if candidate.is_file():
            return candidate.read_text(encoding="utf-8", errors="replace")
    try:
        return (importlib.resources.files("tzdata") / "zoneinfo" / name).read_text(encoding="utf-8")
    except (ModuleNotFoundError, OSError):
        return None


def _fold(name: str) -> str:
    """The form zone names are compared in: no surrounding spaces, spaces as underscores, any case."""
    return "_".join(name.split()).casefold()


# Old names the link data sends to another country's city, because that city has had the same clocks
# since 1970. Each goes to its own country's zone instead. Checked by hand against every old name in the
# data (tests/test_users.py holds the reviewed list, so a new old name fails a test until it is checked).
OLD_NAMES = {
    "Africa/Asmera": "Africa/Asmara",              # Eritrea, not Kenya
    "Africa/Timbuktu": "Africa/Bamako",            # Mali, not Ivory Coast
    "America/Coral_Harbour": "America/Atikokan",   # Canada, not Panama
    "America/Virgin": "America/St_Thomas",         # US Virgin Islands, not Puerto Rico
    "Antarctica/South_Pole": "Antarctica/McMurdo",  # Antarctica, not New Zealand
    "Atlantic/Jan_Mayen": "Arctic/Longyearbyen",   # Svalbard and Jan Mayen, not Germany
    "Pacific/Ponape": "Pacific/Pohnpei",           # Micronesia, not the Solomon Islands
    "Pacific/Truk": "Pacific/Chuuk",               # Micronesia, not Papua New Guinea
    "Pacific/Yap": "Pacific/Chuuk",                # Micronesia, not Papua New Guinea
}


@lru_cache(maxsize=1)
def _zone_tables() -> tuple[dict[str, str], dict[str, str], frozenset[str] | None]:
    """(accepted names by folded form, old name -> current name, current names or None).

    Accepted: Area/Location names, and UTC. Not accepted, though the zone database holds them:
    abbreviation zones (EST, CET), GMT, fixed offsets (Etc/GMT+5) and other single-word aliases.
    UTC is always accepted, even on a machine with no zone data.
    Current names are zone.tab's: every country's own zones (Europe/Oslo, Asia/Kolkata), plus UTC.
    An accepted name that is not current is an old alias: OLD_NAMES first, then the database's link
    to a current name (Asia/Calcutta -> Asia/Kolkata). A current name is never rewritten, even where
    the database links it to another city with the same clocks (Europe/Oslo stays Europe/Oslo).
    Without zone.tab or the link data, old names stand as given."""
    accepted = sorted({n for n in _zone_names()
                       if ("/" in n and not n.startswith(("Etc/", "posix/", "right/"))) or n in ("UTC", "Etc/UTC")}
                      | {"UTC"})
    by_folded = {_fold(n): n for n in accepted}
    table = _tz_file("zone.tab")
    current = None
    if table is not None:
        listed = {line.split("\t")[2] for line in table.splitlines()
                  if line and not line.startswith("#") and len(line.split("\t")) >= 3}
        current = frozenset((listed & set(accepted)) | {"UTC"})
    links: dict[str, str] = {}
    for line in (_tz_file("tzdata.zi") or "").splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0] == "L":
            links[parts[2]] = parts[1]
    aliases = {"Etc/UTC": "UTC"}
    for name in accepted:
        if current is None or name in current:
            continue
        target = OLD_NAMES.get(name) if OLD_NAMES.get(name) in current else links.get(name)
        for _ in range(5):  # links point at zones, but follow a short chain if one ever appears
            if target is None or target in current:
                break
            target = links.get(target)
        if target in current:
            aliases[name] = target
    return by_folded, aliases, current


def canonical_zone(name: object) -> str | None:
    """The one check of a time zone name: the stored form of `name`, or None when it is not a zone a
    person can live in. The form is forgiven (surrounding spaces, letter case, spaces for
    underscores) and an old alias becomes its current name; the meaning is not forgiven:
    abbreviations, GMT, offsets and bare places give None. UTC is valid."""
    if not isinstance(name, str) or len(name) > 200:
        return None
    by_folded, aliases, _ = _zone_tables()
    found = by_folded.get(_fold(name))
    return aliases.get(found, found) if found is not None else None


def current_zone_names() -> tuple[str, ...]:
    """The names to offer a person choosing a zone, sorted: zone.tab's current names and UTC. Without
    zone.tab, every accepted name in its stored form. Each one survives canonical_zone unchanged."""
    by_folded, aliases, current = _zone_tables()
    if current is not None:
        return tuple(sorted(current))
    return tuple(sorted({aliases.get(n, n) for n in by_folded.values()}))


def closest_zones(text: object) -> list[str]:
    """Zones whose last part is this bare place (Kolkata -> Asia/Kolkata), in their stored form."""
    if not isinstance(text, str) or not text.strip() or len(text) > 200:
        return []
    by_folded, _, _ = _zone_tables()
    wanted = _fold(text)
    return sorted({canonical_zone(n) for n in by_folded.values() if "/" in n and _fold(n.rsplit("/", 1)[1]) == wanted})


def zone_for(name: str | None) -> ZoneInfo | timezone:
    """The zone with this IANA name, or UTC when the name is unset or not a real zone."""
    if name and name in _zone_names():
        try:
            return ZoneInfo(name)
        except (ValueError, OSError):
            pass
    return timezone.utc


def now_for(user: User, at: datetime | None = None) -> datetime:
    """The time now (or at `at`, which must carry a time zone) on the person's own clock."""
    if at is None:
        at = db.utcnow()
    elif at.tzinfo is None or at.utcoffset() is None:
        raise ValueError("A time without a time zone was given; use app.db.utcnow().")
    return at.astimezone(zone_for(user.time_zone))


def today_for(user: User, at: datetime | None = None) -> date:
    """The person's own date today. The one place a date is read from the clock."""
    return now_for(user, at).date()


def units_for(user: User) -> formatting.Units:
    """How this person's texts show weights and distances: (kg or lb, km or mi). Not chosen is kg and km."""
    return formatting.Units("lb" if user.weight_unit == "lb" else "kg", "mi" if user.distance_unit == "mi" else "km")


def units_set(user: User) -> tuple[bool, bool]:
    """Whether the person has chosen a weight unit and a distance unit: (weight, distance)."""
    return user.weight_unit is not None, user.distance_unit is not None
