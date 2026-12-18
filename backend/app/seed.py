from sqlalchemy.orm import Session

from app.models import Domain, Mailbox, utcnow

SEED_DOMAINS = [
    ("drcapi-audit.example", "capi", 76, True, True, True, True, "Active", 4),
    ("trydrcapi.example", "capi", 23, True, True, True, True, "Active", 3),
    ("drcapi-team.example", "capi", 141, True, True, True, False, "Active", 3),
    ("eaglytics-data.example", "eag", 203, True, True, True, True, "Active", 4),
    ("geteaglytics.example", "eag", 98, True, True, True, True, "Active", 3),
    ("eaglytics-team.example", "eag", 310, True, True, False, True, "Active", 3),
]

BOX_NAMES = ["aisha", "rohan", "lena", "sam"]
BOX_FLAGS = {
    5: ("Warming", "Warm-up in progress"),
    8: ("Paused", "Bounce trend above threshold"),
    9: ("Monitoring", "DMARC record missing on domain"),
    12: ("Warming", "Warm-up in progress"),
    15: ("Paused", "Provider sending restriction"),
    18: ("Disconnected", "OAuth token expired, reconnect needed"),
    19: ("Monitoring", "DKIM pending on domain"),
}


def seed_if_empty(db: Session) -> None:
    if db.query(Domain).count() > 0:
        return

    now = utcnow()
    idx = 0
    for name, brand, renew, mx, spf, dkim, dmarc, status, count in SEED_DOMAINS:
        dom = Domain(
            name=name,
            brand=brand,
            registrar="Cloudflare",
            status=status,
            renews_in_days=renew,
            mx_ok=mx,
            spf_ok=spf,
            dkim_ok=dkim,
            dmarc_ok=dmarc,
            dns_provider="Cloudflare",
            last_dns_check_at=now,
            dns_notes="Sample data — connect Cloudflare API token to sync live zones.",
        )
        db.add(dom)
        db.flush()

        for i in range(count):
            st, reason = BOX_FLAGS.get(idx, ("Ready", ""))
            if st == "Ready":
                day = 21
                cap = 30
                warm_on = False
                warm_today = 10
            elif st == "Warming":
                day = 9 if idx == 5 else 14
                cap = 12
                warm_on = True
                warm_today = min(40, 2 + 2 * day)
            elif st in ("Paused", "Disconnected"):
                day = 12 if idx in (8, 15) else 21
                cap = 0
                warm_on = False
                warm_today = 0
            else:
                day = 21
                cap = 12
                warm_on = False
                warm_today = 0

            bounce = 6.4 if (st == "Paused" and idx == 8) else round(0.6 + ((idx * 37) % 17) / 10, 1)
            placement = min(97.0, round(79 + day * 0.85, 1)) if day else None

            db.add(
                Mailbox(
                    address=f"{BOX_NAMES[i]}@{name}",
                    domain_id=dom.id,
                    brand=brand,
                    provider="Google Workspace",
                    status=st,
                    status_reason=reason,
                    warmup_enabled=warm_on,
                    warmup_day=day,
                    warmup_target_days=21,
                    warmup_emails_today=warm_today,
                    inbox_placement_pct=placement,
                    bounce_rate_14d=bounce,
                    daily_send_cap=cap,
                    last_synced_at=now,
                )
            )
            idx += 1

    db.commit()
