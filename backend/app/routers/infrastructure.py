import json
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.adapters.cloudflare import CloudflareAdapter
from app.adapters.instantly import InstantlyAdapter
from app.adapters.mailbox_provider import MailboxProviderAdapter
from app.config import Settings, get_settings
from app.database import get_db
from app.models import AuditLog, Domain, Mailbox, MailboxHealth, WebhookEvent, utcnow
from app.schemas import (
    ActionResult,
    DomainDnsSetupRequest,
    DomainOut,
    DomainPurchaseRequest,
    DomainSearchRequest,
    DomainSearchResult,
    MailboxHealthSummary,
    MailboxOut,
    MailboxProvisionRequest,
    ProviderStatus,
)

router = APIRouter(prefix="/api", tags=["infrastructure"])


def _log(db: Session, action: str, entity_type: str, entity_id: str | None, details: str):
    db.add(
        AuditLog(
            actor="operator",
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details,
        )
    )


def _domain_to_out(d: Domain) -> DomainOut:
    return DomainOut(
        id=d.id,
        name=d.name,
        brand=d.brand,
        registrar=d.registrar,
        cloudflare_zone_id=d.cloudflare_zone_id,
        status=d.status,
        renews_in_days=d.renews_in_days,
        mx_ok=d.mx_ok,
        spf_ok=d.spf_ok,
        dkim_ok=d.dkim_ok,
        dmarc_ok=d.dmarc_ok,
        dns_provider=d.dns_provider,
        last_dns_check_at=d.last_dns_check_at,
        dns_notes=d.dns_notes,
        mailbox_count=len(d.mailboxes),
    )


def _mailbox_to_out(m: Mailbox) -> MailboxOut:
    return MailboxOut(
        id=m.id,
        address=m.address,
        domain_id=m.domain_id,
        domain_name=m.domain_rel.name if m.domain_rel else m.address.split("@")[-1],
        brand=m.brand,
        provider=m.provider,
        instantly_account_id=m.instantly_account_id,
        status=m.status,
        status_reason=m.status_reason,
        warmup_enabled=m.warmup_enabled,
        warmup_day=m.warmup_day,
        warmup_target_days=m.warmup_target_days,
        warmup_emails_today=m.warmup_emails_today,
        inbox_placement_pct=m.inbox_placement_pct,
        bounce_rate_14d=m.bounce_rate_14d,
        daily_send_cap=m.daily_send_cap,
        last_synced_at=m.last_synced_at,
    )


# ---------- Provider status ----------


@router.get("/settings/providers", response_model=ProviderStatus)
def get_provider_status(settings: Settings = Depends(get_settings)):
    db_engine = "PostgreSQL" if "postgres" in settings.database_url.lower() else "SQLite (local)"
    return ProviderStatus(
        cloudflare_live=settings.cloudflare_live,
        instantly_live=settings.instantly_live,
        workspace_live=settings.workspace_live,
        database_engine=db_engine,
    )


# ---------- Domains & Cloudflare DNS ----------


@router.get("/domains", response_model=list[DomainOut])
def list_domains(db: Session = Depends(get_db)):
    domains = db.query(Domain).order_by(Domain.created_at.desc()).all()
    return [_domain_to_out(d) for d in domains]


@router.post("/domains/search", response_model=list[DomainSearchResult])
def search_domains(
    body: DomainSearchRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    owned = {d.name.lower() for d in db.query(Domain.name).all()}
    cf = CloudflareAdapter(settings)
    return cf.search_domains(body.query, owned)


@router.post("/domains/purchase", response_model=DomainOut)
def request_domain_purchase(body: DomainPurchaseRequest, db: Session = Depends(get_db)):
    name = body.domain.strip().lower()
    if db.query(Domain).filter(Domain.name == name).first():
        raise HTTPException(status_code=409, detail=f"Domain '{name}' is already in inventory.")

    dom = Domain(
        name=name,
        brand=body.brand,
        registrar=body.registrar,
        status="Awaiting approval",
        renews_in_days=365,
        mx_ok=False,
        spf_ok=False,
        dkim_ok=False,
        dmarc_ok=False,
        dns_provider="Cloudflare",
        dns_notes="Purchase requested; awaiting administrator approval.",
    )
    db.add(dom)
    db.flush()
    _log(db, "domain.purchase_requested", "domain", dom.id, f"Requested {name} ({body.brand})")
    db.commit()
    db.refresh(dom)
    return _domain_to_out(dom)


@router.post("/domains/{domain_id}/approve", response_model=DomainOut)
def approve_domain(domain_id: str, db: Session = Depends(get_db)):
    dom = db.query(Domain).filter(Domain.id == domain_id).first()
    if not dom:
        raise HTTPException(status_code=404, detail="Domain not found.")
    dom.status = "DNS pending"
    dom.dns_notes = "Approved. Ready for Cloudflare DNS setup (MX, SPF, DKIM, DMARC)."
    _log(db, "domain.approved", "domain", dom.id, f"Approved {dom.name}")
    db.commit()
    db.refresh(dom)
    return _domain_to_out(dom)


@router.post("/domains/{domain_id}/dns/setup", response_model=ActionResult)
async def setup_domain_dns(
    domain_id: str,
    body: DomainDnsSetupRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    dom = db.query(Domain).filter(Domain.id == domain_id).first()
    if not dom:
        raise HTTPException(status_code=404, detail="Domain not found.")

    cf = CloudflareAdapter(settings)
    try:
        res = await cf.setup_email_dns(
            dom.name,
            provider=body.provider,
            zone_id=dom.cloudflare_zone_id,
            dkim_value=body.dkim_value,
            dmarc_policy=body.dmarc_policy,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    dom.cloudflare_zone_id = res.zone_id or dom.cloudflare_zone_id
    dom.mx_ok = res.mx_ok
    dom.spf_ok = res.spf_ok
    dom.dkim_ok = res.dkim_ok
    dom.dmarc_ok = res.dmarc_ok
    dom.last_dns_check_at = utcnow()
    dom.dns_notes = res.notes

    if res.mx_ok and res.spf_ok and res.dmarc_ok:
        dom.status = "Active"

    # Unblock any mailboxes in Monitoring once all DNS records pass
    if dom.mx_ok and dom.spf_ok and dom.dkim_ok and dom.dmarc_ok:
        for mb in dom.mailboxes:
            if mb.status == "Monitoring":
                mb.status = "Ready" if mb.warmup_day >= mb.warmup_target_days else "New"
                mb.daily_send_cap = 30 if mb.status == "Ready" else 0
                mb.status_reason = ""

    _log(db, "domain.dns_setup", "domain", dom.id, f"{dom.name} ({res.mode}): {res.notes}")
    db.commit()
    return ActionResult(
        ok=True,
        message=res.notes,
        mode=res.mode,
        details={
            "zone_id": dom.cloudflare_zone_id,
            "mx_ok": dom.mx_ok,
            "spf_ok": dom.spf_ok,
            "dkim_ok": dom.dkim_ok,
            "dmarc_ok": dom.dmarc_ok,
        },
    )


@router.post("/domains/{domain_id}/dns/verify", response_model=ActionResult)
async def verify_domain_dns(
    domain_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    dom = db.query(Domain).filter(Domain.id == domain_id).first()
    if not dom:
        raise HTTPException(status_code=404, detail="Domain not found.")

    cf = CloudflareAdapter(settings)
    try:
        res = await cf.verify_email_dns(dom.name, zone_id=dom.cloudflare_zone_id)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    dom.cloudflare_zone_id = res.zone_id or dom.cloudflare_zone_id
    dom.mx_ok = res.mx_ok
    dom.spf_ok = res.spf_ok
    dom.dkim_ok = res.dkim_ok
    dom.dmarc_ok = res.dmarc_ok
    dom.last_dns_check_at = utcnow()
    dom.dns_notes = res.notes
    if res.mx_ok and res.spf_ok and res.dmarc_ok:
        dom.status = "Active"

    _log(db, "domain.dns_verified", "domain", dom.id, f"{dom.name} ({res.mode}): {res.notes}")
    db.commit()
    return ActionResult(ok=True, message=res.notes, mode=res.mode)


@router.post("/domains/sync-cloudflare", response_model=ActionResult)
async def sync_cloudflare_zones(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    cf = CloudflareAdapter(settings)
    if not cf.is_live:
        return ActionResult(
            ok=False,
            mode="sandbox",
            message="CLOUDFLARE_API_TOKEN is not configured in backend/.env. Running in sandbox mode.",
        )

    try:
        zones = await cf.list_zones()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    imported = 0
    updated = 0
    for z in zones:
        name = z["name"].lower()
        zid = z["id"]
        ver = await cf.verify_email_dns(name, zone_id=zid)
        existing = db.query(Domain).filter(Domain.name == name).first()
        if existing:
            existing.cloudflare_zone_id = zid
            existing.mx_ok = ver.mx_ok
            existing.spf_ok = ver.spf_ok
            existing.dkim_ok = ver.dkim_ok
            existing.dmarc_ok = ver.dmarc_ok
            existing.last_dns_check_at = utcnow()
            existing.dns_notes = ver.notes
            existing.status = "Active" if z.get("status") == "active" else "DNS pending"
            updated += 1
        else:
            brand = "eag" if "eag" in name else "capi"
            db.add(
                Domain(
                    name=name,
                    brand=brand,
                    registrar="Cloudflare",
                    cloudflare_zone_id=zid,
                    status="Active" if z.get("status") == "active" else "DNS pending",
                    mx_ok=ver.mx_ok,
                    spf_ok=ver.spf_ok,
                    dkim_ok=ver.dkim_ok,
                    dmarc_ok=ver.dmarc_ok,
                    last_dns_check_at=utcnow(),
                    dns_notes=ver.notes,
                )
            )
            imported += 1

    _log(db, "cloudflare.sync", "domain", None, f"Imported {imported}, updated {updated} zones")
    db.commit()
    return ActionResult(
        ok=True,
        mode="live",
        message=f"Synced Cloudflare zones: {imported} imported, {updated} updated.",
        details={"imported": imported, "updated": updated},
    )


# ---------- Mailboxes & Instantly Warm-up ----------


@router.get("/mailboxes", response_model=list[MailboxOut])
def list_mailboxes(db: Session = Depends(get_db)):
    rows = db.query(Mailbox).order_by(Mailbox.created_at.desc()).all()
    return [_mailbox_to_out(m) for m in rows]


@router.get("/mailboxes/health", response_model=MailboxHealthSummary)
def mailbox_health_summary(db: Session = Depends(get_db)):
    boxes = db.query(Mailbox).all()
    domains = db.query(Domain).all()
    return MailboxHealthSummary(
        ready_count=sum(1 for m in boxes if m.status == "Ready"),
        daily_send_capacity=sum(m.daily_send_cap for m in boxes),
        warming_count=sum(1 for m in boxes if m.status == "Warming"),
        new_count=sum(1 for m in boxes if m.status == "New"),
        paused_or_disconnected_count=sum(
            1 for m in boxes if m.status in ("Paused", "Disconnected", "Monitoring")
        ),
        monitoring_count=sum(1 for m in boxes if m.status == "Monitoring"),
        total_mailboxes=len(boxes),
        total_domains=len(domains),
        active_domains=sum(1 for d in domains if d.status == "Active"),
    )


@router.post("/mailboxes/provision", response_model=MailboxOut)
async def provision_mailbox(
    body: MailboxProvisionRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    local = body.local_part.strip().lower()
    if not re.match(r"^[a-z0-9][a-z0-9._-]{0,30}$", local):
        raise HTTPException(
            status_code=400,
            detail="Use letters, numbers, dots, underscores, or hyphens for the mailbox address.",
        )

    dom = db.query(Domain).filter(Domain.id == body.domain_id).first()
    if not dom:
        raise HTTPException(status_code=404, detail="Selected domain not found.")
    if dom.status != "Active":
        raise HTTPException(
            status_code=400, detail="Register the domain and complete DNS setup before creating mailboxes."
        )

    addr = f"{local}@{dom.name}"
    if db.query(Mailbox).filter(Mailbox.address == addr).first():
        raise HTTPException(status_code=409, detail=f"Mailbox '{addr}' already exists.")

    prov = MailboxProviderAdapter(settings)
    await prov.provision_mailbox(addr, body.provider)

    mb = Mailbox(
        address=addr,
        domain_id=dom.id,
        brand=dom.brand,
        provider=body.provider,
        status="Warming" if body.auto_start_warmup else "New",
        status_reason="Warm-up in progress" if body.auto_start_warmup else "Warm-up not started",
        warmup_enabled=body.auto_start_warmup,
        warmup_day=1 if body.auto_start_warmup else 0,
        warmup_emails_today=4 if body.auto_start_warmup else 0,
        inbox_placement_pct=80.0 if body.auto_start_warmup else None,
        bounce_rate_14d=0.0 if body.auto_start_warmup else None,
        daily_send_cap=5 if body.auto_start_warmup else 0,
        last_synced_at=utcnow(),
    )
    db.add(mb)
    db.flush()
    _log(db, "mailbox.provisioned", "mailbox", mb.id, f"Created {addr} ({body.provider})")
    db.commit()
    db.refresh(mb)
    return _mailbox_to_out(mb)


@router.post("/mailboxes/{mailbox_id}/warmup/{action}", response_model=ActionResult)
async def control_mailbox_warmup(
    mailbox_id: str,
    action: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    if action not in ("start", "pause", "resume"):
        raise HTTPException(status_code=400, detail="Action must be start, pause, or resume.")

    mb = db.query(Mailbox).filter(Mailbox.id == mailbox_id).first()
    if not mb:
        raise HTTPException(status_code=404, detail="Mailbox not found.")

    instantly = InstantlyAdapter(settings)
    mode = "live" if instantly.is_live else "sandbox"

    try:
        if action == "pause":
            await instantly.disable_warmup([mb.address])
            mb.status = "Paused"
            mb.warmup_enabled = False
            mb.daily_send_cap = 0
            mb.warmup_emails_today = 0
            mb.status_reason = (
                "Paused manually"
                if mb.warmup_day >= mb.warmup_target_days
                else "Warm-up paused manually"
            )
            msg = f"Paused {mb.address}."
        else:
            await instantly.enable_warmup([mb.address])
            if mb.warmup_day >= mb.warmup_target_days:
                mb.status = "Ready"
                mb.warmup_enabled = True
                mb.daily_send_cap = 30
                mb.warmup_emails_today = 10
                mb.status_reason = ""
                mb.bounce_rate_14d = min(mb.bounce_rate_14d or 0.8, 2.4)
                msg = f"{mb.address} is back in ready rotation."
            else:
                mb.status = "Warming"
                mb.warmup_enabled = True
                mb.warmup_day = max(1, mb.warmup_day)
                mb.daily_send_cap = min(30, round(4 + mb.warmup_day * 1.2))
                mb.warmup_emails_today = min(40, 2 + 2 * mb.warmup_day)
                mb.inbox_placement_pct = min(97.0, round(79 + mb.warmup_day * 0.85, 1))
                mb.bounce_rate_14d = min(mb.bounce_rate_14d or 0.8, 2.4)
                mb.status_reason = "Warm-up in progress"
                msg = f"Warm-up active for {mb.address} ({mode} mode)."
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    mb.last_synced_at = utcnow()
    db.add(
        MailboxHealth(
            mailbox_id=mb.id,
            warmup_day=mb.warmup_day,
            warmup_emails_sent=mb.warmup_emails_today,
            inbox_placement_pct=mb.inbox_placement_pct,
            bounce_rate_14d=mb.bounce_rate_14d,
            source=mode,
        )
    )
    _log(db, f"mailbox.warmup_{action}", "mailbox", mb.id, msg)
    db.commit()
    return ActionResult(ok=True, message=msg, mode=mode)


@router.post("/mailboxes/warmup/simulate-day", response_model=ActionResult)
def simulate_warmup_day(db: Session = Depends(get_db)):
    warming = db.query(Mailbox).filter(Mailbox.status == "Warming").all()
    completed = 0
    for mb in warming:
        mb.warmup_day += 1
        mb.daily_send_cap = min(30, round(4 + mb.warmup_day * 1.2))
        mb.warmup_emails_today = min(40, 2 + 2 * mb.warmup_day)
        mb.inbox_placement_pct = min(97.0, round(79 + mb.warmup_day * 0.85, 1))
        if mb.warmup_day >= mb.warmup_target_days:
            mb.status = "Ready"
            mb.daily_send_cap = 30
            mb.warmup_emails_today = 10
            mb.status_reason = ""
            completed += 1
    db.commit()
    msg = (
        f"{completed} mailbox{'es' if completed != 1 else ''} finished warm-up and joined the ready pool."
        if completed
        else f"Advanced warm-up by 1 day for {len(warming)} mailbox(es)."
    )
    return ActionResult(ok=True, message=msg, mode="sandbox")


@router.post("/mailboxes/sync-instantly", response_model=ActionResult)
async def sync_instantly_accounts(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    instantly = InstantlyAdapter(settings)
    if not instantly.is_live:
        return ActionResult(
            ok=False,
            mode="sandbox",
            message="INSTANTLY_API_KEY is not configured in backend/.env. Running in sandbox mode.",
        )

    try:
        accounts = await instantly.list_accounts()
        emails = [a.get("email") for a in accounts if a.get("email")]
        analytics = await instantly.get_warmup_analytics(emails) if emails else {}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    agg = analytics.get("aggregate_data", {}) if isinstance(analytics, dict) else {}
    synced = 0
    for acc in accounts:
        email = (acc.get("email") or "").lower()
        if not email or "@" not in email:
            continue
        dom_name = email.split("@", 1)[1]
        dom = db.query(Domain).filter(Domain.name == dom_name).first()
        if not dom:
            dom = Domain(
                name=dom_name,
                brand="eag" if "eag" in dom_name else "capi",
                registrar="External",
                status="Active",
                mx_ok=True,
                spf_ok=True,
                dkim_ok=True,
                dmarc_ok=True,
                dns_notes="Discovered via Instantly account sync.",
            )
            db.add(dom)
            db.flush()

        stats = agg.get(email, {})
        warmup_status = acc.get("warmup_status")
        is_warming = warmup_status == 1 or warmup_status is True
        score = stats.get("health_score")

        mb = db.query(Mailbox).filter(Mailbox.address == email).first()
        if not mb:
            mb = Mailbox(
                address=email,
                domain_id=dom.id,
                brand=dom.brand,
                provider="Google Workspace",
                instantly_account_id=str(acc.get("id", email)),
                status="Warming" if is_warming else "Ready",
                warmup_enabled=is_warming,
                warmup_day=14 if is_warming else 21,
                daily_send_cap=acc.get("daily_limit") or 30,
                inbox_placement_pct=float(score) if score is not None else None,
                last_synced_at=utcnow(),
            )
            db.add(mb)
        else:
            mb.instantly_account_id = str(acc.get("id", email))
            mb.warmup_enabled = is_warming
            if acc.get("daily_limit"):
                mb.daily_send_cap = int(acc["daily_limit"])
            if score is not None:
                mb.inbox_placement_pct = float(score)
            mb.last_synced_at = utcnow()
        synced += 1

    _log(db, "instantly.sync", "mailbox", None, f"Synced {synced} Instantly accounts")
    db.commit()
    return ActionResult(
        ok=True,
        mode="live",
        message=f"Synced {synced} mailbox account(s) from Instantly.",
        details={"synced": synced},
    )


# ---------- Webhooks (Blueprint Section 6 & 7) ----------


@router.post("/webhooks/instantly", response_model=ActionResult)
async def receive_instantly_webhook(request: Request, db: Session = Depends(get_db)):
    payload: dict[str, Any] = await request.json()
    event_id = str(payload.get("event_id") or payload.get("id") or "") or None
    event_type = str(payload.get("event_type") or payload.get("type") or "unknown")

    if event_id:
        existing = (
            db.query(WebhookEvent)
            .filter(WebhookEvent.provider_event_id == event_id)
            .first()
        )
        if existing:
            return ActionResult(ok=True, message="Duplicate webhook ignored.", mode="live")

    db.add(
        WebhookEvent(
            provider="instantly",
            provider_event_id=event_id,
            event_type=event_type,
            payload_json=json.dumps(payload),
            processed=True,
        )
    )
    db.commit()
    return ActionResult(ok=True, message=f"Recorded Instantly event '{event_type}'.", mode="live")
