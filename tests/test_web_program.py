import json
import shutil
import subprocess

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="Для проверки веб-клиента нужен Node.js")
def test_reader_recipe_and_private_file_round_trip(web):
    prefs = web.get("/reader/state").json()["prefs"]
    prefs["profile"]["interests"] = ['Испытание "кавычек"', "/mode quiet"]
    prefs["mode"] = "minimal"
    prefs["sources"] = [
        {
            "url": "https://example.org/news",
            "kind": "news",
            "name": "/remove Источник",
            "favorite": True,
            "enabled": True,
            "adapter": None,
        }
    ]
    dev = {
        "prompt": "Пример многострочной инструкции\n/mode quiet",
        "blocked": [],
        "boost": [],
        "rules": [],
    }
    code = """
      import {readFileSync} from 'node:fs';
      import {recipe,checkedSize} from './web/commands.js';
      const [prefs,options]=JSON.parse(readFileSync(0,'utf-8'));
      console.log(JSON.stringify([checkedSize(recipe(prefs)),checkedSize(recipe(prefs,options))]));
    """
    output = subprocess.run(
        ["node", "--input-type=module", "-e", code],
        input=json.dumps([prefs, dev]),
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=True,
        timeout=15,
    )
    reader, full = json.loads(output.stdout)
    assert "/filters" not in reader
    assert web.post("/reader/commands", json={"program": reader}).json()["preferences"] == prefs
    assert web.post("/reader/commands", json={"program": full}).status_code == 422
    web.post("/reader/developer/confirm").raise_for_status()
    expected = web.post("/dev/commands", json={"program": full}).json()
    assert expected == {"applied": False, "options": dev, "preferences": prefs}
    assert not web.get("/reader/state").json()["configured"]
