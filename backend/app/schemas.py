from datetime import datetime
from pydantic import BaseModel, Field


class ProviderStatus(BaseModel):
    cloudflare_live: bool
    instantly_live: bool
    workspace_live: bool
    database_engine: str


class DomainSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=100)


class DomainSearchResult(BaseModel):
    domain: str
    available: bool
    owned: bool
    price_usd: float
    registrar: str
    mode: str


class DomainPurchaseRequest(BaseModel):
    domain: str = Field(..., min_length=3, max_length=255)
    brand: str = Field(default="capi", pattern="^(capi|eag)$")
    registrar: str = Field(default="Cloudflare")


class DomainDnsSetupRequest(BaseModel):
    provider: str = Field(default="Google Workspace")
    dkim_value: str | None = None
    dmarc_policy: str = Field(default="none", pattern="^(none|quarantine|reject)$")


class DomainOut(BaseModel):
    id: str
    name: str
    brand: str
    registrar: str
    cloudflare_zone_id: str | None
    status: str
    renews_in_days: int | None
    mx_ok: bool
    spf_ok: bool
    dkim_ok: bool
    dmarc_ok: bool
    dns_provider: str
    last_dns_check_at: datetime | None
    dns_notes: str | None
    mailbox_count: int = 0

    model_config = {"from_attributes": True}


class MailboxProvisionRequest(BaseModel):
    local_part: str = Field(..., min_length=1, max_length=64)
    domain_id: str
    provider: str = Field(default="Google Workspace")
    auto_start_warmup: bool = False


class MailboxOut(BaseModel):
    id: str
    address: str
    domain_id: str
    domain_name: str
    brand: str
    provider: str
    instantly_account_id: str | None
    status: str
    status_reason: str
    warmup_enabled: bool
    warmup_day: int
    warmup_target_days: int
    warmup_emails_today: int
    inbox_placement_pct: float | None
    bounce_rate_14d: float | None
    daily_send_cap: int
    last_synced_at: datetime | None

    model_config = {"from_attributes": True}


class MailboxHealthSummary(BaseModel):
    ready_count: int
    daily_send_capacity: int
    warming_count: int
    new_count: int
    paused_or_disconnected_count: int
    monitoring_count: int
    total_mailboxes: int
    total_domains: int
    active_domains: int


class ActionResult(BaseModel):
    ok: bool
    message: str
    mode: str = "sandbox"
    details: dict | None = None
