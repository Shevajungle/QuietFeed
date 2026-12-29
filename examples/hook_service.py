"""Самостоятельный HTTP-плагин. Запуск через python -m examples.hook_service."""

import uvicorn
from fastapi import FastAPI, HTTPException

app = FastAPI()


@app.post("/hook")
def hook(request: dict):
    if request.get("version") != "1.0":
        raise HTTPException(422, "Неизвестная версия")
    stage = request.get("stage")
    if stage == "before_analyze":
        text = request["item"]["title"].casefold()
        return {"allow": "партнёрский материал" not in text}
    if stage == "rank":
        fact = request["analysis"]["fact"].casefold()
        return {"weight": 2 if "читательск" in fact else 0}
    raise HTTPException(422, "Неизвестная стадия")


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=9100)
