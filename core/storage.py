import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import HttpUrl

from core import decisions
from core.balance import Candidate, Hint, arrange
from core.decisions import Explanation
from core.preferences import Preferences
from schemas import CalmCard, Digest, Receipt

DAY = 86400
QUEUE_TTL = 2 * DAY
DEDUP_TTL = 30 * DAY

DDL = """
CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY,
    link_hash TEXT UNIQUE NOT NULL,
    title_hash TEXT UNIQUE NOT NULL,
    created REAL NOT NULL,
    score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 10),
    state TEXT NOT NULL CHECK (state IN ('ready', 'quarantine', 'spent')),
    card TEXT
);
CREATE INDEX IF NOT EXISTS candidates ON items(state, score DESC, created DESC);
CREATE INDEX IF NOT EXISTS expiry ON items(created);
CREATE TABLE IF NOT EXISTS editions (
    day TEXT NOT NULL,
    slot INTEGER NOT NULL CHECK (slot IN (0, 1)),
    evening_hour INTEGER,
    payload TEXT NOT NULL,
    PRIMARY KEY (day, slot)
);
CREATE TABLE IF NOT EXISTS options (name TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS weekly (week TEXT PRIMARY KEY, day TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT NOT NULL, entity TEXT, created REAL NOT NULL
);
"""


class Storage:
    def __init__(self, directory: Path):
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = directory / "quietfeed.sqlite3"
        with closing(self.connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(DDL + decisions.DDL)
            existing = {row[1] for row in db.execute("PRAGMA table_info(items)")}
            for name, spec in [
                ("feed", "TEXT"),
                ("trace", "TEXT"),
                ("hint", "TEXT"),
                ("weight", "INTEGER DEFAULT 0"),
                ("expires", "REAL"),
            ]:
                if name not in existing:
                    db.execute(f"ALTER TABLE items ADD COLUMN {name} {spec}")

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, isolation_level=None, timeout=10)

    @contextmanager
    def transaction(self, now: datetime) -> Iterator[sqlite3.Connection]:
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            timestamp = now.timestamp()
            db.execute("DELETE FROM decisions WHERE changed<=?", (timestamp - decisions.LIFETIME,))
            db.execute("DELETE FROM items WHERE created <= ?", (timestamp - DEDUP_TTL,))
            db.execute(
                """UPDATE items SET state='spent', card=NULL, feed=NULL, trace=NULL, hint=NULL
                   WHERE COALESCE(expires, created + ?) <= ? AND card IS NOT NULL""",
                (QUEUE_TTL, timestamp),
            )
            db.execute(
                "DELETE FROM editions WHERE day < date(?, 'unixepoch', '-2 days')", (timestamp,)
            )
            db.execute("DELETE FROM events WHERE created <= ?", (timestamp - 7 * DAY,))
            db.execute(
                "DELETE FROM weekly WHERE day < date(?, 'unixepoch','-8 days')", (timestamp,)
            )
            yield db

    @staticmethod
    def event(db, name: str, now: datetime, entity: str | None = None):
        db.execute(
            "INSERT INTO events(type,entity,created) VALUES(?,?,?)", (name, entity, now.timestamp())
        )

    def events(self, after: int, now: datetime) -> list[dict]:
        with closing(self.connect()) as db:
            db.row_factory = sqlite3.Row
            return [
                dict(row)
                for row in db.execute(
                    "SELECT * FROM events WHERE seq>? AND created>? ORDER BY seq LIMIT 100",
                    (after, now.timestamp() - 7 * DAY),
                )
            ]

    def option(self, name: str) -> dict | None:
        with closing(self.connect()) as db:
            row = db.execute("SELECT payload FROM options WHERE name=?", (name,)).fetchone()
            return json.loads(row[0]) if row else None

    def save(self, name: str, value: dict, now: datetime) -> None:
        with self.transaction(now) as db:
            db.execute(
                "INSERT OR REPLACE INTO options(name,payload) VALUES(?,?)",
                (name, json.dumps(value, ensure_ascii=False)),
            )
            self.event(db, name + ".changed", now)

    @staticmethod
    def _find(db: sqlite3.Connection, keys: tuple[str, str], now: datetime) -> str | None:
        row = db.execute(
            "SELECT id FROM items WHERE (link_hash=? OR title_hash=?) AND created > ? LIMIT 1",
            (*keys, now.timestamp() - DEDUP_TTL),
        ).fetchone()
        return row[0] if row else None

    def duplicate(self, keys: tuple[str, str], now: datetime) -> str | None:
        with closing(self.connect()) as db:
            return self._find(db, keys, now)

    def attempt(self, trace: Explanation, url: HttpUrl, now: datetime):
        with self.transaction(now) as db:
            decisions.record(db, trace, url, now)

    def history(self, now: datetime, *, decision_id: str | None = None, url: HttpUrl | None = None):
        with closing(self.connect()) as db:
            return decisions.window(db, now, decision_id=decision_id, url=url)

    @staticmethod
    def initial_trace(raw, card, now):
        if raw:
            return Explanation.model_validate_json(raw)
        trace = Explanation.begin(card.source_url, now, card.item_id)
        trace.add("legacy")
        return trace

    def enqueue(
        self,
        card: CalmCard,
        keys: tuple[str, str],
        quarantine: bool,
        now: datetime,
        *,
        trace: Explanation | None = None,
        hint: Hint = "unknown",
        feed: str | None = None,
        weight: int = 0,
        weekly: bool = False,
    ) -> Receipt:
        with self.transaction(now) as db:
            # Другой процесс мог принять ту же запись, пока модель отвечала.
            trace = trace or self.initial_trace(None, card, now)
            if existing := self._find(db, keys, now):
                duplicate = Explanation.begin(card.source_url, now, trace.decision_id)
                duplicate.outcome = "duplicate"
                duplicate.add("duplicate")
                decisions.record(db, duplicate, card.source_url, now)
                return Receipt(status="duplicate", item_id=existing)
            db.execute(
                """INSERT INTO items (id, link_hash, title_hash, created, score, state, card,feed,weight,expires,trace,hint)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    card.item_id,
                    *keys,
                    now.timestamp(),
                    card.impact_score,
                    "quarantine" if quarantine else "ready",
                    card.model_dump_json(),
                    feed,
                    weight,
                    now.timestamp() + (7 * DAY if weekly and not quarantine else QUEUE_TTL),
                    trace.model_dump_json(),
                    hint,
                ),
            )
            decisions.record(db, trace, card.source_url, now)
            self.event(db, "item.quarantined" if quarantine else "item.accepted", now, card.item_id)
        return Receipt(
            status="quarantined" if quarantine else "accepted",
            item_id=card.item_id,
            reason="needs_confirmation" if quarantine else None,
        )

    def pending(self, now: datetime) -> list[CalmCard]:
        with self.transaction(now) as db:
            rows = db.execute("SELECT card FROM items WHERE state='quarantine' ORDER BY created")
            return [CalmCard.model_validate_json(row[0]) for row in rows]

    def confirm(self, item_id: str, url: HttpUrl, now: datetime) -> bool:
        with self.transaction(now) as db:
            row = db.execute(
                "SELECT card,trace FROM items WHERE id=? AND state='quarantine'", (item_id,)
            ).fetchone()
            if not row:
                return False
            card = CalmCard.model_validate_json(row[0])
            card.confirmation_url = url
            trace = self.initial_trace(row[1], card, now)
            trace.outcome = "accepted"
            trace.add("confirmed")
            decisions.record(db, trace, card.source_url, now)
            db.execute(
                "UPDATE items SET state='ready', card=?, trace=? WHERE id=?",
                (card.model_dump_json(), trace.model_dump_json(), item_id),
            )
            self.event(db, "item.confirmed", now, item_id)
            return True

    def peek(self, prefs: Preferences, now: datetime) -> tuple[str | None, Digest | None]:
        with closing(self.connect()) as db:
            return self._current(db, prefs, now)[:2]

    def _current(self, db, prefs: Preferences, now: datetime):
        profile = prefs.effective()
        local = now.astimezone(ZoneInfo(profile.timezone))
        day = local.date().isoformat()
        row = db.execute(
            "SELECT evening_hour, payload FROM editions WHERE day=? ORDER BY slot DESC LIMIT 1",
            (day,),
        ).fetchone()
        hour, limit, used = profile.evening_hour, profile.daily_limit, 0
        if reason := prefs.pause(now):
            return reason, None, hour, limit, used
        if row:
            hour, payload = row
            previous = Digest.model_validate_json(payload)
            if previous.edition != "morning" or local.hour < hour or prefs.mode == "weekly":
                return None, previous, hour, limit, used
            limit, used = previous.daily_limit, len(previous.cards)
        if (
            prefs.mode == "weekly"
            and db.execute(
                "SELECT 1 FROM weekly WHERE week=?", (local.strftime("%G-%V"),)
            ).fetchone()
        ):
            return "weekly", None, hour, limit, used
        return None, None, hour, limit, used

    def lab_routes(self, digest: Digest | None, now: datetime) -> dict[str, str]:
        if not digest or not digest.cards:
            return {}
        ids = [card.item_id for card in digest.cards]
        marks = ",".join("?" for _ in ids)
        with closing(self.connect()) as db:
            rows = db.execute(
                f"SELECT id,payload FROM decisions WHERE published=1 AND changed>? AND id IN ({marks})",
                (now.timestamp() - decisions.LIFETIME, *ids),
            )
            return {
                ref: lab.route
                for ref, raw in rows
                if (lab := Explanation.model_validate_json(raw).lab)
            }

    def issue(self, prefs: Preferences, now: datetime, *, allow_empty: bool = True) -> Digest:
        local = now.astimezone(ZoneInfo(prefs.profile.timezone))
        day = local.date().isoformat()
        # Даже пустая газета — выпуск. Чтение, выбор и фиксация идут под одной блокировкой.
        with self.transaction(now) as db:
            reason, previous, hour, limit, used = self._current(db, prefs, now)
            if previous:
                return previous
            if reason:
                return Digest(
                    day=local.date(), edition="daily", issued_at=now, daily_limit=limit, cards=[]
                )

            evening = hour is not None and local.hour >= hour
            edition = "daily" if hour is None else ("evening" if evening else "morning")
            capacity = (limit + 1) // 2 if edition == "morning" else limit - used
            ranked = []
            for raw, feed, weight, base, hint in db.execute(
                "SELECT card,feed,weight,trace,hint FROM items WHERE state='ready' ORDER BY created DESC,id"
            ):
                card = CalmCard.model_validate_json(raw)
                trace = self.initial_trace(base, card, now)
                priority = prefs.priority(card, feed, weight, trace)
                if priority is None:
                    trace.outcome = "deferred"
                    decisions.record(db, trace, card.source_url, now, update_only=True)
                    continue
                ranked.append(Candidate(priority, card, trace, hint or "unknown"))

            def sort_key(entry):
                lab = entry.trace.lab
                candidate = bool(prefs.lab.enabled and lab and lab.route in {"priority", "context"})
                return entry.priority, candidate

            ranked.sort(key=sort_key, reverse=True)
            other_priorities = {entry.priority for entry in ranked if not sort_key(entry)[1]}
            for place, entry in enumerate(ranked, 1):
                if sort_key(entry)[1] and entry.priority in other_priorities:
                    entry.trace.add(
                        "lab_tiebreak",
                        "При одинаковом приоритете экспериментальный фильтр ставит значимые темы раньше. Это не подтверждение фактов.",
                    )
                entry.trace.rank = place
                entry.trace.capacity = capacity
                entry.trace.add(
                    "ranked",
                    f"Приоритет {entry.priority}, место {place} при отборе. В этом выпуске до {capacity} карточек.",
                )
                if place > capacity:
                    entry.trace.outcome = "deferred"
                    entry.trace.add(
                        "limit",
                        "Места закончились. До истечения срока карточка остаётся в очереди.",
                    )
                    decisions.record(db, entry.trace, entry.card.source_url, now, update_only=True)
            chosen = ranked[:capacity]
            arrange(chosen, prefs.balance, prefs.balance_after)
            cards = [entry.card for entry in chosen]
            for place, entry in enumerate(chosen, 1):
                entry.trace.outcome = "published"
                entry.trace.position = place
                entry.trace.add("published", f"Выпуск от {day}, карточка №{place}.")
                decisions.record(db, entry.trace, entry.card.source_url, now)
            digest = Digest(
                day=local.date(), edition=edition, issued_at=now, daily_limit=limit, cards=cards
            )
            if not cards and not allow_empty:
                return digest
            db.executemany(
                "UPDATE items SET state='spent', card=NULL, feed=NULL,trace=NULL,hint=NULL WHERE id=?",
                [(card.item_id,) for card in cards],
            )
            db.execute(
                "INSERT INTO editions(day, slot, evening_hour, payload) VALUES (?, ?, ?, ?)",
                (day, int(evening), hour, digest.model_dump_json()),
            )
            if prefs.mode == "weekly":
                db.execute("INSERT INTO weekly VALUES(?,?)", (local.strftime("%G-%V"), day))
            self.event(db, "digest.published", now, day + "/" + edition)
            return digest
