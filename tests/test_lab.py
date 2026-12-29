"""Synthetic, offline tests of the opt-in prefilter and its public interfaces."""

import json
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from core import lab
from plugins.lab import quiet
from schemas import RawItem
from tests.test_decisions import codes, decision, send

CALL = "Ставьте лайк под записью."


def run(web, program):
    return web.post("/reader/commands", json={"program": program, "apply": True})


def test_defaults_and_plugin_compatibility(client, web, monkeypatch):
    def fail():
        raise AssertionError("Disabled rules must not load a dictionary")

    monkeypatch.setattr(lab, "_rules", fail)
    assert client.app.version == "0.3.0"
    assert not web.get("/reader/state").json()["prefs"]["lab"]["enabled"]
    receipt, ref = send(client, "demo", CALL)
    assert receipt["protocol_version"] == "1.0" and receipt["status"] == "accepted"
    assert decision(client, ref)["lab"] is None
    assert len(client.get("/digest").json()["cards"]) == 1
    assert web.get("/reader/status").json()["lab_routes"] == {}


def test_lab_hidden_redacted_before_network(client, web, monkeypatch):
    def fail(*args):
        raise AssertionError("No engine or hook call")

    run(web, "/lab on").raise_for_status()
    p = client.app.state.pipeline
    monkeypatch.setattr(p.extensions, "filter", fail)
    monkeypatch.setattr(p.analyzer, "analyze", fail)
    receipt, ref = send(client, "hidden?key=not-public", CALL, text="synthetic-only")
    assert receipt["status"] == "rejected" and receipt["reason"] == "lab_engagement"
    row = decision(client, ref)
    assert row["outcome"] == "rejected" and row["source"] == "example.org"
    result = row["lab"]
    assert result["filtered"] and not result["protected"] and result["status"] == "unknown"
    assert result["signals"] == ["engagement"]
    assert {"lab_skip", "lab_engagement"} <= set(codes(row))
    assert all(
        s not in json.dumps(row, ensure_ascii=False)
        for s in ("private.", "not-public", "synthetic-only", "Ставьте", "ставьте лайк")
    )
    contracts = client.get("/extensions/protocol").json()
    for schema, data in [
        ("Explanation", row),
        ("LabResult", result),
        ("LabSettings", result["thresholds"]),
    ]:
        Draft202012Validator(contracts[schema]).validate(data)
    run(web, "/lab off").raise_for_status()
    assert decision(client, ref) == row


@pytest.mark.parametrize(
    "text,extra,flag",
    [
        ("Опровержение прежней заметки.", {}, "correction"),
        ("Ранее ошибочно сообщили об открытии.", {}, "correction"),
        ("Изменился налог.", {}, "stakes"),
        ("Есть риск болезни.", {}, "risk"),
        ("Объявлена угроза.", {}, "critical"),
        ("", {"kind": "document", "document_status": "draft"}, None),
        ("", {"is_breaking": True}, None),
    ],
)
def test_lab_preserves_special_cases(text, extra, flag):
    item = RawItem(title=CALL, text=text, source_url="https://sample.example.org/1", **extra)
    result = lab.assess(item, lab.LabSettings(enabled=True))
    assert not result.filtered and result.status == "unknown"
    if flag:
        assert flag in result.signals
    else:
        assert result.protected
    if flag == "correction":
        assert result.route == "priority"


def test_urgent_and_normal_quarantine(client, web):
    run(web, "/lab on").raise_for_status()
    receipt, ref = send(client, "breaking", CALL, is_breaking=True)
    assert receipt["status"] == "quarantined"
    row = decision(client, ref)
    assert not row["lab"]["filtered"] and row["lab"]["protected"]
    assert not client.get("/digest").json()["cards"]


@pytest.mark.parametrize("disable_before_issue", [False, True])
def test_lab_only_breaks_ties_and_respects_limit(client, web, clock, disable_before_issue):
    run(web, "/limit 1\n/lab on").raise_for_status()
    _, old = send(client, "first", "Городской комитет сообщил об изменении налогов.")
    clock.now += timedelta(seconds=1)
    _, new = send(client, "next", "Открылась выставка картин.")
    if disable_before_issue:
        run(web, "/lab off").raise_for_status()
    digest = client.get("/digest").json()
    expected = new if disable_before_issue else old
    assert [c["item_id"] for c in digest["cards"]] == [expected]
    a, b = decision(client, old), decision(client, new)
    assert a["priority"] == b["priority"]
    assert ("lab_tiebreak" in codes(a)) == (not disable_before_issue)
    assert web.get("/reader/state").json()["lab_routes"] == {
        expected: decision(client, expected)["lab"]["route"]
    }
    run(web, "/lab off").raise_for_status()
    assert client.get("/digest").json() == digest


@pytest.mark.parametrize(
    "arg",
    [
        "on",
        '{"enabled":1}',
        '{"enabled":"false"}',
        '{"short":false}',
        '{"short":0}',
        '{"short":1601}',
        '{"urgent":-1}',
        '{"importance":0.8}',
        '{"attributed":1.1}',
        '{"framing":NaN}',
        '{"ledger":"file:///tmp/fake"}',
        '{"url":"https://example.org/"}',
    ],
)
def test_lab_bad_thresholds_and_capabilities_do_not_apply(web, arg):
    assert run(web, "/lab on\n/lab-settings " + arg).status_code == 422
    assert not web.get("/reader/state").json()["prefs"]["lab"]["enabled"]


def test_lab_template_and_legacy_client(web, client):
    program = Path("examples/lab.qf").read_text(encoding="utf-8")
    plan = web.post("/reader/programs/preview", json={"program": program}).raise_for_status().json()
    assert any(change["field"] == "lab.enabled" for change in plan["changes"])
    assert any("Эксперимент" in note for note in plan["warnings"])
    assert not web.get("/reader/state").json()["prefs"]["lab"]["enabled"]
    run(web, '/lab-settings {"importance":0,"urgent":0.5,"short":50}\n/lab on').raise_for_status()
    prefs = web.get("/reader/state").json()["prefs"]
    custom = prefs.pop("lab")
    web.put("/reader/preferences", json=prefs).raise_for_status()
    assert web.get("/reader/state").json()["prefs"]["lab"] == custom
    receipt, ref = send(client, "custom", CALL)
    assert receipt["status"] == "accepted"
    run(web, "/lab off\n/lab on").raise_for_status()
    assert web.get("/reader/state").json()["prefs"]["lab"] == custom
    run(web, "/lab-settings {}").raise_for_status()
    assert decision(client, ref)["lab"]["thresholds"] == custom
    assert lab.assess(
        RawItem(title=CALL, source_url="https://example.org/"), lab.LabSettings(enabled=True)
    ).filtered


def test_offline_cli_is_inert_without_opt_in_and_never_verifies():
    source = Path("examples/lab.json")
    command = [sys.executable, "-m", "plugins.lab.quiet", str(source)]
    assert json.loads(subprocess.check_output(command)) == quiet.load(source)
    cards = json.loads(subprocess.check_output(command + ["--enabled", "--cards"]))
    assert len(cards) == 3 and cards[2]["route"] == "skip"
    assert all(
        c["status"] == "unknown"
        and c["by"] == "rules"
        and c["evidence_by"] == "none"
        and not c["quote"]
        for c in cards
    )


def test_ledger_provenance_and_stale_evidence():
    config = quiet.compile_config(quiet.load(quiet.ROOT / "config.json") | {"enabled": True})
    row = quiet.load("examples/lab.json")[0]
    check = dict(
        url=row["url"],
        digest=quiet.digest(row),
        status="core",
        mode="primary",
        sources="https://example.net/news",
        scope="demo",
        title="demo",
        event="demo",
    )
    result = quiet.evaluate([row], config, [check])[0][0]
    assert result["by"] == "rules" and quiet.card(result)["evidence_by"] == "ledger"
    assert result["route"] != "pass"
    explicit = check | dict(route="pass", reason="manual")
    verified = quiet.evaluate([row], config, [explicit])[0][0]
    assert verified["by"] == "ledger" and verified["route"] == "pass"
    stale = quiet.evaluate([row | {"text": "Изменённое сообщение."}], config, [explicit])[0][0]
    assert stale["stale"] and stale["status"] == "unknown" and stale["route"] == "priority"
    for bad in ("", "javascript:bad", "file:///tmp"):
        with pytest.raises(ValueError):
            quiet.evaluate([row], config, [check | {"sources": bad}])
