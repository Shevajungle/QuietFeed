"""Настройки чтения не меняют контракт внешнего анализатора v1."""

from datetime import date, datetime
from typing import Literal, Self
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator, model_validator

from core import rules
from core.balance import Balance
from core.decisions import Explanation
from core.lab import LabSettings
from schemas import Analysis, CalmCard, Contract, Link, RawItem, Score, ShortText, UserProfile

Mode = Literal["daily", "minimal", "vacation", "focus", "family", "weekly", "quiet", "custom"]
Protection = Literal["isolated", "guarded", "local"]

TOPICS = [
    ("Мой город", "city"),
    ("Технологии", "cpu"),
    ("Наука", "atom"),
    ("Здоровье", "heart"),
    ("Образование", "book"),
    ("Культура", "palette"),
    ("Путешествия", "plane"),
    ("Природа", "leaf"),
    ("Экономика", "chart"),
    ("Семья", "users"),
    ("Спорт", "ball"),
    ("Законы", "scale"),
    ("Транспорт", "bus"),
    ("Искусство", "palette"),
    ("Работа", "briefcase"),
    ("Музыка", "music"),
    ("Экология", "leaf"),
    ("Космос", "atom"),
    ("Книги", "book"),
    ("Архитектура", "city"),
]
SYNONYMS = {
    "мой город": ["город", "район", "улица", "городской", "муниципальный", "маршрут"],
    "технологии": [
        "ии",
        "нейросеть",
        "разработчик",
        "программирование",
        "алгоритм",
        "интернет",
        "процессор",
    ],
    "наука": ["ученые", "научный", "исследование", "эксперимент", "физики", "биологи"],
    "семья": ["дети", "ребенок", "школа", "родители", "детский"],
    "образование": ["школа", "университет", "курс", "студент", "учебный"],
    "природа": ["животные", "растения", "погода", "парк", "экология"],
    "спорт": ["футбол", "чемпионат", "турнир", "хоккей", "матч"],
    "путешествия": ["маршрут", "туризм", "рейс", "отель"],
    "законы": ["законопроект", "правила", "законодательство", "постановление"],
    "экономика": ["финансы", "инфляция", "банк", "рынок"],
    "культура": ["театр", "кино", "музей", "концерт", "выставка"],
    "здоровье": ["врач", "медицина", "поликлиника", "больница"],
}


class Source(Contract):
    name: ShortText
    url: Link
    kind: Literal["news", "document", "service"] = "news"
    enabled: bool = True
    favorite: bool = False
    adapter: ShortText | None = None

    @model_validator(mode="after")
    def check_url(self) -> Self:
        if self.kind != "service" and self.url.port != (443 if self.url.scheme == "https" else 80):
            raise ValueError("Для сводки нужен стандартный HTTP(S)-порт")
        if self.kind == "service" and self.adapter:
            raise ValueError("Сервис открывается вручную")
        return self


CATALOG = [
    Source(name="Хабр", url="https://habr.com/ru/rss/articles/?fl=ru"),
    Source(name="N + 1", url="https://nplus1.ru/rss"),
    Source(name="Элементы", url="https://elementy.ru/rss/news"),
    Source(name="3DNews", url="https://3dnews.ru/news/rss"),
    Source(name="Naked Science", url="https://naked-science.ru/feed"),
    Source(name="Банк России · акты", url="https://www.cbr.ru/rss/navr", kind="document"),
    Source(name="Банк России · проекты", url="https://www.cbr.ru/rss/project", kind="document"),
    Source(name="Госуслуги", url="https://www.gosuslugi.ru/", kind="service"),
    Source(name="Яндекс Карты", url="https://yandex.ru/maps/", kind="service"),
    Source(name="Википедия", url="https://ru.wikipedia.org/", kind="service"),
]


class Preferences(Contract):
    profile: UserProfile
    sources: list[Source] = Field(default_factory=list, max_length=30)
    mode: Mode = "daily"
    protection: Protection = "isolated"
    min_impact: Score = 0
    lab: LabSettings = Field(default_factory=LabSettings)
    balance: Balance = "off"
    balance_after: int = Field(default=1, ge=1, le=3)
    focus_topics: list[ShortText] = Field(default_factory=list, max_length=30)
    weekly_day: int = Field(default=6, ge=0, le=6)
    quiet_until: date | None = None

    @field_validator("quiet_until", mode="before")
    @classmethod
    def parse_date(cls, value):
        return date.fromisoformat(value) if isinstance(value, str) else value

    @model_validator(mode="after")
    def valid_choices(self) -> Self:
        for values in (
            self.profile.interests,
            self.focus_topics,
            [str(s.url) for s in self.sources],
        ):
            if len({v.casefold() for v in values}) != len(values):
                raise ValueError("Уберите повторяющиеся темы или адреса")
        if not set(self.focus_topics).issubset(self.profile.interests):
            raise ValueError("Выберите темы из своих интересов")
        if self.mode == "vacation" and not self.focus_topics:
            raise ValueError("Выберите хотя бы одну тему на время отпуска")
        if self.mode == "focus" and self.profile.profession == "—" and not self.focus_topics:
            raise ValueError("Укажите профессию или хотя бы одну рабочую тему")
        return self

    def effective(self) -> UserProfile:
        cap = {"minimal": 3, "vacation": 2, "weekly": 7}.get(self.mode, 7)
        changes = {"daily_limit": min(cap, self.profile.daily_limit)}
        if self.mode in {"minimal", "vacation", "weekly"}:
            changes["evening_hour"] = None
        return self.profile.model_copy(update=changes)

    def pause(self, now: datetime) -> str | None:
        day = now.astimezone(ZoneInfo(self.profile.timezone)).date()
        if self.mode == "quiet" and (not self.quiet_until or day < self.quiet_until):
            return "quiet"
        if self.mode == "weekly" and day.weekday() != self.weekly_day:
            return "weekly"
        return None

    def priority(
        self, card: CalmCard, feed: str | None, weight: int, trace: Explanation | None = None
    ) -> int | None:
        def note(code):
            if trace:
                trace.add(code)

        source = next((s for s in self.sources if str(s.url) == feed), None)
        if feed and (not source or not source.enabled or source.kind == "service"):
            note("disabled")
            return None
        if self.mode == "custom" and card.impact_score < self.min_impact:
            note("min_impact")
            return None
        text = rules.normalize(card.fact)

        def relevant(topic: str) -> bool:
            key = topic.casefold()
            if key == "мой город" and self.profile.city != "—":
                return rules.matches(self.profile.city, text)
            if key == "законы" and card.kind == "document":
                return True
            return any(rules.matches(word, text) for word in (topic, *SYNONYMS.get(key, [])))

        if self.mode == "family" and not any(
            relevant(t) for t in ("Семья", "Образование", "Здоровье", "Мой город")
        ):
            note("family")
            return None
        if (
            self.mode in {"focus", "vacation"}
            and not any(relevant(t) for t in self.focus_topics)
            and (self.mode != "focus" or not rules.matches(self.profile.profession, text))
        ):
            note("focus")
            return None
        favorite = bool(source and source.favorite)
        affinity = any(relevant(t) for t in self.profile.interests)
        if favorite:
            note("favorite")
        if affinity:
            note("affinity")
        total = card.impact_score + 2 * favorite + 2 * affinity + weight
        if trace:
            label = {
                "daily": "Обычный",
                "minimal": "Минимализм",
                "vacation": "Отпуск",
                "focus": "Работа",
                "family": "Семейный",
                "weekly": "Раз в неделю",
                "quiet": "Тишина",
                "custom": "Свой режим",
            }[self.mode]
            trace.impact_score = card.impact_score
            trace.priority = total
            trace.add(
                "priority", f"Режим «{label}». Влияние на вас оценено в {card.impact_score} из 10."
            )
        return total


class Condition(Contract):
    field: Literal["title", "text", "host", "kind", "status", "score", "flag"]
    op: Literal["contains", "equals", "at_least", "below"]
    value: ShortText
    effect: Literal["drop", "quarantine", "boost"]

    @model_validator(mode="after")
    def check_operator(self) -> Self:
        numeric = self.op in {"at_least", "below"}
        if numeric != (self.field == "score") or (numeric and not 0 <= int(self.value) <= 10):
            raise ValueError("Для score используйте at_least или below с целым числом 0–10")
        return self

    def matches(self, item: RawItem, analysis: Analysis | None = None) -> bool:
        if self.field == "score":
            if analysis is None:
                return False
            return (
                (analysis.impact_score >= int(self.value))
                if self.op == "at_least"
                else (analysis.impact_score < int(self.value))
            )
        if self.field == "flag":
            return bool(analysis and self.value in analysis.manipulations)
        value = {
            "title": item.title,
            "text": item.text,
            "host": item.source_url.host,
            "kind": item.kind,
            "status": item.document_status or "",
        }[self.field].casefold()
        return (
            self.value.casefold() in value
            if self.op == "contains"
            else self.value.casefold() == value
        )


class DeveloperOptions(Contract):
    prompt: str = Field(default="", max_length=6000)
    blocked: list[ShortText] = Field(default_factory=list, max_length=40)
    boost: list[ShortText] = Field(default_factory=list, max_length=40)
    rules: list[Condition] = Field(default_factory=list, max_length=50)
