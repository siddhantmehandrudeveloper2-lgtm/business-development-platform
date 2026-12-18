from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Business Development Platform API"
    database_url: str = "sqlite:///./bizdev.db"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Provider credentials (backend-only)
    cloudflare_api_token: str = ""
    cloudflare_account_id: str = ""
    instantly_api_key: str = ""
    instantly_webhook_secret: str = ""
    millionverifier_api_key: str = ""
    zerobounce_api_key: str = ""
    google_workspace_domain: str = ""
    google_workspace_admin_email: str = ""
    microsoft_tenant_id: str = ""

    @property
    def verification_live(self) -> bool:
        return bool(self.millionverifier_api_key.strip() or self.zerobounce_api_key.strip())

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def cloudflare_live(self) -> bool:
        return bool(self.cloudflare_api_token.strip())

    @property
    def instantly_live(self) -> bool:
        return bool(self.instantly_api_key.strip())

    @property
    def workspace_live(self) -> bool:
        return bool(
            self.google_workspace_domain.strip()
            and self.google_workspace_admin_email.strip()
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
