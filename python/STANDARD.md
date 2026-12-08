---
domain: python
applies-to: any directory that uses ruff.toml and ty.toml from this folder
checked-with: ruff 0.15.21, ty 0.0.59
---

# Python standard

This file says what good Python looks like under this setup. Each rule below is a statement with a stable ID, called a slug. A finding cites the slug, so it means the same thing in a lint message, a review comment, or a `noqa` reason.

The format follows Cloudflare's Codex ([How Cloudflare enforces engineering standards using AI](https://blog.cloudflare.com/engineering-standards-enforcement/)). Standards are written first. A tool enforces a statement only when the tool can check it mechanically. A reviewer, either a person or an agent, checks the rest.

## How to read a statement

- **Level.** MUST and SHOULD mean what RFC 2119 says. Break a SHOULD only when you can say why.
- **Status.** `enforced` means a rule in `ruff.toml` or `ty.toml` fails the check today. `approved` means a reviewer flags it, but nothing blocks it.
- **Check.** This is the rule that catches a violation. `candidate` means the rule exists, catches a test violation, and is not turned on yet. `review` means no ruff or ty rule caught the test violation. Coverage lists what was tested.
- **Promotion.** To move a statement from `approved` to `enforced`, add its candidate rule to the config. Do not change its slug.
- **Exceptions.** A suppression names the code and the slug, as in `# noqa: BLE001  py-no-blind-except: CLI entry point`. A bare `# noqa` or `# type: ignore` is a violation of `py-suppress-with-reason`.

## Statements

### Setup

**`py-declare-python-version`** · MUST · approved · review
Declare `requires-python` in the project's `pyproject.toml`. Without it, the two tools disagree. Ruff applies Python 3.10 rules and does not report syntax that 3.10 lacks. ty assumed Python 3.14 on this machine. Neither tool reads PEP 723 script metadata, so a standalone script gets the same mismatch.

**`py-pass-the-checks`** · MUST · enforced · `ruff check`, `ruff format --check`, `ty check`
All three exit clean. Run them from the project root. Under the fallback, ruff treats the working directory as the root for first-party imports, so `I` sorts imports differently when run from a parent directory. Format with `ruff format`. Do not hand-align code.

**`py-suppress-with-reason`** · MUST · approved · candidate `PGH003`
Every `noqa` or `type: ignore` names its code and gives a reason.

### Types

**`py-annotate-signatures`** · MUST · approved · candidate `ANN`
Annotate every parameter and return type.

**`py-no-any`** · MUST · approved · candidate `TID251` banning `typing.Any` and `typing.cast`
Narrow with `match`, `isinstance`, or a `TypeIs` function instead. `TID251` only bans the import. An `Any` that leaks out of an untyped call such as `json.loads` is covered by `py-external-data-is-object`.

**`py-parameterize-generics`** · MUST · enforced · ty `missing-type-argument`
Write `re.Match[str]`, not `re.Match`.

**`py-current-syntax`** · MUST · enforced · `UP`
Write `X | None`, `list[int]`, and `type Alias = ...` as far as `requires-python` allows.

**`py-external-data-is-object`** · MUST · approved · review
Assign data from outside the program to an `object` variable, as in `raw: object = json.loads(text)`, and parse it into domain types right away. This covers JSON, files, env, request bodies, and database rows. No check catches this. ty does not report `Any` flowing out of `json.loads`.

**`py-parse-dont-validate`** · MUST · approved · review
Parsing happens once, at the boundary. Past it, trust the types. Do not re-check them. State an invariant with a plain `assert`.

**`py-newtype-from-a-parser`** · SHOULD · approved · review
Give each meaningful primitive its own `NewType`. Create a value of it only in a function that checks the input.

**`py-frozen-records`** · SHOULD · approved · review
Model a record as `@dataclass(frozen=True, slots=True)`. Take `Sequence` and `Mapping` in signatures, not `list` and `dict`.

**`py-variants-are-unions`** · MUST · approved · review
Model variants as a union of record types. Branch with `match`, and end the `match` with `case _: assert_never(x)`. ty reports a missing case only when `assert_never` is there.

**`py-keyword-only-flags`** · SHOULD · approved · candidate `FBT`
Make boolean parameters, and runs of same-typed parameters, keyword-only with `*`.

**`py-no-shared-mutable-defaults`** · MUST · enforced · `B006`, `B008`
Defaults are evaluated once and shared by every call.

### Errors

**`py-exception-per-domain`** · SHOULD · approved · review
Each domain module defines a base exception. Its expected failures subclass it. Each one is a `@dataclass` that carries the data a handler needs. A handler never parses the message.

**`py-document-raises`** · MUST · approved · candidate `DOC501` (preview)
List every expected failure in the docstring's `Raises:` section. The type checker cannot see exceptions, so this section is the only record of them.

**`py-chain-raised-errors`** · MUST · enforced · `B904`
A `raise` inside `except` uses `from err`, or `from None` when the cause is an internal detail.

**`py-no-blind-except`** · MUST · enforced · `BLE001`, `E722`
Catch the narrowest class, and only where the code can decide what to do. `except Exception` is allowed only in the outermost entry point.

**`py-narrow-try`** · SHOULD · approved · review
Put only the call that raises in `try`. Put the success path in `else:`. `TRY300` did not fire on a test case, so this rule stays with review.

**`py-collect-input-errors`** · SHOULD · approved · review
When a person wrote the input, report every problem in one pass.

**`py-log-once`** · SHOULD · approved · review
Log an error once, where it is handled. Never log it and then re-raise it.

**`py-close-with-with`** · MUST · approved · candidate `SIM115`
Release resources with `with` or `async with`.

### Effects

**`py-io-at-the-edges`** · SHOULD · approved · review
Keep business logic in plain functions that take and return values. Do the reading, writing, and logging in the entry point.

**`py-no-module-state`** · MUST · approved · review
Module-level variables are not mutated, and importing a module has no side effects.

**`py-no-print`** · SHOULD · approved · candidate `T20`
Shipped code logs, or writes to `sys.stdout` on purpose. Scripts are exempt.

**`py-lazy-log-args`** · SHOULD · approved · candidate `G004`
Pass values as logging arguments, as in `logger.info("user %s", user)`, not as an f-string.

**`py-await-every-task`** · MUST · approved · candidate `RUF006`
Run concurrent work in `asyncio.TaskGroup`. Do not start a `create_task` and drop it.

### Style

**`py-no-unused-args`** · MUST · enforced · `ARG`
Prefix the name with `_` when an interface requires the parameter.

**`py-comprehensions`** · SHOULD · enforced · `C417`
Use a comprehension, not `map(lambda ...)`.

**`py-sorted-imports`** · MUST · enforced · `I`

**`py-no-dead-comments`** · SHOULD · approved · candidate `ERA001` for commented-out code, review for the rest
Do not leave commented-out code. Write a comment only for context the code cannot show, such as an outside constraint or the source of a rule.

### Tests

**`py-test-failures-by-type`** · MUST · approved · candidate `PT011`
Use `pytest.raises(SpecificError)` and assert on its fields, not its message.

**`py-test-laws`** · SHOULD · approved · review
When a function obeys a law, such as "transfers do not create money", test the law with hypothesis. Check how many generated cases reach the assertion.

## Coverage

This table comes from one test file that breaks each statement once, checked under the fallback and under the fallback plus every candidate rule.

| Caught by the fallback today | Caught only with candidates | Caught by nothing |
|---|---|---|
| `B006`, `B904`, `BLE001`, `UP045`, `ARG001`, ty `missing-type-argument` | `ANN001`, `ANN201`, `TID251`, `PGH003`, `FBT001`, `T201`, `DOC501`, `SIM115`, `RUF006`, `G004`, `ERA001`, `PT011` | `Any` from `json.loads`, a mutable record dataclass, a `match` without `assert_never`, mutated module state, a `try` around more than the raising call |

The last column is review work. No ruff or ty rule here covers those violations.
