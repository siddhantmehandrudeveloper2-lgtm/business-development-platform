from typing import Any

import httpx

from app.config import Settings

INSTANTLY_API_V2 = "https://api.instantly.ai/api/v2"


class InstantlyAdapter:
    """Adapter for Instantly API V2 (Accounts, Warm-up, Campaigns, and Leads)."""

    def __init__(self, settings: Settings):
        self.api_key = settings.instantly_api_key.strip()

    @property
    def is_live(self) -> bool:
        return bool(self.api_key)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    async def _request(
        self, method: str, path: str, *, params: dict | None = None, json: dict | None = None
    ) -> Any:
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.request(
                method,
                f"{INSTANTLY_API_V2}{path}",
                headers=self._headers(),
                params=params,
                json=json,
            )
            if resp.status_code >= 400:
                raise RuntimeError(
                    f"Instantly API V2 error ({resp.status_code}): {resp.text[:300]}"
                )
            return resp.json() if resp.text else {}

    # ---------- Accounts & Warm-up ----------

    async def list_accounts(self) -> list[dict[str, Any]]:
        if not self.is_live:
            return []
        data = await self._request("GET", "/accounts", params={"limit": 100})
        if isinstance(data, list):
            return data
        return data.get("items", data.get("data", []))

    async def get_warmup_analytics(self, emails: list[str]) -> dict[str, Any]:
        if not self.is_live or not emails:
            return {}
        return await self._request(
            "POST", "/accounts/warmup-analytics", json={"emails": emails}
        )

    async def enable_warmup(self, emails: list[str]) -> dict[str, Any]:
        if not self.is_live:
            return {"mode": "sandbox", "emails": emails, "warmup": "enabled"}
        return await self._request(
            "POST", "/accounts/warmup/enable", json={"emails": emails}
        )

    async def disable_warmup(self, emails: list[str]) -> dict[str, Any]:
        if not self.is_live:
            return {"mode": "sandbox", "emails": emails, "warmup": "disabled"}
        return await self._request(
            "POST", "/accounts/warmup/disable", json={"emails": emails}
        )

    async def pause_account(self, email: str) -> dict[str, Any]:
        if not self.is_live:
            return {"mode": "sandbox", "email": email, "status": "paused"}
        return await self._request("POST", f"/accounts/{email}/pause")

    async def resume_account(self, email: str) -> dict[str, Any]:
        if not self.is_live:
            return {"mode": "sandbox", "email": email, "status": "active"}
        return await self._request("POST", f"/accounts/{email}/resume")

    # ---------- Campaigns & Leads (Phase 1 Part 2) ----------

    async def list_campaigns(self) -> list[dict[str, Any]]:
        if not self.is_live:
            return []
        data = await self._request("GET", "/campaigns", params={"limit": 100})
        if isinstance(data, list):
            return data
        return data.get("items", data.get("data", []))

    async def create_campaign(self, name: str, *, timezone: str = "Asia/Dubai") -> dict[str, Any]:
        if not self.is_live:
            return {"id": f"sandbox-camp-{name[:12]}", "name": name, "mode": "sandbox"}
        return await self._request(
            "POST",
            "/campaigns",
            json={
                "name": name,
                "campaign_schedule": {
                    "schedules": [
                        {
                            "name": "Default",
                            "timing": {"from": "09:00", "to": "17:00"},
                            "days": {"1": True, "2": True, "3": True, "4": True, "5": True},
                            "timezone": timezone,
                        }
                    ]
                },
            },
        )

    async def activate_campaign(self, campaign_id: str) -> dict[str, Any]:
        if not self.is_live:
            return {"id": campaign_id, "status": "active", "mode": "sandbox"}
        return await self._request("POST", f"/campaigns/{campaign_id}/activate")

    async def pause_campaign(self, campaign_id: str) -> dict[str, Any]:
        if not self.is_live:
            return {"id": campaign_id, "status": "paused", "mode": "sandbox"}
        return await self._request("POST", f"/campaigns/{campaign_id}/pause")

    async def add_leads(self, campaign_id: str, leads: list[dict[str, Any]]) -> dict[str, Any]:
        """Upload verified leads to an Instantly campaign."""
        if not self.is_live:
            return {
                "mode": "sandbox",
                "campaign_id": campaign_id,
                "uploaded": len(leads),
            }
        uploaded = 0
        for lead in leads:
            payload = {
                "campaign": campaign_id,
                "email": lead["email"],
                "first_name": lead.get("first_name", ""),
                "last_name": lead.get("last_name", ""),
                "company_name": lead.get("company", ""),
            }
            await self._request("POST", "/leads", json=payload)
            uploaded += 1
        return {"mode": "live", "campaign_id": campaign_id, "uploaded": uploaded}
