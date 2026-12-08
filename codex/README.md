# Codex

These files hold code-quality rules. Each line in a `.jsonl` file is one rule, called a statement. A reviewer, whether a person or an agent, checks a change against the statements and cites each finding by its slug.

The format follows Cloudflare's Codex, described in [How Cloudflare enforces engineering standards using AI](https://blog.cloudflare.com/engineering-standards-enforcement/). Cloudflare writes each standard as an RFC and pulls every MUST and SHOULD into JSON, so an agent can load only the rules that apply to a change. These files skip the RFC step: the statements are the source.

## Layout

The statements are split by what their wording depends on:

```
codex/
  shared/     rules whose text is the same in any language
  python/     rules whose text depends on the language, written for Python
  go/         the same, written for Go
  typescript/ the same, written for TypeScript 5.8 and Node 22
  bash/       the same, written for bash 4.4 and later
  platform/   kubernetes and helm manifests
```

A rule goes in `shared/` when a reviewer can decide pass or fail from its text without knowing the language's idioms, such as remote API contracts, alerts, or dead code. A rule goes in a language folder when the language changes how it is followed: how errors are raised or returned, how variants are modeled, which call needs a timeout. Each language writes such a rule in its own terms, so `keep-the-original-error-as-cause` says `raise ... from err` in Python and `%w` in Go.

| Folder | Statements | MUST |
|---|---|---|
| `shared/` | 83 | 33 |
| `python/` | 76 | 49 |
| `go/` | 84 | 53 |
| `typescript/` | 82 | 52 |
| `bash/` | 30 | 24 |
| `platform/` | 50 | 27 |

Inside each folder, files are named by area. Not every folder has every area.

| Area | Covers | shared | python | go | typescript | bash |
|---|---|---|---|---|---|---|
| `error-handling` | expected failures vs. bugs, where to handle errors, retries, messages | 7 | 15 | 16 | 14 | 6 |
| `type-design` | modeling data, illegal states, unions, primitives, signatures | 5 | 17 | 21 | 23 | |
| `interface-design` | function signatures, module boundaries, remote APIs, compatibility | 12 | 7 | 6 | 7 | 5 |
| `state-and-effects` | mutable state, I/O at the edges, configuration, operations that converge | 9 | 3 | 4 | 4 | 3 |
| `boundaries` | parsing input into types, schemas, coercion, text parsing | 6 | 5 | 5 | 5 | 5 |
| `simplicity` | scope, when to extract or inline, dead code, dependencies | 9 | | | | 1 |
| `readability` | naming, comments, docs | 7 | 3 | 3 | 3 | 2 |
| `testing` | what to assert, trusting tests, property tests, mocks, mutation testing, fuzzing, differential testing | 17 | 9 | 11 | 6 | 2 |
| `concurrency` | scoped tasks, races, locks, timeouts, bounds, shutdown | 3 | 7 | 9 | 8 | 2 |
| `observability` | logs, metrics, correlation ids, alerts | 4 | 3 | 3 | 3 | |
| `security` | secrets, injection, input limits, authorization | 4 | 7 | 6 | 9 | 4 |

`platform/` holds `kubernetes.jsonl` (20), `helm.jsonl` (23), and `policy.jsonl` (7). Their statements use `refines` to name the shared or Kubernetes statements they apply. `helm` refines `kubernetes`, because a chart renders manifests, so a chart review loads both files. `policy` covers the policies that check rendered manifests against these standards in CI and in the cluster.

### Slugs across folders

One slug means one intent. When Python and Go both have `keep-the-original-error-as-cause`, the two statements are the same rule written for each language. A slug is unique within a folder, and a language folder never reuses a slug from `shared/`, so a review that loads `shared/` plus one language never sees the same slug twice.

Some slugs exist in only one language. Either the trap exists only there, such as `no-mutable-default-arguments` in Python, `return-the-error-interface` in Go, `no-prototype-pollution` in TypeScript, or `quote-every-expansion` in bash, or the language makes the rule moot, as Go's lack of an event loop does for `no-blocking-calls-on-the-event-loop`. Bash has no type-design file: `bash-is-for-glue` moves a script to Python or Go before it needs one. `check.py` prints these slugs on every run, so a new gap is a visible decision.

### Explanations

Each of `shared/`, `python/`, `go/`, `typescript/`, and `bash/` has an `EXPLAINED.md` that gives every statement in the folder with the failure it prevents and a before/after example. The open questions about which rules to keep are at the end of [`shared/EXPLAINED.md`](shared/EXPLAINED.md).

## Statement format

```json
{"slug": "log-an-error-once", "area": "error-handling", "section": "Where to handle", "level": "MUST", "status": "approved", "stages": ["implementation"], "text": "An error MUST be logged once, where it is handled. Code MUST NOT log an error and then rethrow it.", "why": "Log-and-rethrow produces several log entries for one failure, and readers cannot tell how many failures happened."}
```

| Field | Meaning |
|---|---|
| `slug` | A stable id, unique within its folder and never shared between `shared/` and another folder. Never rename a slug or reuse it for a different rule. To change a rule's meaning, retire the old slug and add a new one. |
| `area` | The file the statement lives in, without `.jsonl`. The folder is not part of it. |
| `section` | A heading that groups related statements inside an area. |
| `level` | `MUST` or `SHOULD`, as RFC 2119 defines them. The text uses only that keyword, with or without `NOT`. A rule that needs both is written as two statements. |
| `status` | `approved` gives findings that do not block a change. `enforced` blocks a change that breaks a MUST. `retired` keeps the slug reserved but no longer applies it. |
| `stages` | When the rule applies: `design`, `implementation`, `test`, or `operations`. A design review loads `design` statements. A code review loads `implementation` and `test`. |
| `text` | The rule, written so a reviewer can decide pass or fail from a diff. |
| `why` | The failure the rule prevents. A reviewer uses it to judge edge cases. |
| `refines` | Optional. Statements in the same folder or in `shared/` that this one applies. Used by `platform/`. |

## Lifecycle

Every statement starts as `approved`: reviewers flag violations, and nothing blocks. Promote a statement to `enforced` once it has been applied for a while without false positives. Cloudflare uses this two-step rollout so that teams have time to adjust before a rule blocks their changes.

When a linter can check a statement mechanically, the lint rule can take over that check. The statement and its slug stay, so a lint finding and a review finding about the same rule cite the same slug.

## Using it in review

1. Load `shared/` and the folder for the change's language, or `platform/` for manifests and charts. Within them, pick the areas the change touches.
2. Keep the statements whose `stages` match the review: `design` for a spec, or `implementation` and `test` for a diff.
3. For each violation, report the slug, the location, and what breaks the rule. Quote `text` only when the reader needs it.
4. Block only on an `enforced` MUST. Report everything else as a recommendation.

## Checking the files

```sh
python3 codex/check.py
```

The script checks the following, and exits 1 if any check fails:

- Every line is valid JSON with the required fields.
- Slugs are kebab-case and unique within each folder, and no folder reuses a slug from `shared/`.
- `area` matches the file name.
- `level`, `status`, and `stages` use the allowed values.
- The text uses only its own level keyword.
- Every `refines` target exists in the same folder or in `shared/`.
- No `.jsonl` file sits in the codex root.
- Every folder with an `EXPLAINED.md` has exactly one entry per statement, and no entry for a slug that does not exist.
- Every copy of the codex in a document next to it is up to date. See [Copies in other documents](#copies-in-other-documents).

It also prints the slugs that exist in only one language folder. Those lines are information, not failures.

## Copies in other documents

A document that must work on its own, such as [`verification/SETUP.md`](../verification/SETUP.md), copies the statements it depends on between two markers:

```markdown
<!-- codex:begin shared/testing go/type-design:nil-safety-is-checked -->
<!-- codex:end -->
```

The opening marker lists the sources. `folder/area` copies a whole file. `folder/area:slug,slug` copies some of its statements. `check.py` fails when a copy differs from the statements, and `python3 codex/check.py --write` rewrites every copy. Edit the statements, never the copy.
