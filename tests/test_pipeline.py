from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from pydantic import HttpUrl

from core.storage import Storage
from schemas import RawItem


def story(number, **changes):
    return {
        "title": f"В городе открылся павильон номер {number}",
        "source_url": f"https://example.org/items/{number}",
    } | changes


def send(client, number, **changes):
    return client.post("/ingest", json=story(number, **changes)).raise_for_status().json()


def digest(client):
    return client.get("/digest").raise_for_status().json()


def test_filters_duplicates_and_document_status(client):
    assert send(client, 1, title="Вы не поверите, что произошло")["reason"] == "clickbait"
    assert send(client, 1, title="ЭТО ОЧЕНЬ ГРОМКИЙ ЗАГОЛОВОК")["reason"] == "caps"
    assert send(client, 2, text="Промокод на скидку")["reason"] == "spam"
    accepted = send(client, 3, published_at="2026-03-10T07:00:00+03:00")
    assert accepted["status"] == "accepted"
    same_link = send(client, 4, source_url="https://example.org/items/3/?utm_medium=rss#main")
    assert same_link["status"] == "duplicate"
    assert same_link["item_id"] == accepted["item_id"]
    assert send(client, 5, title="В городе открылся павильон № номер 3.")["status"] == "accepted"
    same_title = send(client, 6, title="в городе открылся павильон, номер 3.")
    assert same_title["status"] == "duplicate"
    assert send(client, 7, kind="document", document_status="draft")["status"] == "accepted"
    assert send(client, 7, kind="document", document_status="adopted")["status"] == "accepted"
    assert send(client, 8, published_at="2031-05-01T04:05:06Z")["reason"] == "future_date"


def test_deadline_survives_but_pressure_and_clickbait_do_not(client):
    deadline = "Applications for the sample course close at 17:00 today."
    accepted = send(client, 1, title=deadline, kind="document", document_status="draft")
    assert accepted["status"] == "accepted"

    pressure = send(client, 2, title="You must apply for the sample course before 17:00 today.")
    assert pressure["status"] == "rejected"
    assert pressure["reason"] == "no_fact"
    bait = send(client, 3, title="You won't believe why applications close at 17:00 today")
    assert bait["reason"] == "clickbait"

    edition = digest(client)
    (card,) = edition["cards"]
    assert card["fact"] == deadline
    assert card["source_url"] == story(1)["source_url"]
    assert card["document_status"] == "draft"
    assert digest(client) == edition


def test_anxiety_threshold_and_impact(client):
    charged = "Вы не поверите, что произошло"
    neutral = "Открылся новый учебный корпус."
    assert send(client, 1, title=charged, text=neutral)["reason"] == "below_threshold"
    fact = "В Казани открылась библиотека для преподавателей."
    assert (
        send(client, 2, title=charged, text="Вот что скрывают от вас! " + fact)["status"]
        == "accepted"
    )
    assert send(client, 3, title=neutral)["status"] == "accepted"
    high, low = digest(client)["cards"]
    assert high["manipulations"] == ["clickbait"]
    assert high["fact"] == fact and high["impact_score"] == 9
    assert high["outside_control"] and high["actions"]
    assert low["impact_score"] == 1


def test_snapshot_survives_restart_and_midnight(make_client, clock):
    client = make_client()
    clock.now = clock.now.replace(hour=20, minute=59)  # 23.59 Europe/Moscow
    assert send(client, 1)["status"] == "accepted"
    snapshot = digest(client)
    assert snapshot["day"] == "2026-03-10"
    second = make_client()
    accepted = send(second, 2)
    assert digest(second) == snapshot
    assert second.get("/digest?date=2026-04-04&limit=70&offset=1").json() == snapshot
    clock.now += timedelta(minutes=1)
    new = digest(client)
    assert new["day"] == "2026-03-11"
    assert [card["item_id"] for card in new["cards"]] == [accepted["item_id"]]


def test_empty_is_final_and_changes_apply_tomorrow(make_client, clock):
    client = make_client()
    first = digest(client)
    assert first["cards"] == []
    send(client, 1)
    second = make_client(profile={"daily_limit": 7, "evening_hour": 18})
    clock.now += timedelta(hours=12)
    assert digest(second) == first
    clock.now += timedelta(hours=12)
    assert len(digest(second)["cards"]) == 1


def test_day_budget_and_edition_boundary(make_client, clock):
    client = make_client(profile={"daily_limit": 5, "evening_hour": 18})
    for i in range(10):
        send(client, i)
    morning = digest(client)
    assert morning["edition"] == "morning" and len(morning["cards"]) == 3
    clock.now = clock.now.replace(hour=14, minute=59)
    assert digest(client) == morning
    clock.now += timedelta(minutes=1)
    evening = digest(client)
    assert evening["edition"] == "evening" and len(evening["cards"]) == 2
    assert digest(client) == evening
    assert len({c["item_id"] for c in morning["cards"] + evening["cards"]}) == 5


def test_missed_morning_budget(make_client, clock):
    client = make_client(profile={"daily_limit": 7, "evening_hour": 18})
    clock.now = clock.now.replace(hour=16)
    for i in range(8):
        send(client, i)
    result = digest(client)
    assert result["edition"] == "evening"
    assert len(result["cards"]) == 7


def test_quarantine_manual_release_and_expires(client, clock, tmp_path):
    store = Storage(tmp_path)
    hot = send(client, 1, is_breaking=True)
    assert hot["status"] == "quarantined"
    inferred = send(client, 2, title="Срочно! В Казани открылась новая библиотека.")
    assert inferred["status"] == "quarantined"
    assert len(store.pending(clock.now)) == 2
    assert digest(client)["cards"] == []
    link = HttpUrl("https://example.org/confirmation")
    assert store.confirm(hot["item_id"], link, clock.now)
    assert not store.confirm(hot["item_id"], link, clock.now)
    assert digest(client)["cards"] == []
    clock.now += timedelta(days=1)
    (card,) = digest(client)["cards"]
    assert card["confirmation_url"] == str(link)
    assert card["source_url"] == story(1)["source_url"]
    assert card["item_id"] == hot["item_id"]
    clock.now += timedelta(days=1)
    assert store.pending(clock.now) == []
    assert not store.confirm(inferred["item_id"], link, clock.now)
    assert digest(client)["cards"] == []


def test_queue_ttl_and_dedup_ttl(client, clock):
    send(client, 1)
    clock.now += timedelta(hours=48)
    assert digest(client)["cards"] == []
    assert send(client, 1)["status"] == "duplicate"
    clock.now += timedelta(days=28)
    assert send(client, 1)["status"] == "accepted"


def test_concurrent_updates_and_readers(client):
    pipeline = client.app.state.pipeline

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: pipeline.ingest(RawItem(**story(1))), range(12)))
        assert sum(r.status == "accepted" for r in results) == 1
        assert len({r.item_id for r in results}) == 1
        for i in range(2, 11):
            send(client, i)
        snapshots = list(pool.map(lambda _: pipeline.digest().model_dump_json(), range(16)))
        assert len(set(snapshots)) == 1
        assert len(digest(client)["cards"]) == 5
