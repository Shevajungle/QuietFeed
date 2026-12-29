"""RSS 2.0 / Atom → JSON → POST /ingest. Нет импорта из ядра."""

import argparse
import json
import os
import re
import sys
from datetime import datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from xml.etree.ElementTree import Element, ParseError

import httpx
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

MAX_FEED = 2 * 1024 * 1024
REGISTERS = {
    "https://www.cbr.ru/rss/project": "draft",
    "https://www.cbr.ru/rss/navr": "published",
}
STATUS = {
    "проект": "draft",
    "законопроект": "draft",
    "принят": "adopted",
    "подписан": "signed",
    "опубликован": "published",
    "вступил в силу": "in_force",
    "отклонён": "rejected",
    "отменён": "repealed",
    "утратил силу": "repealed",
}


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = False

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden = True

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = False

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def plain(source: str) -> str:
    parser = PlainText()
    parser.feed(source)
    parser.close()
    return " ".join(" ".join(parser.parts).split())


def tag(element: Element) -> str:
    return element.tag.rsplit("}", 1)[-1].lower()


def field(entry: Element, *names: str) -> str:
    for name in names:
        for element in entry:
            if tag(element) == name:
                value = "".join(element.itertext()).strip()
                if value:
                    return value
    return ""


def status_of(entry: Element, register: str | None) -> str:
    values = [field(entry, "document_status", "status")]
    values.extend(e.get("term") or e.text or "" for e in entry if tag(e) == "category")
    known = {register} if register else set()
    for value in values:
        key = value.strip().casefold()
        code = STATUS.get(key, key)
        if code in STATUS.values():
            known.add(code)
    return known.pop() if len(known) == 1 else "unknown"


def published_summary(title: str, description: str) -> str:
    # В ленте опубликованных актов description часто содержит только номер регистрации.
    if len(title) <= 320:
        heading = title.rstrip(".")
    elif match := re.match(r"^([\w-]+) от (\d\d\.\d\d\.\d{4})\b", title):
        heading = f"Банк России опубликовал документ № {match[1]} от {match[2]}"
    else:
        return description
    return f"{heading}. {description}".strip()


def timestamp(value: str) -> str | None:
    if not value:
        return None
    try:
        date = datetime.fromisoformat(value)
    except ValueError:
        date = parsedate_to_datetime(value)
    if date.tzinfo is None:
        raise ValueError("дата без часового пояса")
    return date.isoformat()


def article_url(entry: Element, base: str) -> str:
    for child in entry:
        if tag(child) != "link" or child.get("rel", "alternate") != "alternate":
            continue
        href = (child.get("href") or child.text or "").strip()
        if href:
            url = urljoin(base, href)
            if urlsplit(url).scheme in {"https", "http"} and urlsplit(url).hostname:
                return url
    raise ValueError("нет HTTP(S)-ссылки на материал")


def convert(entry: Element, base: str, kind: str) -> dict:
    title = plain(field(entry, "title"))
    if not title:
        raise ValueError("нет заголовка")
    if len(title) > 1600:
        raise ValueError("заголовок длиннее 1600 символов")
    link = article_url(entry, base)
    text = plain(field(entry, "description", "summary", "encoded", "content"))
    result = {
        "protocol_version": "1.0",
        "source_url": link,
        "title": title,
        "kind": kind,
        "is_breaking": field(entry, "is_breaking").lower() in {"true", "1"},
        "published_at": timestamp(field(entry, "pubdate", "published", "date", "updated")),
    }
    if kind == "document":
        register = REGISTERS.get(base) if link.startswith("https://www.cbr.ru/") else None
        result["document_status"] = status_of(entry, register)
        if register == result["document_status"] == "published":
            text = published_summary(title, text)
    if len(text) > 12000:
        text = text[:12000].rsplit(". ", 1)[0] + "." if ". " in text[:12000] else ""
    result["text"] = text
    return result


def read_feed(source: str) -> bytes:
    if urlsplit(source).scheme in {"http", "https"}:
        # Используем независимый запрос без ключа узла.
        with httpx.stream("GET", source, timeout=20, trust_env=False) as response:
            response.raise_for_status()
            content = bytearray()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > MAX_FEED:
                    raise ValueError("лента больше 2 МиБ")
            return bytes(content)
    with Path(source).open("rb") as file:
        data = file.read(MAX_FEED + 1)
    if len(data) > MAX_FEED:
        raise ValueError("лента больше 2 МиБ")
    return data


def entries(data: bytes) -> list[Element]:
    root = ElementTree.fromstring(data, forbid_dtd=True)
    return [entry for entry in root.iter() if tag(entry) in {"item", "entry"}]


def main() -> int:
    parser = argparse.ArgumentParser(description="Сводка RSS/Atom → QuietFeed")
    parser.add_argument("source", help="URL сводки или путь к XML")
    parser.add_argument("--kind", choices=("news", "document"), default="document")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--dry-run", action="store_true", help="Вывести JSON Lines без отправки")
    parser.add_argument("--api", default=os.getenv("QUIETFEED_URL", "http://127.0.0.1:8000"))
    args = parser.parse_args()
    if not 1 <= args.limit <= 100:
        parser.error("--limit должен быть от 1 до 100")

    records = entries(read_feed(args.source))
    if not records:
        parser.error("В источнике нет элементов item или entry")
    base = args.source if urlsplit(args.source).scheme in {"http", "https"} else ""
    token = ""
    if not args.dry_run:
        token = (
            os.getenv("QUIETFEED_TOKEN")
            or Path(os.getenv("DATA_DIR", "data"), "api.token").read_text(encoding="ascii").strip()
        )
    errors = 0
    with httpx.Client(timeout=310, trust_env=False) as client:
        for index, record in enumerate(records[: args.limit], 1):
            try:
                item = convert(record, base, args.kind)
                if args.dry_run:
                    print(json.dumps(item, ensure_ascii=False))
                    continue
                response = client.post(
                    args.api.rstrip("/") + "/ingest",
                    json=item,
                    headers={"Authorization": f"Bearer {token}"},
                )
                response.raise_for_status()
                result = response.json()
                print(f"{index:02}  {result['status']}  {result.get('reason') or ''}".rstrip())
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code != 422:
                    raise
                print(f"{index:02}  Пропуск, ядро отклонило формат", file=sys.stderr)
                errors += 1
            except (ValueError, OverflowError) as exc:
                print(f"{index:02}  Пропуск, {exc}", file=sys.stderr)
                errors += 1
    return int(errors > 0)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, httpx.HTTPError, ParseError, DefusedXmlException) as exc:
        sys.exit(f"Импорт прерван. {exc}")
