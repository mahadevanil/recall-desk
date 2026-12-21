"""Settings come from environment variables only, so no secret lives in the repo."""
import os
from dataclasses import dataclass

DEMO_KEYS = "asha:demo-agent-key:agent,ravi:demo-reviewer-key:reviewer"


@dataclass(frozen=True)
class User:
    name: str
    role: str  # "agent" can ask and open cases; "reviewer" can also decide them


@dataclass(frozen=True)
class Settings:
    database_url: str
    checkpoint_path: str
    api_keys: dict[str, User]
    env: str
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    rate_per_minute: int

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_base_url and self.llm_model)


def load() -> Settings:
    env = os.getenv("RD_ENV", "dev")
    raw = os.getenv("RD_API_KEYS", "")
    if not raw:
        if env == "prod":
            raise RuntimeError("RD_API_KEYS must be set when RD_ENV=prod")
        raw = DEMO_KEYS
    if env == "prod" and "demo-" in raw:
        raise RuntimeError("demo keys are not allowed when RD_ENV=prod")
    keys: dict[str, User] = {}
    for item in raw.split(","):
        name, key, role = item.strip().split(":")
        if role not in {"agent", "reviewer"}:
            raise RuntimeError(f"unknown role for {name}")
        keys[key] = User(name, role)
    return Settings(
        database_url=os.getenv("RD_DATABASE_URL", "sqlite:///recalldesk.db"),
        checkpoint_path=os.getenv("RD_CHECKPOINT_PATH", "checkpoints.db"),
        api_keys=keys,
        env=env,
        llm_base_url=os.getenv("RD_LLM_BASE_URL", "").rstrip("/"),
        llm_api_key=os.getenv("RD_LLM_API_KEY", ""),
        llm_model=os.getenv("RD_LLM_MODEL", ""),
        rate_per_minute=int(os.getenv("RD_RATE_PER_MINUTE", "60")),
    )
