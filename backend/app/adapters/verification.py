from typing import Any

import httpx

from app.config import Settings


class EmailVerificationAdapter:
    """Adapter for inexpensive email verification (MillionVerifier / ZeroBounce).

    Sits between lead sourcing and Instantly upload so invalid, disposable, and
    spam-trap addresses are blocked before entering any sending campaign.
    """

    def __init__(self, settings: Settings):
        self.mv_key = settings.millionverifier_api_key.strip()
        self.zb_key = settings.zerobounce_api_key.strip()

    @property
    def provider_name(self) -> str:
        if self.mv_key:
            return "MillionVerifier"
        if self.zb_key:
            return "ZeroBounce"
        return "Sandbox"

    @property
    def is_live(self) -> bool:
        return bool(self.mv_key or self.zb_key)

    async def verify_email(self, email: str) -> dict[str, Any]:
        email = email.strip().lower()
        if self.mv_key:
            async with httpx.AsyncClient(timeout=20.0) as client:
                r = await client.get(
                    "https://api.millionverifier.com/api/v3/",
                    params={"api": self.mv_key, "email": email, "timeout": 10},
                )
                data = r.json()
                raw = str(data.get("result", "unknown")).lower()
                mapped = (
                    "Valid"
                    if raw == "ok"
                    else "Catch-all"
                    if raw == "catch_all"
                    else "Invalid"
                    if raw in ("invalid", "disposable")
                    else "Unknown"
                )
                return {
                    "email": email,
                    "status": mapped,
                    "eligible": mapped == "Valid",
                    "provider": "MillionVerifier",
                    "raw": raw,
                }

        if self.zb_key:
            async with httpx.AsyncClient(timeout=20.0) as client:
                r = await client.get(
                    "https://api.zerobounce.net/v2/validate",
                    params={"api_key": self.zb_key, "email": email},
                )
                data = r.json()
                raw = str(data.get("status", "unknown")).lower()
                mapped = (
                    "Valid"
                    if raw == "valid"
                    else "Catch-all"
                    if raw == "catch-all"
                    else "Invalid"
                    if raw in ("invalid", "spamtrap", "abuse", "do_not_mail")
                    else "Unknown"
                )
                return {
                    "email": email,
                    "status": mapped,
                    "eligible": mapped == "Valid",
                    "provider": "ZeroBounce",
                    "raw": raw,
                }

        # Deterministic sandbox check
        h = sum(ord(c) for c in email) % 10
        status = "Valid" if h < 7 else ("Catch-all" if h < 9 else "Invalid")
        return {
            "email": email,
            "status": status,
            "eligible": status == "Valid",
            "provider": "Sandbox",
            "raw": status.lower(),
        }

    async def verify_batch(self, emails: list[str]) -> dict[str, Any]:
        results = [await self.verify_email(e) for e in emails[:100]]
        summary = {
            "total": len(results),
            "valid": sum(1 for r in results if r["status"] == "Valid"),
            "catch_all": sum(1 for r in results if r["status"] == "Catch-all"),
            "invalid": sum(1 for r in results if r["status"] == "Invalid"),
            "unknown": sum(1 for r in results if r["status"] == "Unknown"),
        }
        return {
            "provider": self.provider_name,
            "mode": "live" if self.is_live else "sandbox",
            "summary": summary,
            "results": results,
        }
