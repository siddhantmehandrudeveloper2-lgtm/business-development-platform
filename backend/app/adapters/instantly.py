from typing import Any

import httpx

from app.config import Settings

INSTANTLY_API_V2 = "https://api.instantly.ai/api/v2"


class InstantlyAdapter:
    """Adapter for Instantly API V2 (Accounts + Warm-up)."""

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
        async with httpx.AsyncClient(timeout=20.0) as client:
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
