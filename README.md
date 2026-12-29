# QuietFeed

[English](README.md) · [Русский](README.ru.md)

**A personal newspaper you can finish.**

QuietFeed is an open-source, self-hosted **information-hygiene language and reference news reader**. Instead of an endless feed, it offers one or two finite editions a day: five cards by default, at most seven in total. The goal is to help readers understand what matters and get back to their day—not to maximise the time they spend reading.

**[How to run](#try-it) · [For developers](#build-your-own-client-or-filter) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)**

## A look at the prototype

![QuietFeed onboarding in Russian](quietfeed-onboarding.jpg)

[View a finite sample edition](quietfeed-finite-edition.jpg) · [See the .qf rule editor](quietfeed-language-preview.jpg). The screenshots are from the actual v0.2.0 interface using **fictional example data**, not current news. Interface localization is currently Russian.

## The difference

A card gives you a concise fact, an estimated personal relevance score, what is outside your control, a possible next step, and a link to its source. Legal documents include their reported status; publication alone does not mean a law is in force. The local rules are heuristics, not an independent fact-checker.

> **Illustrative card — synthetic data, not current news:** A proposal would add two morning bus services on route 12 in Kazan.
>
> Personal relevance: 7/10 · document status: draft  
> Outside your control: the final wording of the proposal.  
> Possible next step: compare the proposed timetable with your commute.

- **A fixed end:** the first read freezes that edition; refreshes do not reveal more stories. A separate evening edition can use the remaining daily budget.
- **Your sources and rules:** choose topics and public feeds, set limits, or pause reading entirely. Your settings and history are stored in SQLite on your own node.
- **Extensible:** a small, deliberately constrained policy language (`.qf`), REST/JSON contracts, and HTTP hooks let developers create different readers, source adapters and filters.
- **Local by default:** the built-in rules do not require a model, API keys or a GPU. Optional Ollama, OpenAI-compatible and external engines can be configured explicitly.
- **Separate emergency channel:** a red bell can surface an active, reviewed immediate threat outside the normal edition budget and schedule. It requires manual checks or an explicitly configured trusted service; no emergency provider is supplied.

## Try it

### Windows, macOS or Linux

Clone or download the **whole** repository:

```sh
git clone https://github.com/Shevajungle/QuietFeed.git
cd QuietFeed
```

Install Python **3.12 or later**, then:

- Windows: double-click `Открыть ленту.cmd` in the project folder.
- macOS/Linux: run `python3 launch.py`.

The launcher creates a virtual environment and installs the dependencies if needed. The first run may require internet access; keep the launcher running. The app opens at [http://127.0.0.1:8000/](http://127.0.0.1:8000/).

### Docker

Use Docker with Compose v2 and Linux containers. In the repository root:

```sh
docker compose up -d --build --wait core
```

Open [the reader](http://127.0.0.1:8000/). Stop it without deleting the data:

```sh
docker compose down
```

### What you'll see

The reader UI is currently Russian-language; English localisation is a useful first contribution.

1. Select interests, optionally your city and profession, and public feeds.
2. Choose a reading mode: daily, minimal, vacation, focus, family, weekly, quiet or custom.
3. Select **«Собрать выпуск»** (Collect edition). Read it and close the app.

Use **«Пример выпуска»** (Sample edition) to see clearly labelled fictional cards without consuming a real edition. Sources can use RSS, Atom, JSON Feed, or an HTML page advertising a feed. Service links are bookmarks, not login or account integrations.

Collection is currently triggered by the reader or an external scheduler; it isn't a built-in continuous background news service. Closed-device push notifications are not implemented.

### Try the two example plugins without touching your personal edition

From the repository root:

```sh
docker compose run --rm --build demo
```

The initial image build downloads dependencies. The demo itself then runs without external networking, API keys or a GPU. It uses six synthetic items from [examples/bulletin.xml](examples/bulletin.xml), emits four cards, quarantines one and rejects one. Its temporary database is separate from your own edition.

## The information-hygiene language

The reader is one implementation of the language, not the language itself. Here's an example policy (save as `.qf`):

```text
/mode minimal
/limit 3
/topic Science
/topic Urban transport
/protect isolated
/when status equals draft then quarantine
/when title contains "sponsored content" then drop
/when score at_least 7 then boost
```

In the local browser, open [the developer console](http://127.0.0.1:8000/developer) and acknowledge its warning. Paste a policy and choose **«Проверить»** (Check) to preview; **«Применить»** (Apply) saves it. It is also possible to validate a policy using the CLI:

```sh
python -m core.language examples/morning.qf
```

Run it in the same activated environment and data directory as the node. To apply instead of previewing, append `--apply`. The interpreter validates the entire program before saving it atomically, and cannot change an already published edition. Rules cannot raise the daily budget above seven, remove quarantine, execute arbitrary code or publish emergency alerts.

See [LANGUAGE.md](LANGUAGE.md) for the current grammar (in Russian).

## Build your own client or filter

QuietFeed runs one owner-controlled node (FastAPI + Pydantic + SQLite). There is no shared server or registration, and nodes do not yet federate automatically. Clients can use any language that speaks the JSON/REST contracts.

| Interface | Purpose |
| --- | --- |
| `POST /ingest` | Submit a source item to the normal pipeline |
| `GET /digest/status` | Check readiness without freezing an edition |
| `GET /digest` | Get a finite edition; the first read freezes it, even if empty |
| `GET /protocol` | Base JSON schemas |
| `GET /extensions/protocol` | Extension schemas |
| `POST /sources/sync` | Start collecting chosen feeds without opening an edition |
| `GET /events?after=0` | Poll the bounded, sequenced event log |
| `POST /cortisol` | Small headline-filter regression benchmark; not a medical measure |

The HTTP hook stages are `source.fetch`, `before_analyze`, `after_analyze` and `rank`. A separate process receives the appropriate typed message and returns a bounded result. The core does not execute plugin code supplied by articles. The example [hook service](examples/hook_service.py) uses the manifest [examples/extensions.json](examples/extensions.json).

For the complete contracts and running examples, see [PROTOCOL.md](PROTOCOL.md), [EXTENSIONS.md](EXTENSIONS.md), and the exported [protocol.json](protocol.json) / [extensions.schema.json](extensions.schema.json). Runtime documentation is also available on [Swagger UI](http://127.0.0.1:8000/docs).

### Optional analysis engines

The default is `ENGINE=rules`. Docker Compose reads environment variables from `.env`; use [.env.example](.env.example). When running natively, set variables in your shell.

| Engine | What to set |
| --- | --- |
| `rules` | No API needed |
| `ollama` | `ENGINE_URL`, e.g. `http://host.docker.internal:11434/api/chat` in Docker; `ENGINE_MODEL` |
| `openai` | OpenAI-compatible Chat Completions URL, `ENGINE_MODEL`, `ENGINE_KEY` if needed |
| `external` | Full POST URL for your `EngineRequest` → `EngineResult` implementation, optional key |

The default `isolated` setting gives OpenAI/Ollama a set of candidate source sentences, without the profile; selection is checked against the source and scoring/actions are generated locally. A configured external engine receives the source item and a de-identified profile. `guarded` permits sending the full item and text profile to the chosen engine for free-form summarisation. `local` disables network engines and HTTP hooks; chosen public feeds can still be fetched. Always check the implications before connecting a remote provider. Models can be wrong.

### Emergency alerts and safety

A normal article or AI model cannot directly publish a red-bell alert. A proposal must be reviewed manually against two independent sources, or accepted from a separately authenticated configured provider with allowed domains. Alerts have an area, category, two HTTPS references, an expiration and revocation path. The current reader polls active alerts while its page is open (every 15 seconds and on return). It does not notify a closed device.

**This is not an official emergency-warning system.** Two URLs do not establish truth; the operator or provider is responsible for confirmation, geographic filtering and cancellation. Continue to rely on official alerts from your local emergency services.

The prototype binds its port to loopback and trusts the owner of the local browser. Do not expose it directly to the Internet or share the node key, database, private profile or `.env`. It is not a hardened public multi-tenant service. Filtering can miss context or discard useful facts; important decisions require reading the source.

## Develop and test

Python 3.12+ from the root:

```sh
python -m venv .venv
```

Activate on PowerShell with `.\.venv\Scripts\Activate.ps1`, or on Bash with `source .venv/bin/activate`, then:

```sh
python -m pip install -r requirements-dev.txt
python -m examples.demo
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

The 0.2 source passed 105 automated tests in the development environment. The Docker Compose configuration has been checked; a full Docker runtime test has not yet been verified on the development machine.

## Contribute

This is an early prototype; we are looking for people who care about attention, accurate sources, privacy and open standards. Start with [CONTRIBUTING.md](CONTRIBUTING.md) and see [the manifesto](MANIFESTO.md) (Russian). In particular, we welcome English UI translations, high-quality public feed adapters, and reproducible tests for harmful false positives and false negatives.

The concept and direction are human-led. The initial prototype and documentation were created with substantial AI assistance; AI-generated code still needs ordinary human review, tests and security scrutiny. Contributions should disclose substantial AI assistance where it affects review.

[MIT](LICENSE) · Built for a newspaper with a last page.
