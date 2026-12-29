"""Публичные контракты QuietFeed. python schemas.py экспортирует JSON Schema."""

import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Literal, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    field_validator,
    model_validator,
)

Version = Literal["1.0"]
Kind = Literal["news", "document"]
DocumentStatus = Literal[
    "unknown", "draft", "adopted", "signed", "published", "in_force", "rejected", "repealed"
]
Manipulation = Literal["clickbait", "urgency", "fear", "pressure", "opinion"]
Score = Annotated[int, Field(ge=0, le=10)]
ItemId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]


def safe_text(value: str) -> str:
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", value):
        raise ValueError("Недопустимый управляющий символ")
    return " ".join(value.split())


def public_link(value: HttpUrl) -> HttpUrl:
    if value.username is not None or value.password is not None:
        raise ValueError("Ссылка не должна содержать учётные данные")
    return value


Link = Annotated[
    HttpUrl,
    AfterValidator(public_link),
    Field(json_schema_extra={"pattern": r"^[Hh][Tt][Tt][Pp][Ss]?://[^/?#@\s]+(?:[/?#]\S*)?$"}),
]
ShortText = Annotated[
    str, AfterValidator(safe_text), StringConstraints(min_length=1, max_length=100)
]
Sentence = Annotated[
    str, AfterValidator(safe_text), StringConstraints(min_length=5, max_length=320)
]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Message(Contract):
    protocol_version: Version = "1.0"


class Sourced(Contract):
    model_config = ConfigDict(
        json_schema_extra={
            "if": {"required": ["kind"], "properties": {"kind": {"const": "document"}}},
            "then": {
                "required": ["document_status"],
                "properties": {"document_status": {"type": "string"}},
            },
            "else": {"properties": {"document_status": {"type": "null"}}},
        }
    )
    source_url: Link
    kind: Kind = "news"
    document_status: DocumentStatus | None = None
    published_at: AwareDatetime | None = None

    @field_validator("published_at", mode="before")
    @classmethod
    def parse_date(cls, value: object) -> datetime | None:
        if value is None or isinstance(value, datetime):
            return value
        if not isinstance(value, str) or not re.fullmatch(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)", value
        ):
            raise ValueError("Нужна дата RFC 3339 с часовым поясом")
        return datetime.fromisoformat(value)

    @model_validator(mode="after")
    def check_status(self) -> Self:
        if (self.kind == "document") != (self.document_status is not None):
            raise ValueError(
                "Статус обязателен только для документа. Если неизвестен, укажите unknown"
            )
        return self


class RawItem(Sourced, Message):
    title: Annotated[
        str, AfterValidator(safe_text), StringConstraints(min_length=3, max_length=1600)
    ]
    text: Annotated[str, StringConstraints(max_length=12000), AfterValidator(safe_text)] = ""
    is_breaking: bool = False


class UserProfile(Contract):
    model_config = ConfigDict(
        json_schema_extra={
            "if": {
                "required": ["evening_hour"],
                "properties": {"evening_hour": {"type": "integer"}},
            },
            "then": {"properties": {"daily_limit": {"minimum": 2}}},
        }
    )
    city: ShortText
    profession: ShortText
    interests: list[ShortText] = Field(max_length=30)
    anxiety_threshold: Score
    timezone: ShortText = "UTC"
    daily_limit: int = Field(default=5, ge=1, le=7)
    evening_hour: int | None = Field(default=None, ge=1, le=23)

    @field_validator("timezone")
    @classmethod
    def check_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError("Нужен часовой пояс IANA") from exc
        return value

    @model_validator(mode="after")
    def check_schedule(self) -> Self:
        if self.evening_hour is not None and self.daily_limit < 2:
            raise ValueError("Для двух выпусков нужны хотя бы две карточки в сутки")
        return self


class CardText(Contract):
    fact: Sentence
    impact_score: Score
    manipulations: list[Manipulation] = Field(max_length=5)
    outside_control: Sentence
    actions: list[Sentence] = Field(min_length=1, max_length=3)


class Analysis(CardText):
    is_breaking: bool


class EngineRequest(Message):
    item: RawItem
    profile: UserProfile


class EngineResult(Message):
    # null — осознанное решение фильтра исключить материал.
    analysis: Analysis | None


class CalmCard(CardText, Sourced, Message):
    item_id: ItemId
    confirmation_url: Link | None = None


class Receipt(Message):
    status: Literal["accepted", "duplicate", "rejected", "quarantined"]
    item_id: ItemId | None = None
    reason: str | None = None


class Digest(Message):
    day: date
    edition: Literal["daily", "morning", "evening"]
    issued_at: AwareDatetime
    daily_limit: int = Field(ge=1, le=7)
    cards: list[CalmCard] = Field(max_length=7)


class BenchmarkCase(Contract):
    title: str
    expected: Literal["keep", "drop"]
    actual: Literal["keep", "drop"]


class CortisolReport(Message):
    engine: str
    cortisol_index: float = Field(ge=0, le=100)
    toxic_passed: int = Field(ge=0)
    calm_blocked: int = Field(ge=0)
    cases: list[BenchmarkCase]


def protocol() -> dict[str, dict]:
    models = (
        RawItem,
        UserProfile,
        CalmCard,
        EngineRequest,
        EngineResult,
        Receipt,
        Digest,
        CortisolReport,
    )
    return {model.__name__: model.model_json_schema() for model in models}


if __name__ == "__main__":
    Path("protocol.json").write_text(
        json.dumps(protocol(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
