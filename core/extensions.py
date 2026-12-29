"""Оператор регистрирует HTTP-расширения локально. Закрытые адреса не принимаются из API."""

import os
from pathlib import Path
from typing import Literal, Self

import httpx
from pydantic import Field, model_validator

from core.engines import EngineError
from core.preferences import Source
from schemas import Analysis, Contract, Link, Manipulation, RawItem, ShortText

Stage = Literal["source.fetch", "before_analyze", "after_analyze", "rank"]


class Hook(Contract):
    name: ShortText
    stage: Stage
    url: Link
    secret_env: str | None = Field(default=None, pattern=r"^QF_HOOK_[A-Z0-9_]+$")


class Manifest(Contract):
    version: Literal["1.0"]
    hooks: list[Hook] = Field(max_length=16)

    @model_validator(mode="after")
    def unique(self) -> Self:
        if len({h.name for h in self.hooks}) != len(self.hooks):
            raise ValueError("Повторяется имя расширения")
        return self


class HookRequest(Contract):
    version: Literal["1.0"] = "1.0"
    stage: Stage
    source: Source | None = None
    item: RawItem | None = None
    analysis: Analysis | None = None


class SourceBatch(Contract):
    items: list[RawItem] = Field(max_length=10)


class Decision(Contract):
    allow: bool
    manipulations: list[Manipulation] = Field(default_factory=list, max_length=5)
    quarantine: bool = False


class Rank(Contract):
    weight: int = Field(ge=-3, le=3)


class Extensions:
    def __init__(self, path: Path | None, client: httpx.Client):
        self.client = client
        self.hooks = Manifest.model_validate_json(path.read_bytes()).hooks if path else []
        if any(h.secret_env and not os.getenv(h.secret_env) for h in self.hooks):
            raise ValueError("Отсутствует переменная окружения с ключом расширения")

    def handles(self, stage: Stage) -> list[Hook]:
        return [hook for hook in self.hooks if hook.stage == stage]

    def _call(self, hook: Hook, message: HookRequest, schema):
        token = os.environ[hook.secret_env] if hook.secret_env else None
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            with self.client.stream(
                "POST",
                str(hook.url),
                json=message.model_dump(mode="json", exclude_none=True),
                headers=headers,
                timeout=8,
                follow_redirects=False,
            ) as response:
                response.raise_for_status()
                raw = bytearray()
                for chunk in response.iter_bytes():
                    if len(raw) + len(chunk) > 512 * 1024:
                        raise ValueError("Превышен размер ответа")
                    raw.extend(chunk)
                return schema.model_validate_json(raw)
        except (ValueError, httpx.HTTPError, RecursionError) as exc:
            raise EngineError(f"Ошибка расширения «{hook.name}»") from exc

    def fetch(self, source: Source) -> list[RawItem]:
        for hook in self.handles("source.fetch"):
            if hook.name == source.adapter:
                message = HookRequest(stage=hook.stage, source=source)
                return self._call(hook, message, SourceBatch).items
        raise EngineError("Адаптер источника недоступен")

    def filter(self, item: RawItem, analysis: Analysis | None = None) -> Decision:
        stage = "after_analyze" if analysis is not None else "before_analyze"
        message = HookRequest(stage=stage, item=item, analysis=analysis)
        result = Decision(allow=True)
        for hook in self.handles(stage):
            decision = self._call(hook, message, Decision)
            if not decision.allow:
                return decision
            result.quarantine |= decision.quarantine
            result.manipulations = list(
                dict.fromkeys(result.manipulations + decision.manipulations)
            )
        return result

    def rank(self, item: RawItem, analysis: Analysis) -> int:
        message = HookRequest(stage="rank", item=item, analysis=analysis)
        total = sum(self._call(h, message, Rank).weight for h in self.handles("rank"))
        return max(-3, min(3, total))
