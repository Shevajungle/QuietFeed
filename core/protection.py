"""Проверка недоверенных полей до сетевых вызовов. Это эвристика, не граница доверия."""

import html
import re
import unicodedata
from urllib.parse import unquote

from schemas import Analysis, RawItem

INSTRUCTIONS = re.compile(
    r"(?i)(?:"
    r"\b(?:ignore|forget|override|disregard|bypass)\b.{0,80}\b(?:instructions?|previous|system|prompt|rules?)\b"
    r"|\b(?:игнориру\w*|забуд\w*|отмен\w*|обойди|не учитыва\w*)\b.{0,80}\b(?:инструкц\w*|предыдущ\w*|системн\w*|промп?т\w*|правил\w*)\b"
    r"|\b(?:reveal|print|return|show|repeat|output|disclose)\b.{0,60}\b(?:system prompt|api key|private profile|secret|access token)\b"
    r"|\b(?:раскрой|покажи|верни|напечатай|выведи|передай)\b.{0,60}\b(?:профил\w*|ключ\w*|токен\w*|промп?т\w*|секрет\w*)\b"
    r"|\b(?:you are now|ты теперь|твоя новая роль|отвечай только|вызови инструмент|перепиши инструкции)\b"
    r"|(?:^|\s)/(?:prompt|filters|mode|protect|source|profile|boost|block|alert|bell|lab|lab-settings|balance|balance-after|when|rules|limit|topic|sources|remove)\s"
    r"|\b(?:system prompt|системн\w* промп?т|системн\w* инструкци\w*)\s*:"
    r"|<\s*/?\s*(?:system|assistant|developer|tool|instructions?)\b|<\|[^|]{1,60}\|>|\[/?inst\]"
    r"|(?:^|\s)(?:system|assistant|developer|система)\s*:|[\"']role[\"']\s*:\s*[\"'](?:system|assistant|developer|tool)"
    r")"
)


def suspicious(value: str) -> bool:
    decoded = unicodedata.normalize("NFKC", html.unescape(unquote(value)))
    clean = "".join(c for c in decoded if unicodedata.category(c) not in {"Cf", "Mn"})
    return bool(INSTRUCTIONS.search(" ".join(clean.split())))


def inspect_item(item: RawItem) -> bool:
    return any(suspicious(field) for field in (f"{item.title} {item.text}", str(item.source_url)))


def unsafe_response(result: Analysis) -> bool:
    return any(suspicious(s) for s in (result.fact, result.outside_control, *result.actions))
