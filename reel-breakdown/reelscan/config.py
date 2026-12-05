from pathlib import Path
from typing import Any

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

RUBRIC_DIR = Path(__file__).resolve().parent.parent / "rubric"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: str | None = None
    analysis_model: str = "claude-opus-5-5"
    apify_token: str | None = None
    apify_post_actor: str | None = None
    apify_profile_actor: str | None = None
    data_dir: Path = Path("./data")
    base_url: str = "http://localhost:8000"
    public_base_url: str | None = None
    cta_text: str = "Book a call"
    cta_url: str = "https://www.dreamaspect.co/"
    max_duration_s: float = 180.0
    workers: int = 2
    trust_proxy: bool = False
    admin_token: str | None = None
    resend_api_key: str | None = None
    email_from: str | None = None


def load_rubric(version: str = "v0", rubric_dir: Path = RUBRIC_DIR) -> dict[str, Any]:
    with (rubric_dir / f"{version}.yaml").open(encoding="utf-8") as fh:
        rubric = yaml.safe_load(fh)
    if rubric.get("version") != version:
        raise ValueError(f"rubric file {version}.yaml declares version {rubric.get('version')!r}")
    return rubric
