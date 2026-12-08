# Shared rules explained

Each rule in `shared/` with the failure it prevents and an example. These rules read the same in every language, so a review loads them together with one language folder. The examples are in Python, but the rule text does not depend on it. Rules whose wording depends on the language live in `python/` and `go/`, each with its own explanation.

## Contents

1. [Error handling](#error-handling) (7)
2. [Type design](#type-design) (5)
3. [Interface design](#interface-design) (12)
4. [State and effects](#state-and-effects) (9)
5. [Boundaries](#boundaries) (6)
6. [Simplicity](#simplicity) (9)
7. [Readability](#readability) (7)
8. [Testing](#testing) (17)
9. [Concurrency](#concurrency) (3)
10. [Observability](#observability) (4)
11. [Security](#security) (4)
12. [Open questions](#open-questions)

---

## Error handling

### `no-silent-fallbacks` · MUST

**Rule:** Don't turn an error into a default value (`None`, `[]`, `0`, placeholder data) unless the domain says that value is correct.

**Why:** A failure disguised as data travels far before anyone notices. The classic case is a dashboard showing $0 revenue because the query timed out and the code returned `0`.

```python
# Bad
def revenue_today():
    try: return warehouse.sum_revenue(today())
    except QueryTimeout: return 0           # $0 looks like a real answer

# Good: let the timeout propagate. The dashboard shows "data unavailable", not $0.
```

Fine: `config.get("theme", "light")`, when "light" really is the product default.

In Go, the same bug is `return 0, nil` after an error.

### `log-an-error-once` · MUST

**Rule:** Log an error where it is handled, once. Never log it and then re-raise it.

**Why:** Log-and-rethrow at three layers gives three ERROR lines for one failure. On-call can't tell whether one or three things went wrong, and alert counts inflate.

```python
# Bad: repeated at every layer
except DbError as e:
    log.error("db failed", exc_info=e); raise

# Good: no logging in the middle. The edge logs once, with context.
```

### `report-all-problems-in-human-input` · SHOULD

**Rule:** When a person wrote the input (form, config, CLI flags), report every problem at once. Machine pipelines stop at the first.

**Why:** Making someone fix a 40-line config one error at a time is miserable. A pipeline should stop early because later errors are often caused by the first one.

```text
Bad:   error: line 3: port must be a number         (fix, rerun)
       error: line 9: unknown key "hostnmae"        (fix, rerun)
Good:  3 problems in config.toml:
         line 3: port: expected a number, found "80a"
         line 9: unknown key "hostnmae" (did you mean "hostname"?)
         line 12: timeout_seconds: expected > 0, found -1
```

### `retry-only-transient-failures-of-safe-operations` · MUST

**Rule:** Retry only failures that can go away on their own (timeouts, 503s), only around operations that are safe to repeat, with a limit and backoff with jitter, at one layer.

**Why:** Retrying a 400 just wastes time. Retrying a non-idempotent "charge card" can charge twice. Retries at three layers of 3 tries each make 27 requests per failure, which turns a slow dependency into an outage (a retry storm).

```python
# Bad
for _ in range(5):
    try: return charge(card, 100)         # might charge 5 times
    except Exception: pass                # also retries a "card declined"

# Good
@retry(on=(Timeout, ServiceUnavailable), attempts=3, backoff=expo_with_jitter)
def fetch_rates(): ...                    # a read: safe to repeat
```

### `error-messages-say-expected-found-next` · SHOULD

**Rule:** An error message says what was expected, what was found, and what to do next.

**Why:** "Invalid input" sends the reader into the source code to find out which input and why.

```text
Bad:   Invalid config
Good:  config.toml: timeout_seconds must be a positive number, found "-5". Set it to 30 or remove it to use the default.
```

### `user-messages-hide-internals` · MUST

**Rule:** Messages shown to end users never include stack traces, SQL, file paths or internal hostnames.

**Why:** They confuse users and give attackers a map of your system ("ah, Postgres 13 at db-prod-2, table `users_v2`").

```text
Bad (shown in the browser):  psycopg2.errors.UniqueViolation: duplicate key value violates "users_email_key"
Good:                        An account with this email already exists. Sign in instead?
```

### `developer-messages-name-ids-and-values` · SHOULD

**Rule:** Messages for developers (logs, internal errors) include the ids and values involved.

**Why:** "Payment failed" in a log is useless at 3 a.m. "Payment failed for order=ord_812 amount=4999 card=…4242 reason=issuer_timeout" can be acted on.

```python
log.error("payment failed")                                   # Bad
log.error("payment_failed", order_id=oid, amount=amt, reason=e.code)   # Good
```

---

## Type design

### `name-the-data-before-the-logic` · SHOULD

**Rule:** Before writing logic, name the data shapes and trace how each one is read and written.

**Why:** Logic written first ends up with `if` branches that patch over a shape that doesn't fit. Example: store "order items" as a list, and later every query wants "items by SKU", so the code gains loops that build dicts everywhere.

```text
Before coding "refunds":  Refund = {order, items[], reason, state}
  written by: support tool (create), payment worker (state changes)
  read by:    customer page (by order), finance report (by month)
  → index by order_id; a state enum, not booleans; items reference order lines by id
```

### `model-stateful-flows-as-state-machines` · SHOULD

**Rule:** Name the states, the events that move between them, and the allowed transitions. Anything unlisted is impossible.

**Why:** Writing down the transitions exposes questions at design time: can you refund a cancelled order? Can a shipped order go back to pending? Without the table, the answer is whatever the code happens to do.

```python
TRANSITIONS = {
    (OrderState.PENDING, "pay"):    OrderState.PAID,
    (OrderState.PENDING, "cancel"): OrderState.CANCELLED,
    (OrderState.PAID,    "refund"): OrderState.REFUNDED,
}
def apply(state, event):
    try: return TRANSITIONS[(state, event)]
    except KeyError: raise IllegalTransition(state=state, event=event) from None
```

### `branch-on-kind-in-one-place` · SHOULD

**Rule:** If several files branch on the same "kind" field, replace those branches with one table, registry or union.

**Why:** Adding a kind means finding every `if kind == "pdf"` chain in the codebase, and one is always missed.

```python
# Bad: spread across export.py, preview.py, upload.py
if kind == "pdf": ... elif kind == "csv": ...

# Good: one table
FORMATS = {
    "pdf": Format(mime="application/pdf", ext=".pdf", render=render_pdf),
    "csv": Format(mime="text/csv",        ext=".csv", render=render_csv),
}
```

### `narrow-inputs-make-total-functions` · SHOULD

**Rule:** Accept the narrowest input type your real callers need, so the function has an answer for every input of that type.

**Why:** A function that blows up on part of its declared input pushes a check onto every caller.

```python
def ship(order: Order): 
    if order.state != OrderState.PAID: raise NotPaid()   # Bad: partial over Order

def ship(order: PaidOrder): ...                          # Good: total over PaidOrder
```

### `many-escape-hatches-mean-redesign` · SHOULD

**Rule:** If one change needs several escape hatches, redesign the types instead.

**Why:** Five casts in one function mean the types describe the problem wrong. Patching around it spreads the lie.

```text
Symptom: cast(Card, payment.method) in 6 places
Fix:     PaymentMethod becomes a union and you match on it (`variants-are-tagged-unions` and `branch-over-every-variant`); the casts disappear
```

---

## Interface design

### `apis-are-declarative` · SHOULD

**Rule:** Callers say what they want, not the steps to get there.

**Why:** If every caller does the steps, each repeats them slightly differently, and one forgets step 3.

```python
# Bad: every caller orchestrates
cart = carts.load(uid); cart.lock(); price = pricing.compute(cart); cart.set_total(price); cart.unlock()

# Good
checkout.price_cart(user_id=uid)
```

### `no-boolean-mode-switches` · SHOULD

**Rule:** Don't pass a boolean that switches a function between two different behaviors. Use two functions, or an enum when there are more than two.

**Why:** `render(doc, True)` hides two functions in one, and every branch inside pays for both.

```python
def export(report, as_csv: bool): ...                 # Bad
def export_csv(report): ...; def export_pdf(report): ...   # Good
```

### `correct-use-is-the-easy-use` · SHOULD

**Rule:** Required inputs are required parameters, steps that must happen in order are enforced by the types they return, and defaults are the safe choice.

**Why:** Docs that say "remember to call `connect()` first" describe a bug waiting for the next new caller.

```python
# Bad
c = Client(); c.set_url(url); c.connect(); c.send(msg)   # forget connect() → crash

# Good: you can't hold a Connection without connecting
conn = Client(url=url).connect()
conn.send(msg)
# Safe default: verify_tls=True. Opting out has to be explicit.
```

### `minimal-public-surface` · SHOULD

**Rule:** Expose only what callers use. Helpers are private (`_name`).

**Why:** Everything public may already have a caller, so you can't rename or delete it freely.

```python
# billing.py
def invoice_total(...): ...          # public: used by 3 modules
def _apply_tax_rounding(...): ...    # private: free to change tomorrow
```

In Go, lowercase names are private to the package, and a package under `internal/` is private to the module.

### `group-code-by-domain-not-by-step` · SHOULD

**Rule:** Organize modules by the knowledge they own (`billing/`, `accounts/`), not by pipeline step (`loaders/`, `validators/`, `transformers/`).

**Why:** With step folders, the rule "refunds need a reason" is spread across `validators/refund.py`, `transformers/refund.py` and `loaders/refund.py`. Changing it touches 3 files.

```text
Bad:  loaders/ validators/ transformers/   (each with order.py, refund.py, user.py)
Good: orders/ refunds/ users/             (each owns its load, check and transform)
```

### `every-layer-changes-the-abstraction` · SHOULD

**Rule:** Each layer offers something new. A wrapper with one caller and one implementation that only passes calls through gets inlined.

**Why:** `UserService.get(id)` → `UserManager.get(id)` → `UserRepository.get(id)` → `db.get(id)` is four files to read for one line of meaning.

```python
class UserService:
    def get(self, uid): return self.repo.get(uid)   # Bad: adds nothing; call the repo directly
```

### `remote-apis-have-a-machine-readable-contract` · MUST

**Rule:** A remote API has an OpenAPI, protobuf or JSON Schema contract.

**Why:** Without one, server and every client keep their own idea of the shape, and they drift. With one, you can generate clients and diff breaking changes.

```text
Bad:  "see the README for the request body"
Good: openapi.yaml in the repo; server and clients are generated from it or validated against it
```

### `remote-errors-have-stable-codes` · MUST

**Rule:** API errors include a stable machine code plus a human message. Clients branch on the code.

**Why:** It's `errors-carry-data-not-strings` across a network. Messages get translated and reworded; codes are part of the contract.

```json
{"error": {"code": "card_declined", "message": "Your card was declined.", "decline_code": "insufficient_funds"}}
```

### `published-interfaces-change-additively` · MUST

**Rule:** For APIs with outside callers, only add things (new optional fields, new endpoints). Removing or changing meaning needs a new version and a migration path.

**Why:** You can't update outside callers in the same change. Renaming `amount` to `amount_cents` breaks every mobile app still installed on phones.

```text
Bad:  v1 response: rename "amount" → "amount_cents"
Good: v1 adds "amount_cents" alongside "amount"; "amount" is removed only in v2
```

### `internal-apis-change-with-all-callers` · MUST

**Rule:** When all callers are in this repo, change the API and every caller in one change, and delete the old version. No compatibility shims.

**Why:** `published-interfaces-change-additively` is for callers you can't reach. For callers you can reach, a shim keeps two versions alive forever. "Deprecated, use X" comments that are 3 years old are this.

```python
def get_user(uid): return fetch_user(uid)   # Bad: "kept for compatibility" with 40 internal callers
# Good: rename all 40 call sites in the same PR and delete get_user
```

### `unbounded-collections-are-paginated` · MUST

**Rule:** Endpoints that return lists that can grow without limit paginate, ideally with an opaque cursor.

**Why:** `GET /orders` returns 200 rows in testing and 4 million in year two, and then times out or runs out of memory.

```text
Bad:  GET /orders → [... every order ever ...]
Good: GET /orders?limit=100&cursor=eyJpZCI6IjgxMiJ9 → {items: [...], next_cursor: "..."}
```

### `creates-accept-an-idempotency-key` · SHOULD

**Rule:** Remote "create" operations accept an idempotency key.

**Why:** When a request times out, the client doesn't know whether the charge happened. With a key, retrying returns the original result instead of creating a second charge.

```text
POST /charges  Idempotency-Key: order-812-attempt   → creates the charge
POST /charges  Idempotency-Key: order-812-attempt   → returns the same charge, no duplicate
```

---

## State and effects

### `state-lives-in-the-narrowest-scope` · SHOULD

**Rule:** Keep state as narrow as possible: return values, then locals, then object fields, then module state.

**Why:** The narrower the scope, the fewer places can change it. A `self.temp_total` field that only one method uses can be changed by every other method.

```python
class Report:
    def build(self):
        self.running = 0                     # Bad: a field used only here
        for r in self.rows: self.running += r.amount
        return self.running

    def build(self):
        return sum(r.amount for r in self.rows)   # Good: no stored state at all
```

### `derive-values-instead-of-syncing-copies` · SHOULD

**Rule:** If a value can be computed from other state, compute it when needed instead of storing it and keeping it in sync.

**Why:** Stored copies drift as soon as one update path forgets them. Classic case: `order.total` stays stale after someone edits a line item's quantity.

```python
@dataclass
class Order:
    items: list[LineItem]
    total: int                     # Bad: must be updated on every items change

    @property
    def total(self) -> int:        # Good: always correct
        return sum(i.cents * i.qty for i in self.items)
```

### `pure-core-io-at-the-edges` · SHOULD

**Rule:** Business logic is plain functions from values to values. Files, network, database and console happen in the outer layer.

**Why:** A pure function can be tested with literals, without mocking a database. You can also read it without knowing the environment.

```python
# Bad: the logic is tangled with I/O
def late_fee(order_id):
    o = db.get(order_id); now = datetime.now()
    return 500 if (now - o.due).days > 30 else 0

# Good
def late_fee(*, due: date, today: date) -> Cents:
    return Cents(500) if (today - due).days > 30 else Cents(0)
```

### `time-randomness-and-environment-are-inputs` · SHOULD

**Rule:** Logic that depends on now, random numbers or environment variables receives them as parameters.

**Why:** `datetime.now()` inside logic means tests that fail at midnight, on Feb 29, or in another timezone, and bugs you can't reproduce.

```python
def is_expired(token): return token.expires_at < datetime.now(UTC)           # Bad
def is_expired(token, *, now: datetime): return token.expires_at < now      # Good
```

### `configuration-is-parsed-once-at-startup` · SHOULD

**Rule:** Read and parse config once at startup into a typed object, and pass it down.

**Why:** A bad config value should crash at boot, not on the first Saturday-night request that happens to read it.

```python
@dataclass(frozen=True)
class Settings:
    db_url: str
    timeout_seconds: float
settings = parse_settings(os.environ)   # in main(): fails at startup if wrong
```

### `business-logic-does-not-read-config-sources` · MUST

**Rule:** Business logic never calls `os.environ` or opens config files itself.

**Why:** Hidden config reads make behavior depend on the machine, and you can't see them in signatures. It's the "works on my laptop" bug.

```python
def tax_rate(): return float(os.environ.get("TAX", "0.2"))      # Bad
def tax_rate(settings: Settings): return settings.tax_rate      # Good
```

### `state-changing-operations-converge` · MUST

**Rule:** Operations that change persistent state end in the same state whether they run once, twice, or rerun after a crash at any point.

**Why:** Jobs get retried, deploys get rerun, and machines die halfway. A migration that adds a column fails on rerun with "column exists". A job that does `balance += 10` pays twice.

```python
cur.execute("ALTER TABLE users ADD COLUMN plan text")                  # Bad: second run fails
cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS plan text")    # Good

ledger.add(Credit(user, 10))                                  # Bad: double credit on retry
ledger.add_once(Credit(user, 10, key=f"signup-bonus-{user}"))  # Good
```

### `converge-by-applying-the-difference` · SHOULD

**Rule:** To converge, read the current state, compare it to the goal, and apply only the difference.

**Why:** This is how Terraform and Kubernetes work, and it makes reruns safe by design rather than by luck.

```python
# Bad: replays steps
for user in team: add_member(repo, user)        # fails on "already a member"

# Good
current = set(list_members(repo))
for u in set(team) - current: add_member(repo, u)
for u in current - set(team): remove_member(repo, u)
```

### `file-replacements-are-atomic` · MUST

**Rule:** If readers must never see a half-written file, write to a temp file in the same directory, then rename it over the target.

**Why:** A crash mid-write leaves a truncated `config.json` that the next startup loads as valid, or fails to parse. Rename is atomic on POSIX filesystems; a write is not.

```python
Path("state.json").write_text(data)     # Bad: a crash leaves half a file

tmp = Path("state.json.tmp")            # Good
tmp.write_text(data, encoding="utf-8")
os.replace(tmp, "state.json")
```

---

## Boundaries

### `parse-at-the-boundary` · MUST

**Rule:** Data entering the program (CLI args, env, files, HTTP, external APIs, DB rows, queue messages) is parsed into domain types right where it enters.

**Why:** Then everything inside can trust its inputs. Otherwise every function re-checks, or worse, none do and each assumes another one did.

```python
@app.post("/transfer")
def transfer(body: dict):
    service.transfer(body["from"], body["to"], body["amount"])   # Bad: raw dict flows inward

def transfer(body: dict):
    req = TransferRequest.parse(body)                            # Good: parse here, once
    service.transfer(req)
```

### `parse-into-types-not-flags` · MUST

**Rule:** Validation produces a new type that proves the check happened, not a boolean beside the raw value.

**Why:** After `if is_valid_email(s)`, `s` is still a plain `str`. Nothing stops the next function from receiving an unchecked string. A parsed `Email` carries the proof.

```python
if is_valid_email(raw): send(raw)        # Bad: send() can't tell checked from unchecked
send(parse_email(raw))                   # Good: send(to: Email) accepts only parsed values
```

### `trust-types-inside-the-boundary` · MUST

**Rule:** Past the boundary, don't re-validate parsed values or add defensive checks for states the types already rule out.

**Why:** Defensive checks blur who owns validation, and they handle bugs as if they were bad input. You get `if order is None: return` in 15 places when `order` can't be `None`.

```python
def ship(order: PaidOrder):
    if order is None or order.state != "paid": return   # Bad: the type already guarantees both
    ...
```

### `decide-unknown-field-handling` · SHOULD

**Rule:** Each boundary decides on purpose whether unknown fields are rejected or ignored, and its parser does that.

**Why:** Hand-written config should reject (catches `"hostnmae"` typos). Responses from someone else's API should ignore (they add fields without warning you). Getting it backwards either hides typos or breaks you when they ship a feature.

```python
class AppConfig(BaseModel, extra="forbid"): ...      # hand-written by you
class StripeEvent(BaseModel, extra="ignore"): ...    # someone else's evolving API
```

In Go, call `DisallowUnknownFields()` on the `json.Decoder` for formats you own. The default ignores unknown fields.

### `prefer-structured-sources-over-text` · MUST

**Rule:** If a structured format exists (JSON output, an AST, a typed API), use it instead of parsing human-readable text.

**Why:** Human output changes without notice ("Ahead 3" becomes "ahead by 3 commits") and has edge cases (filenames with spaces) that structured formats already handle.

```python
out = run(["git", "status"]); dirty = "modified:" in out                # Bad
out = run(["git", "status", "--porcelain=v2", "-z"]); dirty = bool(out)  # Good
```

### `regex-is-a-last-resort` · SHOULD

**Rule:** Use a regex only when there's no structured source. Keep it short and test it on real inputs.

**Why:** A regex is a small program with its own bugs, and it's hard to review. Email-validation regexes are the famous case: they reject valid addresses and accept invalid ones.

```python
re.match(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})", s)   # Bad: hand-rolled ISO 8601
datetime.fromisoformat(s)                                    # Good
```

---

## Simplicity

### `simplest-solution-to-the-whole-problem` · SHOULD

**Rule:** Use the simplest thing that solves the whole problem. A small diff beats an elegant one.

**Why:** Every line is something to read, test and maintain. "Whole problem" matters too: simple-but-incomplete just moves the work to later.

```text
Need: retry one flaky HTTP call
Bad:  a generic RetryPolicy framework with strategies, hooks, and a registry
Good: a 3-attempt loop with backoff around that one call (or the library's retry decorator)
```

### `no-speculative-generality` · MUST

**Rule:** No abstractions, parameters, config or plugin points for needs that don't exist today.

**Why:** Guesses about future needs are usually wrong. The unused flexibility then makes today's code harder to change in the direction the future actually goes.

```python
def send_notification(user, msg, channel="email", priority=None, template_engine=None,
                      retry_policy=None, hooks=()):   # Bad: only email is ever sent
def send_email(user, msg): ...                         # Good
```

### `extract-only-for-real-reuse` · SHOULD

**Rule:** Extract a function only when it's reused today or implements a named interface. Inline a single-use helper you have to open to understand its caller.

**Why:** Ten 3-line helpers, each called once, make a reader jump through ten definitions to follow one idea.

```python
def process(order):
    _validate(order); _compute(order); _persist(order)   # Bad: 3 single-use jumps
# Good: if each is ~5 lines, write them inline in process(); the flow reads top to bottom
```

(This one is opinionated; see the end.)

### `extend-existing-helpers` · MUST

**Rule:** Before writing a helper, search for one that already does the job, and extend it instead of adding a parallel version.

**Why:** `format_money()`, `money_fmt()` and `to_currency_str()` drift. A fix for negative amounts lands in one of them, and the other two keep the bug.

```text
grep -rn "def .*money\|def .*currency" before writing format_price()
```

### `functions-read-locally` · SHOULD

**Rule:** You can understand a function by reading it and the types it names. A new reader can answer "where does this value come from?" and "what can change it?" in under 30 seconds.

**Why:** Code that needs the whole system in your head can't be changed safely by a newcomer, or by you in six months.

```python
def price(item): return item.base * FACTOR      # Bad: FACTOR is a global set by 3 other modules
def price(item, *, markup: Decimal): return item.base * markup   # Good
```

### `flatten-control-flow` · SHOULD

**Rule:** Flatten nested conditionals with early returns, inverted conditions and merged conditions.

**Why:** Each level of nesting is one more condition to hold in your head to understand the inner line.

```python
# Bad
def refund(o):
    if o:
        if o.paid:
            if not o.refunded:
                return do_refund(o)
    return None

# Good
def refund(o):
    if not o or not o.paid or o.refunded:
        return None
    return do_refund(o)
```

### `delete-dead-code` · MUST

**Rule:** Delete dead code, unused parameters, unreachable branches, always-on flags and commented-out code. Git keeps the history.

**Why:** Dead code gets read, searched, kept compiling and "fixed" during refactors, as if it mattered.

```python
def charge(card, amount, legacy_mode=False):   # legacy_mode: no caller passes True since 2022
    # old_charge(card, amount)
    if USE_NEW_GATEWAY:                          # always True
```

### `redesign-instead-of-bolting-on` · SHOULD

**Rule:** When a new requirement doesn't fit, reshape the design as if it had always been a requirement. Don't add a special case.

**Why:** Special cases pile up until the original design can't be seen, and every later change gets harder.

```python
# Bad: "gift cards are payments, sort of"
if payment.method == "card" and payment.card_type == "gift" and not payment.refundable: ...

# Good: GiftCard becomes its own variant in the PaymentMethod union; the match statements tell you every place to handle it
```

### `new-dependencies-are-justified` · SHOULD

**Rule:** A new third-party dependency is maintained, does something non-trivial, costs less than the code it replaces, and the change says why it was added.

**Why:** Each dependency brings supply-chain risk (left-pad, event-stream, xz), upgrade work and behavior you didn't write.

```text
Bad:  add "is-even" / a 40-MB SDK to call one endpoint
Good: add "httpx" for HTTP with timeouts and pooling; reason in the PR: "replaces urllib wrapper"
```

---

## Readability

### `one-name-per-concept` · MUST

**Rule:** One concept gets one name across the codebase, and two concepts never share a name.

**Why:** If "customer", "client" and "account" mean the same thing in different files, readers assume they differ. If "account" means both "login" and "billing account", readers assume they're the same. Both mistakes cost real bugs.

```text
Bad:  user_id in api/, customer_id in billing/, client_id in emails/   (all the same thing)
Good: user_id everywhere; billing_account_id for the different thing
```

### `booleans-read-as-questions` · SHOULD

**Rule:** Name booleans as yes/no questions: `is_active`, `has_access`, `should_retry`.

**Why:** `active`, `retry` or `access` could be a value, an action or a count. `if retry:`: is that a count, a function or a flag?

```python
retry = True; admin = False                    # Bad
should_retry = True; is_admin = False          # Good
```

### `function-names-match-their-effect` · SHOULD

**Rule:** Name effectful functions with a verb for the effect (`save_invoice`, `send_email`). Name computing functions for what they return (`total_due`).

**Why:** Readers decide from the name whether a call is safe to move, repeat or delete.

```python
def invoice(order): ...            # Bad: builds it? sends it? saves it?
def build_invoice(order) -> Invoice: ...
def send_invoice(invoice) -> None: ...
```

### `name-magic-values` · SHOULD

**Rule:** A literal with domain meaning (a limit, threshold or status code) is a named constant. 0, 1 and `""` are exempt.

**Why:** With a bare `86400`, the reader has to work out "one day", and can't tell whether another `86400` is the same rule or a coincidence.

```python
if age > 86400: expire()                           # Bad
SESSION_TTL = timedelta(days=1)
if age > SESSION_TTL: expire()                     # Good
```

### `comments-do-not-restate-the-code` · MUST

**Rule:** A comment never says what the code says.

**Why:** It's a second copy that drifts when the code changes, and then it lies.

```python
# increment retries by one
retries += 1                      # Bad
```

### `comments-record-context-the-code-cannot-show` · SHOULD

**Rule:** Comments record what nothing in the repo shows: outside constraints, workarounds for dependency bugs, the source of a business rule.

**Why:** That knowledge exists nowhere else. Without it, the next reader "cleans up" the weird code and brings the bug back.

```python
# Stripe retries webhooks for 3 days; dedupe window must exceed that.
DEDUPE_WINDOW = timedelta(days=4)

# Legal (ticket LEG-212): EU invoices must show VAT even when it's 0.
```

### `todos-link-to-tracked-work` · SHOULD

**Rule:** A TODO links to a ticket.

**Why:** A TODO with no ticket never gets done. Worse, it reads as "known bug, ignored".

```python
# TODO: handle partial refunds                 # Bad
# TODO(PAY-431): handle partial refunds        # Good
```

---

## Testing

### `test-observable-behavior` · MUST

**Rule:** Tests assert on what callers can see: return values, raised errors, state read back, effects on outside systems. Not private helpers or internal call order.

**Why:** Tests tied to internals fail on every refactor (so people stop trusting them), and they still pass when real behavior breaks.

```python
mock_repo.save.assert_called_once_with(ANY)       # Bad: tests how, not what
svc.register("a@b.c"); assert svc.find("a@b.c").email == "a@b.c"   # Good: read it back
```

### `expected-values-come-from-the-requirement` · MUST

**Rule:** Expected values come from the spec, not from running the code and copying its output.

**Why:** Copying output turns today's bug into a requirement the test now protects.

```python
assert late_fee(days_late=31) == 517     # Bad: copied from the output; the spec says $5.00
assert late_fee(days_late=31) == 500     # Good: from "late fee is $5 after 30 days"
```

### `see-a-new-test-fail` · SHOULD

**Rule:** After writing a test, break the line it protects, watch the test fail, then restore the line.

**Why:** A test that passes either way protects nothing, and nothing else tells you.

```text
change `if balance + delta < 0` to `< -1` → run tests → expect a failure → revert
```

### `bug-fixes-include-a-failing-test` · SHOULD

**Rule:** A bug fix comes with a test that fails without the fix and passes with it.

**Why:** Without it, the next refactor brings the bug back and nobody notices.

```text
Bug: JSON `true` accepted as 1 cent
Fix PR includes: test that {"cents": true} is rejected — fails on main, passes on the branch
```

### `generated-cases-reach-the-assertion` · MUST

**Rule:** A property test must not throw away most generated cases before the assertion.

**Why:** It reports "100 passed" while testing almost nothing. In one ledger test, 90 of 100 generated cases overdrew an account and returned early.

```python
@given(st.lists(moves))
def test_conserves(moves):
    try: b = settle(moves)
    except InsufficientFunds: return        # Bad: 90% of cases exit here
# Good: fund the accounts first so cases reach the assert (that test went to 100/100)
```

### `measure-property-test-coverage` · SHOULD

**Rule:** Measure what fraction of generated cases reach the assertion, and fix the generator if it's low.

**Why:** Discarded cases look the same as passing ones in the test report. You only know by counting.

```python
# hypothesis: --hypothesis-show-statistics, or hypothesis.event("overdrawn") to count each outcome
```

### `run-real-code-over-mocks` · SHOULD

**Rule:** Prefer real things (SQLite or a local Postgres, temp dirs, a local server) over mocks. Mock only what tests can't run, like paid third-party APIs.

**Why:** A mock encodes your belief about the dependency. If the belief is wrong (wrong SQL, wrong file mode), the test passes anyway.

```python
db = Mock(); db.query.return_value = [row]                 # Bad: real SQL never runs
db = make_db("sqlite:///:memory:"); migrate(db)            # Good: the real query runs
```

### `test-data-is-built-in-the-test` · SHOULD

**Rule:** Build the minimal data a test needs inside the test, not in big shared fixtures other tests also change.

**Why:** With a shared fixture, you can't see which of its 50 fields matter to this test, and changing it for one test breaks six others.

```python
def test_refund(big_shared_order_fixture): ...                    # Bad: which part matters?
def test_refund(): order = paid_order(cents=500); ...             # Good: the relevant fact is visible
```

### `no-test-only-branches-in-production` · MUST

**Rule:** Production code has no `if TESTING:` branches or flags that exist only for tests.

**Why:** The tests then exercise a path production never takes, so passing tests prove nothing about production.

```python
if os.environ.get("TESTING"): return FAKE_RATE      # Bad
def convert(amount, *, rates: RateSource): ...      # Good: pass a real-but-local RateSource in tests
```

### `survivors-are-killed-or-explained` · SHOULD

**Rule:** Each mutant that survives in code the change touches is either killed by a new test or listed in the change description as equivalent, with the reason.

**Why:** A surviving mutant is a line whose behavior no test checks. Some survivors are equivalent: the mutated code behaves the same as the original, so no test can kill them. The description is where a reviewer sees which case it is.

```text
Survivor: `if value < low` → `if value <= low` in clamp()
Equivalent: when value == low, both branches return low. Nothing to kill.

Survivor: `return high` → `return None`
Killed by new test_clamp_lowers_high_values: clamp(50, 0, 10) == 10.
```

### `fuzz-tests-check-more-than-crashes` · SHOULD

**Rule:** A fuzz test asserts something about the result (a round trip, agreement with a reference, an invariant), not only that nothing crashed.

**Why:** A crash-only target passes a decoder that returns garbage for every input. The fuzzer can only report failures the test can see.

```python
@given(st.binary())
def test_decode(raw):                                   # Bad: passes if decode returns wrong values
    try: decode(raw)
    except DecodeError: pass

@given(st.binary())
def test_decode_round_trips(raw):                       # Good: the output must mean the input
    try: msg = decode(raw)
    except DecodeError: return
    assert decode(encode(msg)) == msg
```

### `fuzz-targets-keep-no-state` · MUST

**Rule:** A fuzz target keeps no state between inputs, never reads the real clock, and never reaches the network.

**Why:** The fuzzer saves only the input that failed. If the failure also needed an earlier input, the time of day, or a server's reply, replaying the saved input passes and the bug cannot be reproduced.

```python
seen: set[str] = set()
@given(st.text())
def test_dedupe(s):                    # Bad: result depends on what earlier inputs added to `seen`
    seen.add(s); assert dedupe(list(seen)) == sorted(seen)

@given(st.lists(st.text()))
def test_dedupe(xs):                   # Good: everything the test uses comes from this input
    assert dedupe(xs) == sorted(set(xs))
```

### `reference-shares-no-code` · MUST

**Rule:** In a differential test, the reference implementation does not call or copy the logic it is checking. Only the input and output types are shared.

**Why:** Shared logic carries the same bug to both sides. They agree on the wrong answer, and the test passes.

```python
def reference_total(cart):             # Bad: reuses the function under test's rounding helper
    return round_cents(sum(i.price for i in cart.items))

def reference_total(cart):             # Good: written from the requirement, with its own rounding
    return sum(i.price for i in cart.items).quantize(Decimal("0.01"), ROUND_HALF_EVEN)
```

### `reference-is-the-obvious-version` · SHOULD

**Rule:** The reference is the simplest version that is clearly correct: brute force, a linear scan, a standard library function. Not a second clever version.

**Why:** Nobody tests the reference. Its only claim to being right is that a reader can see it is right.

```python
def reference_find(index, key):        # Bad: a second binary search, as easy to get wrong as the first
    lo, hi = 0, len(index.keys) ...

def reference_find(index, key):        # Good: a linear scan nobody can get wrong
    return next((v for k, v in index.items() if k == key), None)
```

### `agreement-is-written-out` · MUST

**Rule:** The comparison in a differential test says what counts as equal: order, float tolerance, and which errors on each side count as the same outcome. It never compares `str()` output or skips fields quietly.

**Why:** The comparison is the test's specification. If it is implicit, it either hides real differences or reports harmless ones until people stop reading the failures.

```python
assert str(new(x)) == str(old(x))                    # Bad: fails on dict order, hides fields repr leaves out

def same_outcome(a: Result | ParseError, b: Result | ParseError) -> bool:   # Good
    match a, b:
        case ParseError(), ParseError(): return True          # any parse error matches any other
        case Result(), Result():
            return sorted(a.rows) == sorted(b.rows) and math.isclose(a.total, b.total, rel_tol=1e-9)
        case _: return False
```

### `inputs-are-valid-for-both-sides` · SHOULD

**Rule:** Generate only inputs both implementations accept, or say what the test expects when only one side rejects an input.

**Why:** Csmith, which tested C compilers against each other, had to avoid programs with undefined behavior. Compilers may legally disagree on those, so every such program looked like a bug. Inputs outside what both sides define bury the real disagreements.

```python
@given(st.text())
def test_parsers_agree(s):             # Bad: old parser accepts "1,000", new one rejects it by design
    assert new_parse(s) == old_parse(s)

@given(st.integers().map(str))
def test_parsers_agree(s):             # Good: only inputs both are specified to accept
    assert new_parse(s) == old_parse(s)
```

### `old-implementation-leaves-with-the-migration` · SHOULD

**Rule:** When a differential test checks a rewrite against the code it replaces, the change that removes the old code's last production caller also deletes the old code and the test.

**Why:** After the migration, the old code has one caller: its test. It becomes a second source of truth that nobody maintains.

```text
Bad:  PR "switch billing to new_tax()" removes the last old_tax() call; old_tax.py and test_tax_agrees.py stay
Good: the same PR deletes old_tax.py and test_tax_agrees.py
```

---

## Concurrency

### `separate-targets-before-locks` · SHOULD

**Rule:** If concurrent workers write the same file, key or object, first try giving each its own target. Add a lock only when one shared target is a real requirement.

**Why:** Separate targets can't conflict. Locks add contention, deadlocks and "who holds the lock?" debugging.

```text
Bad:  8 workers append to results.json under a file lock
Good: each worker writes results/worker-{n}.json; one step merges at the end
```

### `no-check-then-act-races` · MUST

**Rule:** Don't check a condition and then act on it as two steps when someone else can change it in between. Use an atomic operation, a conditional write or a transaction.

**Why:** Two requests both see "username free", and both insert. Two processes both see "file missing", and both create it.

```python
if not db.exists(username): db.insert(username)      # Bad: race
db.insert(username)  # with a UNIQUE constraint, and handle the conflict    # Good
open(path, "x")      # create-only: fails atomically if the file exists      # Good
```

### `acquire-locks-in-one-order` · MUST

**Rule:** Code holding more than one lock takes them in one documented order.

**Why:** Transfer A→B locks A then B. Transfer B→A locks B then A. Run both at once and each holds what the other wants: deadlock.

```python
def transfer(a, b):
    first, second = sorted([a, b], key=lambda acc: acc.id)   # Good: always lowest id first
    with first.lock, second.lock: ...
```

---

## Observability

### `log-levels-have-fixed-meanings` · SHOULD

**Rule:** ERROR means someone must act. WARNING means degraded but handled. INFO means a state change worth keeping. DEBUG is everything else.

**Why:** If "user typed a wrong password" logs at ERROR, the error-rate alert fires all day, gets muted, and then misses the real outage.

```text
wrong password            → INFO (or nothing)
retry succeeded           → WARNING
payment provider down     → ERROR
```

### `no-secrets-or-personal-data-in-telemetry` · MUST

**Rule:** Logs, metrics, traces and error reports never contain secrets, tokens or personal data.

**Why:** Logs are kept a long time, copied to vendors and read by many people. A logged password or card number counts as a breach.

```python
log.info("login", email=email, password=pw)         # Bad
log.debug("request", headers=request.headers)       # Bad: includes Authorization
log.info("login", user_id=uid)                      # Good
```

### `measure-rates-with-metrics` · SHOULD

**Rule:** Counts, rates and latencies are metrics, not something rebuilt from logs.

**Why:** Metrics are cheap to keep for a year and fast to query. Counting log lines is slow, costly, and wrong once logs are sampled.

```python
checkout_latency.observe(elapsed_seconds)
payments_total.labels(result="declined").inc()
```

### `alerts-fire-on-symptoms-and-link-a-runbook` · SHOULD

**Rule:** Alert on what users feel (error rate, latency), not on possible causes (CPU at 80%), and link a runbook.

**Why:** Cause alerts fire when nothing is wrong (CPU is high during a healthy batch job). An alert without a runbook leaves on-call guessing at 3 a.m.

```text
Bad:   CPU > 80% for 5 min
Good:  checkout 5xx rate > 2% for 5 min → runbook: wiki/runbooks/checkout-errors
```

---

## Security

### `no-secrets-in-source` · MUST

**Rule:** Secrets never appear in code, committed config, default values or fixtures. They come from a secret store or the environment at runtime.

**Why:** Git history keeps them forever, even after you delete the line. Bots scan public repos for keys within minutes.

```python
STRIPE_KEY = "sk_live_51H..."                         # Bad
def __init__(self, api_key="sk_test_123"): ...        # Bad: a default value
stripe_key = settings.stripe_key  # loaded from env/secret store   # Good
```

### `authorize-each-resource` · MUST

**Rule:** Check that this caller may act on this specific resource. Being logged in is not enough.

**Why:** It's the most common real-world API bug (IDOR). A logged-in user changes `/invoices/812` to `/invoices/813` and reads someone else's invoice.

```python
@login_required
def get_invoice(iid): return db.invoice(iid)                          # Bad
def get_invoice(iid, user):
    inv = db.invoice(iid)
    if inv.owner_id != user.id: raise NotFound()      # Good (404, so ids don't leak)
    return inv
```

### `least-privilege-credentials` · SHOULD

**Rule:** A service's credentials grant only the permissions it uses.

**Why:** A leaked credential can do only what it was granted. A read-only reporting job holding an admin key is a full breach waiting for one leak.

```text
Bad:  reporting service uses the DB superuser / AWS AdministratorAccess
Good: reporting role: SELECT on 4 tables; S3 read on one bucket
```

### `trace-untrusted-input-to-sinks` · SHOULD

**Rule:** A service that reads untrusted input runs taint analysis in CI, tracing that input to SQL, shell commands, file paths, and HTML templates.

**Why:** Tests check the paths someone thought of. Taint analysis follows every path from a request to a dangerous call, including one added three functions away from the handler, where nobody looks.

```text
handler(request) → build_report(filters=request.args) → query(f"... WHERE {filters['col']} = ...")
A test of the handler passes. Taint analysis reports: request.args reaches a SQL string in query().
```

---

## Open questions

These rules are the ones where reasonable engineers disagree, or that go beyond the themiya-mode rule files. Settle them before promoting anything to `enforced`.

1. **`extract-only-for-real-reuse`** goes against the common "small functions" advice. It comes from `code.md`, but it is the rule most likely to surprise collaborators. Keep it as SHOULD, or add an exception for naming a complex step?
2. **Python's `separate-expected-failures-from-defects`** raises exceptions for expected failures, departing from `errors.md`'s "return errors as values". Go's version returns them, as `errors.md` says.
3. **`run-real-code-over-mocks` and `interfaces-need-a-second-implementation`** take strong positions against test doubles.
4. **`name-the-data-before-the-logic` and `model-stateful-flows-as-state-machines`** are design-stage rules. They apply only if something reviews specs.
5. **Areas beyond the rule files:** concurrency, observability, security, remote-API design, and the naming rules in readability.
6. **`name-magic-values` and `todos-link-to-tracked-work`** are low-stakes and may be noise.
7. **Go's `effects-show-in-the-signature` is MUST, and Python's is SHOULD.** Go has a convention (`ctx` first) that makes the rule cheap to follow and easy to check. Python has no equivalent, so it stays advisory.
8. **Go's `config-struct-over-functional-options`** follows `go.md`. Functional options are common in Go libraries, so this is the Go rule most likely to be contested.
