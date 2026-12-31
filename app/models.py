"""The account, the exercise list, the call log and what goes with them, as tables. What a person logs is in the stores:
weight_store, measure_store, fitness_store, memory_store, shape_store, thing_store, want_store, look_store and import_store,
whose tables are frozen in migrations/*_v1.py. Migration 0038 dropped the tables the stores took over from, with the entry
versions of before.

0005 added the call log's trace columns, 0006 the write keys (write_key), and 0008 the notes people send Spotter's maker
(feedback). 0009 changes data only: every account's claude_can becomes log_delete. 0011 adds the person's units
(user.weight_unit and user.distance_unit). 0012 (contract hardening.md) adds the sweep's created_at indexes, a 64-bit
call-log id on Postgres, and the database's own rules. 0013 (contract exercise-list.md) gives each exercise a stable key
and a retired mark. 0015 (contract macros-and-asking.md) adds protein, carbs and fat in grams to the USDA cache, its
macros_read mark, and the person's three daily amounts in grams. 0017 (contract owner-accounts.md) adds an account's
status (user.status, status_reason, status_at) and the owner's record of each suspend and lift (owner_action). 0018
(contract consent-and-policy.md) adds the record of each yes and take-back (consent_event), and the times of the last
sign-out and of a delete not yet finished on user. 0019 (contract security-part-2.md, D35) lets the owner's record hold a
close and a note deleted too (OWNER_RECORDS), the close with no owner on it (owner_action.by_account_id may be empty).
0020 (BACKLOG DELETE-LINK) adds the person's choice of where a delete through the assistant is confirmed
(user.delete_in_chat): false, the default, on a Spotter page.

- Every table has an integer id, except the two shared caches, which are keyed on the provider's own id.
- Times are timezone-aware UTC (UtcDateTime). Dates are the person's local date.
- Deleting a user deletes everything they own, in the database (ON DELETE CASCADE).
- Allowed values for the string columns are listed here as tuples, and the services check them. Since 0012 the
  database also checks CLAUDE_CAN and the two units; since 0017 STATUSES and OWNER_ACTIONS too (OWNER_RECORDS
  since 0019); since 0018 CONSENT_BOXES and CONSENT_ACTIONS. A new value in
  one of those needs a one-line migration. The lists meant to grow stay unchecked: goal and measurement kinds, a
  measurement's unit, meals, food sources, feedback topics, an exercise's kind and category.
- Since 0012 the database also holds a sign rule and a wide ceiling on every number of an account's row. The rules' text
  lives only in migrations/versions/0012_hardening.py and, for 0015's new numbers, in
  migrations/versions/0015_macros.py: the models declare none, and compare_metadata does not read them.

The migrations in migrations/versions/ build these tables. A test checks the two agree.
"""

import datetime as dt
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, MetaData, String, Text, UniqueConstraint,
    false, text,
)
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from app import db
from migrations import notebook_v1
from migrations.exercise_v2 import UNIQUES as EXERCISE_UNIQUES, UQ_SCOPE, alias_table as exercise_alias_table

# ---------------------------------------------------------------- allowed values

IMPORTED = "import"  # logged_by of every row import_entries writes, whoever called it
LOGGED_BY = ("web", "claude", IMPORTED)
CALLERS = ("web", "claude")  # who a write's `by` may name: the import's mark is never a caller
CLAUDE_CAN = ("log_delete", "log")  # the two settings, the default first (contract switch: read only is gone)
STATUSES = ("active", "suspended")  # an account's status, the default first (owner-accounts.md decision 8)
OWNER_ACTIONS = ("suspend", "lift")  # the owner form's two (owner-accounts.md decision 19)
# What an owner_action row records (0019, security part 2, D35): the form's two, the close command's close and the
# owner's delete of a feedback note.
OWNER_RECORDS = (*OWNER_ACTIONS, "close", "del_note")
# The three boxes, in order (consent-and-policy.md): the Terms, keeping health data, sending it to the assistant.
CONSENT_BOXES = ("terms", "health", "assistant")
CONSENT_ACTIONS = ("yes", "take_back")  # what a consent_event row records
EXERCISE_KINDS = ("lift", "cardio")
GOAL_KINDS = ("bodyweight", "lift", "measurement", "cardio_best", "reps", "distance", "climb", "times_weight",
              "cardio_weekly", "calories", "sessions")
GOAL_DIRECTIONS = ("up", "down")
GOAL_STATUSES = ("open", "hit", "dropped")
MEASUREMENT_KINDS = ("waist", "hips", "chest", "arm", "thigh", "steps", "sleep_hours", "resting_hr", "water_ml")
MEALS = ("breakfast", "lunch", "dinner", "snack")
FOOD_SOURCES = ("you_said", "saved_food", "usda", "claude_estimate")
FEEDBACK_TOPICS = ("logging", "food", "lifts", "cardio", "goals", "import", "pages", "setup", "other")


# ---------------------------------------------------------------- types and base

class UtcDateTime(TypeDecorator):
    """A timezone-aware UTC time on every database. SQLite stores no zone, so values are turned into
    UTC on the way in and marked UTC on the way out. A time without a zone is refused."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("A time without a time zone was given; use app.db.utcnow().")
        return value.astimezone(timezone.utc)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


def _now() -> datetime:
    return db.utcnow()  # looked up at call time, so a test can replace the clock


# Stable constraint names on both databases, so a later migration can find them by name.
NAMING = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


def _user_id(nullable: bool = False) -> Mapped:
    return mapped_column(Integer, ForeignKey("user.id", ondelete="CASCADE"), nullable=nullable)


# ---------------------------------------------------------------- tables

class User(Base):
    __tablename__ = "user"
    __table_args__ = (
        UniqueConstraint("provider", "subject"),
        Index("ix_user_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider: Mapped[str] = mapped_column(String(32))
    subject: Mapped[str] = mapped_column(String(255))
    issuer: Mapped[str | None] = mapped_column(String(255), nullable=True)  # last seen; web sign-in has none
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    time_zone: Mapped[str | None] = mapped_column(String(64), nullable=True)  # IANA name; null = not set yet
    calorie_target_kcal: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_sessions_per_week: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_cardio_minutes_per_week: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # The model's default decides every new account. The database's stays 'log': SQLite would have to rebuild user.
    claude_can: Mapped[str] = mapped_column(String(16), default="log_delete", server_default=text("'log'"))
    add_back_exercise_kcal: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # Where a delete through the assistant is confirmed (0020): false, on a Spotter page the preview links to; true, in
    # the chat, by the preview's confirm code. Only the person sets it, on Settings (account.set_delete_in_chat).
    # The database's default alone, as status: an insert written against an older revision names no such column, and
    # an insert reads it back (RETURNING), so a row just made carries it.
    delete_in_chat: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=_now)
    # Set by the code that edits the row; a last_seen_at touch is not an edit.
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=_now)
    last_seen_at: Mapped[datetime] = mapped_column(UtcDateTime, default=_now)
    # How pages and summaries show weights (kg or lb) and distances (km or mi); null = not chosen, shown as kg
    # and km. Every stored number stays in kg and km whatever these say (contract units.md).
    weight_unit: Mapped[str | None] = mapped_column(String(2), nullable=True)
    distance_unit: Mapped[str | None] = mapped_column(String(2), nullable=True)
    # The daily amounts in grams beside calorie_target_kcal (0015); null = no goal set.
    protein_target_g: Mapped[int | None] = mapped_column(Integer, nullable=True)
    carbs_target_g: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fat_target_g: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # One of STATUSES (0017, owner-accounts.md decisions 8 and 10). status_reason is the owner's note while suspended,
    # null once lifted; status_at is when the status last changed, null until it first does.
    # The database's default alone, so an insert written against an older revision names no status. An insert reads
    # it back (RETURNING, the ORM's eager_defaults "auto"), so a row just made carries it.
    status: Mapped[str] = mapped_column(String(16), server_default=text("'active'"))
    status_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    # 0018 (consent-and-policy.md). signed_out_at: the last Sign out, which ends the pages on every device; null until
    # the first. delete_started_at: a delete that began and is not finished yet; null otherwise (decision 8).
    signed_out_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    delete_started_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)


class ConsentEvent(Base):
    """One row a box a change (0018, consent-and-policy.md): a yes or a take-back of one of the three boxes, the date
    of the pages it was given against, and when. No IP address and no browser name. Written only by
    app/services/consent.py, under the person's lock. Not exported. Goes with the account (ON DELETE CASCADE)."""

    __tablename__ = "consent_event"
    __table_args__ = (Index("ix_consent_event_user_id", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = _user_id()
    box: Mapped[str] = mapped_column(String(16))  # one of CONSENT_BOXES
    action: Mapped[str] = mapped_column(String(16))  # one of CONSENT_ACTIONS
    policy_version: Mapped[dt.date] = mapped_column(Date)  # the date the pages showed
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=_now)


class OwnerAction(Base):
    """The owner's record (0017, owner-accounts.md decisions 19 and 20): one row a suspend or a lift, and since 0019 a
    close by the close command and a feedback note the owner deleted (security part 2, D35). The two account columns
    are plain integers with no foreign key, and neither is user_id: the row outlives a deleted account, is not the
    person's own table, is not exported and is not wiped on a delete. No email, no name."""

    __tablename__ = "owner_action"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    by_account_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # the owner's; empty: the close command
    action: Mapped[str] = mapped_column(String(8))  # one of OWNER_RECORDS
    account_id: Mapped[int] = mapped_column(Integer, index=True)  # the account acted on
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)  # null: a lift with none given
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=_now)


class Exercise(Base):
    """The shared exercise list, and since 0031 a person's own exercises (migrations/exercise_v2.py). A shared row
    (user_id null) is synced by key from app/exercises.py and never deleted: one whose key is no longer listed is
    retired, and keeps its sets. An owned row is its person's only (app/services/exercises_own.py): retired is the
    person's hide, records what a set of it records, linked_id the shared exercise it is a kind of."""

    __tablename__ = "exercise"
    public_kind = "exercise"
    __table_args__ = (
        UniqueConstraint("id", "scope", name=UQ_SCOPE),
        *(Index(name, *cols, unique=True, sqlite_where=text(where), postgresql_where=text(where))
          for name, cols, where in EXERCISE_UNIQUES),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(64))  # lower snake, from the name by the rule (0013)
    name: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(8))  # one of EXERCISE_KINDS
    category: Mapped[str] = mapped_column(String(16))
    met: Mapped[float | None] = mapped_column(Float, nullable=True)
    compendium_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    retired: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())  # no longer on the list
    # 0031: the owner (null: shared), the owner's id again or 0 (an alias's key holds it), and an owned row's own.
    user_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("user.id", ondelete="CASCADE"), nullable=True)
    scope: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    records: Mapped[str | None] = mapped_column(String(24), nullable=True)  # an owned lift's: exercise_v2.RECORDS
    linked_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("exercise.id"), nullable=True)
    revision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    # 0044: what an owned row works, each a list of names as JSON text, and who said so: said or estimate.
    primary_muscles: Mapped[str | None] = mapped_column(Text, nullable=True)
    secondary_muscles: Mapped[str | None] = mapped_column(Text, nullable=True)
    muscle_source: Mapped[str | None] = mapped_column(String(8), nullable=True)


class ExerciseAlias(Base):
    """A person's own words for an exercise, shared or their own (0031, migrations/exercise_v2.py)."""

    __table__ = exercise_alias_table(Base.metadata, UtcDateTime())
    __tablename__ = __table__.name


class CallLog(Base):
    """One row per MCP call and web write: which function, how long, ok or an error code, the result size,
    and its trace (app/calllog.py). Never an argument's value and never a result."""

    __tablename__ = "call_log"
    __table_args__ = (
        Index("ix_call_log_started_at", "started_at"),
        Index("ix_call_log_user_id_started_at", "user_id", "started_at"),
        Index("ix_call_log_function_started_at", "function", "started_at"),
        Index("ix_call_log_request_id", "request_id"),
    )

    # 64 bits (0012): BIGINT on Postgres, with its sequence. SQLite's INTEGER primary key is already a 64-bit rowid,
    # and only INTEGER keeps it numbering itself.
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    user_id: Mapped[int | None] = _user_id(nullable=True)
    function: Mapped[str] = mapped_column(String(64))
    started_at: Mapped[datetime] = mapped_column(UtcDateTime)
    ms: Mapped[int] = mapped_column(Integer)
    ok: Mapped[bool] = mapped_column(Boolean)
    error_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    result_bytes: Mapped[int] = mapped_column(Integer)
    # The trace (migration 0005): null on rows older than it.
    request_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    caller: Mapped[str | None] = mapped_column(String(8), nullable=True)
    tried: Mapped[str | None] = mapped_column(String(400), nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(16), nullable=True)
    step: Mapped[str | None] = mapped_column(String(16), nullable=True)
    frame: Mapped[str | None] = mapped_column(String(128), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(128), nullable=True)
    app: Mapped[str | None] = mapped_column(String(notebook_v1.APP_MOST), nullable=True)  # which app made the call (0040)


class WriteKey(Base):
    """One row per person and key a write carried (migration 0006): which function, a fingerprint of what was
    sent, and the first answer once it is kept. Written in the write's own transaction, under the person's lock
    (services.common.lock_user). Never an argument. Deleted with the account."""

    __tablename__ = "write_key"
    __table_args__ = (UniqueConstraint("user_id", "key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = _user_id()
    key: Mapped[str] = mapped_column(String(64))
    function: Mapped[str] = mapped_column(String(64))
    fingerprint: Mapped[str] = mapped_column(String(64))
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)  # null until the first answer is kept
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=_now, index=True)  # the sweep's (0012)


class Feedback(Base):
    """A note a person sent Spotter's maker with send_feedback (migration 0008, contract feedback.md): their words,
    three optional parts and a topic. dedupe_key is a fingerprint of the five, for the 10-minute rule: never shown,
    never exported. No column says read or done: the owner deletes a note once it is dealt with. Deleted with the
    account."""

    __tablename__ = "feedback"
    __table_args__ = (Index("ix_feedback_user_id_created_at", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = _user_id()
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=_now, index=True)  # the sweep's (0012)
    text: Mapped[str] = mapped_column(Text)
    doing: Mapped[str] = mapped_column(Text, default="")
    expected: Mapped[str] = mapped_column(Text, default="")
    happened: Mapped[str] = mapped_column(Text, default="")
    topic: Mapped[str | None] = mapped_column(String(16), nullable=True)  # one of FEEDBACK_TOPICS
    request_id: Mapped[str | None] = mapped_column(String(16), nullable=True)  # the call log's, null outside a request
    dedupe_key: Mapped[str] = mapped_column(String(64))


class UsdaFood(Base):
    """Shared cache of food data, keyed on the food's own id."""

    __tablename__ = "usda_food"

    fdc_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    description: Mapped[str] = mapped_column(String(255))
    data_type: Mapped[str] = mapped_column(String(32))
    kcal_per_100g: Mapped[float] = mapped_column(Float)
    fetched_at: Mapped[datetime] = mapped_column(UtcDateTime, default=_now)
    # Grams a 100 g (0015); null = the food data gives none.
    protein_g_per_100g: Mapped[float | None] = mapped_column(Float, nullable=True)
    carbs_g_per_100g: Mapped[float | None] = mapped_column(Float, nullable=True)
    fat_g_per_100g: Mapped[float | None] = mapped_column(Float, nullable=True)
    # False on a row cached before 0015: stale, fetched again, as one older than 30 days is.
    macros_read: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class UsdaSearch(Base):
    """Shared cache of food searches. Holds no user id."""

    __tablename__ = "usda_search"

    query_key: Mapped[str] = mapped_column(String(128), primary_key=True)  # the normalised query
    fdc_ids: Mapped[str] = mapped_column(Text)  # a JSON list
    fetched_at: Mapped[datetime] = mapped_column(UtcDateTime, default=_now)


# ---------------------------------------------------------------- lists other code checks against

def user_tables() -> list[str]:
    """Every table with a user_id column, read from the schema itself, so a new table appears here
    without anyone remembering to add it. The isolation guard test compares its own list with this."""
    return sorted(t.name for t in Base.metadata.sorted_tables if "user_id" in t.c)


# The tables of the stores: imported last, as each of them reads Base here.
from app import weight_store as _weight_store  # noqa: E402, F401
from app import measure_store as _measure_store  # noqa: E402, F401
from app import fitness_store as _fitness_store  # noqa: E402, F401
from app import thing_store as _thing_store  # noqa: E402, F401
from app import want_store as _want_store  # noqa: E402, F401
from app import look_store as _look_store  # noqa: E402, F401
