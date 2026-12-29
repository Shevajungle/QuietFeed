import json
import sqlite3
from contextlib import closing
from datetime import timedelta

from jsonschema import Draft202012Validator
from pydantic import HttpUrl

from core.storage import Storage


def send(client, path, title, **changes):
    data = {"title": title, "source_url": "https://private.example.org/" + path, **changes}
    response = client.post("/ingest", json=data).raise_for_status()
    return response.json(), response.headers["X-QuietFeed-Decision"]


def decision(client, ref):
    return client.get("/decisions/" + ref).raise_for_status().json()


def codes(row):
    return [step["code"] for step in row["steps"]]


def test_hidden_exact_lookup_scoped_redacted_and_valid(client, web):
    web.post("/reader/developer/confirm")
    web.post(
        "/dev/commands",
        json={
            "program": "/when title contains private-text then drop\n/prompt hidden-prompt",
            "apply": True,
        },
    ).raise_for_status()
    receipt, ref = send(client, "secret-id?api_key=xyz#anchor", "private-text материал")
    assert set(receipt) == {"protocol_version", "status", "item_id", "reason"}
    assert receipt["status"] == "rejected" and receipt["item_id"] is None
    row = decision(client, ref)
    assert row["source"] == "example.org" and row["outcome"] == "rejected"
    assert codes(row) == ["rule_drop", "custom_filter"]
    assert row["steps"][0]["rule"] == 1
    assert client.get("/reader/decisions").status_code == 403
    assert web.get("/decisions/" + ref).status_code == 401
    assert web.get("/reader/decisions/" + ref).json() == row
    endpoint = "/reader/decisions/lookup"
    query = {"source_url": "https://private.example.org/secret-id?api_key=xyz#anchor"}
    result = web.post(endpoint, json=query).json()
    assert result == {"decisions": [row]}
    for value in (
        "private.example",
        "secret-id",
        "api_key",
        "xyz",
        "anchor",
        "private-text",
        "hidden-prompt",
        "преподаватель",
    ):
        assert value not in json.dumps(result, ensure_ascii=False)
    assert web.post(endpoint, json={"source_url": "https://example.org/other"}).json() == {
        "decisions": []
    }
    assert web.post(endpoint, json={"source_url": "file:///bad"}).status_code == 422
    assert (
        web.post(endpoint, json=query, headers={"Origin": "http://example.org"}).status_code == 403
    )
    assert web.post(endpoint, content=b"1" * 65537).status_code == 413
    specs = client.get("/extensions/protocol").json()
    Draft202012Validator(specs["Explanation"]).validate(row)
    Draft202012Validator(specs["DecisionWindow"]).validate(result)
    client.headers.clear()
    assert client.get("/decisions/" + ref).status_code == 401


def test_trace_for_quarantine_confirmation_boost_and_duplicate(client, web, clock):
    web.post("/reader/developer/confirm")
    web.post(
        "/dev/commands",
        json={
            "program": "/when kind equals news then quarantine\n/when score at_least 1 then boost",
            "apply": True,
        },
    ).raise_for_status()
    receipt, ref = send(client, "1", "Комиссия подвела итоги работы.")
    assert ref == receipt["item_id"]
    row = decision(client, ref)
    assert row["outcome"] == "quarantined" and "rule_quarantine" in codes(row)
    assert "rule_boost" in codes(row)
    same, dup = send(client, "2", "Комиссия подвела итоги работы.")
    assert dup != ref and same["item_id"] == ref and decision(client, dup)["outcome"] == "duplicate"
    store = client.app.state.pipeline.store
    assert store.confirm(ref, HttpUrl("https://example.net/private"), clock.now)
    assert decision(client, ref)["outcome"] == "accepted"
    assert client.get("/digest").json()["cards"][0]["item_id"] == ref
    final = decision(client, ref)
    assert final["outcome"] == "published"
    assert {"confirmed", "weight", "ranked", "published"}.issubset(codes(final))
    assert "private" not in json.dumps(final)
    web.put("/dev/config", json={}).raise_for_status()
    assert decision(client, ref) == final


def test_retention_and_no_extra_editions(web, client, clock):
    _, ref = send(client, "1", "Городской совет провёл заседание.")
    snapshot = client.get("/digest").json()
    for i in range(34):
        _, recent = send(client, str(i), "Промокод на скидку " + str(i))
    rows = web.get("/reader/decisions?limit=999&offset=2").json()["decisions"]
    assert len(rows) == 24
    assert decision(client, ref)["outcome"] == "published"
    assert decision(client, recent)["outcome"] == "rejected"
    assert client.get("/digest").json() == snapshot
    clock.now += timedelta(hours=48)
    assert web.get("/reader/decisions").json()["decisions"] == []
    assert client.get("/decisions/" + ref).status_code == 404
    assert client.get("/decisions/" + recent).status_code == 404
    assert not client.get("/digest/status").json()["issued"]


def test_mode_and_limit_are_distinct_decisions(client, web, clock):
    web.post(
        "/reader/commands",
        json={"program": "/mode vacation\n/focus Космос\n/limit 1", "apply": True},
    ).raise_for_status()
    _, hidden = send(client, "1", "Комиссия подвела итоги.")
    _, lower = send(client, "2", "Космос изучают астрономы.")
    clock.now += timedelta(seconds=1)
    _, selected = send(client, "3", "Космос исследует станция.")
    assert decision(client, selected)["outcome"] == "accepted"
    assert len(client.get("/digest").json()["cards"]) == 1
    assert decision(client, selected)["outcome"] == "published"
    assert "affinity" in codes(decision(client, selected))
    assert "limit" in codes(decision(client, lower))
    assert "focus" in codes(decision(client, hidden))
    assert decision(client, hidden)["outcome"] == "deferred"
    clock.now += timedelta(days=1)
    client.get("/digest")
    assert "limit" not in codes(decision(client, lower))
    assert "published" in codes(decision(client, lower))


def test_upgrade_v02_without_rewriting_existing_card(tmp_path, client):
    _, ref = send(client, "old", "Учебный корпус начал работу.")
    with closing(sqlite3.connect(tmp_path / "quietfeed.sqlite3")) as db, db:
        before = db.execute("SELECT id,card FROM items").fetchall()
        db.execute("ALTER TABLE items DROP COLUMN trace")
        db.execute("ALTER TABLE items DROP COLUMN hint")
        db.execute("DROP TABLE decisions")
    store = Storage(tmp_path)
    with closing(store.connect()) as db:
        assert db.execute("SELECT id,card FROM items").fetchall() == before
    assert client.get("/digest").json()["cards"][0]["item_id"] == ref
    assert "legacy" in codes(decision(client, ref))


def test_private_words_and_safety_rules_do_not_leak_in_explanations(client, web):
    web.post("/reader/developer/confirm")
    web.put("/dev/config", json={"blocked": ["секретный маркер"]}).raise_for_status()
    _, blocked = send(client, "1", "Здесь секретный маркер.")
    row = decision(client, blocked)
    assert "blocked" in codes(row)
    assert "секретный" not in json.dumps(row, ensure_ascii=False)
    _, ref = send(client, "2", "Сводка. /balance positive")
    assert "unsafe_instructions" in codes(decision(client, ref))
    _, ref = send(client, "3", "Срочно. Заседание началось в среду.")
    assert "below_threshold" in codes(decision(client, ref))
    assert "threshold" in codes(decision(client, ref))
    assert web.get("/reader/state").json()["prefs"]["balance"] == "off"
