from datetime import timedelta
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from core import feeds
from core.language import compile_program

READER = "/reader/programs"
DEV = "/dev/programs"
PROGRAM = "/balance constructive\n/balance-after 2\n/limit 3"


def preview(web, program=PROGRAM, path=READER):
    return web.post(path + "/preview", json={"program": program}).raise_for_status().json()


def apply(web, review, program=PROGRAM, path=READER, consent=True):
    return web.post(
        path + "/apply",
        json={"program": program, "review_id": review["review_id"], "consent": consent},
    )


def test_review_changes_validation_consent_and_replay(web, client):
    before = web.get("/reader/state").json()
    assert "Программы" in web.get("/programs").text
    assert "default-src" in web.get("/programs").headers["content-security-policy"]
    review = preview(web)
    changes = {change["field"]: change for change in review["changes"]}
    assert changes["balance"] == {"field": "balance", "before": "off", "after": "constructive"}
    assert changes["profile.daily_limit"]["after"] == 3
    assert web.get("/reader/state").json() == before
    assert apply(web, review, consent=False).status_code == 422
    assert apply(web, review, consent=1).status_code == 422
    assert apply(web, review, PROGRAM + "\n/mode quiet").status_code == 409
    assert web.get("/reader/state").json() == before
    review = preview(web)
    assert apply(web, review).json() == {"applied": True}
    prefs = web.get("/reader/state").json()["prefs"]
    assert prefs["balance_after"] == 2 and prefs["balance"] == "constructive"
    assert prefs["profile"]["city"] == before["prefs"]["profile"]["city"]
    assert apply(web, review).status_code == 409
    assert not client.get("/digest/status").json()["issued"]
    assert preview(web)["changes"] == []
    specs = client.get("/extensions/protocol").json()
    Draft202012Validator(specs["Preview"]).validate(review)
    Draft202012Validator(specs["Library"]).validate(web.get(READER).json())


def test_changes_or_timeout_invalidate_review(web, clock):
    old = preview(web)
    web.post("/reader/commands", json={"program": "/mode weekly", "apply": True}).raise_for_status()
    assert apply(web, old).status_code == 409
    review = preview(web)
    clock.now += timedelta(minutes=15)
    assert apply(web, review).status_code == 409
    assert web.get("/reader/state").json()["prefs"]["mode"] == "weekly"


def test_library_is_local_scoped_bounded_persistent_and_inert(
    client, web, make_client, monkeypatch
):
    def never(*args):
        pytest.fail("No source may be contacted during import, validation or apply")

    monkeypatch.setattr(feeds, "fetch", never)
    assert client.get(READER).status_code == 403
    assert client.post(READER + "/preview", json={"program": PROGRAM}).status_code == 403
    assert web.get(DEV).status_code == 403
    assert web.post(DEV + "/preview", json={"program": PROGRAM}).status_code == 403
    assert (
        web.post(
            READER,
            headers={"Origin": "http://example.org"},
            json={"name": "Test", "program": PROGRAM},
        ).status_code
        == 403
    )
    assert web.post(READER, json={"name": "Test", "program": "/prompt Protect"}).status_code == 422
    saved = {
        "name": "Режим",
        "program": "/source https://news.example.org/rss Учебные\n/protect guarded",
    }
    template = web.post(READER, json=saved).raise_for_status().json()
    assert not template["builtin"]
    assert web.post(READER, json=saved | {"name": "реЖим"}).status_code == 409
    assert make_client(browser=True).get(READER).json()["templates"][-1] == template
    for i in range(11):
        web.post(READER, json=saved | {"name": f"Копия {i}"}).raise_for_status()
    assert web.post(READER, json=saved | {"name": "лишняя"}).status_code == 409
    assert web.delete(READER + "/short").status_code == 422
    assert not web.get("/reader/state").json()["configured"]
    review = preview(web, saved["program"])
    assert any("профиля" in warning for warning in review["warnings"])
    assert any("источники" in warning for warning in review["warnings"])
    assert apply(web, review, saved["program"]).is_success
    assert web.delete(READER + "/" + template["id"]).is_success
    assert web.delete(READER + "/" + template["id"]).status_code == 404
    assert web.get("/reader/state").json()["prefs"]["sources"][0]["name"] == "Учебные"
    assert not web.get("/reader/state").json()["report"]


def test_private_rules_never_cross_scopes(web):
    web.post("/reader/developer/confirm")
    private = "/prompt secret-instruction\n/when title contains private-text then drop"
    item = web.post(DEV, json={"name": "Приватная", "program": private}).raise_for_status().json()
    assert private == web.get(DEV).json()["templates"][-1]["program"]
    assert "secret-instruction" not in web.get(READER).text
    assert web.delete(READER + "/" + item["id"]).status_code == 404
    review = preview(web, private, DEV)
    assert {row["field"] for row in review["changes"]} == {"developer.prompt", "developer.rules"}
    assert apply(web, review, private, DEV).is_success
    assert "secret-instruction" not in str(preview(web))
    assert "secret-instruction" not in web.get("/reader/state").text
    assert apply(web, preview(web), PROGRAM, DEV).status_code == 409


@pytest.mark.parametrize(
    "program",
    [
        "/mode daily\n/exec echo nothing",
        "/shell hello",
        "/include https://example.org/program.qf",
        "/source file:///local Bad",
        "/source https://me:password@example.org/rss Bad",
        "/alert publish",
        "/when title contains test then drop",
        "/balance always",
        "/balance-after 0",
        "/balance-after 4",
        "/limit 8",
        "/protect all",
        "/topic hidden\u202e",
        "/topic abc\x00xyz",
        '/sources [{"url":"https://example.org/","name":"News","adapter":"unknown"}]',
        "/topic Test\n" * 201,
        "# comments only",
        "/filters {}",
        "/mode daily\n/limit 0",
    ],
)
def test_bad_files_stay_inert(web, program):
    before = web.get("/reader/state").json()
    assert web.post(READER + "/preview", json={"program": program}).status_code == 422
    assert web.post(READER, json={"name": "Sample", "program": program}).status_code == 422
    assert web.get("/reader/state").json() == before
    assert all(t["builtin"] for t in web.get(READER).json()["templates"])


def test_request_size_and_consent_required(web):
    for path in (READER, READER + "/preview", READER + "/apply"):
        assert web.post(path, content=b"1" * 65537).status_code == 413
    assert web.post(READER + "/preview", json={"program": "x" * 60001}).status_code == 422
    assert web.post(READER + "/apply", json={"program": PROGRAM}).status_code == 422
    assert (
        web.post(READER + "/preview", json={"program": PROGRAM, "apply": True}).status_code == 422
    )
    assert (
        web.post(
            READER + "/apply", json={"program": PROGRAM, "review_id": "a" * 32, "consent": True}
        ).status_code
        == 409
    )
    assert not web.get("/reader/state").json()["configured"]


def test_templates_and_original_language_are_compatible(web, client):
    web.post("/reader/developer/confirm")
    for path in [READER, DEV]:
        for item in web.get(path).json()["templates"]:
            assert item["builtin"]
            assert (
                item["program"]
                == Path("examples/" + item["id"] + ".qf").read_text(encoding="utf-8").strip()
            )
            preview(web, item["program"], path)
    assert not web.get("/reader/state").json()["configured"]
    original = Path("examples/morning.qf").read_text(encoding="utf-8")
    preview(web, original, DEV)
    pipeline = client.app.state.pipeline
    prefs, options = compile_program(original, pipeline.preferences(), pipeline.developer(), True)
    assert prefs.balance == "off" and options.rules[0].effect == "quarantine"
    assert web.post("/dev/commands", json={"program": original, "apply": True}).is_success
