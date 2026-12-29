"""Disposable synthetic browser demo, with no inherited model, feed or data configuration."""

import argparse
import socket
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import uvicorn

from core.config import Settings
from core.engines import Analyzer
from core.lab import LabSettings
from core.pipeline import Pipeline
from core.preferences import Preferences
from core.storage import Storage
from main import create_app
from schemas import RawItem

STORIES = [
    "Учебный пример · Промокод для читателей.",
    "Учебный пример · Комиссия ожидает уточнения.",
    "Учебный пример · Музей представил расписание выставок.",
    "Учебный пример · Совет обсудил план работ.",
    "Учебный пример · После наводнения перекрыли участок дороги.",
]


def prepare(directory: Path, *, lab: bool = False) -> Settings:
    settings = Settings(data_dir=directory, protection="local")
    prefs = Preferences(
        profile=settings.profile().model_copy(
            update={
                "city": "—",
                "profession": "—",
                "interests": [],
                "daily_limit": 3,
                "evening_hour": None,
                "timezone": "UTC",
            }
        ),
        protection="local",
        balance="calm",
        lab=LabSettings(enabled=lab),
    )
    now = datetime.now(UTC) - timedelta(minutes=1)
    store = Storage(directory)
    store.save("preferences", prefs.model_dump(mode="json"), now)
    with httpx.Client(trust_env=False) as http:
        pipeline = Pipeline(store, prefs.profile, Analyzer(settings, http), lambda: now)
        stories = STORIES.copy()
        if lab:
            stories[3] = "Учебный пример · Администрация сообщила о новых тарифах."
            stories.append("Учебный пример · Ставьте лайк и поделитесь картинкой.")
        for i, title in enumerate(stories):
            now += timedelta(seconds=1)
            pipeline.ingest(
                RawItem(
                    title=title, source_url=f"https://sample.example.org/{i}", is_breaking=i == 1
                )
            )
        now = datetime.now(UTC)
        pipeline.digest()
    return settings


def serve(*, lab=False):
    with TemporaryDirectory(prefix="quietfeed-preview-") as directory, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        settings = prepare(Path(directory), lab=lab)
        print("Вымышленный выпуск. Для остановки нажмите Ctrl+C.", flush=True)
        print(f"http://127.0.0.1:{sock.getsockname()[1]}/", flush=True)
        server = uvicorn.Server(
            uvicorn.Config(create_app(settings), proxy_headers=False, access_log=False)
        )
        with suppress(KeyboardInterrupt):
            server.run(sockets=[sock])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab", action="store_true", help="Включить экспериментальный фильтр")
    serve(lab=parser.parse_args().lab)
