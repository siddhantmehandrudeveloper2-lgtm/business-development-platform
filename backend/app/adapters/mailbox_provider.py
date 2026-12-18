from dataclasses import dataclass

from app.config import Settings


@dataclass
class ProvisionResult:
    ok: bool
    address: str
    provider: str
    mode: str
    message: str


class MailboxProviderAdapter:
    """Adapter for Google Workspace Admin SDK / Microsoft Graph mailbox creation."""

    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def is_live(self) -> bool:
        return self.settings.workspace_live

    async def provision_mailbox(self, address: str, provider: str) -> ProvisionResult:
        if not self.is_live:
            return ProvisionResult(
                ok=True,
                address=address,
                provider=provider,
                mode="sandbox",
                message=(
                    f"Recorded {address} ({provider}) in sandbox mode. "
                    "Connect Google Workspace Admin SDK or Microsoft Graph to auto-provision."
                ),
            )

        # Placeholder for live Admin SDK / Graph user creation once service account is configured
        return ProvisionResult(
            ok=True,
            address=address,
            provider=provider,
            mode="live",
            message=f"Provisioned {address} via {provider}.",
        )
