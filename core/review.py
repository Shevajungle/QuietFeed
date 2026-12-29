"""Ручная проверка доступна только оператору с локальным доступом к данным."""

import argparse
import os
from datetime import UTC, datetime
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from core.storage import Storage
from schemas import Link


def main() -> None:
    parser = argparse.ArgumentParser(description="Карантин QuietFeed")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list", help="Показать ожидающие проверки карточки")
    confirm = commands.add_parser("confirm", help="После ручной сверки указать подтверждение")
    confirm.add_argument("item_id")
    confirm.add_argument("confirmation_url")
    args = parser.parse_args()
    store = Storage(Path(os.getenv("DATA_DIR", "data")))
    now = datetime.now(UTC)
    if args.action == "list":
        for card in store.pending(now):
            print(card.item_id, card.fact, card.source_url, sep="\n", end="\n\n")
        return
    try:
        link = TypeAdapter(Link).validate_python(args.confirmation_url)
    except ValidationError:
        parser.error("Нужна корректная ссылка без учётных данных")
    if link.scheme != "https":
        parser.error("Для подтверждения нужна HTTPS-ссылка")
    if not store.confirm(args.item_id, link, now):
        parser.error("Карточка не найдена в активном карантине")
    print("Проверка записана. Карточка доступна для следующего выпуска.")


if __name__ == "__main__":
    main()
