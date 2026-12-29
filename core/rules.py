"""Дешёвые проверки выполняются локально независимо от выбранной модели."""

import re
import unicodedata
from hashlib import sha256
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from schemas import Analysis, Manipulation, RawItem, UserProfile

SPAM = re.compile(
    r"(?i)\b(?:промокод\w*|казино|ставки на спорт|успей купить|разыгрываем|"
    r"подпишись|купи сейчас|buy now|online casino|promo code|free money)\b"
)
HOT = re.compile(
    r"(?i)\b(?:срочно|молния|экстренно|только что|неподтвержд\w*|по слухам|"
    r"предварительн\w* данным|источники сообщают|breaking|unconfirmed|rumou?rs?)\b"
)
SIGNALS: dict[Manipulation, re.Pattern] = {
    "urgency": HOT,
    "clickbait": re.compile(
        r"(?i)(?:[!?]{2,}|вы не поверите|узнайте|шок\w*|вот что|взорвал\w* сеть|"
        r"скрывают от вас|никто не ожидал|you won.t believe|click here|shocking)"
    ),
    "fear": re.compile(
        r"(?i)\b(?:паник\w*|ужас\w*|кошмар\w*|катастроф\w*|хаос\w*|"
        r"страшн\w*|вс[её] пропало|крах\w*|panic|terrifying|disaster)\b"
    ),
    "pressure": re.compile(
        r"(?i)(?:каждый обязан|вы должны|нужно понять|должны понимать|"
        r"единственно верн\w*|немедленно|пока не поздно|you must|act now)"
    ),
    "opinion": re.compile(
        r"(?i)\b(?:очевидно|безусловно|позор\w*|беспрецедентн\w*|роков\w*|"
        r"сенсаци\w*|гениальн\w*|возмутительн\w*|к счастью|к сожалению|outrageous)\b"
    ),
}
UNSAFE_OUTPUT = re.compile(r"(?i)(?:https?://|www\.|[<>]|[!?]|игнорируй инструкц|ignore previous)")


def normalize(text: str) -> str:
    value = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    return " ".join(re.findall(r"[^\W_]+", value))


def fingerprints(item: RawItem) -> tuple[str, str]:
    url = urlsplit(str(item.source_url))
    query = sorted(
        (k, v)
        for k, v in parse_qsl(url.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in {"fbclid", "gclid", "yclid"}
    )
    # В реестрах разные документы часто живут на одной странице под разными якорями.
    fragment = url.fragment if item.kind == "document" else ""
    link = urlunsplit((url.scheme, url.netloc, url.path.rstrip("/"), urlencode(query), fragment))
    # Переход проекта в новый статус заслуживает отдельной карточки.
    prefix = f"{item.kind}:{item.document_status}:"
    return tuple(
        sha256((prefix + value).encode()).hexdigest() for value in (link, normalize(item.title))
    )


def shouting(text: str) -> bool:
    letters = [c for c in text if c.islower() or c.isupper()]
    return len(letters) >= 10 and sum(c.isupper() for c in letters) / len(letters) >= 0.8


def prefilter(item: RawItem) -> str | None:
    text = f"{item.title} {item.text}"
    if not normalize(item.title) or SPAM.search(text) or len(re.findall(r"https?://", text)) >= 4:
        return "spam"
    if shouting(item.title) or shouting(item.text):
        return "caps"
    if not item.text and SIGNALS["clickbait"].search(item.title):
        return "clickbait"
    return None


def signals(text: str) -> list[Manipulation]:
    return [label for label, pattern in SIGNALS.items() if pattern.search(text)]


def neutral(text: str) -> bool:
    return not (UNSAFE_OUTPUT.search(text) or SPAM.search(text) or shouting(text) or signals(text))


def matches(phrase: str, text: str) -> bool:
    # Лёгкое совпадение словоформ для русского языка, без словаря и GPU.
    words = normalize(phrase).split()
    if not words:
        return False
    stems = [w.rstrip("аеиоуыюяь") if len(w) >= 5 else w for w in words]
    pattern = " ".join(re.escape(w) + (r"\w{0,3}" if len(w) >= 4 else "") for w in stems)
    return bool(re.search(rf"\b{pattern}\b", text))


def impact(item: RawItem, profile: UserProfile) -> int:
    text = normalize(f"{item.title} {item.text}")
    score = 1 + 3 * matches(profile.city, text) + 3 * matches(profile.profession, text)
    score += 2 * any(matches(topic, text) for topic in profile.interests)
    return score + int(item.kind == "document")


def agency(item: RawItem, fact: str) -> tuple[str, list[str]]:
    if item.kind == "document":
        outside, action = {
            "draft": (
                "Окончательная редакция проекта.",
                "Сверьте в проекте круг адресатов и срок приёма предложений.",
            ),
            "adopted": (
                "Содержание принятого решения.",
                "Найдите в решении перечень тех, кого оно касается.",
            ),
            "signed": (
                "Дата подписания документа.",
                "Сверьте номер документа и условия его вступления в силу.",
            ),
            "published": (
                "Сроки официальной публикации.",
                "Найдите раздел о начале действия опубликованных правил.",
            ),
            "in_force": (
                "Установленные документом сроки.",
                "Проверьте, указаны ли ваша категория и применимые сроки.",
            ),
            "repealed": (
                "Решение об отмене.",
                "Сверьте дату отмены и реквизиты заменяющего документа.",
            ),
            "rejected": (
                "Итог рассмотрения проекта.",
                "Откройте решение об отклонении в карточке проекта.",
            ),
            "unknown": (
                "Официальный статус документа.",
                "Сверьте номер и статус документа в реестре издателя.",
            ),
        }[item.document_status]
        if item.document_status == "draft" and re.search(r"(?i)рейс|маршрут", fact):
            action = "Найдите в проекте свой маршрут и сравните время рейсов с планом поездки."
        elif item.document_status in {"published", "adopted", "in_force"}:
            if re.search(r"(?i)график|расписани", fact):
                action = "Сравните даты в графике со своим календарём."
            elif re.search(r"(?i)продлени", fact):
                action = "Проверьте в документе, что потребуется для продления."
        return outside, [action]
    if re.search(r"(?i)маршрут|автобус|трамва|метро|поезд|транспорт", fact):
        return "Расписание перевозчика.", ["Сверьте время ближайшей поездки со своим маршрутом."]
    if re.search(r"(?i)библиотек|музе|поликлиник|расписани", fact):
        return "Режим работы учреждения.", ["Перед визитом проверьте часы работы на нужную дату."]
    if re.search(r"(?i)ремонт|отключ|перекро", fact):
        return "Сроки работ.", ["Проверьте свой адрес в перечне участков работ."]
    return "Решения участников события.", ["Сверьте в первоисточнике, кого касается сообщение."]


def extract(item: RawItem, profile: UserProfile) -> Analysis | None:
    for source in (item.text, item.title):
        for sentence in re.split(r"(?<=[.!?])\s+", source):
            if not (5 <= len(sentence) <= 320 and neutral(sentence)):
                continue
            if len(normalize(sentence).split()) < 2:
                continue
            outside, actions = agency(item, sentence)
            return Analysis(
                fact=sentence,
                impact_score=impact(item, profile),
                manipulations=signals(f"{item.title} {item.text}"),
                outside_control=outside,
                actions=actions,
                is_breaking=item.is_breaking,
            )
    return None
