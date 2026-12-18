import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Domain(Base):
    __tablename__ = "domains"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    brand: Mapped[str] = mapped_column(String(32), default="capi", nullable=False)  # capi | eag
    registrar: Mapped[str] = mapped_column(String(64), default="Cloudflare", nullable=False)
    cloudflare_zone_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), default="Awaiting approval", nullable=False
    )  # Awaiting approval | DNS pending | Active | Suspended
    renews_in_days: Mapped[int | None] = mapped_column(Integer, default=365, nullable=True)

    # DNS authentication checks
    mx_ok: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    spf_ok: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    dkim_ok: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    dmarc_ok: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    dns_provider: Mapped[str] = mapped_column(String(64), default="Cloudflare", nullable=False)
    last_dns_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dns_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    mailboxes: Mapped[list["Mailbox"]] = relationship(
        "Mailbox", back_populates="domain_rel", cascade="all, delete-orphan"
    )


class Mailbox(Base):
    __tablename__ = "mailboxes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    address: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    domain_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("domains.id", ondelete="CASCADE"), nullable=False
    )
    brand: Mapped[str] = mapped_column(String(32), default="capi", nullable=False)
    provider: Mapped[str] = mapped_column(
        String(64), default="Google Workspace", nullable=False
    )  # Google Workspace | Microsoft 365
    instantly_account_id: Mapped[str | None] = mapped_column(String(128), nullable=True)

    status: Mapped[str] = mapped_column(
        String(32), default="New", nullable=False
    )  # New | Warming | Ready | Paused | Monitoring | Disconnected
    status_reason: Mapped[str] = mapped_column(String(255), default="", nullable=False)

    # Warm-up & sending metrics
    warmup_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    warmup_day: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    warmup_target_days: Mapped[int] = mapped_column(Integer, default=21, nullable=False)
    warmup_emails_today: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    inbox_placement_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    bounce_rate_14d: Mapped[float | None] = mapped_column(Float, nullable=True)
    daily_send_cap: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    domain_rel: Mapped["Domain"] = relationship("Domain", back_populates="mailboxes")
    health_snapshots: Mapped[list["MailboxHealth"]] = relationship(
        "MailboxHealth", back_populates="mailbox_rel", cascade="all, delete-orphan"
    )


class MailboxHealth(Base):
    __tablename__ = "mailbox_health"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    mailbox_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("mailboxes.id", ondelete="CASCADE"), nullable=False
    )
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    warmup_day: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    warmup_emails_sent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    inbox_placement_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    bounce_rate_14d: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(32), default="sandbox", nullable=False)

    mailbox_rel: Mapped["Mailbox"] = relationship("Mailbox", back_populates="health_snapshots")


class WebhookEvent(Base):
    __tablename__ = "webhook_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    provider: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    provider_event_id: Mapped[str | None] = mapped_column(
        String(128), unique=True, nullable=True
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    processed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    actor: Mapped[str] = mapped_column(String(64), default="system", nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
