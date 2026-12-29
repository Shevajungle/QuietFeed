from contextlib import ExitStack
from datetime import UTC, datetime

import pytest
import yaml
from fastapi.testclient import TestClient

from core.config import Settings
from main import create_app


class Clock:
    now = datetime(2026, 3, 10, 5, tzinfo=UTC)

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def make_client(tmp_path, clock):
    with ExitStack() as stack:

        def make(*, profile=None, transport=None, browser=False, **options):
            config = Settings(data_dir=tmp_path, **options)
            if profile:
                data = config.profile().model_dump()
                data.update(profile)
                config.profile_path = tmp_path / "test-profile.yaml"
                config.profile_path.write_text(yaml.safe_dump(data), encoding="utf-8")
            kwargs = (
                {
                    "base_url": "http://127.0.0.1:8000",
                    "client": ("127.0.0.1", 50000),
                    "headers": {"Origin": "http://127.0.0.1:8000", "X-QuietFeed": "reader"},
                }
                if browser
                else {}
            )
            client = stack.enter_context(TestClient(create_app(config, clock, transport), **kwargs))
            if browser:
                assert client.post("/reader/session").status_code == 200
                return client
            token = (tmp_path / "api.token").read_text(encoding="ascii").strip()
            client.headers["Authorization"] = f"Bearer {token}"
            return client

        yield make


@pytest.fixture
def client(make_client):
    return make_client()


@pytest.fixture
def web(make_client):
    return make_client(browser=True)
