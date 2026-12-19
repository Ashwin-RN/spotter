from sqlalchemy import Boolean, CheckConstraint, Column, Date, ForeignKey, Index, Integer, JSON, String, Table, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base, UtcDateTime


climbs = Table(
    "context_climb", Base.metadata,
    Column("id", Integer, primary_key=True),
    Column("user_id", Integer, ForeignKey("user.id", ondelete="CASCADE"), nullable=False),
    Column("on_date", Date, nullable=False),
    Column("scale", String(32), nullable=False),
    Column("grade", String(24), nullable=False),
    Column("attempts", Integer, nullable=False),
    Column("completed", Boolean, nullable=False),
    Column("request_key", String(64), nullable=False),
    UniqueConstraint("user_id", "request_key"),
    CheckConstraint("attempts BETWEEN 1 AND 1000", name="attempts_range"),
    Index("ix_context_climb_user_date", "user_id", "on_date"),
)


class ContextClimb(Base):
    __tablename__ = climbs.name
    __table__ = climbs


class ContextPermission(Base):
    __tablename__ = "athlete_context_permission"
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    retain: Mapped[bool] = mapped_column(Boolean)
    share: Mapped[bool] = mapped_column(Boolean)


class ContextRecord(Base):
    __tablename__ = "athlete_context_record"
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    kind: Mapped[str | None] = mapped_column(String(32))
    scope: Mapped[str | None] = mapped_column(String(160))
    text: Mapped[str | None] = mapped_column(Text)
    source_domain: Mapped[str | None] = mapped_column(String(80))
    expires_at = mapped_column(UtcDateTime, nullable=True)
    confirmed_at = mapped_column(UtcDateTime, nullable=True)
    revision: Mapped[int] = mapped_column(Integer)


class ContextVersion(Base):
    __tablename__ = "athlete_context_version"
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    record_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)


class ContextReceipt(Base):
    __tablename__ = "athlete_context_receipt"
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    operation: Mapped[str] = mapped_column(String(12), primary_key=True)
    key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    fingerprint: Mapped[str | None] = mapped_column(String(64))
    record_id: Mapped[str] = mapped_column(String(32))
    revision: Mapped[int] = mapped_column(Integer)
