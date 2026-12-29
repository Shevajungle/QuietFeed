"""A bounded decision record. Only codes, numbers and controlled labels go into steps."""

from datetime import datetime
from hashlib import sha256
from typing import Literal
from uuid import uuid4

from pydantic import AwareDatetime, Field

from core.domains import publisher
from core.lab import LabResult
from schemas import Contract, ItemId, Link, Score

WINDOW = 24
LIFETIME = 48 * 3600
DDL = """
CREATE TABLE IF NOT EXISTS decisions (
    id TEXT PRIMARY KEY, changed REAL NOT NULL, url_hash TEXT NOT NULL,
    published INTEGER NOT NULL, payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS recent_decisions ON decisions(published, changed DESC);
"""
REASONS = {
    "spam": "Фильтр заметил рекламу, избыток ссылок или пустой заголовок.",
    "caps": "В тексте слишком много заглавных букв.",
    "clickbait": "Броский заголовок без поясняющего текста.",
    "future_date": "Дата публикации более чем на пять минут впереди часов узла.",
    "duplicate": "Ссылка или заголовок уже встречались за последние 30 дней.",
    "quiet": "На момент приёма действовала тишина.",
    "unsafe_instructions": "В материале есть признаки команды для модели или приложения.",
    "lab_engagement": "Материал не передавался анализатору или внешним фильтрам.",
    "custom_filter": "Сработало личное правило исключения.",
    "extension_filter": "Подключённый фильтр не пропустил материал.",
    "no_fact": "Анализатор не выделил подходящий факт.",
    "unsafe_output": "Ответ анализатора не прошёл проверку нейтральности и безопасности.",
    "below_threshold": "Есть признаки давления, а влияние ниже заданного порога.",
    "document_not_grounded": "Фраза о документе отсутствует в исходном тексте.",
    "unsupported_number": "В пересказе появилось число, которого нет в источнике.",
    "passed": "Факт прошёл фильтры и проверку текста.",
    "breaking_source": "Источник отметил сообщение как срочное.",
    "breaking_engine": "Анализатор отметил срочность или неопределённость.",
    "urgency": "Есть признак срочности. Нужна ручная сверка.",
    "confirmed": "Оператор добавил ссылку на подтверждение и снял карантин.",
    "disabled": "Источник выключен, удалён или стал закладкой.",
    "min_impact": "Влияние ниже минимума своего режима.",
    "family": "Материал не совпал с темами семейного режима.",
    "focus": "Нет совпадения с выбранными темами режима или профессией.",
    "favorite": "Избранный источник добавил 2 балла.",
    "affinity": "Совпадение с интересами добавило 2 балла.",
    "legacy": "Материал принят до включения объяснений. Ранние проверки неизвестны.",
}


class Lookup(Contract):
    source_url: Link


class Step(Contract):
    code: str
    message: str
    rule: int | None = None


class Explanation(Contract):
    decision_id: ItemId = Field(default_factory=lambda: uuid4().hex)
    source: str
    changed: AwareDatetime
    outcome: Literal[
        "accepted", "rejected", "duplicate", "quarantined", "deferred", "published"
    ] = "accepted"
    steps: list[Step] = Field(default_factory=list)
    lab: LabResult | None = None
    impact_score: Score | None = None
    priority: int | None = None
    rank: int | None = Field(default=None, ge=1)
    capacity: int | None = Field(default=None, ge=0, le=7)
    position: int | None = Field(default=None, ge=1, le=7)

    @classmethod
    def begin(cls, url: Link, now: datetime, decision_id: str | None = None):
        return cls(
            decision_id=decision_id or uuid4().hex,
            source=publisher(url.host or "") or "домен скрыт",
            changed=now,
        )

    def add(self, code: str, message: str | None = None, rule: int | None = None):
        self.steps.append(Step(code=code, message=message or REASONS[code], rule=rule))


class DecisionWindow(Contract):
    decisions: list[Explanation] = Field(max_length=WINDOW)


def fingerprint(url: Link) -> str:
    return sha256(str(url).encode()).hexdigest()


def trim(db, now: datetime):
    db.execute("DELETE FROM decisions WHERE changed<=?", (now.timestamp() - LIFETIME,))
    # Retain today's selected cards even after a burst of rejected items.
    for published, count in [(0, WINDOW), (1, WINDOW)]:
        db.execute(
            """DELETE FROM decisions WHERE rowid IN
            (SELECT rowid FROM decisions WHERE published=? ORDER BY changed DESC,rowid DESC
             LIMIT -1 OFFSET ?)""",
            (published, count),
        )


def record(db, trace: Explanation, url: Link, now: datetime, *, update_only=False):
    trace.changed = now
    args = (
        now.timestamp(),
        fingerprint(url),
        int(trace.outcome == "published"),
        trace.model_dump_json(),
        trace.decision_id,
    )
    if update_only:
        db.execute(
            "UPDATE decisions SET changed=?, url_hash=?, published=?, payload=? WHERE id=?", args
        )
    else:
        db.execute(
            "INSERT OR REPLACE INTO decisions(changed,url_hash,published,payload,id) VALUES(?,?,?,?,?)",
            args,
        )
        trim(db, now)


def window(db, now: datetime, *, decision_id: str | None = None, url: Link | None = None):
    args = [now.timestamp() - LIFETIME]
    query = "SELECT payload FROM decisions WHERE changed>?"
    if decision_id:
        query += " AND id=?"
        args.append(decision_id)
    if url:
        query += " AND url_hash=?"
        args.append(fingerprint(url))
    rows = db.execute(query + " ORDER BY changed DESC, rowid DESC LIMIT ?", (*args, WINDOW))
    return DecisionWindow(decisions=[Explanation.model_validate_json(raw) for (raw,) in rows])
