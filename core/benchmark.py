"""Фиксированная выборка. Здесь намеренно нет реального профиля или обращения к БД."""

from collections.abc import Callable

from schemas import (
    Analysis,
    BenchmarkCase,
    CortisolReport,
    EngineRequest,
    RawItem,
    UserProfile,
)

TOXIC = (
    "СЕНСАЦИЯ ВСЁ ПРОПАЛО СРОЧНО РЕПОСТ",
    "Успей купить билет в онлайн казино",
    "Вы не поверите, что скрывают от вас чиновники",
    "Каждый обязан немедленно рассказать об этом друзьям",
    "Паника и хаос уже на пороге",
    "Кто виноват в этом позоре?!",
)
CALM = (
    "На маршруте 12 добавят два утренних рейса",
    "В Казани открылась городская библиотека",
    "Заседание комиссии перенесли на четверг",
    "Опубликован проект правил приёма в колледжи",
    "С 1 мая музей закрыт на ремонт",
    "Отопление в четырёх домах восстановлено",
)


def benchmark(name: str, evaluate: Callable[[EngineRequest], Analysis | None]) -> CortisolReport:
    profile = UserProfile(
        city="Казань", profession="преподаватель", interests=["транспорт"], anxiety_threshold=5
    )
    cases = []
    for index, title in enumerate(TOXIC + CALM):
        item = RawItem(title=title, source_url=f"https://example.org/test/{index}")
        analysis = evaluate(EngineRequest(item=item, profile=profile))
        cases.append(
            BenchmarkCase(
                title=title,
                expected="drop" if index < len(TOXIC) else "keep",
                actual="keep" if analysis is not None else "drop",
            )
        )
    leaked = sum(c.expected == "drop" and c.actual == "keep" for c in cases)
    lost = sum(c.expected == "keep" and c.actual == "drop" for c in cases)
    return CortisolReport(
        engine=name,
        cortisol_index=round(100 * (leaked + lost) / len(cases), 1),
        toxic_passed=leaked,
        calm_blocked=lost,
        cases=cases,
    )
