"""Один автономный прогон через настоящий HTTP-сервер и оба CLI-процесса."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import httpx
import uvicorn

from core.config import Settings
from main import create_app


def main() -> None:
    with TemporaryDirectory() as directory, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        app = create_app(Settings(data_dir=Path(directory)))
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 15
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError("Не удалось запустить демонстрационный узел")
                time.sleep(0.05)
            env = dict(os.environ, DATA_DIR=directory, QUIETFEED_URL=url, PYTHONUTF8="1")
            env.pop("QUIETFEED_TOKEN", None)
            print("Учебный выпуск. События вымышлены, база временная.\n", flush=True)
            subprocess.run(
                [sys.executable, "plugins/ingestors/rss_laws_parser.py", "examples/bulletin.xml"],
                env=env,
                check=True,
                timeout=30,
            )
            with httpx.Client(
                base_url=url,
                trust_env=False,
                headers={"Authorization": f"Bearer {app.state.token}"},
            ) as client:
                report = client.get("/cortisol").raise_for_status().json()
                first = client.get("/digest").raise_for_status().json()
                second = client.get("/digest").raise_for_status().json()
                if len(first["cards"]) != 4 or first != second or report["cortisol_index"] != 0:
                    raise RuntimeError("Нарушена контрольная проверка учебного выпуска")
                print(
                    f"\nИндекс кортизола {report['cortisol_index']:g}/100 на 12 примерах\n",
                    flush=True,
                )
            subprocess.run(
                [sys.executable, "plugins/renderers/cli_viewer.py"], env=env, check=True, timeout=30
            )
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    main()
