# Building a local QuietFeed client

[Russian command reference](LANGUAGE.md) · [REST protocol](PROTOCOL.md) · [Extension schemas](extensions.schema.json) · [Browser implementation](web/library.js)

A `.qf` file is plain UTF-8. Each command changes a field on the current settings. Empty lines and lines beginning with `#` after trimming are ignored. The file limit is 64 KiB, 60,000 characters and 200 commands. HTTP requests also have a 65,536-byte limit **including JSON encoding** and require Content-Length. Never interpolate untrusted strings into commands. Use the JSON forms and a serializer, as in [recipe](web/commands.js).

## Write a small program

```text
# Keep existing sources, limits, topics and filters.
/balance constructive
/balance-after 2
```

This asks for a practical resource after two consecutive difficult items. Other choices are `calm`, `positive`, `mixed` and `off` (default). The interval is 1–3. The first matching quote within the same selected edition may move forward. The reorder stops before a document, a manually confirmed story or a card with impact at least 8. The local Russian and English word lists can miss context. No new facts, articles, scores or model requests are produced by this step. Verified alerts have a separate path. See [balance.py](core/balance.py) and the [boundary tests](tests/test_balance.py).

Start with [short.qf](examples/short.qf), [culture.qf](examples/culture.qf) or [constructive.qf](examples/constructive.qf). [review.qf](examples/review.qf) needs the developer context. [morning.qf](examples/morning.qf) also replaces interests, changes processing, configures outside sources and sets a prompt. Read it before applying it.

## Opt into the experimental prefilter

Use `/lab on` and `/lab off` to toggle the Russian rule set while keeping the thresholds. Use `/lab-settings` followed by a JSON object to replace all lab settings. Missing fields revert to their defaults. The [template](examples/lab.qf) also selects `/protect local`. Thresholds `importance`, `urgent`, `framing` and `attributed` are finite numbers from 0 to 1. Require `urgent >= importance` and an integer `short` from 1 to 1600. The higher importance threshold has no connection to emergency alerts.

Read `Explanation.lab` when present. Use `filtered` for effective exclusion and `outcome` for the final disposition. A protected document can have a `skip` suggestion without being excluded. The local rules always return `status: "unknown"`. Scores are text features with no probability or clinical interpretation. Refer to [LabSettings and LabResult](extensions.schema.json), [integration tests](tests/test_lab.py) and the [CLI guide](plugins/lab/REPORT.md). The reader accepts no configuration paths, ledgers or executable code in these settings.

## Choose a trust boundary

A node has one owner. A normal feed plugin uses a node bearer token and can read a single decision by reference. Library editing is restricted to the same-origin local owner interface. A node token alone cannot edit the library.

The example below runs **in a client served by this node**. Use the reader session with the `X-QuietFeed: reader` header and same-origin cookies. For developer commands, first display a warning about prompts and filtering and wait for the user to acknowledge it. Only then call `POST /reader/developer/confirm` and switch the library prefix to `/dev/programs`. Developer acknowledgement expires after 30 minutes. Reader and developer templates use separate namespaces. Both apply to the same active profile.

```js
import {api} from '/static/common.js';

await api('/reader/session', 'POST');
const path = '/reader/programs';
const library = await api(path);
const {program} = library.templates.find(t => t.id === 'constructive');
const plan = await api(path + '/preview', 'POST', {program});

// Render both sides of each change and every warning as plain text.
// Connect this function to a separate, explicit user confirmation.
async function applyReviewedText() {
  return api(path + '/apply', 'POST', {
    program,
    review_id: plan.review_id,
    consent: true
  });
}
```

For a new profile the plan includes a change like this one. Additional warnings depend on the processing settings.

```json
{"field":"balance","before":"off","after":"constructive"}
```

Check the proposed source addresses and active adapters, prompt, exclusions and processing choice. The server compiles the program again at apply time and checks both its text and the relevant settings. Changing either requires a fresh preview. Each scope keeps up to 32 pending reviews in memory for up to 15 minutes. A review identifier is single-use and lost at restart. Run one server worker for this local session model.

| Method under the chosen prefix | Request | Result |
| --- | --- | --- |
| `GET` | None | `Library` with built-ins and up to 12 user templates |
| `POST /preview` | `ProgramText` with `program` | `Preview` with `review_id`, `changes` and `warnings` |
| `POST /apply` | `ApplyProgram` | `{"applied":true}` after a single settings transaction |
| `POST` | `NamedProgram` with `name` and `program` | HTTP 201 and a `Template`. No activation |
| `DELETE /{id}` | User template ID from the same scope | `{"deleted":true}`. Active settings remain unchanged |

For HTTP 409, check whether collection is busy, the review is stale or a library name or limit conflicts. HTTP 411 and 413 indicate body framing or size problems. HTTP 422 means validation failed. A local session or developer acknowledgement may need renewal on 401 or 403. Export by writing the checked `program` text to a UTF-8 file. Names are display labels and never filesystem paths. Files can contain personal details, URL parameters and prompts. Inspect them before sharing. The application does not put its node key, provider credentials or reading history into an export.

Opening, validating, saving or applying a template never initiates a feed fetch, downloads code, registers an adapter, changes trusted issuers or publishes an alert. Future collection can use newly selected sources and previously configured network services. The existing `/reader/commands`, `/dev/commands` and CLI remain available for trusted direct callers. For file imports use the review flow above.

## Explain a plugin submission

```python
import os
import httpx

with httpx.Client(
    base_url=os.environ["QUIETFEED_URL"],
    headers={"Authorization": "Bearer " + os.environ["QUIETFEED_TOKEN"]},
    trust_env=False,
) as client:
    submitted = client.post(
        "/ingest",
        json={
            "title": "Synthetic example. Museum exhibition dates published.",
            "source_url": "https://sample.example.org/exhibit",
        },
    ).raise_for_status()
    ref = submitted.headers.get("X-QuietFeed-Decision")
    if ref:
        explanation = client.get("/decisions/" + ref).raise_for_status().json()
        print(explanation["outcome"], [step["code"] for step in explanation["steps"]])
```

Use a disposable test node for this write. A submitted item may later be published or deferred. A lookup never freezes an edition. The base `Receipt` and `Digest` schemas still use protocol 1.0. On older nodes the extra header may be absent. Handle a missing or expired explanation (404) without reconstructing reasons from today's rules. The reader window is finite, without a cursor. Avoid polling it as a feed.

The live schemas are at `GET /extensions/protocol`. Validate against individual top-level entries, which include their own definitions. To regenerate the checked-in schemas run `python -m core.contracts`. To test the complete interaction run `python -m tests.ui_smoke` with Playwright available to Node and a Chromium browser installed.
