"""Интерфейс владельца узла и раздельные права для чтения и разработки."""

import logging
import secrets
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from zoneinfo import ZoneInfo

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from core import feeds
from core.alerts import authorized_issuers, register_alerts
from core.contracts import extension_protocol
from core.decisions import DecisionWindow, Explanation, Lookup
from core.engines import SELECTOR, SYSTEM, EngineError
from core.language import COMMANDS, Program, compile_program, save_plan
from core.library import register_programs
from core.pipeline import Pipeline
from core.preferences import CATALOG, TOPICS, DeveloperOptions, Preferences, Source
from core.rules import extract
from plugins.ingestors.rss_laws_parser import convert, entries
from schemas import ItemId, RawItem, UserProfile

ROOT = Path(__file__).resolve().parent.parent
LOG = logging.getLogger(__name__)


def preview():
    profile = UserProfile(
        city="Казань",
        profession="преподаватель",
        interests=["библиотека", "транспорт", "образование"],
        anxiety_threshold=5,
    )
    sample = entries((ROOT / "examples/bulletin.xml").read_bytes())
    cards = []
    for row in sample[:3]:
        item = RawItem.model_validate(convert(row, "", "document"))
        analysis = extract(item, profile)
        if analysis:
            cards.append(
                dict(
                    **analysis.model_dump(),
                    source_url=str(item.source_url),
                    kind="document",
                    document_status=item.document_status,
                )
            )
    return {"edition": "daily", "cards": cards}


class Collection:
    def __init__(self):
        self.lock = Lock()
        self.progress = 0

    @staticmethod
    def load(p: Pipeline, source: Source, prefs: Preferences):
        try:
            if source.adapter:
                if prefs.protection == "local":
                    return [], "Включена локальная обработка"
                return p.extensions.fetch(source)[:5], None
            return feeds.fetch(source), None
        except EngineError:
            return [], "Адаптер не ответил"
        except Exception:
            return [], "Проверьте адрес и наличие RSS, Atom или JSON Feed"

    def run(self, p: Pipeline, prefs: Preferences, issue: bool):
        reports = []
        try:
            sources = [s for s in prefs.sources if s.enabled and s.kind != "service"]
            sources.sort(key=lambda s: not s.favorite)
            with ThreadPoolExecutor(max_workers=4) as pool:
                loaded = pool.map(lambda s: self.load(p, s, prefs), sources)
                for source, (items, error) in zip(sources, loaded, strict=True):
                    accepted = 0
                    for item in items:
                        try:
                            result = p.ingest(item, feed=str(source.url))
                            accepted += int(result.status == "accepted")
                        except EngineError:
                            error = "Фильтр не смог обработать запись"
                            break
                    reports.append({"name": source.name, "accepted": accepted, "error": error})
                    self.progress += 1
            if issue:
                p.store.issue(
                    prefs,
                    p.clock(),
                    allow_empty=bool(reports and any(not r["error"] for r in reports)),
                )
            p.store.save("collection", {"at": p.clock().isoformat(), "sources": reports}, p.clock())
        except Exception:
            LOG.exception("Сбор прерван")
            p.store.save(
                "collection",
                {"at": p.clock().isoformat(), "sources": reports, "failed": True},
                p.clock(),
            )
        finally:
            self.lock.release()


def register(app: FastAPI, authorized):
    collection = Collection()
    session = secrets.token_urlsafe(32)
    acknowledged = secrets.token_urlsafe(32)
    app.mount("/static", StaticFiles(directory=ROOT / "web"), name="static")

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(ROOT / "web/index.html")

    @app.get("/programs", include_in_schema=False)
    def programs_page():
        return FileResponse(ROOT / "web/programs.html")

    @app.get("/developer", include_in_schema=False)
    def developers():
        return FileResponse(ROOT / "web/developer.html")

    def local(request: Request):
        host = request.url.hostname
        if host not in {"localhost", "127.0.0.1", "::1"}:
            raise HTTPException(403, "Откройте ленту через localhost")
        if not app.state.config.ui_loopback_proxy and (
            not request.client or request.client.host not in {"127.0.0.1", "::1"}
        ):
            raise HTTPException(403, "Только локальный интерфейс")
        if request.headers.get("x-quietfeed") != "reader":
            raise HTTPException(403, "Неизвестный клиент")
        origin = request.headers.get("origin")
        if (
            origin or request.method != "GET"
        ) and origin != f"{request.url.scheme}://{request.url.netloc}":
            raise HTTPException(403, "Недопустимый источник запроса")
        if request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
            raise HTTPException(403, "Требуется исходное окно приложения")

    # Cookies are shared across ports. Keep parallel local versions signed in independently.
    def cookie_name(request: Request, name: str):
        port = request.url.port
        return name if port in {None, 8000} else f"{name}_{port}"

    @app.post("/reader/session", dependencies=[Depends(local)])
    def begin(request: Request, response: Response):
        response.set_cookie(
            cookie_name(request, "qf_reader"),
            session,
            httponly=True,
            secure=request.url.scheme == "https",
            path="/reader",
            samesite="strict",
        )
        return {"ok": True}

    def reader(request: Request):
        local(request)
        if not secrets.compare_digest(
            request.cookies.get(cookie_name(request, "qf_reader"), "").encode(), session.encode()
        ):
            raise HTTPException(401, "Обновите страницу для входа")
        return app.state.pipeline

    @app.post("/reader/developer/confirm", dependencies=[Depends(reader)])
    def acknowledge(request: Request, response: Response):
        response.set_cookie(
            cookie_name(request, "qf_ack"),
            acknowledged,
            httponly=True,
            secure=request.url.scheme == "https",
            samesite="strict",
            path="/dev",
            max_age=1800,
        )
        return {"ok": True}

    def developer(request: Request):
        local(request)
        if not secrets.compare_digest(
            request.cookies.get(cookie_name(request, "qf_ack"), "").encode(),
            acknowledged.encode(),
        ):
            raise HTTPException(403, "Сначала прочитайте предупреждение")
        return app.state.pipeline

    as_reader, as_dev, as_plugin = Depends(reader), Depends(developer), Depends(authorized)
    register_alerts(app, authorized, reader, developer)

    def status(p: Pipeline, prefs: Preferences):
        now = p.clock()
        reason, digest = p.store.peek(prefs, now)
        return {
            "paused": reason,
            "issued": bool(digest),
            "busy": collection.lock.locked(),
            "progress": collection.progress,
            "date": now.astimezone(ZoneInfo(prefs.profile.timezone)).date(),
            "digest": digest,
            "lab_routes": p.store.lab_routes(digest, now),
            "report": p.store.option("collection"),
        }

    def visible_preferences(p):
        prefs = p.preferences()
        if not p.store.option("preferences") and (
            prefs.profile.city,
            prefs.profile.profession,
            prefs.profile.interests,
        ) == (
            "Казань",
            "преподаватель",
            ["транспорт", "библиотека", "образование"],
        ):
            prefs.profile = prefs.profile.model_copy(
                update={"city": "—", "profession": "—", "interests": []}
            )
        return prefs

    @app.get("/reader/state")
    def state(p: Pipeline = as_reader):
        prefs = visible_preferences(p)
        onboarded = bool(p.store.option("preferences"))
        values = prefs.model_dump(mode="json")
        return {
            "configured": onboarded,
            "prefs": values,
            "topics": TOPICS,
            "catalog": CATALOG,
            "adapters": [h.name for h in p.extensions.handles("source.fetch")],
            "engine": p.analyzer.settings.engine,
            "hooks": bool(p.extensions.hooks),
            "automatic_alerts": bool(authorized_issuers(app.state.config, app.state.token)),
            "preview": preview(),
            **status(p, prefs),
        }

    @app.get("/reader/status")
    def current(p: Pipeline = as_reader):
        return status(p, p.preferences())

    @app.get("/digest/status")
    def digest_status(p: Pipeline = as_plugin):
        result = status(p, p.preferences())
        return {key: result[key] for key in ("paused", "issued", "date", "busy")}

    def check_adapters(p: Pipeline, prefs: Preferences):
        if prefs.protection == "local":
            return
        known = {h.name for h in p.extensions.handles("source.fetch")}
        if any(s.enabled and s.adapter and s.adapter not in known for s in prefs.sources):
            raise HTTPException(422, "Адаптер источника не найден")

    for prefix, auth in [("/reader", reader), ("/dev", developer)]:
        register_programs(app, prefix, auth, collection.lock, check_adapters, visible_preferences)

    @app.put("/reader/preferences")
    def save(prefs: Preferences, p: Pipeline = as_reader):
        if not collection.lock.acquire(blocking=False):
            raise HTTPException(409, "Подождите окончания сбора")
        try:
            check_adapters(p, prefs)
            current = p.preferences()
            for field in ("balance", "balance_after", "lab"):
                if field not in prefs.model_fields_set:
                    setattr(prefs, field, getattr(current, field))
            p.store.save("preferences", prefs.model_dump(mode="json"), p.clock())
            return {"saved": True}
        finally:
            collection.lock.release()

    def execute(job: Program, p: Pipeline, privileged: bool):
        if not collection.lock.acquire(blocking=False):
            raise HTTPException(409, "Подождите окончания сбора")
        try:
            prefs, options = compile_program(
                job.program, p.preferences(), p.developer(), privileged
            )
            check_adapters(p, prefs)
            if job.apply:
                save_plan(p.store, prefs, options if privileged else None, p.clock())
            return {
                "applied": job.apply,
                "preferences": prefs,
                "options": options if privileged else None,
            }
        except ValueError as exc:
            raise HTTPException(
                422, "Проверьте параметры. " + str(exc).split(" [type=")[0][:230]
            ) from exc
        finally:
            collection.lock.release()

    @app.post("/reader/commands")
    def reader_commands(job: Program, p: Pipeline = as_reader):
        return execute(job, p, False)

    @app.post("/dev/commands")
    def developer_commands(job: Program, p: Pipeline = as_dev):
        return execute(job, p, True)

    def schedule(p: Pipeline, tasks: BackgroundTasks, issue: bool):
        if not collection.lock.acquire(blocking=False):
            raise HTTPException(409, "Выпуск уже собирается")
        try:
            prefs = p.preferences()
            reason, existing = p.store.peek(prefs, p.clock())
            if reason == "quiet" or (issue and (existing or reason)):
                collection.lock.release()
                return {"started": False}
            collection.progress = 0
            tasks.add_task(collection.run, p, prefs, issue)
            return {"started": True}
        except Exception:
            collection.lock.release()
            raise

    @app.post("/reader/collect")
    def collect(tasks: BackgroundTasks, p: Pipeline = as_reader):
        return schedule(p, tasks, True)

    @app.post("/sources/sync")
    def sync(tasks: BackgroundTasks, p: Pipeline = as_plugin):
        return schedule(p, tasks, False)

    @app.get("/extensions/protocol")
    def contracts():
        return extension_protocol()

    @app.get("/events")
    def events(after: int = 0, p: Pipeline = as_plugin):
        return {"events": p.store.events(max(0, min(after, 2**63 - 1)), p.clock())}

    @app.get("/reader/decisions")
    def recent(p: Pipeline = as_reader) -> DecisionWindow:
        return p.store.history(p.clock())

    @app.post("/reader/decisions/lookup")
    def lookup(query: Lookup, p: Pipeline = as_reader) -> DecisionWindow:
        return p.store.history(p.clock(), url=query.source_url)

    def explain(ref: str, p: Pipeline):
        rows = p.store.history(p.clock(), decision_id=ref).decisions
        if not rows:
            raise HTTPException(404, "Объяснение не сохранилось или срок хранения истёк.")
        return rows[0]

    @app.get("/reader/decisions/{ref}")
    def reader_explanation(ref: ItemId, p: Pipeline = as_reader) -> Explanation:
        return explain(ref, p)

    @app.get("/decisions/{ref}")
    def plugin_explanation(ref: ItemId, p: Pipeline = as_plugin) -> Explanation:
        return explain(ref, p)

    @app.get("/dev/config")
    def developer_state(p: Pipeline = as_dev):
        prefs = p.preferences()
        return {
            "options": p.developer(),
            "base": SELECTOR if prefs.protection == "isolated" else SYSTEM,
            "engine": p.analyzer.settings.engine,
            "protection": prefs.protection,
            "commands": COMMANDS,
            "hooks": [{"stage": h.stage, "name": h.name} for h in p.extensions.hooks],
        }

    @app.put("/dev/config")
    def update_developer(options: DeveloperOptions, p: Pipeline = as_dev):
        if not collection.lock.acquire(blocking=False):
            raise HTTPException(409, "Подождите окончания сбора")
        try:
            p.store.save("developer", options.model_dump(), p.clock())
            return {"saved": True}
        finally:
            collection.lock.release()
