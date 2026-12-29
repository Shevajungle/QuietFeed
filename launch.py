"""Запуск локального читателя через Python 3.12+ без ввода ключей."""

import argparse
import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
URL = "http://127.0.0.1:8000/"


def dependencies():
    if not PYTHON.is_file():
        print("Создаём локальное окружение…", flush=True)
        subprocess.run([sys.executable, "-m", "venv", str(ROOT / ".venv")], check=True)
    ready = subprocess.run(
        [str(PYTHON), "-c", "import main, uvicorn, tzdata"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if ready.returncode:
        print("Устанавливаем библиотеки из requirements.txt…", flush=True)
        if shutil.which("uv"):
            cmd = ["uv", "pip", "install", "--python", str(PYTHON)]
        else:
            subprocess.run([str(PYTHON), "-m", "ensurepip"], check=True)
            cmd = [str(PYTHON), "-m", "pip", "install"]
        subprocess.run([*cmd, "-r", "requirements.txt"], check=True)
    if Path(sys.executable).absolute() != PYTHON.absolute():
        sys.exit(subprocess.call([str(PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]]))


def launch():
    import httpx
    import uvicorn

    try:
        response = httpx.get(URL + "protocol", timeout=2, trust_env=False)
    except httpx.HTTPError:
        pass
    else:
        if response.is_success and all(
            k in response.text for k in ('"RawItem"', '"CalmCard"', '"CortisolReport"')
        ):
            webbrowser.open(URL)
            return
        sys.exit("Порт 8000 занят другим приложением.")

    class LocalServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            if self.started:
                print(f"Тихая лента • {URL}\nЧтобы остановить приложение, нажмите Ctrl+C.")
                webbrowser.open(URL)

    LocalServer(
        uvicorn.Config(
            "main:app", host="127.0.0.1", port=8000, proxy_headers=False, access_log=False
        )
    ).run()


if __name__ == "__main__":
    os.chdir(ROOT)
    if sys.version_info < (3, 12):  # noqa: UP036 — launcher may run outside the environment
        sys.exit("Для запуска нужен Python 3.12 или новее.")
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Проверить окружение без запуска")
    mode.add_argument("--preview", action="store_true", help="Временный выпуск на отдельном порту")
    parser.add_argument("--lab", action="store_true", help="Добавить эксперимент в пробный выпуск")
    args = parser.parse_args()
    if args.lab and not args.preview:
        parser.error("--lab требует --preview")
    dependencies()
    if args.preview:
        from examples.preview import serve

        serve(lab=args.lab)
    elif not args.check:
        launch()
