"""QuietFeed commands v1. Перевод текста в проверенный план без выполнения кода."""

import argparse
import json
import shlex
from datetime import UTC, datetime
from pathlib import Path

from pydantic import Field, TypeAdapter, ValidationError, field_validator

from core.config import Settings
from core.lab import LabSettings
from core.preferences import Condition, DeveloperOptions, Preferences, Source
from core.storage import Storage
from schemas import Contract, Link, safe_text


class Program(Contract):
    program: str = Field(min_length=1, max_length=60000)
    apply: bool = False

    @field_validator("program")
    @classmethod
    def clean_program(cls, value):
        safe_text(value)
        return value


COMMANDS = {
    "mode": "daily | minimal | vacation | focus | family | weekly | quiet | custom",
    "limit": "1…7",
    "lab": "on | off (экспериментальный фильтр)",
    "lab-settings": "JSON LabSettings",
    "balance": "off | calm | positive | constructive | mixed",
    "balance-after": "1…3",
    "evening": "1…23 | off",
    "threshold": "0…10",
    "impact": "0…10",
    "city": "название",
    "profession": "профессия",
    "timezone": "Europe/Moscow",
    "topic": "добавить тему",
    "forget": "убрать тему",
    "focus": "тема режима",
    "week": "0…6",
    "until": "YYYY-MM-DD | off",
    "protect": "isolated | guarded | local",
    "source": "URL Название",
    "document": "URL Название",
    "service": "URL Название",
    "favorite": "URL",
    "remove": "URL",
    "block": "исключить по слову",
    "boost": "повысить приоритет слова",
    "prompt": "редакционная инструкция",
    "when": 'title contains "слово" then drop | quarantine | boost',
    "rules": "clear",
    "profile": "JSON UserProfile",
    "sources": "JSON Source[]",
    "topics": "JSON string[]",
    "focus-list": "JSON string[]",
    "filters": "JSON DeveloperOptions",
}
PRIVILEGED = {"block", "boost", "prompt", "filters", "when", "rules"}


def compile_program(
    program: str, prefs: Preferences, dev: DeveloperOptions, privileged: bool = False
):
    if len(program) > 60000:
        raise ValueError("Слишком длинная программа")
    safe_text(program)
    data = prefs.model_dump(mode="json")
    options = dev.model_dump()
    count = 0
    for line_no, line in enumerate(program.split("\n"), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        count += 1
        word, _, arg = line.partition(" ")
        cmd = word[1:]
        arg = arg.strip()
        try:
            if count > 200 or not word.startswith("/") or cmd not in COMMANDS or not arg:
                raise ValueError("Нужна команда из справочника и её аргумент")
            if cmd in PRIVILEGED and not privileged:
                raise ValueError("Команда доступна только в разделе разработчика")
            p = data["profile"]
            if cmd in {"city", "profession", "timezone"}:
                p[cmd] = arg
            elif cmd in {"mode", "protect"}:
                data["protection" if cmd == "protect" else "mode"] = arg
            elif cmd == "lab":
                if arg not in ("on", "off"):
                    raise ValueError("Допустимо только /lab on или /lab off")
                data["lab"]["enabled"] = arg == "on"
            elif cmd == "lab-settings":
                data["lab"] = LabSettings.model_validate_json(arg).model_dump()
            elif cmd == "balance":
                data["balance"] = arg
            elif cmd == "balance-after":
                data["balance_after"] = int(arg)
            elif cmd in {"limit", "threshold"}:
                p["daily_limit" if cmd == "limit" else "anxiety_threshold"] = int(arg)
            elif cmd in {"impact", "week"}:
                data["min_impact" if cmd == "impact" else "weekly_day"] = int(arg)
            elif cmd == "evening":
                p["evening_hour"] = None if arg == "off" else int(arg)
            elif cmd == "until":
                data["quiet_until"] = None if arg == "off" else arg
            elif cmd in {"topic", "focus", "forget"}:
                if cmd == "forget":
                    p["interests"] = [v for v in p["interests"] if v != arg]
                    data["focus_topics"] = [v for v in data["focus_topics"] if v != arg]
                else:
                    if arg not in p["interests"]:
                        p["interests"].append(arg)
                    if cmd == "focus" and arg not in data["focus_topics"]:
                        data["focus_topics"].append(arg)
            elif cmd in {"source", "document", "service", "remove", "favorite"}:
                url, _, name = arg.partition(" ")
                link = TypeAdapter(Link).validate_python(url)
                old = next((s for s in data["sources"] if s["url"] == str(link)), None)
                if cmd == "remove":
                    if old:
                        data["sources"].remove(old)
                elif cmd == "favorite":
                    if not old or old["kind"] == "service":
                        raise ValueError("Сначала добавьте источник")
                    old.update(favorite=True, enabled=True)
                elif not old:
                    source = Source(
                        name=name or link.host, url=link, kind="news" if cmd == "source" else cmd
                    )
                    data["sources"].append(source.model_dump(mode="json"))
            elif cmd in {"block", "boost"}:
                target = options["blocked" if cmd == "block" else "boost"]
                if arg not in target:
                    target.append(arg)
            elif cmd == "prompt":
                options["prompt"] = "" if arg == "off" else arg
            elif cmd == "when":
                parts = shlex.split(arg)
                if len(parts) != 5 or parts[3] != "then":
                    raise ValueError('Пример /when title contains "Реклама" then drop')
                rule = Condition(
                    field=parts[0], op=parts[1], value=parts[2], effect=parts[4]
                ).model_dump()
                if rule not in options["rules"]:
                    options["rules"].append(rule)
            elif cmd == "rules":
                if arg != "clear":
                    raise ValueError("Допустимо только /rules clear")
                options["rules"] = []
            elif cmd == "profile":
                data["profile"] = (
                    type(prefs.profile).model_validate_json(arg).model_dump(mode="json")
                )
            elif cmd == "sources":
                data["sources"] = [
                    s.model_dump(mode="json") for s in TypeAdapter(list[Source]).validate_json(arg)
                ]
            elif cmd == "filters":
                options = DeveloperOptions.model_validate_json(arg).model_dump()
            elif cmd in {"topics", "focus-list"}:
                target = TypeAdapter(list[str]).validate_json(arg, strict=True)
                if cmd == "topics":
                    p["interests"] = target
                else:
                    data["focus_topics"] = target
        except (ValueError, TypeError, KeyError, RecursionError) as exc:
            detail = (
                str(exc)
                if str(exc).startswith(
                    (
                        "Нужна команда",
                        "Команда доступна",
                        "Сначала добавьте",
                        "Пример /when",
                        "Допустимо только",
                    )
                )
                else "Проверьте тип и формат значения"
            )
            raise ValueError(f"Строка {line_no}. {detail[:180]}") from exc
    if not count:
        raise ValueError("Программа пуста")
    return Preferences.model_validate(data), DeveloperOptions.model_validate(options)


def save_plan(store: Storage, prefs: Preferences, dev: DeveloperOptions | None, now: datetime):
    with store.transaction(now) as db:
        for name, model in [("preferences", prefs), ("developer", dev)]:
            if model is not None:
                db.execute(
                    "INSERT OR REPLACE INTO options(name,payload) VALUES(?,?)",
                    (name, model.model_dump_json()),
                )
                store.event(db, name + ".changed", now)


def main():
    parser = argparse.ArgumentParser(description="Проверить или применить программу QuietFeed")
    parser.add_argument("file", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    settings = Settings.from_env()
    store = Storage(settings.data_dir)
    prefs = store.option("preferences")
    initial = (
        Preferences.model_validate(prefs)
        if prefs
        else Preferences(profile=settings.profile(), protection=settings.protection)
    )
    dev = DeveloperOptions.model_validate(store.option("developer") or {})
    try:
        with args.file.open("rb") as file:
            body = file.read(65537)
        if len(body) > 65536:
            raise ValueError("Файл больше 64 КиБ")
        job = Program(program=body.decode("utf-8-sig"), apply=args.apply)
        result, options = compile_program(job.program, initial, dev, True)
    except ValidationError:
        parser.error("Проверьте значения и сочетание настроек")
    except (ValueError, OSError) as exc:
        parser.error(str(exc)[:230])
    if args.apply:
        save_plan(store, result, options, datetime.now(UTC))
    print(
        json.dumps(
            {
                "applied": args.apply,
                "mode": result.mode,
                "lab": result.lab.enabled,
                "balance": result.balance,
                "balance_after": result.balance_after,
                "sources": len(result.sources),
                "topics": len(result.profile.interests),
                "protection": result.protection,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
