# Contributing to QuietFeed

Thank you for helping build a newspaper people can finish. The project is in an early 0.2 prototype stage. You do not need to use the Russian UI or speak Russian to contribute; English issues and PRs are welcome as well.

## Good first contributions

These are proposed contribution areas, not pre-existing issue numbers.

| Task | Where to start | Acceptance check |
| --- | --- | --- |
| English reader UI | `web/app.js`, `web/developer.js`, HTML | Extract strings without changing command semantics; reader and developer warning work; keep Russian as an option |
| Better public feed compatibility | `core/feeds.py`, ingestor plugin | Add synthetic fixtures for RSS/Atom/JSON Feed variants; no network access in unit tests; preserve fetch limits and redirect protections |
| Improve false-positive / false-negative tests | `core/rules.py`, `core/benchmark.py`, tests | Show one harmful headline that should be caught and one legitimate headline that should survive; preserve fact/source/status and finite budget |
| A small independent client | `PROTOCOL.md`, `protocol.json`, CLI example | Demonstrate a finite, non-refreshable edition using only JSON/REST; show a clear end to reading |
| A minimal HTTP extension | `EXTENSIONS.md`, examples | Include a synthetic fixture and a failure test; no credentials or private user data; leave core bounds intact |
| Documentation and accessibility | README, `web/` | Reproduce an unclear step; keyboard navigation, clear contrast/labels, no surveillance or engagement loops |

Please do not add integrations to real emergency services as a "good first issue." Those require a clear threat model, verified source contracts, testing, geographic relevance and expiry/revocation. Use labelled synthetic fixtures for alert tests.

## Workflow

1. Open a GitHub issue with the problem, expected behaviour and a small reproducible example before a large change.
2. Fork and work on a focused branch. Run from the repository root using Python 3.12 or later.
3. Set up a virtual environment, activate it, and run:

```sh
python -m venv .venv
# Activate: source .venv/bin/activate
# PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m examples.demo
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
```

4. Add or update tests, and describe the trade-off and a case your change may misclassify. If the schema changes, update the exported contracts too (see protocol documentation). Submit a focused pull request with verification details.

## Design constraints

- The reader controls sources, profile and policies.
- One or two finite editions, at most seven cards in total per day (unless a mode lowers the bound); don't incentivise repeated checks.
- Keep a source link and document status; never equate a neutral tone with truth.
- Do not let ordinary ingestors, article text, model output or language commands publish an emergency alert.
- Don't collect telemetry, add engagement mechanics, expose the personal node to the Internet, or include keys, private profiles or live personal data in fixtures or screenshots.
- Use small, readable changes. Human review, tests and reproducibility matter more than who wrote a particular line. Disclose substantial AI assistance in your PR.

For a suspected security issue, do not post exploit details, keys or user data publicly. Report the minimum necessary information through an appropriate private GitHub route if available or ask the maintainer for a private channel.

See [the manifesto](MANIFESTO.md), [language grammar](LANGUAGE.md), and [extension contracts](EXTENSIONS.md). The project uses the [MIT license](LICENSE).
