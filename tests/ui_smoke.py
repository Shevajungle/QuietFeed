"""Run from the root with python -m tests.ui_smoke. Requires Node and Playwright."""

import os
import secrets
import socket
import subprocess
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Thread

import httpx
import uvicorn

from core.config import Settings
from examples.preview import prepare
from main import create_app


def seed(url, folder, provider):
    with httpx.Client(base_url=url, trust_env=False) as http:
        auth = {
            "Authorization": "Bearer " + (folder / "api.token").read_text(encoding="ascii").strip()
        }
        for i, (title, expected) in enumerate(
            [
                ("Учебный пример. Промокод для читателей.", "rejected"),
                ("Учебная заявка ожидает уточнения.", "quarantined"),
                ("Музей представил расписание выставок.", "accepted"),
                ("Комиссия обсудила новый проект.", "accepted"),
                ("После наводнения перекрыли участок дороги.", "accepted"),
            ]
        ):
            data = {
                "title": title,
                "is_breaking": i == 1,
                "source_url": f"https://sample.example.org/{i}",
            }
            assert (
                http.post("/ingest", json=data, headers=auth).raise_for_status().json()["status"]
                == expected
            )
        alert = {
            "fact": "Учебная проверка отдельного канала. Событие вымышленное.",
            "area": "Тестовый район",
            "category": "public_danger",
            "primary": "https://notice.example.org/1",
            "corroboration": "https://notice.example.net/2",
            "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        }
        http.post(
            "/alerts/verified", headers={"Authorization": "Bearer " + provider}, json=alert
        ).raise_for_status()


def check(*, lab=False):
    with tempfile.TemporaryDirectory(prefix="quietfeed-ui-") as directory, socket.socket() as sock:
        provider = secrets.token_urlsafe(32)
        folder = Path(directory)
        settings = Settings(
            data_dir=folder,
            protection="local",
            qf_alert_token=provider,
            qf_alert_issuers="notice.example.org,notice.example.net",
        )
        if lab:
            settings = prepare(folder, lab=True)
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(
            uvicorn.Config(create_app(settings), proxy_headers=False, access_log=False)
        )
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(150):
                if server.started:
                    break
                time.sleep(0.1)
            assert server.started
            if not lab:
                seed(url, folder, provider)
            print(f"Testing isolated UI at {url}", flush=True)
            subprocess.run(
                ["node", "tests/ui_smoke.cjs", url, "lab" if lab else "default"],
                check=True,
                timeout=100,
                env=os.environ.copy(),
            )
        finally:
            server.should_exit = True
            thread.join(10)


if __name__ == "__main__":
    check()
    check(lab=True)
