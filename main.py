"""Business Development Platform — Cloud Run Service (entry point: run).

Serves the interactive Business Development Platform HTML frontend
(Business development platform.html) directly at `/` along with backend
`/api/*` endpoints for Cloudflare DNS, domains, mailboxes, and Instantly
warm-up monitoring.

Deploy with:
    gcloud run deploy business-development-platform \
      --source . \
      --function run \
      --base-image python312 \
      --region us-central1 \
      --allow-unauthenticated
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

import flask

BASE_DIR = Path(__file__).resolve().parent
BACKEND_DIR = BASE_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

HTML_PATH = BASE_DIR / "Business development platform.html"
_HTML_CACHE: str | None = None
_DB_READY: bool | None = None


def _load_html() -> str:
    global _HTML_CACHE
    if _HTML_CACHE is None:
        _HTML_CACHE = HTML_PATH.read_text(encoding="utf-8")
    return _HTML_CACHE


def _json_response(data: Any, status: int = 200) -> flask.Response:
    return flask.Response(
        json.dumps(data, default=str),
        status=status,
        mimetype="application/json",
        headers={
            "Cache-Control": "no-store",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type, Authorization",
            "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
        },
    )


def _try_init_db() -> bool:
    """Use PostgreSQL/SQLite when available; fall back gracefully on Cloud Run without libsqlite3."""
    global _DB_READY
    if _DB_READY is not None:
        return _DB_READY
    try:
        if not os.environ.get("DATABASE_URL") and os.environ.get("K_SERVICE"):
            # Cloud Run without Cloud SQL attached: skip SQLite if libsqlite3 is absent
            import sqlite3  # noqa: F401
            os.environ["DATABASE_URL"] = "sqlite:////tmp/bizdev.db"
        from app.database import Base, SessionLocal, engine
        from app.seed import seed_if_empty

        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            seed_if_empty(db)
        finally:
            db.close()
        _DB_READY = True
    except Exception:
        _DB_READY = False
    return _DB_READY


def _sample_domains() -> list[dict[str, Any]]:
    from app.seed import SEED_DOMAINS

    return [
        {
            "id": f"seed-{i + 1}",
            "name": name,
            "brand": brand,
            "registrar": "Cloudflare",
            "cloudflare_zone_id": None,
            "status": status,
            "renews_in_days": renew,
            "mx_ok": mx,
            "spf_ok": spf,
            "dkim_ok": dkim,
            "dmarc_ok": dmarc,
            "mailbox_count": count,
        }
        for i, (name, brand, renew, mx, spf, dkim, dmarc, status, count) in enumerate(
            SEED_DOMAINS
        )
    ]


def _handle_api(request: flask.Request) -> flask.Response:
    if request.method == "OPTIONS":
        return _json_response({"ok": True}, 204)

    from app.adapters.cloudflare import CloudflareAdapter
    from app.adapters.instantly import InstantlyAdapter
    from app.config import get_settings

    settings = get_settings()
    path = request.path.rstrip("/")
    method = request.method.upper()

    if path == "/api/health" and method == "GET":
        return _json_response(
            {
                "status": "ok",
                "service": "business-development-platform",
                "cloudflare_live": settings.cloudflare_live,
                "instantly_live": settings.instantly_live,
            }
        )

    if path == "/api/settings/providers" and method == "GET":
        db_ok = _try_init_db()
        engine_label = (
            "PostgreSQL"
            if "postgres" in settings.database_url.lower()
            else ("SQLite" if db_ok else "In-memory sandbox")
        )
        return _json_response(
            {
                "cloudflare_live": settings.cloudflare_live,
                "instantly_live": settings.instantly_live,
                "workspace_live": settings.workspace_live,
                "database_engine": engine_label,
            }
        )

    if path == "/api/domains/sync-cloudflare" and method == "POST":
        cf = CloudflareAdapter(settings)
        if not cf.is_live:
            return _json_response(
                {
                    "ok": False,
                    "mode": "sandbox",
                    "message": "Set CLOUDFLARE_API_TOKEN env var on Cloud Run to sync live zones.",
                }
            )
        zones = asyncio.run(cf.list_zones())
        return _json_response({"ok": True, "mode": "live", "zones_count": len(zones)})

    if path == "/api/mailboxes/sync-instantly" and method == "POST":
        inst = InstantlyAdapter(settings)
        if not inst.is_live:
            return _json_response(
                {
                    "ok": False,
                    "mode": "sandbox",
                    "message": "Set INSTANTLY_API_KEY env var on Cloud Run to sync live accounts.",
                }
            )
        accounts = asyncio.run(inst.list_accounts())
        return _json_response(
            {"ok": True, "mode": "live", "accounts_count": len(accounts)}
        )

    if not _try_init_db():
        if path == "/api/domains" and method == "GET":
            return _json_response(_sample_domains())
        if path == "/api/mailboxes" and method == "GET":
            return _json_response([])
        return _json_response({"detail": f"Route not found: {method} {path}"}, 404)

    from app.database import SessionLocal
    from app.models import Domain, Mailbox

    db = SessionLocal()
    try:
        if path == "/api/domains" and method == "GET":
            rows = db.query(Domain).order_by(Domain.created_at.desc()).all()
            return _json_response(
                [
                    {
                        "id": d.id,
                        "name": d.name,
                        "brand": d.brand,
                        "registrar": d.registrar,
                        "cloudflare_zone_id": d.cloudflare_zone_id,
                        "status": d.status,
                        "renews_in_days": d.renews_in_days,
                        "mx_ok": d.mx_ok,
                        "spf_ok": d.spf_ok,
                        "dkim_ok": d.dkim_ok,
                        "dmarc_ok": d.dmarc_ok,
                        "mailbox_count": len(d.mailboxes),
                    }
                    for d in rows
                ]
            )

        if path == "/api/mailboxes" and method == "GET":
            rows = db.query(Mailbox).order_by(Mailbox.created_at.desc()).all()
            return _json_response(
                [
                    {
                        "id": m.id,
                        "address": m.address,
                        "domain": m.domain_rel.name if m.domain_rel else "",
                        "brand": m.brand,
                        "provider": m.provider,
                        "status": m.status,
                        "status_reason": m.status_reason,
                        "warmup_enabled": m.warmup_enabled,
                        "warmup_day": m.warmup_day,
                        "warmup_target_days": m.warmup_target_days,
                        "warmup_emails_today": m.warmup_emails_today,
                        "inbox_placement_pct": m.inbox_placement_pct,
                        "bounce_rate_14d": m.bounce_rate_14d,
                        "daily_send_cap": m.daily_send_cap,
                    }
                    for m in rows
                ]
            )

        return _json_response({"detail": f"Route not found: {method} {path}"}, 404)
    finally:
        db.close()


def run(request: flask.Request) -> flask.Response:
    """Cloud Run Functions HTTP entry point."""
    path = request.path or "/"
    if path.startswith("/api/"):
        return _handle_api(request)

    if path in ("/", "/index.html"):
        return flask.Response(
            _load_html(),
            status=200,
            mimetype="text/html; charset=utf-8",
            headers={"Cache-Control": "public, max-age=60"},
        )

    return flask.Response("Not Found", status=404, mimetype="text/plain")
