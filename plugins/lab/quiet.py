"""QuietFeed lab. Python >= 3.10, standard library. No network."""

import argparse
import csv
import hashlib
import json
import math
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
AXES = ("anxiety", "manipulation", "attribution", "importance")
ROUTES = {"pass", "context", "review", "priority", "optional", "skip", "duplicate"}
STATUS = {
    "core",
    "partial",
    "statement",
    "disputed",
    "weak",
    "unknown",
    "nonclaim",
    "outdated",
    "incomplete",
}
MODE = {"primary", "report", "separate", "party", "chain", "conflict", "none"}
TAIL = re.compile(
    r"^(?:[\W_]*(?:подпис(?:аться|ывай|ывайтесь|ишись|аться)|мы в максе|сайт без vpn|подпишись|подпишитесь)|#\w+(?:\s+#\w+)*$)",
    re.I,
)
TOKEN = re.compile(r"[a-zа-яё0-9]+", re.I)
STOP = set(
    [
        "после",
        "время",
        "перед",
        "около",
        "которые",
        "который",
        "этого",
        "этом",
        "этой",
        "этом",
        "также",
        "самого",
        "весь",
        "всех",
        "этом",
        "было",
        "стало",
        "было",
        "стали",
        "него",
        "сообщил",
        "сообщили",
        "будет",
        "между",
        "которую",
        "другие",
        "двое",
        "свои",
        "более",
        "словам",
        "заявил",
        "очень",
        "российский",
        "россия",
        "россии",
        "этом",
    ]
)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def dump(path, obj):
    Path(path).write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def rows(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv(path, data):
    if not data:
        raise ValueError("Нет строк для CSV")

    def safe(v):
        s = str(v) if v is not None else ""
        return "'" + s if s.lstrip().startswith(("=", "+", "-", "@")) else s

    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(data[0]))
        w.writeheader()
        w.writerows({k: safe(v) for k, v in r.items()} for r in data)


def normal(s):
    return " ".join(unicodedata.normalize("NFKC", s).lower().replace("ё", "е").split())


def clean(s):
    lines = [t.strip() for t in s.splitlines() if t.strip()]
    # Only remove trailing metadata lines. Never split inside the body.
    while lines and TAIL.match(lines[-1]) and len(lines[-1]) < 115 and len(lines) > 1:
        lines.pop()
    return "\n".join(lines)


def digest(r):
    obj = [r.get(k, "") for k in ("url", "date", "text", "links")]
    return hashlib.sha256(
        json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def compile_config(c):
    if type(c.get("enabled")) is not bool:
        raise ValueError("enabled должен быть true или false")
    if not c["enabled"]:
        return c
    if type(c["dedup"]["enabled"]) is not bool or type(c["cards"]["extract"]) is not bool:
        raise ValueError("Переключатели должны быть логическими")
    if set(c["weights"]) != set(AXES):
        raise ValueError("Нужны четыре оси")
    for d in c["weights"].values():
        if (
            not d
            or any(type(w) not in (int, float) or not math.isfinite(w) or w < 0 for w in d.values())
            or sum(d.values()) <= 0
        ):
            raise ValueError("Веса должны быть конечными, неотрицательными с положительной суммой")
    t = c["thresholds"]
    if (
        set(t) != {"importance", "urgent", "framing", "attributed", "uncertain", "short"}
        or type(t["short"]) is not int
        or not 1 <= t["short"] <= 1600
        or not all(type(v) in (float, int) and 0 <= v <= 1 for k, v in t.items() if k != "short")
        or t["urgent"] < t["importance"]
    ):
        raise ValueError("Некорректные пороги")
    d = c["dedup"]
    if not (
        0 <= d["similarity"] <= 1
        and d["hours"] > 0
        and d["shared"] >= 1
        and t["short"] > 0
        and 1 <= c["cards"]["limit"] <= 300
    ):
        raise ValueError("Некорректные настройки окна или карточек")
    c["_patterns"] = {}
    for key, words in dict(c["lexicon"], baseline=c["baseline"]).items():
        if not isinstance(words, list) or not all(isinstance(s, str) and normal(s) for s in words):
            raise ValueError(f"Некорректный словарь {key}")
        # Literal prefixes, no user-supplied regex.
        items = sorted({normal(s) for s in words}, key=lambda s: (-len(s), s))
        c["_patterns"][key] = (
            re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, items)) + ")") if items else None
        )
    return c


def inspect(r, c):
    body = clean(r["text"])
    s = normal(body)
    tokens = TOKEN.findall(s)
    hits = {k: sorted(set(p.findall(s))) if p else [] for k, p in c["_patterns"].items()}
    b = {k: int(bool(v)) for k, v in hits.items()}
    for key in ("critical", "risk", "loaded", "sweep", "alarm", "scale", "hook"):
        b[key] = min(1.0, len(hits[key]) * 0.6)
    upper = [
        w
        for w in TOKEN.findall(body)
        if w.isalpha() and len(w) >= 4 and w not in c["abbreviations"]
    ]
    b["caps"] = min(1.0, sum(w.isupper() for w in upper) / max(2, len(upper) * 0.2))
    b["emphasis"] = min(1.0, len(re.findall(r"[!❗‼⚡🔥🤯]|[?]{2,}", body)) * 0.5)
    b["hook"] = max(b["hook"], 0.6 * int("?" in body[:125]))
    named = re.search(r"\b[А-ЯЁ][а-яё]{2,}\s+[А-ЯЁ][а-яё]{2,}\b", body)
    b["named"] = int(bool(b["outlet"] or (named and b["speech"])))
    b["incomplete"] = int(
        not tokens
        or s.endswith(("...", "…", "?"))
        or (len(s) < c["thresholds"]["short"] and bool(b["hook"]))
    )
    b["uncertain"] = int(bool(b["uncertain"] or b["correction"]))
    values, contributions = {}, {}
    for key, weights in c["weights"].items():
        den = sum(weights.values())
        contributions[key] = {k: v * b[k] / den for k, v in weights.items() if b[k] and v}
        values[key] = sum(contributions[key].values())
    t = c["thresholds"]
    high = values["importance"] >= t["urgent"]
    relevant = values["importance"] >= t["importance"]
    protected = bool(
        high or b["stakes"] or b["civic"] or b["world"] or b["correction"] or b["critical"]
    )
    named_source = values["attribution"] >= t["attributed"]
    warning = bool(
        b["incomplete"]
        or b["uncertain"] >= t["uncertain"]
        or values["manipulation"] >= t["framing"]
    )
    if b["correction"]:
        route, why = "priority", "Возможное исправление. Сверить с прежним сообщением"
    elif protected and (warning or not named_source):
        route, why = "priority", "Значимый сигнал с оговоркой или слабой атрибуцией"
    elif protected or relevant:
        route, why = (
            "context" if named_source and not warning else "priority",
            "Сохранить для дайджеста с атрибуцией или дополнительной проверкой",
        )
    elif b["engagement"] and not b["risk"]:
        route, why = "skip", "Вовлечение без признаков общественной значимости"
    elif b["incomplete"] or warning or b["risk"] or (not named_source and not b["interest"]):
        route, why = "review", "Не хватает основания или контекста"
    else:
        route, why = "optional", "Второстепенная тема"
    return dict(
        auto=route,
        reason=why,
        protected=protected,
        features=b,
        hits={k: v for k, v in hits.items() if v},
        scores={k: round(v, 5) for k, v in values.items()},
        parts={k: {a: round(v, 6) for a, v in m.items()} for k, m in contributions.items()},
        baseline=bool(b["baseline"]),
        relevant=relevant,
        high=high,
    )


def instant(r):
    if not r.get("date"):
        return None
    dt = datetime.fromisoformat(r["date"].replace("Z", "+00:00"))
    if dt.tzinfo is None:
        return None
    return dt.timestamp()


def pairs(feed, scores, c):
    """Short-list related items. Only literal replicas may be collapsed automatically."""
    d = c["dedup"]
    if not d["enabled"]:
        return []
    out, window = [], []
    for r in sorted(feed, key=lambda x: instant(x) or 0):
        time, u = instant(r), r["url"]
        if time is None:
            continue
        s = normal(clean(r["text"]))
        ts = {w[:6] for w in TOKEN.findall(s) if len(w) >= 4 and w not in STOP}
        window = [z for z in window if time - z[0] <= d["hours"] * 3600]
        for _, other, old, os in window:
            v = other["url"]
            if other.get("cohort") != r.get("cohort"):
                continue
            same = (
                r["text"].strip() == other["text"].strip()
                and r.get("links", []) == other.get("links", [])
                and len(s) >= 40
            )
            n = len(ts & os)
            sim = n / math.sqrt(max(1, len(ts) * len(os)))
            if not same and (n < d["shared"] or sim < d["similarity"]):
                continue
            guard = any(
                scores[x]["features"][k]
                for k in ("correction", "uncertain", "incomplete")
                for x in (u, v)
            )
            guard |= re.findall(r"\d+(?:[.,]\d+)?", s) != re.findall(r"\d+(?:[.,]\d+)?", old)
            guard |= any(re.search(r"\b(?:не|нет|ни|без)\b", z) for z in (s, old))
            out.append(
                dict(
                    first=v,
                    second=u,
                    similarity=round(sim, 4),
                    shared=n,
                    kind="compare" if guard else ("exact" if same else "related"),
                )
            )
        window.append((time, r, s, ts))
    return out


def excerpt(r, score, c):
    # All-or-nothing. No truncation, automatic paraphrase, or stitching.
    s = clean(r["text"])
    b = score["features"]
    if (
        c["cards"]["extract"]
        and 15 <= len(s) <= c["cards"]["limit"]
        and not any(
            b[k]
            for k in ("uncertain", "incomplete", "correction", "risk", "critical", "loaded", "hook")
        )
        and b["authority"]
        and b["speech"]
        and s.endswith(".")
        and not re.search(r"[\n?!…;:]|\.\s|\b(?:не|нет|без|ни)\b", s, re.I)
    ):
        return s
    return ""


def checked(records):
    out = {}
    for e in records:
        u = e["url"]
        if u in out or not e.get("digest"):
            raise ValueError(f"Дублированное или неполное решение {u}")
        out[u] = e
    return out


def evaluate(feed, c, evidence=(), edits=()):
    if not c["enabled"]:
        return feed, []
    if not isinstance(feed, list) or not all(
        isinstance(r, dict)
        and isinstance(r.get("url"), str)
        and isinstance(r.get("text"), str)
        and urlparse(r["url"]).scheme in ("http", "https")
        and urlparse(r["url"]).hostname
        for r in feed
    ):
        raise ValueError("Нужен список объектов с text и ссылкой url (HTTP/HTTPS)")
    if len(set(r["url"] for r in feed)) != len(feed):
        raise ValueError("Повтор URL. Выберите одну версию каждого поста")
    ledger, overrides = checked(evidence), checked(edits)
    results = {r["url"]: inspect(r, c) for r in feed}
    sim = pairs(feed, results, c)
    exact = {}
    for item in sim:
        if item["kind"] == "exact":
            exact.setdefault(item["second"], item["first"])
    for r in feed:
        url, fp = r["url"], digest(r)
        a = results[url]
        route, why = a["auto"], a["reason"]
        a.update(
            url=url,
            digest=fp,
            sample_id=r.get("sample_id", ""),
            date=r.get("date", ""),
            channel=r.get("channel", ""),
            cohort=r.get("cohort", ""),
            status="unknown",
            mode="none",
            evidence_by="none",
            event="",
            sources="",
            scope="",
            title="",
            parent="",
            by="rules",
            stale=False,
            extract=excerpt(r, a, c),
        )
        if url in exact:
            a.update(parent=exact[url], auto="duplicate")
            route, why = "duplicate", "Дословный повтор в пределах окна с теми же ссылками"
        for layer, rr in [("ledger", ledger), ("manual", overrides)]:
            if url not in rr:
                continue
            e = rr[url]
            if e["digest"] != fp:
                a.update(stale=True, parent="", extract="", by=layer)
                route, why = "priority", "Материал изменился, старая проверка неприменима"
                continue
            if layer == "ledger":
                if e["status"] not in STATUS or e["mode"] not in MODE:
                    raise ValueError("Неизвестный статус или вид свидетельства")
                a.update(
                    {k: e[k] for k in ("status", "mode", "sources", "scope", "title", "event")},
                    evidence_by="ledger",
                )
                if any(
                    urlparse(link).scheme not in ("http", "https") or not urlparse(link).hostname
                    for link in e["sources"].split()
                ):
                    raise ValueError("Некорректная ссылка в реестре")
                if (
                    e["status"] in {"core", "partial", "statement", "disputed", "outdated"}
                    and not e["sources"].strip()
                ):
                    raise ValueError("Укажите основание проверки")
            if e.get("route"):
                if not e.get("reason", "").strip() or e["route"] not in ROUTES:
                    raise ValueError("Нужны допустимый маршрут и причина")
                if e["route"] == "duplicate" and not c["dedup"]["enabled"]:
                    route, why = (
                        ("priority" if a["protected"] else "review"),
                        "Группировка выключена. Рассмотреть отдельно",
                    )
                    a.update(parent="", by=layer)
                    continue
                route, why = e["route"], e["reason"]
                a.update(parent=e.get("parent", ""), by=layer)
        if route == "skip" and (a["protected"] or a["relevant"]):
            route, why = "priority", "Защита важной темы. Требуется явное рассмотрение"
        if route == "pass" and (
            a["status"] != "core" or not a["sources"] or a["mode"] not in {"primary", "separate"}
        ):
            route, why = (
                "priority",
                "Для пропуска нужна сверка ядра с прямым документом или отдельным свидетельством",
            )
        if route == "duplicate" and a["features"]["correction"]:
            route, why = "priority", "Исправление показать отдельно"
        if a["stale"]:
            route, why = "priority", "Изменение данных. Нужна повторная проверка"
        if route != "duplicate":
            a["parent"] = ""
        if route in ("review", "priority", "skip", "duplicate") or a["status"] not in (
            "core",
            "unknown",
        ):
            a["extract"] = ""
        a.update(route=route, final_reason=why)
    # A missing or unsuitable cluster head must never swallow the post.
    duplicates = {url for url, a in results.items() if a["route"] == "duplicate"}
    for url in duplicates:
        a = results[url]
        p = results.get(a["parent"])
        if (
            not p
            or a["parent"] in duplicates
            or p["route"] == "skip"
            or (a["protected"] and p["route"] in {"optional", "review"})
            or (a["event"] and a["event"] != p["event"])
        ):
            a.update(
                route="priority",
                parent="",
                final_reason="Нужна отдельная карточка. Нет подходящей основной записи",
            )
    return [results[r["url"]] for r in feed], sim


def card(a):
    cues = []
    if a["features"]["correction"]:
        cues.append("возможное исправление")
    if a["features"]["uncertain"]:
        cues.append("сохранить оговорку")
    if a["features"]["incomplete"]:
        cues.append("мало контекста")
    if a["scores"]["anxiety"] >= 0.5:
        cues.append("тяжёлая тема")
    if a["status"] == "unknown":
        cues.append("проверки нет")
    elif a["status"] == "statement":
        cues.append("проверены слова стороны")
    return dict(
        title=a["title"] or "Публикация " + a["channel"],
        route=a["route"],
        by=a["by"],
        evidence_by=a["evidence_by"],
        status=a["status"],
        date=a["date"],
        cues=cues,
        note=a["scope"],
        quote=a["extract"],
        url=a["url"],
        parent=a["parent"],
        reason=a["final_reason"],
        sources=a["sources"].split(),
    )


def main():
    p = argparse.ArgumentParser(
        description="Локальный фильтр QuietFeed. Читает JSON-массив, пишет JSON."
    )
    p.add_argument("input", type=Path)
    p.add_argument("--config", type=Path, default=ROOT / "config.json")
    p.add_argument("--ledger", type=Path, help="CSV проверок и редакционных решений")
    p.add_argument("--edits", type=Path, help="CSV ручных поправок с причиной")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument(
        "--enabled",
        action="store_true",
        help="Включить экспериментальные правила для этого запуска",
    )
    mode.add_argument("--disabled", action="store_true", help="Сквозной вывод исходных данных")
    p.add_argument("--cards", action="store_true")
    p.add_argument("-o", "--output", type=Path)
    args = p.parse_args()
    if args.output and any(
        x and args.output.resolve() == x.resolve()
        for x in (args.config, args.input, args.ledger, args.edits)
    ):
        p.error("Выберите отдельный выходной файл")
    source = {"enabled": False} if args.disabled else load(args.config)
    if args.enabled:
        source["enabled"] = True
    c = compile_config(source)
    feed = load(args.input)
    if c["enabled"]:
        result, matches = evaluate(
            feed,
            c,
            rows(args.ledger) if args.ledger else [],
            rows(args.edits) if args.edits else [],
        )
        obj = [card(a) for a in result] if args.cards else {"items": result, "pairs": matches}
    else:
        obj = feed
    if args.output:
        dump(args.output, obj)
    else:
        sys.stdout.buffer.write(
            (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        )


if __name__ == "__main__":
    main()
