from pathlib import Path

import pytest
from defusedxml.common import DefusedXmlException

from plugins.ingestors.rss_laws_parser import convert, entries, read_feed
from plugins.renderers.cli_viewer import GOODBYE, render
from schemas import RawItem


def test_atom_dates_relative_links_and_status():
    feed = """<feed xmlns="http://www.w3.org/2005/Atom"><entry>
        <title>Сводка комиссии</title>
        <link rel="self" href="/feed"/>
        <link href="/documents/project"/>
        <category term="проект"/>
        <summary type="html">&lt;b&gt;Новые правила&lt;/b&gt;&lt;script&gt;bad()&lt;/script&gt;</summary>
        <published>2026-03-08T06:00:00Z</published>
    </entry></feed>""".encode()
    item = convert(entries(feed)[0], "https://example.org/atom", "document")
    assert item["source_url"] == "https://example.org/documents/project"
    assert item["text"] == "Новые правила"
    assert item["document_status"] == "draft"
    assert item["published_at"] == "2026-03-08T06:00:00+00:00"
    RawItem.model_validate(item)


def test_dtd_is_rejected():
    with pytest.raises(DefusedXmlException):
        entries(b'<!DOCTYPE rss [<!ENTITY x "x">]><rss>&x;</rss>')


def test_official_registers_and_fragment_links(client):
    for i in [1, 2]:
        feed = f"""<item><title>Проект документа {i}</title>
            <link>https://www.cbr.ru/project_na/#a_{i}</link></item>""".encode()
        item = convert(entries(feed)[0], "https://www.cbr.ru/rss/project", "document")
        assert item["document_status"] == "draft"
        assert client.post("/ingest", json=item).json()["status"] == "accepted"
    long_title = "42-У от 22.01.2026 " + "длинное название " * 24
    feed = f"""<item><title>{long_title}</title>
        <link>https://www.cbr.ru/example</link></item>""".encode()
    item = convert(entries(feed)[0], "https://www.cbr.ru/rss/navr", "document")
    assert item["document_status"] == "published"
    assert "42-У от 22.01.2026" in item["text"]
    assert (
        convert(entries(feed)[0], "https://example.org/rss/navr", "document")["document_status"]
        == "unknown"
    )


def test_rss_news_and_cli(client):
    feed = read_feed(str(Path("examples/bulletin.xml")))
    items = entries(feed)
    news = convert(items[0], "", "news")
    assert "document_status" not in news
    assert client.post("/ingest", json=news).json()["status"] == "accepted"
    assert convert(items[3], "", "document")["document_status"] == "unknown"
    output = render(client.get("/digest").json())
    assert output.endswith(GOODBYE)
    assert "Вне вашего контроля" in output and "Что вы можете сделать прямо сейчас" in output
    assert news["source_url"] in output
