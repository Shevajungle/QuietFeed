"""Один выпуск и независимый канал подтверждённых оповещений."""

import argparse
import os
import sys
import textwrap
from datetime import date
from pathlib import Path

import httpx

EDITIONS = {"daily": "Утренняя газета", "morning": "Утренний выпуск", "evening": "Вечерний выпуск"}
STATUSES = {
    "draft": "проект",
    "adopted": "принят",
    "signed": "подписан",
    "published": "опубликован",
    "in_force": "вступил в силу",
    "repealed": "утратил силу",
    "rejected": "отклонён",
    "unknown": "статус неизвестен",
}
LABELS = {
    "fear": "запугивание",
    "pressure": "давление",
    "clickbait": "кликбейт",
    "urgency": "срочность",
    "opinion": "оценочное суждение",
}
GOODBYE = "На сегодня всё. Пора закрыть экран и жить реальную жизнь."


def line(text: str, prefix="   ") -> str:
    return textwrap.fill(text, width=78, initial_indent=prefix, subsequent_indent="   ")


def render(digest: dict) -> str:
    if digest["protocol_version"] != "1.0":
        raise ValueError("Неподдерживаемая версия протокола")
    day = date.fromisoformat(digest["day"]).strftime("%d.%m.%Y")
    rows = [f"ТИХАЯ ЛЕНТА   /   {EDITIONS[digest['edition']]}   /   {day}"]
    if not digest["cards"]:
        rows += ["", "Для этого выпуска нет новых карточек."]
    for number, card in enumerate(digest["cards"], 1):
        rows += ["", line(card["fact"], f"{number}. ")]
        details = f"   Личное влияние {card['impact_score']}/10"
        if card["kind"] == "document":
            details += f"  ·  Документ — {STATUSES[card['document_status']]}"
        rows.append(details)
        if card["manipulations"]:
            rows.append(
                line(
                    "Приёмы в оригинале — "
                    + ", ".join(LABELS[label] for label in card["manipulations"])
                )
            )
        rows.append(line("Вне вашего контроля — " + card["outside_control"]))
        rows.append("   Что вы можете сделать прямо сейчас")
        rows.extend(line(action, "   • ") for action in card["actions"])
        rows.append(f"   Первоисточник — {card['source_url']}")
        if card.get("confirmation_url"):
            rows.append(f"   Подтверждение — {card['confirmation_url']}")
    rows += [
        "",
        GOODBYE
        if digest["edition"] != "morning"
        else "Выпуск прочитан. Пора закрыть экран и жить реальную жизнь.",
    ]
    return "\n".join(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Прочитать текущий выпуск QuietFeed")
    parser.add_argument(
        "--alerts-only", action="store_true", help="Проверить оповещения без открытия выпуска"
    )
    parser.add_argument("--api", default=os.getenv("QUIETFEED_URL", "http://127.0.0.1:8000"))
    args = parser.parse_args()
    token = (
        os.getenv("QUIETFEED_TOKEN")
        or Path(os.getenv("DATA_DIR", "data"), "api.token").read_text(encoding="ascii").strip()
    )
    with httpx.Client(
        base_url=args.api.rstrip("/"),
        timeout=15,
        trust_env=False,
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        response = client.get("/alerts")
        if response.status_code != 404 or args.alerts_only:
            alerts = response.raise_for_status().json()["alerts"]
            for row in alerts:
                print(
                    f"[!] {row['area']} · до {row['expires_at']}",
                    line(row["fact"]),
                    row["primary"],
                    row["corroboration"],
                    sep="\n",
                    end="\n\n",
                )
            if args.alerts_only and not alerts:
                print("Активных оповещений нет.")
        if not args.alerts_only:
            print(render(client.get("/digest").raise_for_status().json()))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, httpx.HTTPError) as exc:
        sys.exit(f"Выпуск недоступен. {exc}")
