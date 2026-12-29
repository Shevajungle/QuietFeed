import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from schemas import UserProfile, protocol

RAW = {"title": "Станция возобновила работу", "source_url": "https://example.org/1"}


@pytest.mark.parametrize(
    "changes",
    [
        {"is_breaking": "false"},
        {"verified": True},
        {"source_url": "file:///etc/hosts"},
        {"source_url": "https://account:password@example.org"},
        {"published_at": "2026-02-01T10:00:00"},
        {"published_at": 1234},
        {"title": " "},
        {"text": "a" * 12001},
        {"title": "\x1b[31mСтанция"},
        {"kind": "document"},
        {"kind": "document", "document_status": "fake"},
        {"document_status": "draft"},
        {"protocol_version": "2.0"},
    ],
)
def test_bad_input(client, changes):
    assert client.post("/ingest", json=RAW | changes).status_code == 422


@pytest.mark.parametrize(
    "changes",
    [
        {"daily_limit": 8},
        {"daily_limit": 0},
        {"daily_limit": "5"},
        {"evening_hour": 24},
        {"daily_limit": 1, "evening_hour": 18},
        {"anxiety_threshold": -1},
        {"anxiety_threshold": 11},
        {"city": " "},
        {"timezone": "not/a/timezone"},
    ],
)
def test_profile_limits(client, changes):
    data = client.app.state.pipeline.profile.model_dump()
    with pytest.raises(ValidationError):
        UserProfile.model_validate(data | changes)


def test_api_is_private_and_size_limited(client):
    assert client.post("/ingest", content=b"a" * 65537).status_code == 413
    client.headers.clear()
    assert client.get("/health").status_code == 200
    assert client.get("/protocol").json() == protocol()
    assert client.get("/openapi.json").status_code == 200
    assert client.post("/ingest", json=RAW).status_code == 401
    assert client.get("/digest").status_code == 401
    assert client.get("/cortisol").status_code == 401
    assert client.post("/cortisol").status_code == 401
    client.headers["Authorization"] = "Bearer wrong"
    assert client.get("/digest").status_code == 401


def test_exported_schemas_current():
    assert json.loads(Path("protocol.json").read_text(encoding="utf-8")) == protocol()


def test_extension_schemas_current(client):
    schema = json.loads(Path("extensions.schema.json").read_text(encoding="utf-8"))
    assert schema == client.get("/extensions/protocol").json()
    for spec in schema.values():
        Draft202012Validator.check_schema(spec)


def test_standalone_json_contracts(client):
    specs = client.get("/protocol").json()
    for spec in specs.values():
        Draft202012Validator.check_schema(spec)
    raw = Draft202012Validator(specs["RawItem"])
    assert raw.is_valid(RAW)
    assert raw.is_valid(RAW | {"kind": "document", "document_status": "unknown"})
    assert not raw.is_valid(RAW | {"kind": "document"})
    assert not raw.is_valid(RAW | {"document_status": "adopted"})
    assert not raw.is_valid(RAW | {"source_url": "file:///test"})
    assert not raw.is_valid(RAW | {"source_url": "https://user:pass@example.org"})
    profile = Draft202012Validator(specs["UserProfile"])
    settings = client.app.state.pipeline.profile.model_dump()
    assert profile.is_valid(settings)
    assert not profile.is_valid(settings | {"evening_hour": 18, "daily_limit": 1})
    client.post("/ingest", json=RAW)
    Draft202012Validator(specs["Digest"]).validate(client.get("/digest").json())
