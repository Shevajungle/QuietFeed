"""Optional prefilter. The reader has no evidence ledger, network client or model here."""

from functools import cache
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from core import rules
from plugins.lab import quiet
from schemas import Contract, RawItem

Unit = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Route = Literal["priority", "context", "review", "optional", "skip"]


class LabSettings(Contract):
    enabled: bool = False
    importance: Unit = 0.32
    urgent: Unit = 0.49
    framing: Unit = 0.35
    attributed: Unit = 0.42
    short: int = Field(default=95, ge=1, le=1600)

    @model_validator(mode="after")
    def thresholds(self) -> Self:
        if self.urgent < self.importance:
            raise ValueError("Повышенная значимость должна быть не ниже обычной")
        return self


class LabScores(Contract):
    anxiety: Unit
    manipulation: Unit
    attribution: Unit
    importance: Unit


class LabResult(Contract):
    route: Route
    status: Literal["unknown"] = "unknown"
    scores: LabScores
    thresholds: LabSettings
    signals: list[
        Literal[
            "correction",
            "uncertain",
            "incomplete",
            "engagement",
            "risk",
            "critical",
            "stakes",
            "civic",
            "world",
        ]
    ]
    reason: str
    protected: bool
    filtered: bool

    def explain(self) -> str:
        label = {
            "priority": "нужна проверка значимой темы",
            "context": "сохранить контекст",
            "review": "проверить контекст",
            "optional": "дополнительная тема",
            "skip": "призыв к вовлечению",
        }[self.route]
        action = "Материал исключён." if self.filtered else "Обычные проверки сохраняются."
        if self.route == "skip" and not self.filtered:
            action = "Документ или срочный сигнал передан обычным фильтрам."
        return f"Экспериментальный фильтр — {label}. {self.reason}. {action} Достоверность не проверена."


@cache
def _rules():
    # Static, operator-maintained word lists. Never read a path from a request.
    config = quiet.load(quiet.ROOT / "config.json")
    return quiet.compile_config(config | {"enabled": True})


def assess(item: RawItem, settings: LabSettings) -> LabResult | None:
    if not settings.enabled:
        return None
    base = _rules()
    thresholds = base["thresholds"] | settings.model_dump(exclude={"enabled"})
    data = quiet.inspect({"text": item.title + " " + item.text}, base | {"thresholds": thresholds})
    flags = data["features"]
    protected = bool(
        data["protected"]
        or data["relevant"]
        or item.kind == "document"
        or item.is_breaking
        or rules.HOT.search(item.title + " " + item.text)
    )
    return LabResult(
        route=data["auto"],
        scores=LabScores(**data["scores"]),
        thresholds=settings,
        signals=[
            key
            for key in (
                "correction",
                "uncertain",
                "incomplete",
                "engagement",
                "risk",
                "critical",
                "stakes",
                "civic",
                "world",
            )
            if flags[key]
        ],
        reason=data["reason"],
        protected=protected,
        filtered=data["auto"] == "skip" and not protected and not flags["risk"],
    )
