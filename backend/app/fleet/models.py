from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Index, LargeBinary, String, false, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Cab(Base):
    """A screen in a cab: its key and the last known state of the truck."""

    __tablename__ = "cabs"

    dev_id: Mapped[str] = mapped_column(String(24), primary_key=True)
    # SHA-256 of the key, the key itself is shown once and not stored. Empty after the cab was deleted.
    key_hash: Mapped[str | None] = mapped_column(String(64))
    key_hint: Mapped[str] = mapped_column(String(4))
    fleet_name: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(80), default="")
    driver_phone: Mapped[str] = mapped_column(String(16), default="")
    enabled: Mapped[bool] = mapped_column(default=True)
    # The truck of tools/device_sim: nothing about it is true, so it stays out of Telegram and of training.
    simulated: Mapped[bool] = mapped_column(server_default=false())
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())
    # The row stays for the journal of alarms, but the truck leaves the fleet.
    deleted_at: Mapped[datetime | None]
    # Records measured before this moment are stored without a place, however late the cab sends them.
    places_erased_at: Mapped[datetime | None]

    seen_at: Mapped[datetime | None]  # the last contact
    # The newest measurement, the state below is from it. Empty: the cab has started, but not measured yet.
    measured_at: Mapped[datetime | None]
    fw: Mapped[str] = mapped_column(String(24), default="")
    tractor: Mapped[str] = mapped_column(String(16), default="")
    trailer: Mapped[str] = mapped_column(String(16), default="")
    lat: Mapped[float | None]
    lon: Mapped[float | None]
    kmh: Mapped[int | None]
    vbus: Mapped[float | None]
    severity: Mapped[int] = mapped_column(default=0)
    moving_with_red: Mapped[bool] = mapped_column(default=False)
    max_temp: Mapped[float | None]
    max_delta: Mapped[float] = mapped_column(default=0.0)
    hottest_wheel: Mapped[str] = mapped_column(String(8), default="")
    reason: Mapped[str] = mapped_column(String(40), default="NORMAL")
    muted: Mapped[bool] = mapped_column(default=False)
    wheels: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    total_records: Mapped[int] = mapped_column(BigInteger, default=0)


class CabRecord(Base):
    """One measurement of a truck."""

    __tablename__ = "cab_records"
    __table_args__ = (
        Index("uq_cab_records_dev_id_rec_id", "dev_id", "rec_id", unique=True),
        Index("ix_cab_records_dev_id_measured_at", "dev_id", "measured_at", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    dev_id: Mapped[str] = mapped_column(ForeignKey("cabs.dev_id"))
    rec_id: Mapped[str] = mapped_column(String(32))
    measured_at: Mapped[datetime]
    received_at: Mapped[datetime]
    type: Mapped[str] = mapped_column(String(20))
    lat: Mapped[float | None]
    lon: Mapped[float | None]
    kmh: Mapped[int | None]
    vbus: Mapped[float | None]
    tractor: Mapped[str] = mapped_column(String(16))
    trailer: Mapped[str] = mapped_column(String(16))
    unbound: Mapped[bool]  # about the trailer of another truck nearby
    muted: Mapped[bool]
    alarm_id: Mapped[int]
    wheel: Mapped[str] = mapped_column(String(8))
    reason: Mapped[str] = mapped_column(String(40))
    severity: Mapped[int]
    max_temp: Mapped[float | None]
    max_delta: Mapped[float]
    hottest_wheel: Mapped[str] = mapped_column(String(8))
    wheels: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    raw: Mapped[dict[str, Any]] = mapped_column(JSONB)


class CabAlert(Base):
    """A record that a person has to see. What was measured is in the record itself."""

    __tablename__ = "cab_alerts"
    # The bot looks for the next message every second.
    __table_args__ = (Index("ix_cab_alerts_queued", "id", postgresql_where=text("message = 'queued'")),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    dev_id: Mapped[str] = mapped_column(ForeignKey("cabs.dev_id"), index=True)
    record_id: Mapped[int] = mapped_column(ForeignKey("cab_records.id"), unique=True)
    fleet_name: Mapped[str] = mapped_column(String(64))
    tractor: Mapped[str] = mapped_column(String(16))
    trailer: Mapped[str] = mapped_column(String(16))  # the name in the record can be made up
    severity: Mapped[int]
    wheel: Mapped[str] = mapped_column(String(8))
    label: Mapped[str] = mapped_column(String(20), default="unreviewed")
    note: Mapped[str] = mapped_column(String(240), default="")
    labeled_by: Mapped[str] = mapped_column(String(80), default="")
    labeled_at: Mapped[datetime | None]
    # The message for the Telegram chat: queued, sent, failed or dry_run. Empty = no message about it.
    message: Mapped[str | None] = mapped_column(String(10))

    record: Mapped[CabRecord] = relationship(lazy="raise")
    cab: Mapped["Cab"] = relationship(lazy="raise")


class CabHitch(Base):
    """Which trailer a truck pulled and when."""

    __tablename__ = "cab_hitches"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    dev_id: Mapped[str] = mapped_column(ForeignKey("cabs.dev_id"), index=True)
    tractor: Mapped[str] = mapped_column(String(16))
    trailer: Mapped[str] = mapped_column(String(16))
    since: Mapped[datetime]
    until: Mapped[datetime | None]


class Firmware(Base):
    __tablename__ = "cab_firmware"
    __table_args__ = (
        Index("uq_cab_firmware_active", "active", unique=True, postgresql_where=text("active")),
    )

    version: Mapped[str] = mapped_column(String(16), primary_key=True)
    image: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    size: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    # ECDSA P-256 r||s from firmware/scripts/ota_sign.py. The cab checks it, this server has no keys.
    sig: Mapped[str] = mapped_column(String(128), default="")
    notes: Mapped[str] = mapped_column(String(240), default="")
    active: Mapped[bool] = mapped_column(default=False)
    uploaded_at: Mapped[datetime]
    downloads: Mapped[int] = mapped_column(default=0)


class Dispatcher(Base):
    """A person who may log in to the panel."""

    __tablename__ = "dispatchers"

    id: Mapped[int] = mapped_column(primary_key=True)
    login: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class DispatcherSession(Base):
    __tablename__ = "dispatcher_sessions"

    # SHA-256 of the cookie, so a copy of the database opens no session.
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    dispatcher_id: Mapped[int] = mapped_column(ForeignKey("dispatchers.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime]
