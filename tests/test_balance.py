from datetime import timedelta

import pytest

from core.balance import hint
from schemas import CalmCard, RawItem

HEAVY = "После наводнения перекрыли участок дороги."
ORDINARY = "Комиссия подвела итоги работы."
CALM = "Музей представил расписание выставок."
POSITIVE = "Возобновилось движение поездов."
HELP = "В городе работает пункт помощи."


def configure(web, commands):
    web.post("/reader/commands", json={"program": commands, "apply": True}).raise_for_status()


def seed(client, clock, titles):
    for i, title in reversed(list(enumerate(titles))):
        clock.now += timedelta(seconds=1)
        data = {"title": title, "source_url": f"https://news.example.org/{i}"}
        assert client.post("/ingest", json=data).json()["status"] == "accepted"


def codes(client, card):
    return [s["code"] for s in client.get("/decisions/" + card["item_id"]).json()["steps"]]


@pytest.mark.parametrize(
    ("mode", "candidate"),
    [("calm", CALM), ("positive", POSITIVE), ("constructive", HELP), ("mixed", HELP)],
)
def test_balance_only_reorders_selected_cards(client, web, clock, mode, candidate):
    configure(web, f"/limit 3\n/balance {mode}")
    seed(client, clock, [HEAVY, ORDINARY, candidate, "Завершили ремонт стадиона."])
    digest = client.get("/digest").json()
    first, moved, last = digest["cards"]
    assert [first["fact"], moved["fact"], last["fact"]] == [HEAVY, candidate, ORDINARY]
    assert moved["source_url"] == "https://news.example.org/2"
    assert "balance_match" in codes(client, first)
    assert "reordered" in codes(client, moved)
    assert "balance_" + ("constructive" if mode == "mixed" else mode) in codes(client, moved)
    configure(web, "/balance off\n/limit 7")
    assert client.get("/digest").json() == digest


@pytest.mark.parametrize(
    ("mode", "candidate"),
    [
        ("off", CALM),
        ("calm", HELP),
        ("positive", "Движение поездов не восстановили."),
        ("mixed", "Музей пока закрыт."),
        ("positive", "Возможно, движение поездов возобновилось."),
        ("calm", "После пожара музей отменил выставку."),
        ("mixed", "Комитет провёл заседание."),
    ],
)
def test_unknown_negated_and_no_match_preserve_order(client, web, clock, mode, candidate):
    if mode != "off":
        configure(web, "/balance " + mode)
    else:
        assert web.get("/reader/state").json()["prefs"]["balance"] == "off"
    titles = [HEAVY, ORDINARY, candidate]
    seed(client, clock, titles)
    cards = client.get("/digest").json()["cards"]
    assert [c["fact"] for c in cards] == titles
    assert ("balance_none" in codes(client, cards[0])) == (mode != "off")


def test_two_in_a_row_and_day_budget(web, client, clock):
    configure(web, "/balance mixed\n/balance-after 2\n/limit 7\n/evening 18")
    titles = [
        HEAVY,
        "После пожара идёт ремонт.",
        ORDINARY,
        CALM,
        HELP,
        POSITIVE,
        "Депутаты заслушали отчёт.",
        "В архив поступили документы.",
    ]
    seed(client, clock, titles)
    morning = client.get("/digest").json()["cards"]
    assert [c["fact"] for c in morning] == [titles[0], titles[1], CALM, ORDINARY]
    clock.now = clock.now.replace(hour=16)
    evening = client.get("/digest").json()["cards"]
    assert len(morning) + len(evening) == 7
    assert len({c["item_id"] for c in morning + evening}) == 7


def test_no_pull_from_outside_limit_quarantine_or_alerts(client, web, clock):
    configure(web, "/balance mixed\n/limit 1")
    seed(client, clock, [HEAVY, CALM])
    candidate = {"title": HELP, "source_url": "https://example.org/hot", "is_breaking": True}
    assert client.post("/ingest", json=candidate).json()["status"] == "quarantined"
    web.post("/reader/developer/confirm")
    alert = {
        "fact": "Тестовый сигнал, событие вымышленное.",
        "area": "Учебная зона",
        "category": "fire",
        "primary": "https://example.org/primary",
        "corroboration": "https://example.net/secondary",
        "expires_at": (clock.now + timedelta(hours=1)).isoformat(),
    }
    ref = client.post("/alerts", json=alert).json()["id"]
    web.post(
        "/dev/alerts/" + ref + "/confirm", json={"checked_both_sources": True}
    ).raise_for_status()
    assert [c["fact"] for c in client.get("/digest").json()["cards"]] == [HEAVY]
    assert web.get("/reader/alerts").json()["alerts"][0]["id"] == ref
    configure(web, "/mode quiet")
    assert client.get("/digest").json()["cards"] == []
    assert web.get("/reader/alerts").json()["alerts"][0]["id"] == ref


def test_rewrite_never_promoted_as_source_quote():
    raw = RawItem(title=ORDINARY, source_url="https://example.org")
    card = CalmCard(
        fact=POSITIVE,
        item_id="a" * 32,
        source_url=raw.source_url,
        impact_score=4,
        manipulations=[],
        outside_control="Итоги работы.",
        actions=["Сверьте дату."],
    )
    assert hint(raw, card) == "unknown"


@pytest.mark.parametrize("barrier", ["document", "high_impact", "confirmed"])
def test_balance_never_crosses_protected_positions(barrier):
    from datetime import UTC, datetime

    from pydantic import HttpUrl

    from core.balance import Candidate, arrange
    from core.decisions import Explanation

    def entry(number, source, tone, **options):
        url = HttpUrl(f"https://example.org/{number}")
        ref = f"{number:032x}"
        card = CalmCard(
            fact=source,
            item_id=ref,
            source_url=url,
            manipulations=[],
            outside_control="Итоги работы.",
            actions=["Сверьте дату."],
            **({"impact_score": 3} | options),
        )
        return Candidate(7 - number, card, Explanation.begin(url, datetime.now(UTC), ref), tone)

    attrs = {
        "document": {"kind": "document", "document_status": "draft"},
        "high_impact": {"impact_score": 8},
        "confirmed": {"confirmation_url": "https://example.net/confirmation"},
    }[barrier]
    chosen = [
        entry(1, HEAVY, "heavy"),
        entry(2, ORDINARY, "unknown", **attrs),
        entry(3, CALM, "calm"),
    ]
    arrange(chosen, "calm", 1)
    assert [entry.card.fact for entry in chosen] == [HEAVY, ORDINARY, CALM]
    assert chosen[0].trace.steps[-1].code == "balance_priority"
