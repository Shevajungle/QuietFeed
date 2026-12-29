import json

import httpx
import pytest

from schemas import EngineRequest

ITEM = {"title": "Добавлены два автобусных рейса", "source_url": "https://example.org/a"}
ANALYSIS = {
    "fact": "Добавлены два автобусных рейса.",
    "impact_score": 8,
    "manipulations": [],
    "outside_control": "Расписание перевозчика.",
    "actions": ["Сверьте время рейсов с планом поездки."],
    "is_breaking": False,
}


def network_client(make_client, handler, engine="external"):
    return make_client(
        protection="guarded",
        engine=engine,
        engine_url="https://engine.example.org/run",
        engine_model="test-model",
        engine_key="engine-only",
        transport=httpx.MockTransport(handler),
    )


@pytest.mark.parametrize("engine", ["ollama", "openai", "external"])
def test_adapters_and_local_prefilter(make_client, engine):
    calls = []

    def respond(request):
        calls.append(request)
        assert str(request.url) == "https://engine.example.org/run"
        assert request.headers["authorization"] == "Bearer engine-only"
        data = json.loads(request.content)
        result = {"protocol_version": "1.0", "analysis": ANALYSIS}
        if engine == "external":
            assert EngineRequest.model_validate_json(request.content).profile.city == "Казань"
            return httpx.Response(200, json=result)
        assert data["model"] == "test-model"
        assert data["stream"] is False
        system, user = data["messages"]
        assert system["role"] == "system" and "Сухой переводчик" in system["content"]
        assert (
            user["role"] == "user" and json.loads(user["content"])["item"]["title"] == ITEM["title"]
        )
        message = {"role": "assistant", "content": json.dumps(result)}
        if engine == "ollama":
            assert data["format"]["additionalProperties"] is False
            return httpx.Response(200, json={"message": message})
        assert data["response_format"]["type"] == "json_object"
        return httpx.Response(200, json={"choices": [{"message": message}]})

    client = network_client(make_client, respond, engine)
    assert (
        client.post("/ingest", json=ITEM | {"title": "Промокод на скидку"}).json()["reason"]
        == "spam"
    )
    assert client.post("/ingest", json=ITEM).json()["status"] == "accepted"
    assert client.post("/ingest", json=ITEM).json()["status"] == "duplicate"
    (card,) = client.get("/digest").json()["cards"]
    assert card["fact"] == ANALYSIS["fact"] and card["source_url"] == ITEM["source_url"]
    assert len(calls) == 1


@pytest.mark.parametrize(
    "failure",
    [
        {"analysis": ANALYSIS | {"source_url": "https://wrong.example.org"}},
        {"analysis": ANALYSIS | {"impact_score": 11}},
        {"analysis": ANALYSIS | {"impact_score": "7"}},
        {"analysis": ANALYSIS | {"actions": []}},
        {"missing": "analysis"},
        {"protocol_version": "2.0", "analysis": None},
        "invalid-json",
        "timeout",
        "too-big",
        "upstream-error",
    ],
)
def test_bad_engine_fails_closed_and_can_retry(make_client, failure):
    def respond(request):
        if failure == "invalid-json":
            return httpx.Response(200, text="Модель вернула текст")
        if failure == "timeout":
            raise httpx.ReadTimeout("sensitive content")
        if failure == "too-big":
            return httpx.Response(200, content=b"a" * 262145)
        if failure == "upstream-error":
            return httpx.Response(503, text="sensitive content")
        return httpx.Response(200, json=failure)

    client = network_client(make_client, respond)
    response = client.post("/ingest", json=ITEM)
    assert response.status_code == 502 and "sensitive" not in response.text
    retry = network_client(make_client, lambda r: httpx.Response(200, json={"analysis": ANALYSIS}))
    assert retry.post("/ingest", json=ITEM).json()["status"] == "accepted"


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"fact": "На маршрут добавлено 98 рейсов."}, "unsupported_number"),
        ({"fact": "Кошмар на дорогах."}, "unsafe_output"),
        ({"actions": ["Зайдите на https://example.org"]}, "unsafe_output"),
    ],
)
def test_postfilter(make_client, changes, reason):
    client = network_client(
        make_client, lambda r: httpx.Response(200, json={"analysis": ANALYSIS | changes})
    )
    assert client.post("/ingest", json=ITEM).json()["reason"] == reason
    assert client.get("/digest").json()["cards"] == []


def test_engine_cannot_change_document_or_release_hot_item(make_client):
    client = network_client(make_client, lambda r: httpx.Response(200, json={"analysis": ANALYSIS}))
    doc = ITEM | {
        "title": "Подготовлен проект плана",
        "kind": "document",
        "document_status": "draft",
    }
    assert client.post("/ingest", json=doc).json()["reason"] == "document_not_grounded"
    assert (
        client.post("/ingest", json=ITEM | {"is_breaking": True}).json()["status"] == "quarantined"
    )
    assert client.get("/digest").json()["cards"] == []


@pytest.mark.parametrize("always_keep", [True, False])
def test_cortisol_detects_constant_filters_and_leaves_no_state(make_client, always_keep):
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(200, json={"analysis": ANALYSIS if always_keep else None})

    client = network_client(make_client, respond)
    local = client.get("/cortisol").json()
    assert local["cortisol_index"] == 0 and not calls
    assert len(local["cases"]) == 12
    active = client.post("/cortisol?scope=engine").json()
    assert active["cortisol_index"] == 50 and len(calls) == 12
    assert (active["toxic_passed"], active["calm_blocked"]) == ((6, 0) if always_keep else (0, 6))
    assert client.get("/digest").json()["cards"] == []
