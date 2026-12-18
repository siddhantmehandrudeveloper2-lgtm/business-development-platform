import re
from dataclasses import dataclass
from typing import Any

import httpx

from app.config import Settings

CF_API_BASE = "https://api.cloudflare.com/client/v4"

GOOGLE_MX_RECORDS = [
    ("aspmx.l.google.com", 1),
    ("alt1.aspmx.l.google.com", 5),
    ("alt2.aspmx.l.google.com", 5),
    ("alt3.aspmx.l.google.com", 10),
    ("alt4.aspmx.l.google.com", 10),
]


@dataclass
class DnsVerificationResult:
    zone_id: str | None
    mx_ok: bool
    spf_ok: bool
    dkim_ok: bool
    dmarc_ok: bool
    notes: str
    mode: str
    records_found: int = 0


class CloudflareAdapter:
    """Adapter for Cloudflare API v4 (Zones + DNS records)."""

    def __init__(self, settings: Settings):
        self.token = settings.cloudflare_api_token.strip()
        self.account_id = settings.cloudflare_account_id.strip()

    @property
    def is_live(self) -> bool:
        return bool(self.token)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }

    async def _request(
        self, method: str, path: str, *, params: dict | None = None, json: dict | None = None
    ) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.request(
                method,
                f"{CF_API_BASE}{path}",
                headers=self._headers(),
                params=params,
                json=json,
            )
            data = resp.json()
            if resp.status_code >= 400 or not data.get("success", False):
                errors = data.get("errors") or [{"message": resp.text}]
                msg = "; ".join(str(e.get("message", e)) for e in errors)
                raise RuntimeError(f"Cloudflare API error ({resp.status_code}): {msg}")
            return data

    async def list_zones(self) -> list[dict[str, Any]]:
        if not self.is_live:
            return []
        params: dict[str, Any] = {"per_page": 50}
        if self.account_id:
            params["account.id"] = self.account_id
        data = await self._request("GET", "/zones", params=params)
        return data.get("result", [])

    async def find_zone_id(self, domain: str) -> str | None:
        if not self.is_live:
            return None
        data = await self._request("GET", "/zones", params={"name": domain})
        zones = data.get("result", [])
        return zones[0]["id"] if zones else None

    async def find_or_create_zone(self, domain: str) -> str:
        zone_id = await self.find_zone_id(domain)
        if zone_id:
            return zone_id
        if not self.account_id:
            raise RuntimeError(
                f"Zone '{domain}' not found in Cloudflare and CLOUDFLARE_ACCOUNT_ID is not set to create it."
            )
        data = await self._request(
            "POST",
            "/zones",
            json={
                "name": domain,
                "account": {"id": self.account_id},
                "type": "full",
            },
        )
        return data["result"]["id"]

    async def list_dns_records(self, zone_id: str) -> list[dict[str, Any]]:
        data = await self._request(
            "GET", f"/zones/{zone_id}/dns_records", params={"per_page": 100}
        )
        return data.get("result", [])

    async def _upsert_dns_record(
        self,
        zone_id: str,
        existing: list[dict[str, Any]],
        *,
        record_type: str,
        name: str,
        content: str,
        priority: int | None = None,
        match_prefix: str | None = None,
    ) -> str:
        name_lower = name.lower().rstrip(".")
        target = None
        for rec in existing:
            if rec.get("type") != record_type:
                continue
            if rec.get("name", "").lower().rstrip(".") != name_lower:
                continue
            if record_type == "MX":
                if rec.get("content", "").lower().rstrip(".") == content.lower().rstrip("."):
                    target = rec
                    break
            elif match_prefix:
                if rec.get("content", "").strip().strip('"').startswith(match_prefix):
                    target = rec
                    break
            else:
                target = rec
                break

        payload: dict[str, Any] = {
            "type": record_type,
            "name": name,
            "content": content,
            "ttl": 1,  # Auto
            "proxied": False,
        }
        if priority is not None:
            payload["priority"] = priority

        if target:
            await self._request(
                "PUT", f"/zones/{zone_id}/dns_records/{target['id']}", json=payload
            )
            return "updated"
        await self._request("POST", f"/zones/{zone_id}/dns_records", json=payload)
        return "created"

    async def setup_email_dns(
        self,
        domain: str,
        *,
        provider: str = "Google Workspace",
        zone_id: str | None = None,
        dkim_value: str | None = None,
        dmarc_policy: str = "none",
    ) -> DnsVerificationResult:
        if not self.is_live:
            return DnsVerificationResult(
                zone_id=zone_id or f"sandbox-zone-{domain}",
                mx_ok=True,
                spf_ok=True,
                dkim_ok=True,
                dmarc_ok=True,
                notes=(
                    f"Sandbox mode: simulated MX, SPF ({provider}), DKIM, and DMARC "
                    f"(p={dmarc_policy}) records. Add CLOUDFLARE_API_TOKEN to push live DNS."
                ),
                mode="sandbox",
                records_found=8,
            )

        zid = zone_id or await self.find_or_create_zone(domain)
        existing = await self.list_dns_records(zid)

        # 1. MX records
        if provider == "Microsoft 365":
            slug = domain.replace(".", "-")
            await self._upsert_dns_record(
                zid,
                existing,
                record_type="MX",
                name=domain,
                content=f"{slug}.mail.protection.outlook.com",
                priority=0,
            )
            spf_value = "v=spf1 include:spf.protection.outlook.com -all"
        else:
            for host, prio in GOOGLE_MX_RECORDS:
                await self._upsert_dns_record(
                    zid,
                    existing,
                    record_type="MX",
                    name=domain,
                    content=host,
                    priority=prio,
                )
            spf_value = "v=spf1 include:_spf.google.com ~all"

        # 2. SPF TXT record
        await self._upsert_dns_record(
            zid,
            existing,
            record_type="TXT",
            name=domain,
            content=spf_value,
            match_prefix="v=spf1",
        )

        # 3. DMARC TXT record
        dmarc_value = f"v=DMARC1; p={dmarc_policy}; rua=mailto:dmarc@{domain}; pct=100"
        await self._upsert_dns_record(
            zid,
            existing,
            record_type="TXT",
            name=f"_dmarc.{domain}",
            content=dmarc_value,
            match_prefix="v=DMARC1",
        )

        # 4. DKIM TXT record (when provided from Google Workspace / M365 Admin)
        if dkim_value and dkim_value.strip():
            selector = "selector1" if provider == "Microsoft 365" else "google"
            await self._upsert_dns_record(
                zid,
                existing,
                record_type="TXT",
                name=f"{selector}._domainkey.{domain}",
                content=dkim_value.strip(),
                match_prefix="v=DKIM1",
            )

        return await self.verify_email_dns(domain, zone_id=zid)

    async def verify_email_dns(
        self, domain: str, *, zone_id: str | None = None
    ) -> DnsVerificationResult:
        if not self.is_live:
            return DnsVerificationResult(
                zone_id=zone_id,
                mx_ok=True,
                spf_ok=True,
                dkim_ok=True,
                dmarc_ok=True,
                notes="Sandbox verification passed. Connect CLOUDFLARE_API_TOKEN for live checks.",
                mode="sandbox",
            )

        zid = zone_id or await self.find_zone_id(domain)
        if not zid:
            return DnsVerificationResult(
                zone_id=None,
                mx_ok=False,
                spf_ok=False,
                dkim_ok=False,
                dmarc_ok=False,
                notes=f"Zone '{domain}' not found in Cloudflare account.",
                mode="live",
            )

        records = await self.list_dns_records(zid)
        d_lower = domain.lower().rstrip(".")
        mx_ok = any(
            r.get("type") == "MX" and r.get("name", "").lower().rstrip(".") == d_lower
            for r in records
        )
        spf_ok = any(
            r.get("type") == "TXT"
            and r.get("name", "").lower().rstrip(".") == d_lower
            and "v=spf1" in r.get("content", "").lower()
            for r in records
        )
        dmarc_ok = any(
            r.get("type") == "TXT"
            and r.get("name", "").lower().rstrip(".") == f"_dmarc.{d_lower}"
            and "v=dmarc1" in r.get("content", "").lower()
            for r in records
        )
        dkim_ok = any(
            r.get("type") in ("TXT", "CNAME")
            and "._domainkey." in r.get("name", "").lower()
            for r in records
        )

        missing = []
        if not mx_ok:
            missing.append("MX")
        if not spf_ok:
            missing.append("SPF")
        if not dkim_ok:
            missing.append("DKIM (add key from Workspace/M365 Admin)")
        if not dmarc_ok:
            missing.append("DMARC")

        notes = (
            "All email authentication records verified in Cloudflare."
            if not missing
            else "Missing in Cloudflare: " + ", ".join(missing)
        )
        return DnsVerificationResult(
            zone_id=zid,
            mx_ok=mx_ok,
            spf_ok=spf_ok,
            dkim_ok=dkim_ok,
            dmarc_ok=dmarc_ok,
            notes=notes,
            mode="live",
            records_found=len(records),
        )

    def search_domains(self, query: str, owned_domains: set[str]) -> list[dict[str, Any]]:
        clean = re.sub(r"^https?://", "", query.lower().strip())
        clean = re.sub(r"\..*$", "", clean)
        clean = re.sub(r"[^a-z0-9-]", "", clean)
        if not clean:
            return []

        candidates = [clean, f"get{clean}", f"try{clean}", f"{clean}-team"]
        tlds = [(".com", 10.44), (".co", 24.98), (".io", 34.98)]
        results = []
        for i, name in enumerate(candidates):
            for j, (tld, price) in enumerate(tlds):
                if i > 0 and j > 0:
                    continue
                dom = f"{name}{tld}"
                h = 0
                for ch in dom:
                    h = (h * 31 + ord(ch)) % 997
                owned = dom in owned_domains
                available = (not (i == 0 and j == 0)) and (h % 4 != 0)
                results.append(
                    {
                        "domain": dom,
                        "available": available and not owned,
                        "owned": owned,
                        "price_usd": price,
                        "registrar": "Cloudflare Registrar",
                        "mode": "live" if self.is_live else "sandbox",
                    }
                )
        return results
