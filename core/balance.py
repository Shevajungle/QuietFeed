"""Conservative lexical hints only. Reorder a closed selection without changing its members."""

import re
from dataclasses import dataclass
from typing import Literal

from core import rules
from core.decisions import Explanation
from schemas import CalmCard, RawItem

Balance = Literal["off", "calm", "positive", "constructive", "mixed"]
Hint = Literal["heavy", "calm", "positive", "constructive", "unknown"]
LABELS = {
    "calm": "спокойной темы",
    "positive": "положительного события",
    "constructive": "практической помощи",
    "mixed": "спокойной темы, помощи или положительного события",
}
HEAVY = re.compile(
    r"\b(?:погиб\w*|жертв\w*|пострадал\w*|убит\w*|ранен\w*|разруш\w*|пожар(?:а|ов|ы|ом|е|у|ами|ах)?|авари[яиюей]\w*|"
    r"наводнени\w*|землетрясени\w*|эвакуац\w*|взрыв\w*|гибел\w*|смерт\w*|войн\w*|"
    r"fire|flood\w*|earthquake\w*|deaths?|died|killed|injured|explosion\w*|evacuat\w*)\b"
)
UNCERTAIN = re.compile(
    r"\b(?:не|нет|ни|без|никто|нельзя|неизвестн\w*|сомнен\w*|уголовн\w*|опасн\w*|обруш\w*|травм\w*|убийств\w*|ущерб\w*|огранич\w*|отмен\w*|задерж\w*|приостанов\w*|закры\w*|"
    r"отказ\w*|угроз\w*|риск\w*|возмож\w*|может|могут|планир\w*|пока|якобы|"
    r"если|но|однако|предполож\w*|вероятн\w*|предварительн\w*|ожида\w*|"
    r"no|not|never|cancel\w*|delay\w*|risk\w*|closed|may|could|might|but|if|without)\b"
)
HINTS = {
    "constructive": re.compile(
        r"\b(?:пункт\w* помощи|горяч\w+ лини\w*|бесплатн\w+ консультаци\w*|центр\w* поддержки|"
        r"опубликовал\w* инструкци\w*|help cent(?:er|re)|support hotline|free consultations?)\b"
    ),
    "positive": re.compile(
        r"\b(?:восстановил\w*|возобновил\w*|открылась|открылся|открылись|завершил\w* ремонт|"
        r"reopened|restored|resumed)\b"
    ),
    "calm": re.compile(
        r"\b(?:выставк\w*|библиотек\w*|экскурси\w*|лекци\w*|концерт\w*|"
        r"музе[йеяюи]\w*|выходн\w*|выставочн\w*|exhibitions?|libraries|library|museum\w*|lectures?)\b"
    ),
}


def hint(item: RawItem, card: CalmCard) -> Hint:
    original = rules.normalize(f"{item.title} {item.text}")
    if HEAVY.search(original) or "fear" in card.manipulations:
        return "heavy"
    if (
        item.kind != "news"
        or item.is_breaking
        or card.manipulations
        or UNCERTAIN.search(original)
        or card.fact
        not in [s for part in (item.text, item.title) for s in re.split(r"(?<=[.!?])\s+", part)]
    ):
        return "unknown"
    fact = rules.normalize(card.fact)
    return next((k for k, pattern in HINTS.items() if pattern.search(fact)), "unknown")


@dataclass
class Candidate:
    priority: int
    card: CalmCard
    trace: Explanation
    hint: Hint = "unknown"


def arrange(chosen: list[Candidate], mode: Balance, after: int) -> None:
    if mode == "off":
        return
    streak = 0
    before = [entry.card.item_id for entry in chosen]
    for i, current in enumerate(chosen):
        if current.hint != "heavy":
            streak = 0
            continue
        streak += 1
        current.trace.add(
            "heavy", "В тексте есть признаки тяжёлой темы. Это приблизительная оценка по словам."
        )
        if streak < after:
            continue
        for j in range(i + 1, len(chosen)):
            other = chosen[j]
            if (
                other.card.confirmation_url
                or other.card.impact_score >= 8
                or other.card.kind == "document"
            ):
                current.trace.add(
                    "balance_priority",
                    "Порядок перед важной карточкой, документом или подтверждённым сообщением сохранён.",
                )
                break
            if other.hint in LABELS and mode in {"mixed", other.hint}:
                chosen.insert(i + 1, chosen.pop(j))
                other.trace.add(
                    "balance_" + other.hint,
                    f"После тяжёлой темы выбрана цитата с признаками {LABELS[other.hint]}. Это подсказка по словам, оценка может быть неточной.",
                )
                current.trace.add(
                    "balance_match",
                    "Следующая карточка подобрана из того же выпуска. Состав выпуска сохранился.",
                )
                break
        else:
            current.trace.add(
                "balance_none",
                f"Дальше нет подходящей цитаты с признаками {LABELS[mode]}. Ничего не добавлено.",
            )

    for i, entry in enumerate(chosen):
        if before[i] != entry.card.item_id:
            entry.trace.add(
                "reordered",
                f"Баланс изменил позицию с {before.index(entry.card.item_id) + 1} на {i + 1}.",
            )
