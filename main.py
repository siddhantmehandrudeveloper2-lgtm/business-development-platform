"""Business Development Platform — Cloud Run Service (entry point: run).

Serves the interactive Business Development Platform wireframe
(Business development platform.html) at `/` with a lightweight live-API bridge
injected at render time, backed by Phase 1 provider adapters:
  - Cloudflare API v4 (Zones + MX/SPF/DKIM/DMARC DNS automation & verification)
  - Instantly API V2 (Accounts, Warm-up enable/disable, Warm-up analytics, Campaigns & Leads)
  - Email Verification (MillionVerifier / ZeroBounce gate before Instantly upload)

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

LIVE_BRIDGE_SCRIPT = r"""
<script>
(function(){
  "use strict";
  const toastEl = document.getElementById("toast");
  function showToast(msg){
    if(!toastEl) return;
    toastEl.textContent = msg;
    toastEl.classList.add("show");
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => toastEl.classList.remove("show"), 3600);
  }

  async function apiJson(url, opts){
    const res = await fetch(url, Object.assign({headers: {"Content-Type": "application/json"}}, opts || {}));
    const data = await res.json().catch(() => ({}));
    if(!res.ok) throw new Error(data.detail || ("HTTP " + res.status));
    return data;
  }

  function renderProviderBar(providers){
    const topRight = document.querySelector(".top > div:last-child");
    if(!topRight) return;
    let bar = document.getElementById("live-provider-bar");
    if(!bar){
      bar = document.createElement("div");
      bar.id = "live-provider-bar";
      bar.style.cssText = "display:flex;gap:8px;align-items:center;flex-wrap:wrap";
      topRight.innerHTML = "";
      topRight.appendChild(bar);
    }
    const pill = (label, live) =>
      `<span class="pill ${live ? "good" : "warn"}">${label}: ${live ? "Live" : "Sandbox"}</span>`;
    bar.innerHTML =
      pill("Cloudflare", providers.cloudflare_live) +
      pill("Instantly", providers.instantly_live) +
      pill("Verifier", providers.verification_live) +
      `<button type="button" class="btn small" id="btn-sync-live">Sync Live APIs</button>`;

    const note = document.querySelector(".railnote");
    if(note){
      if(providers.cloudflare_live || providers.instantly_live){
        note.textContent = "Connected to Cloud Run backend. Live providers are active; set remaining API keys in Cloud Run env vars to enable all integrations.";
      } else {
        note.textContent = "Connected to Cloud Run backend (Sandbox mode). Add CLOUDFLARE_API_TOKEN, INSTANTLY_API_KEY, and MILLIONVERIFIER_API_KEY in Cloud Run env vars to switch to live data.";
      }
    }

    const btn = document.getElementById("btn-sync-live");
    if(btn){
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        btn.textContent = "Syncing…";
        try{
          const st = await apiJson("/api/infrastructure/state");
          renderProviderBar(st.providers);
          showToast(st.summary_message || "Synced with backend.");
        } catch(err){
          showToast("Sync error: " + err.message);
        } finally {
          btn.disabled = false;
          btn.textContent = "Sync Live APIs";
        }
      });
    }
  }

  // Wire infrastructure actions (Cloudflare DNS setup & Instantly warm-up) to backend
  document.addEventListener("click", async (e) => {
    const t = e.target.closest("[data-act]");
    if(!t) return;
    const act = t.dataset.act;
    if(act === "dns-domain" && t.dataset.d){
      try{
        const res = await apiJson("/api/domains/dns/setup", {
          method: "POST",
          body: JSON.stringify({domain: t.dataset.d, provider: "Google Workspace"})
        });
        showToast(res.message || "Cloudflare DNS updated.");
      } catch(err){
        showToast("Cloudflare DNS error: " + err.message);
      }
    } else if((act === "warm-start" || act === "warm-pause" || act === "warm-resume") && t.dataset.id){
      const row = t.closest("tr");
      const addrEl = row && row.querySelector("td b");
      const email = addrEl ? addrEl.textContent.trim() : "";
      if(!email) return;
      const action = act === "warm-pause" ? "pause" : "start";
      try{
        const res = await apiJson("/api/mailboxes/warmup", {
          method: "POST",
          body: JSON.stringify({email, action})
        });
        showToast(res.message || "Instantly warm-up updated.");
      } catch(err){
        showToast("Instantly API error: " + err.message);
      }
    }
  }, false);

  // Initial load: fetch provider connection status from Cloud Run backend
  apiJson("/api/settings/providers").then(renderProviderBar).catch(() => {});
})();
</script>
"""


def _load_html() -> str:
    global _HTML_CACHE
    if _HTML_CACHE is None:
        raw = HTML_PATH.read_text(encoding="utf-8")
        if "</body>" in raw:
            _HTML_CACHE = raw.replace("</body>", LIVE_BRIDGE_SCRIPT + "\n</body>", 1)
        else:
            _HTML_CACHE = raw + LIVE_BRIDGE_SCRIPT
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


def _sample_domains() -> list[dict[str, Any]]:
    return [
        {"name": "drcapi-audit.example", "brand": "capi", "status": "Active", "renews_in_days": 76, "mx_ok": True, "spf_ok": True, "dkim_ok": True, "dmarc_ok": True, "mailbox_count": 4},
        {"name": "trydrcapi.example", "brand": "capi", "status": "Active", "renews_in_days": 23, "mx_ok": True, "spf_ok": True, "dkim_ok": True, "dmarc_ok": True, "mailbox_count": 3},
        {"name": "drcapi-team.example", "brand": "capi", "status": "Active", "renews_in_days": 141, "mx_ok": True, "spf_ok": True, "dkim_ok": True, "dmarc_ok": False, "mailbox_count": 3},
        {"name": "eaglytics-data.example", "brand": "eag", "status": "Active", "renews_in_days": 203, "mx_ok": True, "spf_ok": True, "dkim_ok": True, "dmarc_ok": True, "mailbox_count": 4},
        {"name": "geteaglytics.example", "brand": "eag", "status": "Active", "renews_in_days": 98, "mx_ok": True, "spf_ok": True, "dkim_ok": True, "dmarc_ok": True, "mailbox_count": 3},
        {"name": "eaglytics-team.example", "brand": "eag", "status": "Active", "renews_in_days": 310, "mx_ok": True, "spf_ok": True, "dkim_ok": False, "dmarc_ok": True, "mailbox_count": 3},
    ]


def _handle_api(request: flask.Request) -> flask.Response:
    if request.method == "OPTIONS":
        return _json_response({"ok": True}, 204)

    from app.adapters.cloudflare import CloudflareAdapter
    from app.adapters.instantly import InstantlyAdapter
    from app.adapters.verification import EmailVerificationAdapter
    from app.config import get_settings

    settings = get_settings()
    cf = CloudflareAdapter(settings)
    inst = InstantlyAdapter(settings)
    verifier = EmailVerificationAdapter(settings)

    path = request.path.rstrip("/")
    method = request.method.upper()
    body = request.get_json(silent=True) or {}

    providers_payload = {
        "cloudflare_live": cf.is_live,
        "instantly_live": inst.is_live,
        "verification_live": verifier.is_live,
        "verification_provider": verifier.provider_name,
        "workspace_live": settings.workspace_live,
    }

    if path == "/api/health" and method == "GET":
        return _json_response(
            {"status": "ok", "service": "business-development-platform", **providers_payload}
        )

    if path == "/api/settings/providers" and method == "GET":
        return _json_response(providers_payload)

    if path == "/api/infrastructure/state" and method == "GET":
        domains: list[dict[str, Any]] = []
        mailboxes: list[dict[str, Any]] = []
        notes: list[str] = []

        if cf.is_live:
            try:
                zones = asyncio.run(cf.list_zones())
                for z in zones:
                    ver = asyncio.run(cf.verify_email_dns(z["name"], zone_id=z["id"]))
                    domains.append(
                        {
                            "name": z["name"],
                            "zone_id": z["id"],
                            "status": "Active" if z.get("status") == "active" else "DNS pending",
                            "mx_ok": ver.mx_ok,
                            "spf_ok": ver.spf_ok,
                            "dkim_ok": ver.dkim_ok,
                            "dmarc_ok": ver.dmarc_ok,
                            "notes": ver.notes,
                        }
                    )
                notes.append(f"Cloudflare: {len(domains)} live zone(s)")
            except Exception as exc:
                notes.append(f"Cloudflare error: {exc}")
        else:
            domains = _sample_domains()
            notes.append("Cloudflare: sandbox")

        if inst.is_live:
            try:
                accounts = asyncio.run(inst.list_accounts())
                emails = [a.get("email") for a in accounts if a.get("email")]
                analytics = asyncio.run(inst.get_warmup_analytics(emails)) if emails else {}
                agg = analytics.get("aggregate_data", {}) if isinstance(analytics, dict) else {}
                for acc in accounts:
                    em = acc.get("email", "")
                    st = agg.get(em, {})
                    mailboxes.append(
                        {
                            "email": em,
                            "daily_limit": acc.get("daily_limit", 30),
                            "warmup_status": acc.get("warmup_status"),
                            "health_score": st.get("health_score"),
                        }
                    )
                notes.append(f"Instantly: {len(mailboxes)} live account(s)")
            except Exception as exc:
                notes.append(f"Instantly error: {exc}")
        else:
            notes.append("Instantly: sandbox")

        return _json_response(
            {
                "providers": providers_payload,
                "domains": domains,
                "mailboxes": mailboxes,
                "summary_message": " · ".join(notes),
            }
        )

    if path == "/api/domains" and method == "GET":
        if cf.is_live:
            zones = asyncio.run(cf.list_zones())
            return _json_response(zones)
        return _json_response(_sample_domains())

    if path == "/api/domains/dns/setup" and method == "POST":
        domain = str(body.get("domain", "")).strip().lower()
        if not domain:
            return _json_response({"detail": "Missing 'domain'."}, 400)
        provider = str(body.get("provider", "Google Workspace"))
        dkim_value = body.get("dkim_value")
        try:
            res = asyncio.run(
                cf.setup_email_dns(domain, provider=provider, dkim_value=dkim_value)
            )
            return _json_response(
                {
                    "ok": True,
                    "mode": res.mode,
                    "message": res.notes,
                    "mx_ok": res.mx_ok,
                    "spf_ok": res.spf_ok,
                    "dkim_ok": res.dkim_ok,
                    "dmarc_ok": res.dmarc_ok,
                }
            )
        except Exception as exc:
            return _json_response({"detail": str(exc)}, 502)

    if path == "/api/domains/dns/verify" and method == "POST":
        domain = str(body.get("domain", "")).strip().lower()
        if not domain:
            return _json_response({"detail": "Missing 'domain'."}, 400)
        try:
            res = asyncio.run(cf.verify_email_dns(domain))
            return _json_response(
                {
                    "ok": True,
                    "mode": res.mode,
                    "message": res.notes,
                    "mx_ok": res.mx_ok,
                    "spf_ok": res.spf_ok,
                    "dkim_ok": res.dkim_ok,
                    "dmarc_ok": res.dmarc_ok,
                }
            )
        except Exception as exc:
            return _json_response({"detail": str(exc)}, 502)

    if path == "/api/mailboxes/warmup" and method == "POST":
        email = str(body.get("email", "")).strip().lower()
        action = str(body.get("action", "start")).strip().lower()
        if not email:
            return _json_response({"detail": "Missing 'email'."}, 400)
        try:
            if action == "pause":
                res = asyncio.run(inst.disable_warmup([email]))
                msg = f"Warm-up paused for {email} ({'live' if inst.is_live else 'sandbox'})."
            else:
                res = asyncio.run(inst.enable_warmup([email]))
                msg = f"Warm-up started for {email} ({'live' if inst.is_live else 'sandbox'})."
            return _json_response(
                {"ok": True, "mode": "live" if inst.is_live else "sandbox", "message": msg, "result": res}
            )
        except Exception as exc:
            return _json_response({"detail": str(exc)}, 502)

    if path == "/api/verification/verify-batch" and method == "POST":
        emails = body.get("emails") or []
        if not isinstance(emails, list) or not emails:
            return _json_response({"detail": "Provide a non-empty 'emails' list."}, 400)
        res = asyncio.run(verifier.verify_batch([str(e) for e in emails]))
        return _json_response(res)

    if path == "/api/campaigns/sync-instantly" and method == "POST":
        name = str(body.get("name", "Outbound Campaign")).strip()
        leads = body.get("leads") or []
        try:
            camp = asyncio.run(inst.create_campaign(name))
            cid = camp.get("id", "sandbox-camp")
            uploaded = asyncio.run(inst.add_leads(cid, leads)) if leads else {"uploaded": 0}
            return _json_response(
                {
                    "ok": True,
                    "mode": "live" if inst.is_live else "sandbox",
                    "campaign": camp,
                    "leads": uploaded,
                }
            )
        except Exception as exc:
            return _json_response({"detail": str(exc)}, 502)

    return _json_response({"detail": f"Route not found: {method} {path}"}, 404)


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
            headers={"Cache-Control": "no-cache"},
        )

    return flask.Response("Not Found", status=404, mimetype="text/plain")
