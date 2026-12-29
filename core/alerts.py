"""Отдельный контур срочных оповещений. Обычная публикация не может повысить свой статус."""

import json
import re
import secrets
from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
from typing import Literal, Self

from fastapi import Depends, HTTPException, Request
from publicsuffixlist import PublicSuffixList
from pydantic import AwareDatetime, field_validator, model_validator

from core.protection import suspicious
from core.storage import Storage
from schemas import Contract, Link, Sentence, ShortText

SUFFIXES = PublicSuffixList(accept_unknown=False, only_icann=True)
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}")


def publisher(host: str) -> str | None:
    if not HOST.fullmatch(host) or len(host) > 253:
        return None
    return SUFFIXES.privatesuffix(host)


def authorized_issuers(config, node_token: str) -> set[str]:
    token = config.qf_alert_token.get_secret_value()
    if len(token) < 32 or secrets.compare_digest(token.encode(), node_token.encode()):
        return set()
    hosts = {s.strip().lower() for s in config.qf_alert_issuers.split(",") if s.strip()}
    domains = {publisher(host) for host in hosts}
    return hosts if None not in domains and len(domains) >= 2 else set()


DDL = """
CREATE TABLE IF NOT EXISTS alerts (
    id TEXT PRIMARY KEY, payload TEXT NOT NULL, expires REAL NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('pending','active','cancelled')),
    confirmed TEXT, created REAL NOT NULL
);
"""


class AlertProposal(Contract):
    category: Literal["fire", "disaster", "evacuation", "public_danger"]
    area: ShortText
    fact: Sentence
    primary: Link
    corroboration: Link
    expires_at: AwareDatetime

    @field_validator("expires_at", mode="before")
    @classmethod
    def date(cls, value):
        return datetime.fromisoformat(value) if isinstance(value, str) else value

    @model_validator(mode="after")
    def check(self) -> Self:
        domains = set()
        for url in (self.primary, self.corroboration):
            domain = publisher(url.host or "")
            if url.scheme != "https" or url.port != 443 or not domain:
                raise ValueError("Нужны две публичные HTTPS-ссылки")
            domains.add(domain)
        if len(domains) != 2:
            raise ValueError("Поддомены одного сайта считаются одним источником")
        self.expires_at = self.expires_at.astimezone(UTC)
        if any(
            suspicious(s) or re.search(r"(?i)https?://|www\.|[<>]", s)
            for s in (self.fact, self.area)
        ):
            raise ValueError("Оповещение должно содержать только место и факт")
        return self


class Verification(Contract):
    checked_both_sources: bool


class Bell:
    def __init__(self, store: Storage):
        self.store = store
        with closing(store.connect()) as db:
            db.executescript(DDL)

    def list(self, now: datetime, state: str = "active") -> list[dict]:
        with closing(self.store.connect()) as db:
            rows = db.execute(
                "SELECT id,payload,confirmed FROM alerts WHERE state=? AND expires>? ORDER BY created DESC",
                (state, now.timestamp()),
            )
            return [dict(id=key, confirmed_by=who, **json.loads(body)) for key, body, who in rows]

    def submit(self, proposal: AlertProposal, now: datetime, verified: bool = False):
        expiry = proposal.expires_at.timestamp()
        if not 0 < expiry - now.timestamp() <= 86400:
            raise HTTPException(422, "Срок оповещения должен быть в пределах следующих 24 часов")
        payload = proposal.model_dump_json()
        key = sha256(payload.encode()).hexdigest()[:32]
        state = "active" if verified else "pending"
        with self.store.transaction(now) as db:
            db.execute("DELETE FROM alerts WHERE expires<=?", (now.timestamp(),))
            existing = db.execute("SELECT state FROM alerts WHERE id=?", (key,)).fetchone()
            if existing and (existing[0] != "pending" or not verified):
                return {"id": key, "status": existing[0]}
            if (
                not verified
                and db.execute("SELECT count(*) FROM alerts WHERE state='pending'").fetchone()[0]
                >= 50
            ):
                raise HTTPException(429, "Очередь проверки заполнена")
            db.execute(
                "INSERT OR REPLACE INTO alerts VALUES(?,?,?,?,?,?)",
                (key, payload, expiry, state, "provider" if verified else None, now.timestamp()),
            )
            self.store.event(db, "alert.published" if verified else "alert.proposed", now, key)
        return {"id": key, "status": state}

    def transition(self, key: str, now: datetime, publish: bool, provider=False):
        with self.store.transaction(now) as db:
            row = db.execute(
                "SELECT state,confirmed FROM alerts WHERE id=? AND expires>?",
                (key, now.timestamp()),
            ).fetchone()
            if not row or (provider and row[1] != "provider"):
                raise HTTPException(404, "Оповещение не найдено или срок истёк")
            if row[0] == "cancelled" or (publish and row[0] != "pending"):
                raise HTTPException(409, "Статус оповещения уже изменился")
            state = "active" if publish else "cancelled"
            db.execute(
                "UPDATE alerts SET state=?,confirmed=? WHERE id=?",
                (state, "operator" if publish else row[1], key),
            )
            self.store.event(db, "alert.published" if publish else "alert.cancelled", now, key)
        return {"id": key, "status": state}


def register_alerts(app, authorized, reader, developer):
    def trusted(request: Request):
        config = app.state.config
        token = config.qf_alert_token.get_secret_value()
        if not authorized_issuers(config, app.state.token) or not secrets.compare_digest(
            request.headers.get("authorization", "").encode(), f"Bearer {token}".encode()
        ):
            raise HTTPException(403, "Нужна авторизация отдельной службы оповещений")
        return app.state.pipeline

    @app.get("/alerts", dependencies=[Depends(authorized)])
    @app.get("/reader/alerts", dependencies=[Depends(reader)])
    def alerts():
        return {"alerts": app.state.bell.list(app.state.pipeline.clock())}

    @app.post("/alerts", dependencies=[Depends(authorized)])
    def propose(proposal: AlertProposal):
        return app.state.bell.submit(proposal, app.state.pipeline.clock())

    @app.post("/alerts/verified", dependencies=[Depends(trusted)])
    def issue(proposal: AlertProposal):
        permitted = authorized_issuers(app.state.config, app.state.token)
        if not {proposal.primary.host, proposal.corroboration.host}.issubset(permitted):
            raise HTTPException(403, "Оба издателя должны быть настроены владельцем")
        return app.state.bell.submit(proposal, app.state.pipeline.clock(), verified=True)

    @app.delete("/alerts/verified/{key}", dependencies=[Depends(trusted)])
    def withdraw(key: str):
        return app.state.bell.transition(key, app.state.pipeline.clock(), False, provider=True)

    @app.get("/dev/alerts", dependencies=[Depends(developer)])
    def review():
        bell, now = app.state.bell, app.state.pipeline.clock()
        return {"pending": bell.list(now, "pending"), "active": bell.list(now)}

    @app.post("/dev/alerts/{key}/confirm", dependencies=[Depends(developer)])
    def confirm(key: str, verification: Verification):
        if not verification.checked_both_sources:
            raise HTTPException(422, "Сначала проверьте оба сообщения")
        return app.state.bell.transition(key, app.state.pipeline.clock(), True)

    @app.delete("/dev/alerts/{key}", dependencies=[Depends(developer)])
    def cancel(key: str):
        return app.state.bell.transition(key, app.state.pipeline.clock(), False)
