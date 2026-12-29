import os
import secrets
from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

from schemas import Link, UserProfile


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data_dir: Path = Path("data")
    profile_path: Path = Path("profile.yaml")
    engine: Literal["rules", "ollama", "openai", "external"] = "rules"
    engine_url: Link | None = None
    engine_model: str = Field(default="", max_length=200)
    engine_key: SecretStr = SecretStr("")
    engine_timeout: float = Field(default=60, gt=0, le=300)
    protection: Literal["isolated", "guarded", "local"] = "isolated"
    ui_loopback_proxy: bool = False
    extensions_file: Path | None = None
    qf_alert_token: SecretStr = SecretStr("")
    qf_alert_issuers: str = ""

    @classmethod
    def from_env(cls) -> Self:
        return cls.model_validate(
            {key: os.environ[key.upper()] for key in cls.model_fields if os.getenv(key.upper())}
        )

    @model_validator(mode="after")
    def check_engine(self) -> Self:
        if self.engine != "rules" and not self.engine_url:
            raise ValueError("Для сетевого фильтра укажите полный адрес ENGINE_URL")
        if self.engine in {"ollama", "openai"} and not self.engine_model.strip():
            raise ValueError("Не задана модель ENGINE_MODEL")
        return self

    def profile(self) -> UserProfile:
        return UserProfile.model_validate(
            yaml.safe_load(self.profile_path.read_text(encoding="utf-8-sig"))
        )


def node_token(data_dir: Path) -> str:
    data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = data_dir / "api.token"
    try:
        fd = os.open(file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        token = file.read_text(encoding="ascii").strip()
    else:
        token = secrets.token_urlsafe(32)
        with os.fdopen(fd, "w", encoding="ascii") as output:
            output.write(token + "\n")
    if len(token) < 32:
        raise ValueError("Некорректный ключ узла в api.token")
    return token
