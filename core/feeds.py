"""RSS, Atom, JSON Feed и поиск ссылки на ленту в HTML."""

import ipaddress
import json
import socket
import time
from html.parser import HTMLParser
from urllib.parse import urljoin

import httpx
from pydantic import TypeAdapter

from core.preferences import Source
from plugins.ingestors.rss_laws_parser import MAX_FEED, convert, entries, plain
from schemas import Link, RawItem

LINK = TypeAdapter(Link)


class FeedLink(HTMLParser):
    href: str | None = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if (
            tag == "link"
            and not self.href
            and "alternate" in (values.get("rel") or "").lower().split()
            and (values.get("type") or "").lower().split(";")[0]
            in {"application/rss+xml", "application/atom+xml", "application/feed+json"}
        ):
            self.href = values.get("href")


def public_address(host: str, port: int) -> str:
    records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = [ipaddress.ip_address(row[4][0]) for row in records]
    for ip in addresses:
        if (
            not ip.is_global
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_loopback
            or ip.is_link_local
        ):
            raise ValueError("Нужен публичный адрес ленты")
        if ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or ip.scope_id):
            raise ValueError("Адрес туннеля не поддерживается")
    if not addresses:
        raise ValueError("Не найден адрес")
    return str(min(addresses, key=lambda a: a.version))


def download(url: str) -> tuple[str, bytes]:
    deadline = time.monotonic() + 16
    discovery = True
    for _ in range(5):
        original = httpx.URL(str(LINK.validate_python(url)))
        host = original.raw_host.decode("ascii")
        port = 443 if original.scheme == "https" else 80
        if original.port not in (None, port) or not host:
            raise ValueError("Недопустимый порт")
        # Подключаемся именно к проверенному адресу, сохраняя исходные Host и TLS SNI.
        address = public_address(host, port)
        headers = {
            "Host": original.netloc.decode("ascii"),
            "Accept-Encoding": "identity",
            "User-Agent": "QuietFeed/0.2 (personal RSS reader)",
        }
        with (
            httpx.Client(trust_env=False, timeout=6) as client,
            client.stream(
                "GET",
                original.copy_with(host=address),
                headers=headers,
                extensions={"sni_hostname": host},
                follow_redirects=False,
            ) as response,
        ):
            if time.monotonic() > deadline:
                raise TimeoutError
            if response.is_redirect:
                url = urljoin(str(original), response.headers["location"])
                continue
            response.raise_for_status()
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise ValueError("Компрессия не поддерживается")
            data = bytearray()
            for chunk in response.iter_bytes():
                if len(data) + len(chunk) > MAX_FEED or time.monotonic() > deadline:
                    raise ValueError("Превышен лимит загрузки")
                data.extend(chunk)
            if "text/html" in response.headers.get("content-type", "").lower() and discovery:
                parser = FeedLink()
                parser.feed(data.decode("utf-8", "replace"))
                if not parser.href:
                    raise ValueError("На странице нет ссылки RSS или Atom")
                url = urljoin(str(original), parser.href)
                discovery = False
                continue
            return str(original), bytes(data)
    raise ValueError("Слишком много перенаправлений")


def json_item(item: dict, base: str, kind: str) -> dict:
    if (
        not isinstance(item, dict)
        or not isinstance(item.get("url"), str)
        or not item["url"].strip()
    ):
        raise ValueError("Нет ссылки")
    text = item.get("summary") or item.get("content_text") or plain(item.get("content_html", ""))
    return {
        "title": item.get("title"),
        "text": text,
        "source_url": urljoin(base, item["url"]),
        "published_at": item.get("date_published"),
        "kind": kind,
        "document_status": "unknown" if kind == "document" else None,
    }


def fetch(source: Source) -> list[RawItem]:
    if source.kind == "service" or not source.enabled or source.adapter:
        return []
    base, data = download(str(source.url))
    is_json = data.lstrip().startswith(b"{")
    if is_json:
        root = json.loads(data)
        if not isinstance(root.get("items"), list):
            raise ValueError("Ожидается JSON Feed")
        records = root["items"]
    else:
        records = entries(data)
    result = []
    for entry in records[:20]:
        try:
            values = (json_item if is_json else convert)(entry, base, source.kind)
            result.append(RawItem.model_validate(values))
        except (ValueError, TypeError, OverflowError, AttributeError):
            continue
        if len(result) == 5:
            break
    if not result:
        raise ValueError("Нет подходящих записей")
    return result
