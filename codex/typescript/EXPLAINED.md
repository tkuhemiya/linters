# TypeScript rules explained

Each rule in `typescript/` with the failure it prevents and a before/after example. A TypeScript review loads these together with `shared/`. The **Rule** line is the statement's text.

The line under each heading names the statement's file and where the rule came from:

- **themiya**: the `themiya-mode` skill (`lang/typescript.md`, `types.md`, `errors.md`, `code.md`)
- **cursor**: Cursor's `typescript-best-practices` skill
- **anti-slop**: the Oxlint rules in `dmmulroy/anti-slop`
- **py/go**: the same slug exists in `python/` or `go/`, with the same intent
- **new**: a TypeScript trap that none of the sources cover

Each entry ends with a **Check**: the compiler flag or lint rule that could enforce it. None has been run yet. They are candidates to verify when a TypeScript lint config is built, the way `python/STANDARD.md` was.

Rules specific to the Effect library are left out. A repo that uses Effect gets the general rules and nothing Effect-specific.

## Contents

1. [Type design](#type-design) (23)
2. [Boundaries](#boundaries) (5)
3. [Error handling](#error-handling) (14)
4. [Interface design](#interface-design) (7)
5. [State and effects](#state-and-effects) (4)
6. [Readability](#readability) (3)
7. [Testing](#testing) (6)
8. [Concurrency](#concurrency) (8)
9. [Observability](#observability) (3)
10. [Security](#security) (9)

## Defaults these rules settle

These choices come up in almost every TypeScript change. They are settled here so agents stop asking.

| Question | Default | Reason |
|---|---|---|
| Discriminant field name | `kind` | Cursor says to pick one name per repo. |
| Absent value | `undefined`. `null` only where an external format sends it. | One kind of nothing. `Map.get`, optional properties, and `?.` all produce `undefined`. |
| Closed sets | String literal unions. No `enum`. | `enum` emits runtime code, and Node's type stripping rejects it. |
| Expected failures | Returned as a `Result` union. `throw` only for defects. | From `lang/typescript.md`. |
| `unknown` in signatures | Allowed on a parse function's input, a type guard's subject, and an error's `cause`. Nowhere else. | anti-slop also rejects it on parse functions. Cursor's `parseUser(input: unknown)` needs it. |
| Schema library | The repo's own. Zod when the repo has none and needs one. | Cursor's examples use Zod. One library per repo. |
| Minimum versions | TypeScript 5.8, Node 22 | 5.8 adds `erasableSyntaxOnly`. Node 20 left support in April 2026. |
| Tools in examples | Vitest, fast-check, pino | The rules themselves say "the repo's test runner" and "the project's logger". |

## Not adopted

| Source rule | Reason |
|---|---|
| anti-slop `no-array-filter-map` | A performance micro-rule. `filter().map()` is the clearest form, and iterator helpers need runtime support. It conflicts with `shared/simplest-solution-to-the-whole-problem`. |
| anti-slop `no-runtime-typeof` | It bans `typeof` outside type guards, but `typeof` is the right way to narrow a `string \| number` union. The real problem it targets, hand-written checks on external data, is covered by `one-schema-per-external-shape`. |
| anti-slop `no-conditional-empty-object-spread` | Under `exactOptionalPropertyTypes`, which `compiler-strictness-stays-on` requires, `...(x === undefined ? {} : { x })` is the correct way to omit a field. |
| anti-slop `require-readable-spacing` | Blank lines are the formatter's job, not a review rule. |
| anti-slop `no-reflect-apply`, `no-reflect-get` | Both return `any`, so `no-unchecked-type-conversions` already catches them. No separate slug. |
| anti-slop `no-chained-type-assertions`, `no-widen-then-assert` | Merged into `no-unchecked-type-conversions`. |
| anti-slop `no-unknown-parameters`, `no-unknown-returns`, `no-unknown-type-aliases`, `no-unsafe-dictionary-type`, `no-object-parameters` | Merged into `unknown-stops-at-the-parse`. |
| anti-slop `no-shape-in-symbol-names` | Merged into `names-say-what-a-value-means`. |
| Cursor "persisted JSON: versioned blob" | Covered by `one-schema-per-external-shape` and `shared/decide-unknown-field-handling`. |
| Cursor "verify UI in a running build" | Covered by `shared/run-real-code-over-mocks`. |
| anti-slop's five Effect rules, and Effect guidance in `lang/typescript.md` | Effect-specific rules are out of scope for this codex. |

---

## Type design

### `make-illegal-states-unrepresentable` · MUST
`type-design.jsonl` · themiya, cursor · py/go

**Rule:** Types MUST be shaped so invalid combinations cannot be constructed: a discriminated union instead of one object type with fields that only some states use, and a checking constructor for constraints a type cannot express.

**Why:** A check can be forgotten at one call site. A value that cannot be constructed needs no check anywhere.

```ts
// Bad: { status: "shipped" } with no tracking number type-checks
type Order = { status: "pending" | "shipped"; trackingNumber?: string };

// Good: a shipped order without a tracking number cannot be written
type Order =
  | { kind: "pending" }
  | { kind: "shipped"; trackingNumber: TrackingNumber };
```

**Check:** review.

### `one-state-field-not-several-booleans` · MUST
`type-design.jsonl` · themiya, cursor · py/go

**Rule:** Stateful data MUST use one state field, a literal union or a discriminated union, instead of several `boolean` or optional fields that must agree with each other.

**Why:** Two booleans and two optional fields allow 16 combinations. Three of them are real, and every reader has to defend against the other 13.

```ts
// Bad: { loading: true, failed: true, diff } is a legal value
type DiffState = { loading: boolean; failed: boolean; diff?: GitDiff; error?: LoadError };

// Good: only the three real states exist
type DiffState =
  | { kind: "loading" }
  | { kind: "ready"; diff: GitDiff }
  | { kind: "failed"; error: LoadError };
```

**Check:** review.

### `variants-are-tagged-unions` · MUST
`type-design.jsonl` · themiya, cursor · py/go

**Rule:** Data that comes in several kinds MUST be a discriminated union with one literal field named `kind`, one member per kind. It MUST NOT be one object type with optional fields that only some kinds use.

**Why:** With optional fields, every reader must know which fields go with which kind. With a discriminant, `switch (p.kind)` narrows each branch and the compiler enforces the pairing. One field name across the repo means no module uses `type` while another uses `tag`.

```ts
// Bad: which fields does a bank transfer have?
type Payment = { method: string; last4?: string; iban?: string };

// Good
type Payment =
  | { kind: "card"; last4: string }
  | { kind: "bankTransfer"; iban: Iban };
```

**Check:** review.

### `branch-over-every-variant` · MUST
`type-design.jsonl` · themiya, cursor · py/go

**Rule:** A `switch` over a union's discriminant MUST end with `default: { const _exhaustive: never = x; }`, so the compiler reports every member that is not handled. It MUST NOT end with a `default` that returns a fallback value.

**Why:** A fallback `default` turns a new variant into silently wrong output. The `never` line turns it into a compile error at every switch that needs updating.

```ts
function label(p: Payment): string {
  switch (p.kind) {
    case "card":
      return `Card ending ${p.last4}`;
    case "bankTransfer":
      return `Transfer from ${p.iban}`;
    default: {
      const _exhaustive: never = p; // add { kind: "wallet" } and this fails to compile
      return _exhaustive;
    }
  }
}

// Bad: a new kind compiles and shows "Unknown" in production
//   default: return "Unknown";
```

**Check:** `@typescript-eslint/switch-exhaustiveness-check`.

### `distinct-types-for-meaningful-primitives` · SHOULD
`type-design.jsonl` · themiya, cursor · py/go

**Rule:** Primitives with domain meaning SHOULD get a branded type, as in `type UserId = string & { readonly __brand: "UserId" }`, so a `UserId` cannot be passed where an `OrderId` is expected.

**Why:** Two `string` ids are interchangeable to the compiler. Swapping them compiles and refunds the wrong order.

```ts
// Bad: both are string, so swapped arguments compile
function refund(orderId: string, approvedBy: string): void {}
refund(user.id, order.id);

// Good: swapped arguments are a compile error
type UserId = string & { readonly __brand: "UserId" };
type OrderId = string & { readonly __brand: "OrderId" };
function refund(orderId: OrderId, approvedBy: UserId): void {}
```

**Check:** review.

### `refined-types-come-from-a-checking-constructor` · MUST
`type-design.jsonl` · themiya, cursor · py/go

**Rule:** A branded value MUST be created only by a type guard or parse function that checks its invariant, or by a schema's `.brand()`. Code MUST NOT create one with `as`.

**Why:** A brand is a claim that the value was checked. `as Email` makes the claim without the check, and every function downstream trusts it.

```ts
// Bad: the brand now lies
const email = req.body.email as Email;

// Good: a guard that checks, then the brand flows from narrowing
function isEmail(s: string): s is Email {
  return EMAIL_PATTERN.test(s);
}

// Good: the schema checks and brands in one place
const EmailSchema = z.string().regex(EMAIL_PATTERN).brand<"Email">();
```

**Check:** `@typescript-eslint/consistent-type-assertions` with `assertionStyle: "never"`.

### `closed-sets-are-literal-unions` · MUST
`type-design.jsonl` · themiya · new (Python and Go use `closed-sets-are-enums` for the same intent)

**Rule:** A closed set of values MUST be a union of string literals, such as `type Role = "admin" | "member"`, written out or derived from an `as const` array or a schema enum. Code MUST NOT declare a TypeScript `enum`.

**Why:** `enum` is the main TypeScript feature that emits runtime code, so Node's type stripping and `erasableSyntaxOnly` reject it. A numeric enum also writes `{"role":0}` to logs and JSON, which nobody can read. A literal union narrows in `switch` and matches what the wire already carries.

```ts
// Bad
enum Role { Admin, Member } // JSON: {"role":0}

// Good
const ROLES = ["admin", "member"] as const;
type Role = (typeof ROLES)[number]; // "admin" | "member"
```

The slug differs from Python and Go on purpose. A finding named `closed-sets-are-enums` on code that declares an `enum` would read backwards.

**Check:** `erasableSyntaxOnly` in `tsconfig.json`.

### `units-are-in-the-type-or-the-name` · MUST
`type-design.jsonl` · py/go

**Rule:** A number that holds a duration, size, or rate MUST carry its unit in its name, as in `timeoutMs` or `sizeBytes`, or in a branded type.

**Why:** `setTimeout` takes milliseconds, and most config files use seconds. `timeout: 30` meant for seconds fires after 30 ms.

```ts
// Bad
const config = { timeout: 30 };
setTimeout(retry, config.timeout); // 30 ms

// Good
const config = { timeoutMs: 30_000 };
```

**Check:** review.

### `money-is-not-a-float` · MUST
`type-design.jsonl` · py/go

**Rule:** Money MUST NOT be a fractional `number`. It MUST be an integer count of the smallest unit, as a `bigint` or a `number` checked with `Number.isSafeInteger`, or a decimal library value, kept together with its currency.

**Why:** `0.1 + 0.2 === 0.3` is `false`. Sums of prices drift by a cent, and invoices stop matching the ledger.

```ts
// Bad
type Price = { amount: number }; // 19.99

// Good
type Money = { minorUnits: bigint; currency: CurrencyCode }; // 1999n, "EUR"
```

**Check:** review.

### `absence-is-explicit-in-the-type` · MUST
`type-design.jsonl` · py/go

**Rule:** A value that may be absent MUST be typed `T | undefined` or be an optional property. Absence MUST NOT be signaled with a sentinel such as `-1`, `""`, `0`, or `new Date(0)`.

**Why:** A sentinel is a valid value of the type, so the compiler can't make callers handle it. `-1` passed to `slice` silently means "the last item".

```ts
// Bad
function findSlot(day: Day): number { /* ... */ return -1; }
items.slice(findSlot(day)); // slice(-1): the last item, no error

// Good
function findSlot(day: Day): SlotIndex | undefined { /* ... */ }
```

**Check:** review.

### `undefined-is-the-absent-value` · SHOULD
`type-design.jsonl` · new

**Rule:** Code SHOULD use `undefined` for an absent value, through optional properties and `T | undefined`. It SHOULD use `null` only where an external format, such as a JSON API or a database column, sends `null`, and SHOULD convert it to `undefined` at the parse.

**Why:** Two kinds of nothing mean every check must cover both. `if (x === null)` misses `undefined`, and `x?.y` produces `undefined` even when the field was declared `null`.

```ts
// Bad: nickname can be null, avatar can be undefined
type User = { nickname: string | null; avatar?: Url };

// Good
type User = { nickname?: string; avatar?: Url };
```

**Check:** `unicorn/no-null`.

### `instants-are-unambiguous` · MUST
`type-design.jsonl` · py/go

**Rule:** An instant MUST be held as a `Date`, an epoch-milliseconds `number` whose name ends in `Ms`, a `Temporal.Instant` where the runtime has one, or an ISO 8601 string with an offset. Code MUST NOT parse a date-time string without an offset into an instant.

**Why:** `new Date("2026-03-10")` is midnight UTC, but `new Date("2026-03-10T09:00")` is 09:00 in the machine's time zone. The same code gives different instants on a laptop and in a UTC container.

```ts
// Bad: local time on one machine, UTC on another
const startsAt = new Date(`${form.date}T${form.time}`);

// Good: the offset is part of the input
const startsAt = new Date(`${form.date}T${form.time}${form.utcOffset}`); // "...T09:00+05:30"
```

**Check:** review.

### `derive-types-from-the-owning-source` · SHOULD
`type-design.jsonl` · themiya, cursor · py/go

**Rule:** A type for an external shape SHOULD come from the source that owns it: the SDK's types, types generated from an OpenAPI spec, GraphQL schema, or `.proto` file, the ORM's inferred row type, or `z.infer` of the schema. A narrower type SHOULD be built from those with `Pick`, `Omit`, `Parameters`, `ReturnType`, `Awaited`, or `typeof` instead of a new hand-written interface.

**Why:** A hand-written copy drifts when the source changes, and the compiler can't see the drift.

```ts
// Bad: a copy of the generated type, out of date the next time the proto changes
type CheckSummary = { totalCount: number; checks: { name: string; status: string }[] };

// Good
import type { ChecksMessage } from "./gen/checks_pb";
function renderChecks(summary: Pick<ChecksMessage, "totalCount" | "checks">): Html {}
```

**Check:** review.

### `immutable-by-default` · SHOULD
`type-design.jsonl` · themiya · py/go

**Rule:** Object types SHOULD mark fields `readonly`, and arrays, maps, and sets in types and signatures SHOULD be `readonly T[]`, `ReadonlyMap`, and `ReadonlySet`. A change SHOULD produce a new value, with spread syntax or `toSorted`, `toSpliced`, and `with`.

**Why:** A mutable value shared between two owners changes under one of them. `readonly` makes the compiler reject the write instead of a reader finding it in a debugger.

```ts
type Cart = { readonly items: readonly LineItem[]; readonly currency: CurrencyCode };

cart.items.push(item); // compile error
const next: Cart = { ...cart, items: [...cart.items, item] };
```

**Check:** `@typescript-eslint/prefer-readonly-parameter-types` (noisy; try before enabling).

### `signatures-claim-everything-true` · SHOULD
`type-design.jsonl` · themiya · py/go

**Rule:** A signature SHOULD state as much as is true: no `| undefined` where a value is always present, `readonly` where an argument is not mutated, a branded type for each domain value, and an error union that names each failure.

**Why:** A weak signature pushes checks onto every caller. Each caller handles `undefined` that never happens, or skips the check where it does.

```ts
// Bad: callers always pass a parsed id, and "missing" is a failure here, not normal absence
function findUser(id: string): Promise<User | undefined>;

// Good
function getUser(id: UserId): Promise<Result<User, UserNotFound>>;
```

**Check:** review.

### `no-unchecked-type-conversions` · MUST
`type-design.jsonl` · themiya, cursor, anti-slop · py/go

**Rule:** Code MUST NOT use `any`, a non-null assertion `!`, or a type assertion (`x as T` or `<T>x`) other than `as const`, unless the assertion carries a `// SAFETY:` comment as `escape-hatches-need-a-reason` requires. A double assertion such as `x as unknown as T` MUST NOT appear even with a comment.

**Why:** Each one tells the compiler to stop checking. `as User` on a response body compiles, then fails three calls later with `Cannot read properties of undefined`, far from the cause.

```ts
// Bad
const user = (await res.json()) as User;
const first = users[0]!;
const config = loaded as unknown as Config;

// Good
const user = UserSchema.parse(await res.json());
const first = users[0];
if (first === undefined) return { ok: false, error: { kind: "NoUsers" } };
```

**Check:** `@typescript-eslint/no-explicit-any`, the `@typescript-eslint/no-unsafe-*` rules, `consistent-type-assertions` (`assertionStyle: "never"`), `no-non-null-assertion`, anti-slop `no-chained-type-assertions` and `no-widen-then-assert`.

### `narrow-by-checking` · SHOULD
`type-design.jsonl` · themiya, cursor · py/go

**Rule:** Code SHOULD narrow a type with, in order of preference, a `switch` on the discriminant, the `in` operator, `typeof` or `instanceof`, and a type guard function.

**Why:** Each step down the list relies more on hand-written code that can be wrong. A discriminant switch is checked entirely by the compiler.

```ts
function area(s: Shape): number {
  switch (s.kind) {
    case "circle":
      return Math.PI * s.radius ** 2;
    case "rect":
      return s.width * s.height;
    default: {
      const _exhaustive: never = s;
      return _exhaustive;
    }
  }
}
```

**Check:** review.

### `type-guards-check-everything-they-claim` · MUST
`type-design.jsonl` · themiya, cursor, anti-slop · new

**Rule:** A function whose return type is `x is T` or `asserts x is T` MUST check every property of `T` that callers rely on. It MUST be named `isX` or `hasX` for `x is T`, and `assertX` for `asserts x is T`.

**Why:** A guard that lies is worse than `as`. The bug hides behind a name that says the value is safe.

```ts
// Bad: claims User, checks only id. user.email.toLowerCase() crashes later.
function isUser(x: unknown): x is User {
  return typeof x === "object" && x !== null && "id" in x;
}

// Good
function isUser(x: unknown): x is User {
  return UserSchema.safeParse(x).success;
}
```

anti-slop adds a related point: call the guard while the value is still `unknown`, at the boundary. Calling `isUser` on a value already typed `User` widens it back to `unknown` for no reason.

**Check:** review.

### `escape-hatches-need-a-reason` · MUST
`type-design.jsonl` · themiya, anti-slop · py/go

**Rule:** An `eslint-disable` comment MUST name the rule and give a reason after `--`. A `@ts-expect-error` comment MUST give a reason. Code MUST NOT use `@ts-ignore` or `@ts-nocheck`. A type assertion allowed by `no-unchecked-type-conversions` MUST have a `// SAFETY:` comment on the line above that says what proved the type.

**Why:** A bare suppression can't be reviewed or removed later. `@ts-ignore` stays silent after the error it hid is fixed, while `@ts-expect-error` fails the build when there is no error left to suppress.

```ts
// Bad
// @ts-ignore
fetch(url, { dispatcher });

// Good
// @ts-expect-error -- lib.dom's RequestInit lacks undici's dispatcher option
fetch(url, { dispatcher });

// SAFETY: the keys come from Object.keys of a value typed Record<Region, Price>
const regions = Object.keys(prices) as Region[];
```

**Check:** `@typescript-eslint/ban-ts-comment`, `eslint-comments/require-description`, anti-slop `require-safety-comment-for-type-assertion`.

### `satisfies-instead-of-widening-annotations` · SHOULD
`type-design.jsonl` · themiya, cursor, anti-slop · new

**Rule:** A literal checked against a wider type SHOULD use `satisfies T` instead of a `: T` annotation or `as T`, so the value keeps its known keys and literal types.

**Why:** The annotation throws away what the compiler knew. A typo in a key then compiles.

```ts
// Bad: any string is now a valid key, so the typo compiles
const handlers: Record<string, Handler> = { start, stop };
handlers.strat;

// Good: the keys stay known, and the typo is a compile error
const handlers = { start, stop } satisfies Record<string, Handler>;
handlers.strat;
```

**Check:** anti-slop `no-known-value-widening`.

### `keep-the-loose-type-while-it-is-total` · SHOULD
`type-design.jsonl` · themiya, cursor · new

**Rule:** A type SHOULD stay loose, such as `T[]`, while every operation on it is total. It SHOULD be strengthened, for example to `type NonEmpty<T> = readonly [T, ...T[]]`, where the loose type forces a `!`, a cast, or a "should never happen" throw.

**Why:** Strengthening every type by reflex adds friction for nothing. The `!` or the impossible throw is the signal that the type is too weak.

```ts
// Fine as T[]: an empty array sums to 0
const sum = (xs: readonly number[]) => xs.reduce((a, b) => a + b, 0);

// Bad: the loose type forces a lie
function newest(sessions: readonly Session[]): Session {
  return sessions[0]!;
}

// Good: the ! disappears
function newest(sessions: NonEmpty<Session>): Session {
  return sessions[0];
}
```

**Check:** review.

### `compiler-strictness-stays-on` · MUST
`type-design.jsonl` · new

**Rule:** A project's `tsconfig.json` MUST enable `strict`, `noUncheckedIndexedAccess`, and `exactOptionalPropertyTypes`. A change MUST NOT turn off a strictness flag the project already has.

**Why:** Every other rule in this file assumes these flags. Without `strict`, `null` fits every type. Without `noUncheckedIndexedAccess`, `arr[0]` is typed `T` even when the array is empty.

```jsonc
// Good
{ "compilerOptions": { "strict": true, "noUncheckedIndexedAccess": true, "exactOptionalPropertyTypes": true } }
```

**Check:** review of `tsconfig.json` diffs.

### `generics-only-for-existing-duplication` · SHOULD
`type-design.jsonl` · themiya · go

**Rule:** A type parameter SHOULD be added only when callers use the function with different types today. A type parameter that appears only once in a signature SHOULD be removed.

**Why:** A type parameter used once checks nothing. `parse<T>` is an `as` with better manners.

```ts
// Bad: T appears once, so nothing is checked
function parseJson<T>(text: string): T {
  return JSON.parse(text);
}
const user = parseJson<User>(body);

// Good
function parseUser(text: string): Result<User, InvalidUser>;
```

**Check:** `@typescript-eslint/no-unnecessary-type-parameters`.

---

## Boundaries

### `unparsed-data-is-unknown` · MUST
`boundaries.jsonl` · themiya, cursor · py/go

**Rule:** Data from outside the program MUST be typed `unknown` until parsed, as in `const raw: unknown = JSON.parse(text)`. This covers `JSON.parse`, `Response.json()`, `postMessage`, IPC, files, and database rows. It MUST NOT be `any`.

**Why:** `JSON.parse` and `res.json()` return `any`, which turns off checking for every value it reaches.

```ts
// Bad: any spreads through the program
const body = await res.json();
chargeCard(body.amount);

// Good
const raw: unknown = await res.json();
const order = OrderSchema.parse(raw);
```

**Check:** `@typescript-eslint/no-unsafe-assignment`, `no-unsafe-member-access`, `no-unsafe-argument`.

### `unknown-stops-at-the-parse` · MUST
`boundaries.jsonl` · themiya, cursor, anti-slop · new

**Rule:** Past the parse, parameters, return types, and type aliases MUST NOT use `unknown`, `object`, `{}`, or a dictionary of them such as `Record<string, unknown>`. The exceptions are a parse function's input, a type guard's subject, and an error's `cause`.

**Why:** `unknown` in a signature hands the parsing job to every caller. Each one writes its own partial check or a cast.

```ts
// Bad
function renderProfile(data: Record<string, unknown>): Html {
  return html`<h1>${String(data.name)}</h1>`;
}

// Good
function renderProfile(profile: Profile): Html {
  return html`<h1>${profile.name}</h1>`;
}
```

**Check:** anti-slop `no-unknown-parameters` (it also rejects parse functions, so it needs a local change), `no-unknown-returns`, `no-unknown-type-aliases`, `no-unsafe-dictionary-type`, `no-object-parameters`.

### `one-schema-per-external-shape` · MUST
`boundaries.jsonl` · themiya, cursor · py/go

**Rule:** Each external shape MUST have one schema in the repo's schema library, and its type MUST be inferred from that schema, as in `type User = z.infer<typeof UserSchema>`. Code MUST NOT keep a schema, an interface, and a hand-written guard for the same shape. When the type must come first, the schema MUST be annotated with it, as in `const UserSchema: z.ZodType<User> = ...`.

**Why:** Three copies of one shape drift apart. A field gets added to the interface, and the schema still lets requests without it through.

```ts
// Bad: three sources of truth
interface User { id: string; role: "admin" | "member" }
const UserSchema = z.object({ id: z.string() });
function isUser(x: unknown): x is User { /* ... */ }

// Good
const UserSchema = z.object({ id: UserIdSchema, role: z.enum(["admin", "member"]) });
type User = z.infer<typeof UserSchema>;
```

**Check:** review.

### `no-silent-coercion` · MUST
`boundaries.jsonl` · py/go

**Rule:** A parser MUST NOT coerce values silently. A JSON field the format defines as a number MUST be read as a number, not converted from a string. Text converted to a number, such as a query parameter, MUST be rejected unless the whole string is a valid number in range. `parseInt`, `Number`, `+x`, and `z.coerce` alone do not check that.

**Why:** `parseInt("12abc", 10)` is `12`, and `Number("")` is `0`. A typo in a form becomes a valid-looking value.

```ts
// Bad
const limit = Number(query.limit); // "" -> 0, "1e3" -> 1000

// Good
const LimitSchema = z
  .string()
  .regex(/^\d{1,3}$/)
  .transform(Number)
  .pipe(z.number().int().min(1).max(100));
```

**Check:** review.

### `state-invariants-as-crashing-asserts` · SHOULD
`boundaries.jsonl` · themiya · py/go

**Rule:** An invariant the types cannot express SHOULD be stated with `assert` from `node:assert` or the repo's `invariant` function, which throws. It SHOULD NOT be a check that logs and continues.

**Why:** If the invariant breaks, the program is already wrong. A crash points at the cause. Logging and continuing spreads bad data to the next step.

```ts
// Bad
if (ledger.debits !== ledger.credits) logger.warn("ledger unbalanced");

// Good
assert.equal(ledger.debits, ledger.credits, `ledger ${ledger.id} unbalanced`);
```

**Check:** review.

---

## Error handling

### `separate-expected-failures-from-defects` · MUST
`error-handling.jsonl` · themiya · py/go

**Rule:** Expected failures (not found, invalid input, conflict, permission denied, timeout) MUST be returned as values: the repo's `Result` type, or `{ ok: true; value: T } | { ok: false; error: E }` when it has none. Defects (broken invariants, impossible branches, programmer mistakes) MUST be thrown.

**Why:** TypeScript signatures can't show what a function throws, and `catch` receives `unknown`. A returned union shows every failure in the type, and the compiler makes the caller check `ok` before it reads `value`.

```ts
type Result<T, E> = { ok: true; value: T } | { ok: false; error: E };

type WithdrawError =
  | { kind: "InsufficientFunds"; balance: Cents; needed: Cents }
  | { kind: "AccountFrozen"; accountId: AccountId };

function withdraw(account: Account, amount: Cents): Result<Account, WithdrawError> {
  if (account.frozen) return { ok: false, error: { kind: "AccountFrozen", accountId: account.id } };
  // ...
}

// Defect: a broken invariant throws
assert(account.balance >= 0n, `account ${account.id} has a negative balance`);
```

**Check:** review.

### `normal-absence-is-not-an-error` · SHOULD
`error-handling.jsonl` · py/go

**Rule:** A lookup where finding nothing is normal SHOULD return `T | undefined`, like `Map.get`, instead of a failure result.

**Why:** Absence is not a failure. Wrapping it in a `Result` makes callers unwrap an error for ordinary control flow.

```ts
function findByEmail(email: Email): User | undefined; // Good: no account is a normal answer
function getUser(id: UserId): Result<User, UserNotFound>; // the caller expected it to exist
```

**Check:** review.

### `make-failures-impossible-before-handling-them` · SHOULD
`error-handling.jsonl` · themiya · py/go

**Rule:** Before adding an error case for a failure, a change SHOULD try to make the failure impossible through types, for example `NonEmpty<T>` for a non-empty array, or a branded type whose constructor rejects the bad value.

**Why:** Every error case needs a test, a message, and a decision at each caller. A failure that can't be constructed needs none of them.

```ts
// Bad: every caller handles "Empty"
function average(xs: readonly number[]): Result<number, { kind: "Empty" }>;

// Good: an empty array doesn't type-check
function average(xs: NonEmpty<number>): number;
```

**Check:** review.

### `never-catch-defects-to-continue` · MUST
`error-handling.jsonl` · themiya · py/go

**Rule:** A `catch` MUST appear only where a library or I/O call throws, to translate its error, or at the outer edge. Code MUST NOT catch an error in order to keep running past it, and a `catch` MUST NOT be empty.

**Why:** In this codebase a thrown error means a defect. Catching it to continue turns one loud crash into quiet corruption.

```ts
// Bad: a renamed field now drops every row without a sound
for (const row of rows) {
  try {
    totals.set(row.account, (totals.get(row.account) ?? 0n) + row.amount);
  } catch {
    continue;
  }
}

// Good: let the bug crash
for (const row of rows) {
  totals.set(row.account, (totals.get(row.account) ?? 0n) + row.amount);
}
```

**Check:** `no-empty` (core ESLint) for empty blocks. The rest is review.

### `errors-carry-data-not-strings` · MUST
`error-handling.jsonl` · themiya · py/go

**Rule:** Each expected failure MUST be a member of a discriminated union with a `kind` field and the data a handler needs, as in `{ kind: "InsufficientFunds"; balance: Cents; needed: Cents }`. A handler MUST NOT read an error's `message` to decide what to do.

**Why:** Someone rewords the message, and every `message.includes(...)` check breaks without a compile error.

```ts
// Bad
return { ok: false, error: `Insufficient funds: has ${balance}, needs ${needed}` };
if (r.error.startsWith("Insufficient")) offerTopUp();

// Good
return { ok: false, error: { kind: "InsufficientFunds", balance, needed } };
if (r.error.kind === "InsufficientFunds") offerTopUp(r.error.needed - r.error.balance);
```

**Check:** review.

### `declare-exactly-the-failures-produced` · MUST
`error-handling.jsonl` · themiya · py/go

**Rule:** A function's error type MUST list exactly the failures it can produce. It MUST NOT be `Error`, `unknown`, `string`, or a union that includes failures the function cannot return.

**Why:** A wide error type makes callers handle cases that never happen, or skip the one that does.

```ts
// Bad
function getUser(id: UserId): Promise<Result<User, Error>>;

// Good
function getUser(id: UserId): Promise<Result<User, UserNotFound | DatabaseUnavailable>>;
```

**Check:** review.

### `handle-errors-where-a-decision-is-made` · MUST
`error-handling.jsonl` · themiya · py/go

**Rule:** Code MUST inspect an error result only where it can decide something: retry, fall back, ask the user, or map it to a response. Everywhere else it MUST return the error result unchanged.

**Why:** A middle layer that rewraps or flattens the error destroys the data the real handler needs.

```ts
// Bad: the handler can no longer tell 404 from 503
if (!r.ok) return { ok: false, error: `load failed: ${r.error.kind}` };

// Good
if (!r.ok) return r;
```

**Check:** review.

### `translate-external-errors-at-the-boundary` · MUST
`error-handling.jsonl` · themiya · py/go

**Rule:** Errors thrown by libraries, `fetch`, the file system, and database drivers MUST be caught where the call enters the program and returned as a domain error. A `Response` whose status is not 2xx MUST be turned into a domain error at the same place.

**Why:** Library errors carry library types that leak into every caller. `fetch` also does not throw on 404 or 500, so code that only catches looks safe and treats an error page as data.

```ts
async function fetchUser(id: UserId, signal: AbortSignal): Promise<Result<Response, FetchUserError>> {
  let res: Response;
  try {
    res = await fetch(`${API}/users/${id}`, { signal });
  } catch (cause) {
    return { ok: false, error: { kind: "Unreachable", userId: id, cause } };
  }
  if (res.status === 404) return { ok: false, error: { kind: "UserNotFound", userId: id } };
  if (!res.ok) return { ok: false, error: { kind: "UpstreamFailed", userId: id, status: res.status } };
  return { ok: true, value: res }; // the caller parses the body with the user schema
}
```

**Check:** review.

### `keep-the-original-error-as-cause` · MUST
`error-handling.jsonl` · themiya · py/go

**Rule:** When code turns a caught error into another error, it MUST keep the original: as a `cause` field in a domain error, or as `new Error(message, { cause: err })` when it throws.

**Why:** Without the cause, the log shows "upstream failed" and nobody can tell whether it was DNS, TLS, or a refused connection.

```ts
// Bad
catch { throw new Error("config load failed"); }

// Good
catch (err) { throw new Error(`config load failed: ${path}`, { cause: err }); }
```

**Check:** `preserve-caught-error` (core ESLint, 9.35 and later).

### `map-errors-to-outcomes-at-the-outer-edge` · MUST
`error-handling.jsonl` · themiya · py/go

**Rule:** The outer edge (request handler, CLI `main`, job runner, message consumer) MUST turn each domain error into an exit code, HTTP status, or user message, with a `switch` over every `kind`. A catch-all `catch` for thrown defects MUST appear only there.

**Why:** Mapping in the middle means one error gets two different statuses depending on which path reported it.

```ts
app.post("/withdraw", async (c) => {
  const r = await withdraw(/* ... */);
  if (r.ok) return c.json(r.value, 200);
  switch (r.error.kind) {
    case "InsufficientFunds":
      return c.json({ code: "insufficient_funds" }, 409);
    case "AccountFrozen":
      return c.json({ code: "account_frozen" }, 423);
    default: {
      const _exhaustive: never = r.error;
      return _exhaustive;
    }
  }
});
```

**Check:** review.

### `guard-only-the-failing-call` · SHOULD
`error-handling.jsonl` · py

**Rule:** A `try` block SHOULD contain only the call whose error is being translated. The success path SHOULD follow the `try`/`catch`, not sit inside it.

**Why:** A wide `try` also catches bugs in the success path and reports them as the expected failure.

```ts
// Bad: a bug in applyConfig is reported as "config file unreadable"
try {
  const text = await readFile(path, "utf8");
  applyConfig(ConfigSchema.parse(JSON.parse(text)));
} catch (cause) {
  return { ok: false, error: { kind: "ConfigUnreadable", path, cause } };
}

// Good
let text: string;
try {
  text = await readFile(path, "utf8");
} catch (cause) {
  return { ok: false, error: { kind: "ConfigUnreadable", path, cause } };
}
```

**Check:** review.

### `release-resources-on-every-path` · MUST
`error-handling.jsonl` · themiya · py/go

**Rule:** Files, connections, locks, timers, and subscriptions MUST be released on every path, failure included: with `using` or `await using` where the runtime supports them, or with `try`/`finally`.

**Why:** A connection that leaks on the error path drains the pool, and the service hangs at the next traffic spike.

```ts
// Bad: a throw in the query leaks the connection
const conn = await pool.connect();
const rows = await conn.query(sql, params);
conn.release();

// Good
const conn = await pool.connect();
try {
  return await conn.query(sql, params);
} finally {
  conn.release();
}
```

**Check:** review.

### `throw-only-error-objects` · MUST
`error-handling.jsonl` · new

**Rule:** Code MUST throw only `Error` or a subclass of it, and MUST reject promises only with one. It MUST NOT throw a string, an object literal, or any other value.

**Why:** A thrown string has no stack trace, and `err instanceof Error` checks at the edge miss it.

```ts
// Bad
throw "invalid state";
return Promise.reject({ code: 500 });

// Good
throw new Error(`order ${order.id} is in state ${order.kind} after payment`);
```

**Check:** `@typescript-eslint/only-throw-error`, `@typescript-eslint/prefer-promise-reject-errors`.

### `catch-variables-are-unknown` · MUST
`error-handling.jsonl` · themiya · new

**Rule:** A `catch` variable and a `.catch()` callback parameter MUST be treated as `unknown` and narrowed before use. Code MUST NOT annotate them `any` or read their properties unchecked.

**Why:** Anything can be thrown, including by a library. `err.message` on a thrown `undefined` crashes the error handler itself.

```ts
// Bad
promise.catch((err: any) => log.error(err.response.status));

// Good
promise.catch((err: unknown) => {
  if (err instanceof HttpError) log.error({ status: err.status }, "upstream failed");
  else throw err;
});
```

**Check:** `useUnknownInCatchVariables` (part of `strict`), `@typescript-eslint/use-unknown-in-catch-callback-variable`.

---

## Interface design

### `name-flags-at-the-call-site` · MUST
`interface-design.jsonl` · themiya, cursor · py/go

**Rule:** A function that takes a `boolean`, or two or more parameters of the same type, MUST take them as named fields of one object parameter, as in `copy({ from, to, overwrite: true })`.

**Why:** `copy(a, b, true, false)` compiles with the arguments swapped, and a reader can't tell what `true` means.

```ts
// Bad
copy(src, dst, true, false);

// Good
copy({ from: src, to: dst, overwrite: true, followSymlinks: false });
```

**Check:** review.

### `one-object-parameter-over-many-positional` · SHOULD
`interface-design.jsonl` · themiya, cursor · new (Python's `keyword-arguments-over-options-objects` and Go's `config-struct-over-functional-options` cover the same ground)

**Rule:** A function with more than two parameters SHOULD take one object parameter. Hot paths, such as per-frame rendering, tokenizers, parsers, and tight loops, are exempt.

**Why:** Named fields don't depend on order, and adding an optional field doesn't break callers. On a hot path the extra object allocation costs more than it saves.

```ts
// Bad
openFile(uri, 10, 1, 10, 1);

// Good
openFile({ uri, selection: { startLine: 10, startColumn: 1, endLine: 10, endColumn: 1 } });
```

**Check:** `max-params` (core ESLint) set to 2, with exemptions per file.

### `accept-general-return-specific` · SHOULD
`interface-design.jsonl` · py/go

**Rule:** A parameter SHOULD be typed with the most general read-only type the function needs, such as `readonly T[]`, `Iterable<T>`, or `ReadonlyMap<K, V>`. A return type SHOULD be the concrete type the function builds.

**Why:** A general parameter accepts more callers, and a `readonly` one promises not to mutate. A concrete return type gives callers every operation the value supports.

```ts
// Bad: rejects a Set and a readonly array, and promises nothing about mutation
function totalOf(items: LineItem[]): Cents;

// Good
function totalOf(items: Iterable<LineItem>): Cents;
```

**Check:** review.

### `do-not-mutate-arguments` · MUST
`interface-design.jsonl` · themiya · py/go

**Rule:** A function MUST NOT mutate an array, map, set, or object passed to it, through calls such as `sort`, `push`, `splice`, `reverse`, `delete`, or property assignment, unless mutating it is the function's stated purpose.

**Why:** `Array.prototype.sort` sorts in place. A helper that "returns the top three" also reorders the caller's array.

```ts
// Bad
function top3(scores: number[]): number[] {
  return scores.sort((a, b) => b - a).slice(0, 3);
}

// Good
function top3(scores: readonly number[]): number[] {
  return scores.toSorted((a, b) => b - a).slice(0, 3);
}
```

**Check:** `readonly` parameter types make the compiler reject it.

### `interfaces-need-a-second-implementation` · SHOULD
`interface-design.jsonl` · themiya · py/go

**Rule:** An `interface` or abstract class that describes a dependency SHOULD be introduced only when a second real implementation exists. A fake for a test that could run the real code does not count.

**Why:** A one-implementation interface doubles the places to read and change, and readers have to search for what actually runs.

```ts
// Bad: one implementation, plus a test fake that could have been a real in-memory database
interface UserRepository { get(id: UserId): Promise<User | undefined> }
class PostgresUserRepository implements UserRepository { /* ... */ }

// Good: use the class directly until a second implementation exists
class UserRepository { /* ... */ }
```

**Check:** review.

### `pass-dependencies-as-parameters` · SHOULD
`interface-design.jsonl` · themiya · py/go

**Rule:** Clients, clocks, configuration, and random sources SHOULD be passed in as parameters or constructor arguments, not imported as module-level instances.

**Why:** An imported instance forces a test to replace a module to swap it out (see `no-module-mocking`). A parameter is visible in the signature and easy to swap.

```ts
// Bad
import { db } from "./db";
export async function closeStaleOrders(): Promise<void> { /* uses db and Date.now() */ }

// Good
export async function closeStaleOrders({ db, now }: { db: Database; now: Date }): Promise<void> {}
```

**Check:** review.

### `exported-functions-declare-return-types` · SHOULD
`interface-design.jsonl` · new

**Rule:** An exported function SHOULD declare its return type.

**Why:** An inferred return type changes whenever the body changes. A refactor that adds `return undefined` on one path widens the type for every caller, and the error shows up far from the edit, or not at all. A declared type stops the error at the function.

```ts
// Bad: returns Session | undefined since last week's change, with no error where it changed
export function currentSession(req: Request) { /* ... */ }

// Good
export function currentSession(req: Request): Session { /* ... */ }
```

**Check:** `@typescript-eslint/explicit-module-boundary-types`, or `isolatedDeclarations` in `tsconfig.json`.

---

## State and effects

### `no-global-mutable-state` · MUST
`state-and-effects.jsonl` · themiya · py/go

**Rule:** A module MUST NOT keep mutable state at module level: no module-level `let` reassigned after load, and no exported array, `Map`, `Set`, or object that code changes after import.

**Why:** Any code that imports the module can change the state, so no reader can answer "what can change this?". Tests that share the module leak state into each other.

```ts
// Bad
export const cache = new Map<UserId, User>();
let requestCount = 0;

// Good: the owner creates it and passes it on
export function createUserCache(maxEntries: number): UserCache { /* ... */ }
```

**Check:** review.

### `effects-show-in-the-signature` · SHOULD
`state-and-effects.jsonl` · themiya · py/go

**Rule:** A function that performs I/O SHOULD show it in its signature, by returning a `Promise` or by taking the client, file handle, or clock it uses as a parameter.

**Why:** A pure-looking signature that hides a database call surprises every caller: it can be slow, fail, and change data.

```ts
// Bad: looks pure, but reads the database through a module import
function priceFor(sku: Sku): Cents;

// Good
function priceFor(sku: Sku, catalog: Catalog): Promise<Cents>;
```

**Check:** review.

### `no-side-effects-on-import` · MUST
`state-and-effects.jsonl` · themiya · py/go

**Rule:** Importing a module MUST NOT perform I/O, open connections, start timers or servers, read `process.env`, or register global handlers. A top-level `await` of I/O counts. That work MUST happen in a function called from the entry point.

**Why:** A test that imports one helper also connects to the database. Import order then decides behavior.

```ts
// Bad
export const db = await connect(process.env.DATABASE_URL);

// Good
export async function connectDatabase(url: DatabaseUrl): Promise<Database> { /* ... */ }
```

**Check:** review.

### `reducers-mutate-their-own-accumulator` · SHOULD
`state-and-effects.jsonl` · anti-slop · new

**Rule:** A `reduce` callback SHOULD update its own accumulator in place and return it. It SHOULD NOT copy the accumulator on each step with spread syntax, `concat`, `slice`, `Object.assign({}, acc, ...)`, or `Array.from(acc)`.

**Why:** Copying the accumulator on each step is quadratic. For 10,000 items, the spread version copies about 50 million entries. Mutating the accumulator is safe because the reducer owns it: it is created in the `reduce` call and nobody else holds it.

```ts
// Bad: O(n²)
const byId = users.reduce((acc, u) => ({ ...acc, [u.id]: u }), {});

// Good: the accumulator is local, so mutating it is safe
const byId = users.reduce((acc, u) => acc.set(u.id, u), new Map<UserId, User>());
```

**Check:** `oxc/no-accumulating-spread`, anti-slop `no-reduce-accumulator-copy`.

---

## Readability

### `names-say-what-a-value-means` · SHOULD
`readability.jsonl` · anti-slop · py/go

**Rule:** A name SHOULD say what a value means in the domain (`unpaidInvoices`), not its type or container (`invoiceList`, `data`, `tmp`). A type name SHOULD NOT have an `I` prefix or a `Shape`, `Type`, `Interface`, or `Data` suffix.

**Why:** `UserData` and `IUser` tell the reader nothing that `User` doesn't. Container names go stale when the container changes.

```ts
// Bad
interface IUserShape { id: string }
const userList = await load();

// Good
type User = { id: UserId };
const activeUsers = await loadActiveUsers();
```

**Check:** anti-slop `no-shape-in-symbol-names` covers only "shape". `@typescript-eslint/naming-convention` can ban the others.

### `getters-have-no-side-effects` · MUST
`readability.jsonl` · py/go

**Rule:** A `get` accessor, and a function or method named `get`, `is`, `has`, `find`, or another query word, MUST NOT have side effects.

**Why:** Readers call query functions freely, in logs, in debuggers, twice in a row. A getter that writes changes behavior when someone adds a log line.

```ts
// Bad
get balance(): Cents {
  this.lastReadAt = Date.now();
  return this.cents;
}
```

**Check:** review.

### `docs-describe-contracts-not-implementation` · SHOULD
`readability.jsonl` · themiya · py/go

**Rule:** An exported function's TSDoc comment SHOULD describe its contract: what it returns, what its arguments must satisfy, and which error kinds it can return. It SHOULD NOT describe how the function works inside.

**Why:** Callers need the contract. A description of the steps goes stale with the next refactor.

```ts
// Bad
/** Loops over the items, adds the prices, and applies the discount. */

// Good
/** Total in the cart's currency, after discounts. Returns `CurrencyMismatch` if an item is priced in another currency. */
```

**Check:** review.

---

## Testing

### `test-each-expected-failure` · SHOULD
`testing.jsonl` · py/go

**Rule:** Each error `kind` a function can return SHOULD have a test that triggers it and asserts on the whole error value, not on a message.

**Why:** The failure paths are the ones nobody runs by hand. Asserting on fields keeps the test passing when the message is reworded.

```ts
it("refuses to overdraw", () => {
  expect(withdraw(accountWith(500n), 800n)).toEqual({
    ok: false,
    error: { kind: "InsufficientFunds", balance: 500n, needed: 800n },
  });
});
```

**Check:** review.

### `tests-are-deterministic` · MUST
`testing.jsonl` · py/go

**Rule:** A test MUST give the same result on every run. It MUST NOT read the real clock, unseeded `Math.random`, the network, or state left by another test.

**Why:** A test that fails one run in fifty teaches the team to rerun CI, and then a real failure gets rerun too.

```ts
// Bad: fails when the suite runs across midnight
expect(isExpired(token)).toBe(false);

// Good
expect(isExpired(token, { now: new Date("2026-01-01T00:00:00Z") })).toBe(false);
```

**Check:** review.

### `property-test-the-laws` · SHOULD
`testing.jsonl` · themiya · py/go

**Rule:** When code obeys a law, such as round-tripping, idempotence, conservation, or ordering, the law SHOULD be tested with fast-check.

**Why:** Hand-picked examples miss the inputs nobody thought of: empty strings, surrogate pairs, the maximum safe integer.

```ts
it("decode inverts encode", () => {
  fc.assert(fc.property(fc.string(), (s) => decode(encode(s)) === s));
});
```

**Check:** review.

### `one-behavior-per-test` · SHOULD
`testing.jsonl` · py/go

**Rule:** Each test SHOULD check one behavior and be named for it, as in `it("refuses to overdraw")`. Variations of one behavior SHOULD use `it.each`.

**Why:** When a test that checks five things fails, its name doesn't say which behavior broke.

```ts
it.each([
  [0n, "zero"],
  [-1n, "negative"],
])("rejects a %s amount (%s)", (amount) => {
  expect(parseAmount(amount).ok).toBe(false);
});
```

**Check:** review.

### `no-module-mocking` · MUST
`testing.jsonl` · themiya, cursor, anti-slop · new

**Rule:** Tests MUST NOT replace modules with `vi.mock`, `vi.doMock`, `jest.mock`, or `jest.unstable_mockModule`. A dependency a test must replace MUST be passed in as a parameter.

**Why:** A module mock is hoisted above the imports, applies to every importer in the file, and its return value is not checked against the real module. It keeps passing after the real function's signature changes.

```ts
// Bad
vi.mock("./user-store", () => ({ getUser: async () => ({ id: "u1" }) }));

// Good: pass a real in-memory store
const store = createInMemoryUserStore([alice]);
expect(await greet({ store, id: alice.id })).toBe("Hello, Alice");
```

**Check:** anti-slop `no-module-mocking`.

### `async-assertions-are-awaited` · MUST
`testing.jsonl` · new

**Rule:** An assertion on a promise, such as `expect(p).rejects` or `expect(p).resolves`, MUST be awaited or returned.

**Why:** Without `await`, the test can finish before the assertion runs, so it passes whatever the promise does.

```ts
// Bad: passes even if transfer succeeds
it("rejects a frozen account", () => {
  expect(transfer(frozen, 100n)).rejects.toThrow();
});

// Good
it("rejects a frozen account", async () => {
  await expect(transfer(frozen, 100n)).rejects.toThrow();
});
```

**Check:** `valid-expect` with `alwaysAwait` from the Vitest or Jest ESLint plugin, `@typescript-eslint/no-floating-promises`.

---

## Concurrency

### `concurrent-work-is-scoped` · MUST
`concurrency.jsonl` · themiya · py/go

**Rule:** Every promise MUST be awaited, returned, or passed to code that awaits it. Code MUST NOT start a promise and drop it. Work started together MUST be awaited together, with `Promise.all` or `Promise.allSettled`.

**Why:** A dropped promise that rejects is an unhandled rejection, which ends a Node process by default. If it doesn't reject, it may still be running when the request has already returned "done".

```ts
// Bad
sendReceipt(order);
return { ok: true, value: order };

// Good
await sendReceipt(order);
return { ok: true, value: order };
```

**Check:** `@typescript-eslint/no-floating-promises`.

### `no-async-callbacks-where-promises-are-ignored` · MUST
`concurrency.jsonl` · new

**Rule:** An async function MUST NOT be passed where the caller ignores its promise: `forEach`, event listeners, `setTimeout`, `setInterval`, and other callbacks typed to return `void`.

**Why:** `forEach` doesn't wait. The loop returns before any save finishes, and a failed save becomes an unhandled rejection.

```ts
// Bad
orders.forEach(async (o) => {
  await save(o);
});

// Good: one at a time
for (const o of orders) await save(o);

// Good: together (see queues-and-pools-are-bounded for large inputs)
await Promise.all(orders.map((o) => save(o)));
```

**Check:** `@typescript-eslint/no-misused-promises`.

### `no-blocking-calls-on-the-event-loop` · MUST
`concurrency.jsonl` · py

**Rule:** Code on a request or message path MUST NOT call synchronous I/O such as `readFileSync`, `execSync`, or `pbkdf2Sync`, or run long CPU-bound work. That work MUST use the async API or a `worker_threads` worker. Startup code is exempt.

**Why:** Node runs JavaScript on one thread. A 200 ms synchronous call stalls every other request for 200 ms.

```ts
// Bad
app.get("/report", (c) => c.text(readFileSync(reportPath, "utf8")));

// Good
app.get("/report", async (c) => c.text(await readFile(reportPath, "utf8")));
```

**Check:** `n/no-sync`.

### `cancellation-leaves-state-consistent` · SHOULD
`concurrency.jsonl` · py/go

**Rule:** Code SHOULD leave state consistent if an `AbortSignal` fires at any `await`. Updates that must happen together SHOULD sit in one transaction, and code SHOULD NOT swallow an `AbortError`.

**Why:** Cancellation can land between two writes. The order is marked paid, but the stock was never reserved.

```ts
// Bad: an abort between the two awaits leaves a paid order with no stock reserved
await orders.markPaid(id, { signal });
await stock.reserve(id, { signal });

// Good
await db.transaction(async (tx) => {
  await tx.orders.markPaid(id);
  await tx.stock.reserve(id);
});
```

**Check:** review.

### `async-work-accepts-a-signal` · SHOULD
`concurrency.jsonl` · new (Go gets this from `context.Context`)

**Rule:** An async function that does network calls or other long work SHOULD accept an `AbortSignal` and pass it to every call that takes one.

**Why:** Promises can't be cancelled from outside. Without a signal, a disconnected client's query keeps running, and `Promise.all` leaves the other tasks running after the first one fails.

```ts
// Bad: nothing can stop it
async function search(q: Query): Promise<Hits> {
  return (await fetch(searchUrl(q))).json();
}

// Good
async function search(q: Query, signal: AbortSignal): Promise<Response> {
  return fetch(searchUrl(q), { signal });
}
```

**Check:** review.

### `every-wait-has-a-timeout` · MUST
`concurrency.jsonl` · py/go

**Rule:** Every network call, lock acquisition, child process, and wait on another task MUST have an explicit timeout: `AbortSignal.timeout(ms)` on `fetch` (joined with the caller's signal through `AbortSignal.any`), the client's timeout option on database and queue clients, and `timeout` on `execFile`.

**Why:** `fetch` has no overall timeout. One stalled upstream holds the request, its socket, and its memory for minutes, and under load the pool runs dry.

```ts
// Bad
await fetch(url);

// Good
await fetch(url, { signal: AbortSignal.any([signal, AbortSignal.timeout(5_000)]) });
```

**Check:** review.

### `queues-and-pools-are-bounded` · MUST
`concurrency.jsonl` · py/go

**Rule:** Concurrency over input of unbounded size MUST have a limit, with a limiter such as `p-limit` or fixed-size batches, not `Promise.all(items.map(...))`. In-memory caches and queues MUST have a maximum size.

**Why:** `Promise.all` over 50,000 ids opens 50,000 requests at once. The upstream rate-limits you, or the process runs out of sockets.

```ts
// Bad
await Promise.all(userIds.map((id) => syncUser(id, signal)));

// Good
const limit = pLimit(10);
await Promise.all(userIds.map((id) => limit(() => syncUser(id, signal))));
```

**Check:** review.

### `processes-shut-down-gracefully` · SHOULD
`concurrency.jsonl` · py/go

**Rule:** A long-running process SHOULD handle `SIGTERM` by stopping new work, finishing or checkpointing work in progress within a deadline, and then exiting.

**Why:** Kubernetes sends `SIGTERM` on every deploy. Without a handler, in-flight requests get cut off mid-write.

```ts
process.once("SIGTERM", () => {
  server.close(() => process.exit(0));
  setTimeout(() => process.exit(1), 25_000).unref();
});
```

**Check:** review.

---

## Observability

### `logs-are-structured-events` · SHOULD
`observability.jsonl` · themiya, cursor · py/go

**Rule:** A log call SHOULD pass key-value fields and a fixed message, not a template string with the values inside the message.

**Why:** Fields can be searched and aggregated. `Order ${id} settled for ${amount}` can only be grepped.

```ts
// Bad
logger.info(`Order ${order.id} settled for ${amount}`);

// Good
logger.info({ orderId: order.id, amountMinor: amount }, "order settled");
```

**Check:** review.

### `use-the-logger-not-print` · MUST
`observability.jsonl` · themiya, cursor · py/go

**Rule:** Shipped code MUST write diagnostics through the project's logger, not `console.log`, `console.error`, or `process.stderr.write`. Output that a CLI produces on purpose, on stdout, is exempt.

**Why:** `console` output has no level, no fields, and no request id, and log routing drops or mangles it.

```ts
// Bad
console.log("retrying", attempt);

// Good
logger.warn({ attempt }, "retrying upstream call");
```

**Check:** `no-console` (core ESLint).

### `requests-carry-a-correlation-id` · SHOULD
`observability.jsonl` · py/go

**Rule:** A request or job SHOULD bind one correlation id to all its log entries, through `AsyncLocalStorage` or a child logger, and SHOULD pass it to downstream calls in a header.

**Why:** Without an id, the log lines from one failed request can't be told apart from a thousand others.

```ts
const requestLogger = logger.child({ requestId });
await fetch(url, { headers: { "x-request-id": requestId }, signal });
```

**Check:** review.

---

## Security

### `compare-secrets-in-constant-time` · MUST
`security.jsonl` · py/go

**Rule:** Code that compares secrets, tokens, or signatures MUST use `crypto.timingSafeEqual` on buffers of equal length, not `===`.

**Why:** `===` stops at the first wrong byte, so response times leak how much of a guess was right.

```ts
// Bad
if (req.headers["x-signature"] === expected) accept();

// Good: timingSafeEqual throws on unequal lengths, so check length first
const given = Buffer.from(signature, "hex");
const ok = given.length === expected.length && timingSafeEqual(given, expected);
```

**Check:** review.

### `use-vetted-crypto-and-secure-randomness` · MUST
`security.jsonl` · py/go

**Rule:** Tokens, keys, and nonces MUST come from `crypto.randomBytes`, `crypto.randomUUID`, or `crypto.getRandomValues`, never `Math.random`. Passwords MUST be hashed with argon2, bcrypt, or `crypto.scrypt`, never a bare SHA digest.

**Why:** `Math.random` is predictable from a few outputs. A fast hash lets a GPU test billions of passwords a second.

```ts
// Bad
const token = Math.random().toString(36).slice(2);

// Good
const token = randomBytes(32).toString("base64url");
```

**Check:** `no-restricted-properties` on `Math.random` in non-test code.

### `never-build-commands-from-strings` · MUST
`security.jsonl` · py/go

**Rule:** SQL MUST be passed to the driver with parameters, or through a tagged template that the driver turns into parameters. It MUST NOT be built by string concatenation or a plain template literal. A child process MUST be started with `execFile` or `spawn` and an argument array, without `shell: true`.

**Why:** One quote in user input becomes SQL or shell syntax.

```ts
// Bad
await db.query(`SELECT * FROM users WHERE email = '${email}'`);
exec(`convert ${file} out.png`);

// Good
await db.query("SELECT * FROM users WHERE email = $1", [email]);
execFile("convert", [file, "out.png"]);
```

**Check:** review.

### `never-evaluate-input-as-code` · MUST
`security.jsonl` · new (Python's `no-unsafe-deserialization` is the nearest rule)

**Rule:** Untrusted input MUST NOT be run as code: no `eval`, `new Function`, `vm.runInContext`, or a string passed to `setTimeout`. It MUST be read with a data-only format such as `JSON.parse`.

**Why:** Any of these lets the sender run code with the process's permissions. `vm` is not a security boundary.

```ts
// Bad
const rule = new Function("order", `return ${req.body.condition}`);

// Good: parse into data that the program interprets
const rule = RuleSchema.parse(req.body.rule);
```

**Check:** `no-eval`, `no-new-func`, `no-implied-eval` (core ESLint).

### `no-prototype-pollution` · MUST
`security.jsonl` · new

**Rule:** Keys from untrusted input MUST NOT be used to write into plain objects through a recursive merge or `obj[key] = value`. Dynamic keys MUST be stored in a `Map`, or the input MUST be parsed by a schema that drops unknown keys.

**Why:** `JSON.parse` keeps a `"__proto__"` key as an ordinary property. A recursive merge then writes through it onto `Object.prototype`, and every object in the process gets the field.

```ts
// Bad
function merge(target: any, src: any) {
  for (const k in src) {
    if (typeof src[k] === "object") merge((target[k] ??= {}), src[k]);
    else target[k] = src[k];
  }
}
merge({}, JSON.parse('{"__proto__": {"isAdmin": true}}'));
// every object in the process now has isAdmin === true

// Good
const prefs = PrefsSchema.parse(JSON.parse(body)); // a z.object drops unknown keys
```

**Check:** review.

### `no-raw-html-from-input` · MUST
`security.jsonl` · new

**Rule:** Strings from input MUST NOT be written as HTML through `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, or React's `dangerouslySetInnerHTML`, unless the string first goes through a sanitizer such as DOMPurify.

**Why:** A user's display name containing `<img onerror=...>` runs script in every other user's browser.

```tsx
// Bad
<div dangerouslySetInnerHTML={{ __html: comment.body }} />

// Good
<div>{comment.body}</div>
```

**Check:** `react/no-danger`, `no-unsanitized/property` and `no-unsanitized/method`.

### `confine-paths-from-input` · MUST
`security.jsonl` · py/go

**Rule:** A path built from input MUST be resolved with `path.resolve(base, input)` and checked with `path.relative(base, resolved)`: the result MUST NOT be `..`, start with `..` followed by the path separator, or be absolute.

**Why:** `../../etc/passwd` walks out of the upload folder. A `startsWith(base)` check also accepts `/srv/uploads-old`.

```ts
const resolved = path.resolve(base, name);
const rel = path.relative(base, resolved);
if (rel === ".." || rel.startsWith(`..${path.sep}`) || path.isAbsolute(rel)) {
  return { ok: false, error: { kind: "PathOutsideRoot", name } };
}
```

**Check:** review.

### `limit-untrusted-input-size` · MUST
`security.jsonl` · py/go

**Rule:** Untrusted input MUST have a size limit enforced before parsing: a body limit in the web framework, a bounded read on other streams, and a cap on decompressed bytes when unpacking archives.

**Why:** A 2 GB JSON body or a zip bomb exhausts memory and takes the process down for every user.

```ts
// Good
app.use(express.json({ limit: "100kb" }));
```

**Check:** review.

### `never-disable-tls-verification` · MUST
`security.jsonl` · py/go

**Rule:** Code MUST NOT set `rejectUnauthorized: false` or `NODE_TLS_REJECT_UNAUTHORIZED=0`. A private certificate authority MUST be trusted explicitly, with the `ca` option or `NODE_EXTRA_CA_CERTS`.

**Why:** Turning verification off accepts any certificate, so anyone on the network path can read and change the traffic.

```ts
// Bad
new https.Agent({ rejectUnauthorized: false });

// Good
new https.Agent({ ca: await readFile("/etc/ssl/internal-ca.pem") });
```

**Check:** review, plus a grep for `NODE_TLS_REJECT_UNAUTHORIZED` in deploy files.
