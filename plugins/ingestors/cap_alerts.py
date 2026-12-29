"""Небольшой профиль CAP 1.2 → заявка на ручную проверку. Без импорта ядра."""

import argparse
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree.ElementTree import Element, ParseError

import httpx
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

CAP = "{urn:oasis:names:tc:emergency:cap:1.2}"
LIMIT = 512 * 1024
CATEGORIES = ("fire", "disaster", "evacuation", "public_danger")


def one(parent: Element, field: str) -> Element:
    matches = parent.findall(CAP + field)
    if len(matches) != 1:
        raise ValueError(f"В этом профиле CAP требуется ровно один элемент {field}")
    return matches[0]


def value(parent: Element, field: str) -> str:
    node = one(parent, field)
    if len(node) or not (node.text or "").strip():
        raise ValueError(f"Ожидался текст в поле {field}")
    return " ".join(node.text.split())


def moment(parent: Element, field: str) -> datetime:
    result = datetime.fromisoformat(value(parent, field))
    if result.tzinfo is None:
        raise ValueError("Для каждого времени CAP нужен часовой пояс")
    return result.astimezone(UTC)


def proposal(data: bytes, corroboration: str, category: str, now: datetime) -> dict[str, str]:
    if len(data) > LIMIT:
        raise ValueError("Документ превышает 512 КиБ")
    root = ElementTree.fromstring(data, forbid_dtd=True)
    if root.tag != CAP + "alert" or category not in CATEGORIES:
        raise ValueError("Неизвестный формат или категория")
    for key, expected in (("status", "Actual"), ("msgType", "Alert"), ("scope", "Public")):
        if value(root, key) != expected:
            raise ValueError(f"Принимаются только первичные публичные сообщения, {key}={expected}")
    value(root, "identifier")
    value(root, "sender")
    info = one(root, "info")
    if (
        value(info, "urgency") != "Immediate"
        or value(info, "severity") not in {"Severe", "Extreme"}
        or value(info, "certainty") != "Observed"
    ):
        raise ValueError("Требуется наблюдаемое серьёзное событие с немедленной угрозой")
    sent, expires = moment(root, "sent"), moment(info, "expires")
    if not sent <= now < expires <= now + timedelta(hours=24):
        raise ValueError("Сводка ещё не выпущена, истекла или действует более суток")
    for field in ("effective", "onset"):
        if info.find(CAP + field) is not None and moment(info, field) > now:
            raise ValueError("Событие ещё не наступило")
    area = value(one(info, "area"), "areaDesc")
    headline = value(info, "headline")
    if len(area) > 100 or not 5 <= len(headline) <= 320:
        raise ValueError("Место или заголовок не подходят для краткого оповещения")
    primary = value(info, "web")
    hosts = set()
    for url in (primary, corroboration):
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.port not in (443, None)
        ):
            raise ValueError("Нужны публичные HTTPS-ссылки")
        hosts.add(parsed.hostname)
    if len(hosts) != 2:
        raise ValueError("Укажите другой источник для подтверждения")
    return {
        "category": category,
        "area": area,
        "fact": headline,
        "primary": primary,
        "corroboration": corroboration,
        "expires_at": expires.isoformat(),
    }


def main():
    parser = argparse.ArgumentParser(description="Сводка CAP 1.2 → заявка QuietFeed")
    parser.add_argument("file", type=Path, help="Сохранённое сообщение CAP в XML")
    parser.add_argument("--category", choices=CATEGORIES, required=True)
    parser.add_argument("--corroboration", required=True, help="Вторая независимая публикация")
    parser.add_argument("--submit", action="store_true", help="Отправить на ручную проверку")
    parser.add_argument("--api", default=os.getenv("QUIETFEED_URL", "http://127.0.0.1:8000"))
    args = parser.parse_args()
    with args.file.open("rb") as source:
        body = proposal(
            source.read(LIMIT + 1), args.corroboration, args.category, datetime.now(UTC)
        )
    if not args.submit:
        print(json.dumps(body, ensure_ascii=False))
        return
    token = (
        os.getenv("QUIETFEED_TOKEN")
        or Path(os.getenv("DATA_DIR", "data"), "api.token").read_text(encoding="ascii").strip()
    )
    with httpx.Client(timeout=10, trust_env=False, follow_redirects=False) as client:
        response = client.post(
            args.api.rstrip("/") + "/alerts",
            headers={"Authorization": f"Bearer {token}"},
            json=body,
        )
        print(json.dumps(response.raise_for_status().json(), ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, ParseError, DefusedXmlException, httpx.HTTPError) as exc:
        sys.exit(f"Заявка не отправлена. {exc}")
