"""Scoped local .qf templates and an explicit review → apply flow."""

import json
import secrets
from collections import OrderedDict
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, JsonValue, ValidationError, field_validator

from core.language import compile_program, save_plan
from core.pipeline import Pipeline
from schemas import Contract, ItemId, safe_text

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
BUILTINS = {
    "short": "До трёх карточек",
    "constructive": "Практическая помощь",
    "culture": "Культура и спокойные темы",
    "lab": "Фильтр без нейросетей · эксперимент",
}
LIMIT = 12


class ProgramText(Contract):
    program: str = Field(min_length=1, max_length=60000)

    @field_validator("program")
    @classmethod
    def validate_text(cls, value):
        safe_text(value)
        if len(value.encode("utf-8")) > 65536:
            raise ValueError("Файл больше 64 КиБ")
        return value


class NamedProgram(ProgramText):
    name: str = Field(min_length=1, max_length=60)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value):
        name = safe_text(value)
        if not name:
            raise ValueError("Нужно название")
        return name


class Template(NamedProgram):
    id: str
    builtin: bool


class Library(Contract):
    templates: list[Template]
    limit: int = LIMIT


class Change(Contract):
    field: str
    before: JsonValue
    after: JsonValue


class Preview(Contract):
    review_id: ItemId
    changes: list[Change]
    warnings: list[str]


class ApplyProgram(ProgramText):
    review_id: ItemId
    consent: bool = Field(json_schema_extra={"const": True})

    @field_validator("consent")
    @classmethod
    def accepted(cls, value):
        if not value:
            raise ValueError("Сначала подтвердите изменения")
        return value


class ProgramSaved(Contract):
    applied: Literal[True] = True


def diff(old, new, old_dev=None, new_dev=None):
    changes = []

    def compare(a, b, prefix=""):
        for field, value in a.items():
            path = prefix + field
            if value == b[field]:
                continue
            if isinstance(value, dict):
                compare(value, b[field], path + ".")
            else:
                changes.append(Change(field=path, before=value, after=b[field]))

    compare(old.model_dump(mode="json"), new.model_dump(mode="json"))
    if old_dev is not None:
        compare(old_dev.model_dump(), new_dev.model_dump(), "developer.")
    return changes


def warnings(changes, prefs):
    fields = {entry.field for entry in changes}
    notes = []
    if prefs.lab.enabled and any(key.startswith("lab.") for key in fields):
        notes.append(
            "Эксперимент может ошибочно исключить призыв к вовлечению или изменить порядок при равном приоритете. Он не проверяет достоверность."
        )
    if "sources" in fields:
        notes.append(
            "Меняются источники или закладки. Проверьте адреса и адаптеры. При сборе узел обратится к включённым источникам."
        )
    if prefs.protection != "local" and fields:
        notes.append("При обработке материалов разрешены настроенные сетевые фильтры и расширения.")
    if prefs.protection == "guarded" and fields:
        notes.append("Пересказ разрешает передачу профиля настроенному движку.")
    if any(field.startswith("developer.") for field in fields):
        notes.append("Меняются правила или промпт. Проверьте исключения и инструкции для модели.")
    if "mode" in fields and prefs.mode == "quiet":
        notes.append(
            "Обычные выпуски и сбор приостанавливаются. Проверенные оповещения продолжат работать."
        )
    return notes


def register_programs(app, prefix: str, auth: Callable, lock, check_adapters, reader_prefs):
    privileged = prefix == "/dev"
    name = "library." + prefix[1:]
    router = APIRouter(prefix=prefix + "/programs")
    dependency = Depends(auth)
    # Only a short-lived in-memory reference to reviewed inputs. No program text in the log.
    pending = OrderedDict()

    def saved(p):
        return (p.store.option(name) or {}).get("templates", [])

    @router.get("")
    def list_programs(p: Pipeline = dependency) -> Library:
        builtins = dict(BUILTINS)
        if privileged:
            builtins["review"] = "Проверка проектов документов"
        result = [
            Template(
                id=slug,
                name=title,
                builtin=True,
                program=(EXAMPLES / (slug + ".qf")).read_text(encoding="utf-8"),
            )
            for slug, title in builtins.items()
        ]
        result.extend(Template.model_validate(row) for row in saved(p))
        return Library(templates=result)

    def plan(job, p):
        old = reader_prefs(p)
        dev = p.developer()
        try:
            prefs, options = compile_program(job.program, old, dev, privileged)
            check_adapters(p, prefs)
        except ValidationError as exc:
            raise HTTPException(
                422, "Проверьте сочетание настроек, лимиты и типы значений."
            ) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)[:220]) from exc
        changes = diff(old, prefs, dev if privileged else None, options)
        notes = warnings(changes, prefs)
        data = [
            prefix,
            job.program,
            old.model_dump(mode="json"),
            dev.model_dump() if privileged else None,
            prefs.model_dump(mode="json"),
            options.model_dump() if privileged else None,
        ]
        signature = sha256(json.dumps(data, sort_keys=True).encode()).digest()
        return prefs, options, changes, notes, signature

    def exclusive():
        if not lock.acquire(blocking=False):
            raise HTTPException(409, "Дождитесь окончания сбора или сохранения.")
        try:
            yield
        finally:
            lock.release()

    write = [dependency, Depends(exclusive)]

    @router.post("/preview", dependencies=write)
    def preview(job: ProgramText, p: Pipeline = dependency) -> Preview:
        _, _, changes, notes, key = plan(job, p)
        ref = uuid4().hex
        pending[ref] = (key, p.clock().timestamp())
        while len(pending) > 32:
            pending.popitem(last=False)
        return Preview(review_id=ref, changes=changes, warnings=notes)

    @router.post("/apply", dependencies=write)
    def apply(job: ApplyProgram, p: Pipeline = dependency) -> ProgramSaved:
        review = pending.pop(job.review_id, None)
        prefs, options, _, _, key = plan(job, p)
        if (
            not review
            or p.clock().timestamp() - review[1] >= 900
            or not secrets.compare_digest(review[0], key)
        ):
            raise HTTPException(
                409, "Изменился текст, настройки или истёк срок проверки. Проверьте ещё раз."
            )
        save_plan(p.store, prefs, options if privileged else None, p.clock())
        return ProgramSaved()

    @router.post("", status_code=201, dependencies=write)
    def add(job: NamedProgram, p: Pipeline = dependency) -> Template:
        plan(job, p)
        rows = saved(p)
        if len(rows) >= LIMIT:
            raise HTTPException(409, "Сохранено 12 программ. Удалите одну и повторите.")
        if any(row["name"].casefold() == job.name.casefold() for row in rows):
            raise HTTPException(409, "Такое название уже есть в вашей библиотеке.")
        template = Template(**job.model_dump(), id=uuid4().hex, builtin=False)
        p.store.save(name, {"templates": [*rows, template.model_dump()]}, p.clock())
        return template

    @router.delete("/{ref}", dependencies=write)
    def remove(ref: Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")], p: Pipeline = dependency):
        rows = saved(p)
        new = [row for row in rows if row["id"] != ref]
        if len(rows) == len(new):
            raise HTTPException(404, "Программа не найдена")
        p.store.save(name, {"templates": new}, p.clock())
        return {"deleted": True}

    app.include_router(router)
