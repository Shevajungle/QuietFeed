# QuietFeed Lab · эксперимент без нейросетей

[English](#english) · [Пример .qf](../../examples/lab.qf) · [Словари и веса](config.json) · [Код эксперимента](quiet.py) · [Подключение к узлу](../../core/lab.py)

## Что видит читатель

По умолчанию эксперимент выключен. Включите его в «Настройки → Режим → Фильтр без нейросетей» или командой `/lab on`. Выключить можно там же или через `/lab off`. Если нужна обработка без моделей на всех этапах, выберите `/protect local`. Узел по-прежнему может загружать выбранные новостные ленты. Сам эксперимент не делает сетевых запросов.

Фильтр ищет начала русских слов, сочетания, восклицания и признаки неполного сообщения. Взвешенные признаки дают четыре оценки от 0 до 1. Они описывают тяжесть темы, возможное давление в формулировке, указание источника и общественную значимость. Наличие названия ведомства не доказывает достоверность. Оценки не измеряют самочувствие или здоровье человека. Пороги и их диапазоны описаны в [справочнике](../../LANGUAGE.md).

| Маршрут | Как его использует читатель |
| --- | --- |
| `priority` | Обратиться к источнику, проверить важную тему или исправление |
| `context` | Сохранить контекст и указание источника |
| `review` | Уточнить контекст. Это подсказка, которая сама не вводит карантин |
| `optional` | Обычная дополнительная тема |
| `skip` | Возможный призыв к вовлечению. Причину окончательного отказа видно в журнале |

Узел применяет этот этап после первичных и личных исключений, до передачи анализатору. Призыв к вовлечению может быть отклонён только при отсутствии распознанной значимости, риска, исправления или срочности. Документы защищены от этого конкретного исключения. Обычные фильтры, персональные правила и карантин продолжают работать. В выпуске две первые категории получают преимущество при равном приоритете, пока эксперимент включён. Новостей сверх лимита не добавляется. Отдельные проверенные оповещения проходят своим путём.

Технические детали решения включают коды признаков, снимок порогов и `status=unknown`. Узел не читает реестр сверок и не делает выводов о правдивости публикации. Распознавание может пропустить отрицание, иронию или исправление. Перед важным решением сверьте первоисточник.

## Что удалось измерить

Для разведочного сравнения использовались 100 текущих публикаций, вручную объединённых в 61 сюжет. Отдельные 20 архивных примеров в эти показатели не вошли. Вручную отмечены 37 важных публикаций в 17 сюжетах. В этом сравнении отобранными считали все `priority` и `context` **до** ручных правок, персональных фильтров и лимита выпуска.

| Метод | Важных найдено | Остальных отобрано | F1 |
| --- | ---: | ---: | ---: |
| Короткий список ключевых слов | 27 из 37 | 24 | 0,614 |
| Экспериментальные правила | 37 из 37 | 44 | 0,627 |

Автоматическое распределение составило 66 `priority`, 15 `context`, 11 `review`, 8 `optional` и 0 `skip`. В первых двух категориях оказалось 46 из 61 сюжетов, включая 17 из 17 отмеченных важных. Порог давления сработал лишь для 4 из 16 материалов, вручную отмеченных по этому признаку. Широкий отбор сохраняет много второстепенного. Эти 81 запись не составляли выпуск читателя.

Словари уточнялись в ходе работы над этой выборкой. Независимой контрольной выборки здесь нет. Версия для читателя также получила дополнительные проверки и расширенный словарь исправлений. Таблица описывает исходный опыт, повторная оценка на новых данных требуется отдельно. Сопоставление источников и редакционные решения выполнялись вручную и в таблицу не включены. Здесь опубликованы только агрегаты и вымышленные примеры. Восстановить эксперимент по синтетическому файлу нельзя.

## English

The optional reader stage uses Russian literal prefixes and weighted text cues, with no model or network requests. The four scores describe difficult subject matter, possible framing pressure, attribution and public importance. They are neither truth probabilities nor measures of a person's health. The reader always sets `status=unknown`. It can skip a detected engagement request unless significance, a risk, a correction, urgency or a document protects it. The other filters and quarantine remain active. While enabled, `priority` and `context` only break ties in normal ranking. Verified alerts bypass this stage.

**Study limits.** The original exploratory study used 100 current posts grouped manually into 61 stories. Twenty archival examples were evaluated separately. The two higher-priority routes contained all 37 manually marked important posts plus 44 others across 46 stories, including all 17 important stories. A short keyword list found 27 important posts plus 24 others. The framing threshold identified only 4 of 16 manually flagged posts. These numbers describe a broad shortlist before the finite edition limit. Rules were tuned on this sample. There was no independent holdout. The reader has additional safeguards and updated correction terms. Human evidence checks are excluded from the automatic counts. Only aggregate metrics are published. The synthetic examples exercise behavior and cannot reproduce the study.

## Local CLI · локальная утилита

Run from the project root. Examples use fictional data and open no network connections.

```sh
python -m plugins.lab.quiet examples/lab.json --enabled
python -m plugins.lab.quiet examples/lab.json --enabled --cards
python -m plugins.lab.quiet examples/lab.json --disabled
python -m pytest -q tests/test_lab.py tests/test_lab_cli.py
```

Input is a UTF-8 JSON array. Each object has a unique HTTP(S) `url` and string `text`. Optional `date` uses an ISO timestamp with offset. Optional `links` is a list, and `cohort` separates comparison groups. The enabled utility returns `items` and `pairs`. Repeated literal text with the same links can be grouped within the configured time window. A similarity match alone never collapses an item. The reader uses its own existing duplicate checks. `--cards` returns a compact experimental representation, separate from the reader's `CalmCard` protocol.

The bundled [configuration](config.json) is disabled by default. `--enabled` forces one run. `--config` chooses a local JSON file. The reader uses its own saved thresholds and only the installed dictionaries and weights. Restart the node after changing the installed dictionary. `--disabled` returns the original input unchanged, **including full text and URLs**. Enabled output can still include identifying URLs, matched words and manual notes. Keep all real inputs and outputs private. Use `-o` for a separate output file.

### Optional manual review

The CLI alone accepts `--ledger` and `--edits` CSV files supplied by an operator. There is no automatic retrieval or verification. Use the exact `url` and `digest` from the current enabled run. A changed post requires a fresh review. Use the following header for a ledger.

```text
url,digest,status,mode,sources,scope,title,event,route,reason,parent
```

For a ledger, `status` records the operator's evidence assessment, `mode` the kind of evidence, and `sources` the space-separated URLs. See `STATUS` and `MODE` in [quiet.py](quiet.py). `scope`, `title` and `event` are editorial context. An edits file needs `url,digest,route,reason` and may add `parent` for a duplicate. A manual route requires a reason. `auto` preserves the rule decision, `route` records the final choice, `by` identifies its origin, and `evidence_by` identifies any manually supplied evidence separately. Automatic rules alone cannot issue `pass`. It requires a matching human record marked `core` with cited `primary` or `separate` evidence and an explicit route. Matching a digest detects a changed item. It does not authenticate the operator or validate the evidence.

Утилита читает только явно выбранные локальные файлы. `--ledger` — ручная сверка, `--edits` — ручная правка маршрута с причиной. Утилита не открывает ссылки, не проверяет основания и не подключается к узлу. При выключенном фильтре на выход попадает весь исходный текст. Не публикуйте файлы с реальными материалами или решениями оператора.
