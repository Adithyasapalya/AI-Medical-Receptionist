"""Application configuration loaded from .env and environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[2]


def _load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


_load_dotenv(ROOT_DIR / ".env")


@dataclass
class Settings:
    art_base_url: str = os.getenv("ART_BASE_URL", "https://demo.arealtimetech.com")
    art_tenant: str = os.getenv("ART_TENANT", "Shadow")
    art_project: str = os.getenv("ART_PROJECT", "MedicalArts")
    art_project_key: str = os.getenv("ART_PROJECT_KEY", "enBeHNSrjiE1YIYmB3a10Mgexd3taaQ9")
    art_environment: str = os.getenv("ART_ENVIRONMENT", "Production")
    art_api_key: str = os.getenv("ART_API_KEY", "")
    art_agent_slug: str = os.getenv("ART_AGENT_SLUG", "hospital-receptionist-agent")
    art_agent_ref: str = os.getenv("ART_AGENT_REF", "")
    art_client_id: str = os.getenv("ART_CLIENT_ID", "")
    art_client_secret: str = os.getenv("ART_CLIENT_SECRET", "")
    art_login_email: str = os.getenv("ART_LOGIN_EMAIL", "")
    art_login_password: str = os.getenv("ART_LOGIN_PASSWORD", "")

    llm_provider: str = os.getenv("LLM_PROVIDER", "auto")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    host: str = os.getenv("HOST", "0.0.0.0")
    port: int = int(os.getenv("PORT", "8000"))
    database_path: str = os.getenv("DATABASE_PATH", str(ROOT_DIR / "backend" / "hospital_reception.db"))
    project_api_key: str = os.getenv("PROJECT_API_KEY", "")

    whatsapp_access_token: str = os.getenv("WHATSAPP_ACCESS_TOKEN", "")
    whatsapp_phone_number_id: str = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
    whatsapp_verify_token: str = os.getenv("WHATSAPP_VERIFY_TOKEN", "harborview-whatsapp-verify")
    whatsapp_template_name: str = os.getenv("WHATSAPP_TEMPLATE_NAME", "hospital_reception_welcome")
    whatsapp_api_version: str = os.getenv("WHATSAPP_API_VERSION", "v21.0")


settings = Settings()
