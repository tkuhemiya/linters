# Python rules explained

Each rule in `python/` with the failure it prevents and a before/after example. A Python review loads these together with `shared/`. The **Rule** line is the statement's text.

## Contents

1. [Error handling](#error-handling) (15)
2. [Type design](#type-design) (17)
3. [Interface design](#interface-design) (7)
4. [State and effects](#state-and-effects) (3)
5. [Boundaries](#boundaries) (5)
6. [Readability](#readability) (3)
7. [Testing](#testing) (9)
8. [Concurrency](#concurrency) (7)
9. [Observability](#observability) (3)
10. [Security](#security) (7)

---

## Error handling

### `separate-expected-failures-from-defects` · MUST

**Rule:** Expected failures (not found, invalid input, conflict, permission denied, timeout) MUST be raised as domain exceptions. Defects (broken invariants, impossible branches, programmer mistakes) MUST fail an `assert` or raise a built-in exception such as `TypeError`, never a domain exception.

**Why:** Callers handle the first kind. Nobody can handle the second; it means a bug. If both use the same exception type, a handler written for "user not found" also catches a `KeyError` from your own typo, and the program keeps running on bad state.

```python
# Bad: one type for both. The handler also swallows the bug on the last line.
def get_user(user_id):
    row = db.fetch(user_id)
    if row is None:
        raise ValueError("not found")         # expected failure
    return User(name=row["nmae"])             # typo: KeyError, a defect
try: get_user(uid)
except Exception: show_404()                  # the typo becomes a 404 page forever

# Good: the expected failure has its own type. The defect crashes and gets fixed.
class UserNotFound(UserError): ...
try: get_user(uid)
except UserNotFound: show_404()
```

**Also:** Python code and libraries expect exceptions. `Result` objects would look foreign to every Python reader and fight the stdlib. This is a deliberate departure from your general errors.md "return errors as values".

```python
def withdraw(...) -> Ok | Err: ...      # Bad in Python: foreign idiom
def withdraw(...) -> Balance:           # Good: raises InsufficientFunds
```

### `asserts-stay-enabled` · MUST

**Rule:** Code MUST NOT be run with `python -O` or `PYTHONOPTIMIZE`, which strip `assert` statements.

**Why:** `-O` strips every assert, so all your invariant checks vanish in exactly the environment where you need them.

```text
Bad:   CMD ["python", "-O", "app.py"]   (or PYTHONOPTIMIZE=1)
```

### `normal-absence-is-not-an-error` · SHOULD

**Rule:** A lookup where finding nothing is normal SHOULD return `T | None`, like `dict.get`, instead of raising.

**Why:** Absence isn't a failure. Raising for it forces callers into try/except for ordinary control flow.

```python
def find_user_by_email(email) -> User | None: ...   # Good: "no such user" is normal
def get_user(uid) -> User: ...                        # raises UserNotFound: the caller expected it to exist
```

### `make-failures-impossible-before-handling-them` · SHOULD

**Rule:** Before adding an `except` for a failure, a change SHOULD try to make the failure impossible through types, for example `tuple[T, *tuple[T, ...]]` for a non-empty sequence, or a parsed type whose constructor rejects the bad value.

**Why:** Every handler needs a test, a message and a decision about what to do. A failure that can't be constructed needs none of that.

```python
# Bad: every caller has to remember the empty case
def average(xs: list[float]) -> float:
    if not xs: raise EmptyInput()
    return sum(xs) / len(xs)

# Good: the type says "at least one". An empty list doesn't type-check.
def average(xs: tuple[float, *tuple[float, ...]]) -> float:
    return sum(xs) / len(xs)
```

### `never-catch-defects-to-continue` · MUST

**Rule:** Code MUST NOT catch `AssertionError`, `TypeError`, `AttributeError`, or another built-in exception that signals a defect in order to keep running. It MUST NOT use a bare `except:`, which also catches `KeyboardInterrupt` and `SystemExit`.

**Why:** A defect means the program's assumptions are already false. Continuing turns one loud crash into quiet corruption. A batch job that "skips bad rows" this way can drop 30% of the data with nobody noticing.

```python
# Bad
for row in rows:
    try: totals[row.account] += row.amount
    except Exception: continue          # a schema change now drops every row silently

# Good: let the bug crash. Handle only the expected failure you named.
for row in rows:
    totals[row.account] += row.amount
```

**Also:** Bare `except:` even catches Ctrl-C (`KeyboardInterrupt`) and `SystemExit`. `except Exception` in the middle swallows bugs.

```python
try: ...
except: pass                      # Bad: even Ctrl-C is swallowed
```

### `errors-carry-data-not-strings` · MUST

**Rule:** Each expected failure MUST be its own exception class whose fields carry the data a handler needs, such as a `@dataclass` that is not frozen (`frozen=True` breaks `add_note`). A handler MUST NOT read `str(err)` or `err.args` to decide what to do.

**Why:** Someone will reword "Insufficient funds" to "Not enough balance", and every `if "Insufficient" in str(e)` check breaks without a sound.

```python
# Bad
raise PaymentError(f"Insufficient funds: has {bal}, needs {amt}")
...
if "Insufficient" in str(e): offer_top_up(int(str(e).split()[3]))

# Good
@dataclass
class InsufficientFunds(PaymentError):
    account: AccountId
    balance: int
    needed: int
...
except InsufficientFunds as e: offer_top_up(e.needed - e.balance)
```

**Also:** Handlers read `e.needed` instead of parsing messages. Not frozen because `add_note()` sets an attribute, and a frozen dataclass rejects that.

```python
@dataclass
class InsufficientFunds(LedgerError):
    account: AccountId; balance: int; needed: int
```

### `each-module-has-a-base-exception` · MUST

**Rule:** Each domain module MUST define one base exception class, and every expected failure it raises MUST subclass it.

**Why:** Callers can catch all billing failures as one group without catching bugs: `except BillingError`, never `except Exception`.

```python
class LedgerError(Exception): ...
class InvalidLedger(LedgerError): ...
class InsufficientFunds(LedgerError): ...
```

### `declare-exactly-the-failures-produced` · MUST

**Rule:** A function's docstring MUST list every expected failure it can raise in a `Raises:` section, and no others. It MUST NOT list a catch-all such as `Exception`.

**Why:** The declaration is how callers learn what to handle. A missing entry crashes them in production. An extra one makes them write dead handlers. "Raises Exception" tells them nothing.

```python
# Bad: claims one failure, actually raises two
def charge(card, amount):
    """Raises: PaymentError"""
    if card.expired: raise CardExpired(...)    # not listed
    ...

# Good
def charge(card, amount):
    """Raises:
        CardExpired: the card's expiry date has passed.
        InsufficientFunds: the issuer declined for balance.
    """
```

**Also:** Python's type system can't see exceptions, so this section is the only record of a function's failures.

```python
def settle(entries):
    """Apply entries in order.

    Raises:
        InsufficientFunds: an entry takes more than its account holds.
    """
```

### `handle-errors-where-a-decision-is-made` · MUST

**Rule:** Code MUST catch an exception only where it can decide something: retry, fall back, ask the user, or map it to a response. Everywhere else it MUST let the exception propagate, without catching and re-raising it.

**Why:** A catch in the middle of the stack that can't decide anything ends up logging and returning `None`, and the caller gets a `None` it never expected.

```python
# Bad: the repository layer can't decide anything, so it guesses
def load_order(oid):
    try: return db.get(oid)
    except OrderNotFound: return None     # callers now crash on None.items

# Good: let it propagate. The HTTP handler decides it's a 404.
def load_order(oid): return db.get(oid)
```

### `translate-external-errors-at-the-boundary` · MUST

**Rule:** Exceptions from libraries, I/O, and remote services, such as `httpx.HTTPError`, `OSError`, or a database driver's errors, MUST be caught where the call enters the program and re-raised as domain exceptions.

**Why:** If `requests.HTTPError` leaks into business logic, switching to `httpx` means editing every handler. Business code should say "pricing service unavailable", not name an HTTP library.

```python
# Bad: business code catches the HTTP library's exception
try: price = pricing.quote(sku)
except requests.HTTPError: ...

# Good: the pricing client translates once
class PricingClient:
    def quote(self, sku):
        try: r = self.http.get(f"/quote/{sku}", timeout=2)
        except httpx.TimeoutException as e: raise PricingUnavailable(sku=sku) from e
```

### `keep-the-original-error-as-cause` · MUST

**Rule:** A `raise` inside an `except` block MUST use `from err`, except that `from None` is allowed when the cause is an internal detail that callers and logs must not see.

**Why:** The original holds the real stack trace and details ("connection refused on 10.0.3.7:5432"). Without it, you're debugging "PricingUnavailable" with nothing else.

```python
except httpx.ConnectError:
    raise PricingUnavailable(sku=sku)            # Bad: the root cause is gone
except httpx.ConnectError as e:
    raise PricingUnavailable(sku=sku) from e     # Good
```

**Also:** Without `from`, the traceback says "During handling of the above exception, another exception occurred", which reads like your handler crashed. With `from`, it says "The above exception was the direct cause", which is the truth.

```python
except KeyError as err:
    raise UserNotFound(user_id=uid) from err
```

### `add-context-without-hiding-the-error` · SHOULD

**Rule:** To add context to a propagating exception, code SHOULD call `err.add_note(...)` and re-raise with a bare `raise`. It SHOULD NOT wrap the exception in a new class only to add a message.

**Why:** Wrapping an exception only to add a message hides its type from handlers higher up. `add_note` (3.11+) adds context and keeps the type.

```python
try: process(row)
except InvalidRow as err:
    err.add_note(f"while importing {path} line {n}")
    raise
```

### `map-errors-to-outcomes-at-the-outer-edge` · MUST

**Rule:** The outer edge (request handler, CLI `main`, job runner, the top of a task) MUST turn domain exceptions into an exit code, status code, or user message. `except Exception` MUST appear only there.

**Why:** Deciding what the outside world sees happens in one place, so it stays consistent. A catch-all deeper in the stack swallows bugs.

```python
@app.post("/orders/{oid}/pay")
def pay(oid):
    try: payments.pay(OrderId(oid))
    except OrderNotFound: return 404
    except InsufficientFunds as e: return 402, {"needed": e.needed}
    # anything else propagates to the framework: a 500, logged with its stack
```

### `guard-only-the-failing-call` · SHOULD

**Rule:** A `try` block SHOULD contain only the call that raises the handled exception. The success path SHOULD go in the `else:` block.

**Why:** A wide block catches the same error type raised by unrelated lines and treats it as the wrong failure.

```python
# Bad: KeyError from the dict lookup gets reported as "user not found"
try:
    user = users.get(uid)           # raises KeyError if missing
    plan = PLANS[user.plan_code]    # also KeyError, for a different reason
except KeyError:
    return "user not found"

# Good
try: user = users.get(uid)
except KeyError: return "user not found"
plan = PLANS[user.plan_code]        # a bad plan code is a bug: let it crash
```

**Also:** `else:` runs only if nothing was raised, and its exceptions aren't caught by the handler above.

```python
try:
    entry = parse_entry(item)
except RejectedEntry as err:
    problems.append(err.expected)
else:
    entries.append(entry)
```

### `release-resources-on-every-path` · MUST

**Rule:** Files, connections, locks, temporary directories, and other resources MUST be released with `with` or `async with`, or with `contextlib.ExitStack` when their number is dynamic, not with manual `close()` calls.

**Why:** A manual `close()` is skipped when an exception jumps past it. After 10,000 requests you hit "too many open files", or a lock stays held forever.

```python
# Bad
conn = pool.acquire()
rows = conn.query(sql)      # raises, so release never runs
pool.release(conn)

# Good
with pool.connection() as conn:
    rows = conn.query(sql)
```

**Also:** An exception before `close()` skips it.

```python
f = open(p); data = f.read(); f.close()        # Bad
with open(p, encoding="utf-8") as f: data = f.read()   # Good
```

---

## Type design

### `make-illegal-states-unrepresentable` · MUST

**Rule:** Types MUST be shaped so invalid combinations cannot be constructed: a union of frozen dataclasses instead of one class with fields that only some states use, and a checking constructor for constraints a type cannot express.

**Why:** A runtime check can be forgotten at one call site. A value that can't exist needs no check anywhere.

```python
# Bad: nothing stops shipped=True with no tracking number
@dataclass
class Order:
    shipped: bool
    tracking_number: str | None

# Good: a tracking number exists exactly when the order has shipped
@dataclass(frozen=True)
class Pending: ...
@dataclass(frozen=True)
class Shipped:
    tracking_number: str
type OrderStatus = Pending | Shipped
```

### `one-state-field-not-several-booleans` · MUST

**Rule:** Stateful data MUST use one state field, an `Enum` or a union of frozen dataclasses, instead of several `bool` or `X | None` fields that must agree with each other.

**Why:** Three booleans give 8 combinations. If only 4 are valid, every reader must defend against the other 4: `is_paid and is_cancelled and not is_refunded`, what does that mean?

```python
# Bad
is_paid: bool; is_cancelled: bool; is_refunded: bool

# Good
class OrderState(Enum):
    PENDING = "pending"; PAID = "paid"; CANCELLED = "cancelled"; REFUNDED = "refunded"
state: OrderState
```

### `variants-are-tagged-unions` · MUST

**Rule:** Data that comes in several kinds MUST be a union of frozen dataclasses, one per kind, as in `type Payment = Card | BankTransfer`. It MUST NOT be one class with optional fields that only some kinds use.

**Why:** With optional fields, every reader must know that `iban` goes with bank transfers and `card_last4` with cards. A union makes the type checker enforce that.

```python
# Bad
@dataclass
class Payment:
    method: str
    card_last4: str | None = None
    iban: str | None = None
    wallet_id: str | None = None

# Good
@dataclass(frozen=True)
class Card: last4: str
@dataclass(frozen=True)
class BankTransfer: iban: str
@dataclass(frozen=True)
class Wallet: wallet_id: str
type PaymentMethod = Card | BankTransfer | Wallet
```

### `branch-over-every-variant` · MUST

**Rule:** A `match` over a union or an `Enum` MUST end with `case _: assert_never(x)`, so the type checker reports every variant that is not handled.

**Why:** With a default branch, a new `Crypto` payment method silently gets the "card" fee rules. With an exhaustive branch, the type checker lists every place that needs a decision.

```python
# Bad
if isinstance(m, BankTransfer): fee = 0
else: fee = amount * 0.029             # Wallet and the future Crypto land here silently

# Good
match m:
    case Card():         fee = amount * 0.029
    case BankTransfer(): fee = 0
    case Wallet():       fee = amount * 0.015
    case _:              assert_never(m)   # adding Crypto fails ty here
```

**Also:** ty reports a missing case only if `assert_never` is there. With `assert_never` in place, deleting a `Transfer` case made ty fail with "Transfer is not equivalent to Never".

```python
type Entry = Deposit | Withdrawal | Transfer
match entry:
    case Deposit(): ...
    case Withdrawal(): ...
    case Transfer(): ...
    case _: assert_never(entry)
```

### `distinct-types-for-meaningful-primitives` · SHOULD

**Rule:** Primitives with domain meaning SHOULD get a `NewType`, as in `UserId = NewType("UserId", str)`, or a small frozen dataclass, so a `UserId` cannot be passed where an `OrderId` is expected.

**Why:** `refund(order_id, user_id)` and `refund(user_id, order_id)` both type-check when both are `str`. With distinct types, the swap is a type error.

```python
UserId = NewType("UserId", str)
OrderId = NewType("OrderId", str)
def refund(order: OrderId, requested_by: UserId): ...
refund(user.id, order.id)    # ty: expected OrderId, found UserId
```

### `refined-types-come-from-a-checking-constructor` · MUST

**Rule:** A `NewType` or refined dataclass MUST be created only inside a function that checks its invariant, such as `parse_email(raw: str) -> Email`. Code MUST NOT call the `NewType` on unchecked input.

**Why:** If anyone can write `Email("lol")`, then the `Email` type promises nothing and every function has to re-check.

```python
Email = NewType("Email", str)

def parse_email(raw: str) -> Email:
    if "@" not in raw or raw.startswith("@"):
        raise InvalidEmail(value=raw)
    return Email(raw.lower())

send_welcome(Email(form["email"]))           # Bad: skips the check
send_welcome(parse_email(form["email"]))     # Good
```

**Also:** `NewType` does nothing at runtime: `UserId("")` is just `""`. Only the parser makes the type mean anything.

```python
UserId("")                               # Bad: type-checks, means nothing
def parse_user_id(raw: str) -> UserId:
    if not raw.startswith("usr_"): raise InvalidUserId(value=raw)
    return UserId(raw)                   # Good
```

### `closed-sets-are-enums` · MUST

**Rule:** A closed set of values MUST be typed `Literal[...]` or an `Enum`, not `str` or `int`.

**Why:** With `str`, `status == "canceled"` (US spelling) vs `"cancelled"` is a silent bug that's never true. With a `Literal`, the type checker catches the typo and can list the cases you must handle.

```python
def set_status(s: str): ...                                  # Bad: "cancled" accepted
def set_status(s: Literal["pending", "paid", "cancelled"]): ...   # Good
```

**Also:** ty flags `"cancled"` and can check that a `match` covers every case.

```python
Currency = Literal["USD", "EUR", "LKR"]
def convert(cents: Cents, to: Currency): ...
convert(500, "usd")    # ty error: "usd" is not a Currency
```

### `units-are-in-the-type-or-the-name` · MUST

**Rule:** A duration MUST be a `timedelta` or carry its unit in its name, as in `timeout_seconds`. Other quantities with units, such as sizes and rates, MUST carry the unit in their type or name, as in `size_bytes`.

**Why:** `timeout=30`: seconds or milliseconds? A real incident pattern: one service reads ms, another passes seconds, and requests time out after 30 ms.

```python
client = Client(timeout=30)                       # Bad
client = Client(timeout_seconds=30)               # Good
client = Client(timeout=timedelta(seconds=30))    # Better: the unit is in the type
```

### `money-is-not-a-float` · MUST

**Rule:** Money MUST NOT be a `float`. It MUST be an `int` count of the smallest unit or a `Decimal`, kept together with its currency.

**Why:** `0.1 + 0.2 == 0.30000000000000004`. Add up a million line items and the books are off by cents, and the rounding differs by order of addition.

```python
total = 0.0
for item in items: total += item.price            # Bad: float drift

total_cents = sum(item.price_cents for item in items)   # Good: exact
```

### `absence-is-explicit-in-the-type` · MUST

**Rule:** A value that may be absent MUST be typed `T | None`. Absence MUST NOT be signaled with a sentinel such as `-1`, `""`, or `datetime.min`.

**Why:** A sentinel looks like a real value. `discount = -1` meaning "no discount" gets added to a price eventually.

```python
def find_index(xs, x) -> int: ...          # Bad: returns -1, and xs[-1] is the last item
def find_index(xs, x) -> int | None: ...   # Good: the checker forces a None check
```

### `instants-are-unambiguous` · MUST

**Rule:** A `datetime` that represents an instant MUST be timezone-aware, created with `datetime.now(UTC)` or parsed with an offset. Code MUST NOT use `datetime.utcnow()` or a naive `datetime` for an instant.

**Why:** A naive datetime silently takes the timezone of whatever machine runs it: your laptop in Colombo vs a server in UTC is a 5.5-hour bug. Comparing naive with aware raises `TypeError` for `<`, and `==` quietly returns `False`.

```python
datetime.now()                 # Bad: naive, machine-local
datetime.utcnow()              # Bad: naive, deprecated since 3.12
datetime.now(UTC)              # Good
```

### `derive-types-from-the-owning-source` · SHOULD

**Rule:** A type for an external shape SHOULD be derived from the source that owns it: the SDK's own types, a model generated from the OpenAPI spec or JSON Schema, or the ORM model behind the table. It SHOULD NOT be a hand-written `TypedDict` or dataclass kept in parallel.

**Why:** A hand-written copy drifts. The API adds `currency`, your copy doesn't have it, and you find out at runtime.

```text
Bad:   class StripeCharge(TypedDict): ...   # hand-typed in 2023
Good:  types generated from Stripe's OpenAPI spec, or the SDK's own types
       DB row types generated from the migration / SQLAlchemy model
```

### `immutable-by-default` · SHOULD

**Rule:** Records SHOULD be `@dataclass(frozen=True, slots=True)`, and collections in records and signatures SHOULD be `tuple`, `frozenset`, `Sequence`, or `Mapping`. A change SHOULD produce a new value with `dataclasses.replace`.

**Why:** If any holder of a reference can change it, you can't know a value's state without tracing everyone who has it.

```python
# Bad: the cart passed to the pricing function comes back changed
def apply_promo(cart):
    cart.items.append(FREE_GIFT)
    return cart

# Good: build a new value. The caller's cart is untouched.
def apply_promo(cart: Cart) -> Cart:
    return replace(cart, items=(*cart.items, FREE_GIFT))
```

**Also:** `frozen` makes mutation raise. `slots` makes a typo like `order.totl = 5` raise instead of quietly creating a new attribute.

```python
@dataclass(frozen=True, slots=True)
class LineItem:
    sku: Sku
    cents: Cents
    qty: int
item.qty = 3    # FrozenInstanceError: use dataclasses.replace(item, qty=3)
```

### `signatures-claim-everything-true` · SHOULD

**Rule:** A signature SHOULD state as much as is true: no `| None` where a value is always present, `Sequence` or `Mapping` where an argument is not mutated, a `NewType` for each domain value, and a `Raises:` section that names specific exceptions.

**Why:** Each true claim is a check the type checker runs for every caller, for free.

```python
def total(items: list) -> float | None: ...                   # Bad: claims too little
def total(items: Sequence[LineItem]) -> Cents: ...            # Good: never None, read-only input, unit in the type
```

### `no-unchecked-type-conversions` · MUST

**Rule:** Code MUST NOT use `typing.Any` or `typing.cast`.

**Why:** `Any` switches off checking. `cast` is a claim the checker believes without verifying. `cast(int, x)` when `x` is `"5"` type-checks and crashes later.

```python
n = cast(int, payload["n"])           # Bad: no runtime check at all
```

### `narrow-by-checking` · SHOULD

**Rule:** Code SHOULD narrow a type with, in order of preference, a `match` class pattern, `isinstance`, or a `TypeIs` function that checks everything it claims.

**Why:** Narrowing checks at runtime and teaches the type checker at the same time. A cast does only the second half, and wrongly.

```python
match payload:
    case {"n": int(n)}: use(n)
    case _: raise InvalidPayload()
```

### `escape-hatches-need-a-reason` · MUST

**Rule:** A `# type: ignore` or `# noqa` MUST name the specific error code and give a reason on the same line, as in `# type: ignore[attr-defined]  # stub lacks this attribute, upstream issue 123`.

**Why:** Each one turns off checking at that spot. The reason tells the next reader whether it can be removed.

```python
x = cast(int, payload["n"])                       # Bad: why is this safe?
x = payload["n"]  # type: ignore[index]  # vendor stub types this as None; fixed in lib 3.2 (#418)   # Good
```

**Also:** A bare ignore hides every future error on that line too, including the real bug someone adds next month.

```python
x = lib.thing()  # type: ignore                                              # Bad
x = lib.thing()  # type: ignore[attr-defined]  # stub missing; upstream #123   # Good
```

---

## Interface design

### `name-flags-at-the-call-site` · MUST

**Rule:** A function that takes a `bool`, or several parameters of the same type, MUST make them keyword-only with `*`, as in `def transfer(*, source: AccountId, target: AccountId, dry_run: bool = False)`.

**Why:** `transfer(a, b, 500, True)`: who pays? Is `True` "dry run" or "notify"?

```python
transfer(alice, bob, 500, True)                                        # Bad
transfer(source=alice, target=bob, cents=500, dry_run=True)            # Good
```

**Also:** Callers are forced to name them, so `send(a, b, True)` stops compiling.

```python
def transfer(*, source: AccountId, target: AccountId, cents: Cents, dry_run: bool = False): ...
```

### `keyword-arguments-over-options-objects` · SHOULD

**Rule:** A function SHOULD take keyword arguments instead of an options or config object.

**Why:** Python already has named, defaulted, type-checked arguments. An `Options` class adds a type and an import for nothing.

```python
fetch(url, FetchOptions(timeout=5, retries=2))     # Bad
fetch(url, timeout_seconds=5, retries=2)           # Good
```

### `no-mutable-default-arguments` · MUST

**Rule:** A default parameter value MUST NOT be mutable (`[]`, `{}`, a dataclass instance) or a call such as `datetime.now()`.

**Why:** Python evaluates defaults once, when the function is defined, so every call shares the same list. And `def log(at=datetime.now())` records the time the module loaded, forever.

```python
def add(item, cart=[]): cart.append(item); return cart
add(1); add(2)   # → [1, 2]  (second call sees the first call's item)

def add(item, cart: Sequence[Item] = ()): return (*cart, item)   # Good
```

### `accept-general-return-specific` · SHOULD

**Rule:** A parameter SHOULD be typed with the most general read-only type the function needs, such as `Sequence`, `Mapping`, or `Iterable`. A return type SHOULD be the concrete type the function builds, such as `list`, `dict`, or a dataclass.

**Why:** Taking `Sequence` lets callers pass a list, tuple or range. Returning `list` (rather than `Iterable`) lets them index and take `len()`.

```python
def total(items: list[LineItem]) -> Iterable[int]: ...       # Bad: picky input, vague output
def total(items: Sequence[LineItem]) -> list[int]: ...       # Good
```

### `do-not-mutate-arguments` · MUST

**Rule:** A function MUST NOT mutate a `list`, `dict`, `set`, or object passed to it, through calls such as `.sort()`, `.append()`, `.pop()`, or attribute assignment, unless mutating it is the function's stated purpose.

**Why:** The caller still holds that object. A hidden `.sort()` or `.pop()` breaks them somewhere far from your code.

```python
def top3(scores: list[int]):
    scores.sort(reverse=True)      # Bad: caller's list is now reordered
    return scores[:3]

def top3(scores: Sequence[int]):
    return sorted(scores, reverse=True)[:3]   # Good
```

### `interfaces-need-a-second-implementation` · SHOULD

**Rule:** A `Protocol` or `ABC` SHOULD be introduced only when a second real implementation exists. A fake for a test that could run the real code does not count.

**Why:** An interface with one implementation means jumping through indirection to find the real code, for a choice nobody has.

```python
class EmailSenderProtocol(Protocol): ...   # Bad: only SesSender exists
# Good: add the Protocol the day SmtpSender arrives
```

### `pass-dependencies-as-parameters` · SHOULD

**Rule:** Clients, clocks, configuration, and random sources SHOULD be passed in as parameters or constructor arguments, not imported as module-level objects or reached through singletons.

**Why:** A dependency in the signature is visible and replaceable in tests. A global is invisible, and tests have to monkeypatch it.

```python
def send_reminders():
    for u in db.users_due(datetime.now()): mailer.send(u)       # Bad: 3 hidden dependencies

def send_reminders(*, users: UserRepo, mailer: Mailer, now: datetime): ...   # Good
```

---

## State and effects

### `no-global-mutable-state` · MUST

**Rule:** A module MUST NOT keep mutable state at module level: no module-level `list`, `dict`, `set`, or object that code changes after import, and no `global` statement.

**Why:** Any code anywhere can change it, so no function that reads it can be understood alone. Tests also leak into each other through it.

```python
_cache: dict[str, User] = {}        # Bad: who fills it, who clears it, is it stale?
def get_user(uid): return _cache.get(uid) or ...

# Good: the cache is an object the caller creates and passes in
```

### `effects-show-in-the-signature` · SHOULD

**Rule:** A function that performs I/O SHOULD show it in its signature, by being `async def` or by taking the client, session, or file it uses as a parameter.

**Why:** `format_name(user)` that secretly calls an API turns a loop over 1,000 users into 1,000 network calls nobody expected.

```python
def display_name(user) -> str:
    return user.name or profile_api.fetch(user.id).nickname   # Bad: hidden network call

async def display_name(user, profiles: ProfileClient) -> str: ...   # Good
```

### `no-side-effects-on-import` · MUST

**Rule:** Importing a module MUST NOT perform I/O, open connections, start threads, read environment variables, or configure logging. That work MUST happen in a function called from `main` or the application factory.

**Why:** Import-time effects run in every test, linter and script that touches the module, in an order nobody controls. One `import app` connecting to production Postgres from a CI job is enough.

```python
# Bad: at module top level
db = connect(os.environ["DATABASE_URL"])

# Good
def make_db(url: str) -> Db: return connect(url)   # called from main()
```

---

## Boundaries

### `unparsed-data-is-unknown` · MUST

**Rule:** Data from outside the program MUST be typed `object` until parsed, as in `raw: object = json.loads(text)`. It MUST NOT be `Any` or `dict[str, Any]`.

**Why:** `Any` turns off checking for everything it touches, so `data["count"] + 1` type-checks even if `count` is a string. With `object`, the type checker forces you to parse first.

```python
data = json.loads(text); data["count"] + 1          # Bad: Any; passes the checker, crashes at runtime
data: object = json.loads(text)                     # Good: ty refuses data["count"] until you narrow it
```

**Also:** `json.loads` returns `Any`, and `Any` spreads: everything derived from it goes unchecked. The `object` annotation stops the spread on line one. ty reports nothing about the `Any` from `json.loads` on its own, so this has to be a habit.

```python
cfg = json.loads(text); cfg["port"] + 1        # Bad: unchecked
raw: object = json.loads(text); cfg = parse_config(raw)   # Good
```

### `state-invariants-as-crashing-asserts` · SHOULD

**Rule:** An invariant that the types cannot express SHOULD be stated with `assert`, for example in a dataclass's `__post_init__`.

**Why:** The assert documents the assumption and stops a bug exactly where it shows up, instead of three modules later.

```python
@dataclass(frozen=True)
class Transfer:
    source: AccountId; target: AccountId; cents: Cents
    def __post_init__(self):
        assert self.source != self.target, "parser rejects self-transfers"
```

### `one-schema-per-external-shape` · MUST

**Rule:** Each external shape MUST have one schema. When the project uses pydantic or msgspec, the model MUST be both the parser and the type. Code MUST NOT keep a model, a `TypedDict`, and a hand-written check for the same shape.

**Why:** A `TypedDict`, a pydantic model and a hand-written `if "email" in d` check for the same shape will disagree within months. Then the type promises what the check never verified.

```python
class User(TypedDict): email: str                         # Bad: three definitions
def validate_user(d): return "email" in d and ...
class UserModel(BaseModel): email: str

class User(BaseModel): email: EmailStr                    # Good: one, used for both
```

**Also:** Three descriptions of one shape drift, and only the model is actually checked at runtime.

```python
class TransferIn(BaseModel, extra="forbid"):
    source: str; target: str; cents: PositiveInt
req = TransferIn.model_validate(raw)
```

### `no-silent-coercion` · MUST

**Rule:** A parser MUST NOT coerce values silently: no `int(x)` on a field the format defines as a number, and no truncation. An integer field MUST reject `bool` explicitly, because `isinstance(True, int)` is true. A pydantic model at a boundary MUST use strict mode unless the boundary documents its coercions.

**Why:** Coercion hides the bug that produced bad input. A client sending `"quantity": "2"` probably has a bug; accepting it means you never find out, until it sends `"2 boxes"`.

```python
qty = int(body["qty"])                                     # Bad: "2" passes, True passes as 1
if not (isinstance(q := body["qty"], int) and not isinstance(q, bool)):
    raise Invalid(field="qty", expected="an integer")      # Good
```

**Also:** `isinstance(True, int)` is `True`, so JSON `{"cents": true}` passes an `int` check and becomes 1 cent. A ledger parser's tests caught exactly this bug.

```python
if isinstance(v, int) and v > 0: return Cents(v)                             # Bad: True passes
if isinstance(v, int) and not isinstance(v, bool) and v > 0: return Cents(v)  # Good
```

### `text-files-name-their-encoding` · MUST

**Rule:** Opening, reading, or writing a text file MUST pass `encoding=` explicitly, usually `"utf-8"`.

**Why:** The default depends on platform and locale. The same code reads `café` fine on your Mac and crashes or garbles it on a Windows box or a minimal Docker image. Python 3.15 changes the default to UTF-8 (PEP 686), but code that supports older versions still needs this.

```python
Path(p).read_text()                      # Bad
Path(p).read_text(encoding="utf-8")      # Good
```

---

## Readability

### `names-say-what-a-value-means` · SHOULD

**Rule:** A name SHOULD say what a value means in the domain (`unpaid_invoices`), not its type or container (`invoice_list`, `data`, `tmp`).

**Why:** The type is already in the signature. The reader is missing the meaning.

```python
data = fetch(); lst = [x for x in data if x.due < today]       # Bad
invoices = fetch(); overdue = [i for i in invoices if i.due < today]   # Good
```

### `getters-have-no-side-effects` · MUST

**Rule:** A function or method named `get_`, `is_`, `has_`, or another query word, and every `@property`, MUST NOT have side effects.

**Why:** People and tools assume queries are safe to cache, reorder, call in a debugger or call twice. A `get_` that also writes breaks all of that.

```python
def get_session(uid):
    s = db.find(uid) or db.insert(new_session(uid))   # Bad: a "get" that creates
    return s

def get_or_create_session(uid): ...                   # Good: the name says it writes
```

### `docs-describe-contracts-not-implementation` · SHOULD

**Rule:** A public function's docstring SHOULD describe its contract in Google style: what it returns, what its arguments must satisfy, and a `Raises:` section. It SHOULD NOT describe how the function works inside.

**Why:** Callers need the contract. Implementation notes go stale with the next refactor.

```python
"""Loops over items, multiplies, then sums with a running total."""         # Bad
"""Total price of the cart in cents, tax included.
Raises: PriceUnavailable if any SKU has no current price."""                # Good
```

---

## Testing

### `test-each-expected-failure` · SHOULD

**Rule:** Each expected failure SHOULD have a test that triggers it with `pytest.raises(SpecificError)` and asserts on the exception's fields, not on its message with `match=`.

**Why:** Failure paths rarely run in production, so a test is often the only time they run before a real incident. That's when you'd find out the handler itself crashes.

```python
with pytest.raises(InsufficientFunds) as e:
    settle([withdraw("bob", 5)])
assert e.value.balance == 0 and e.value.needed == 5
```

**Also:** Messages get reworded and break the test, or a different error with similar wording passes it.

```python
with pytest.raises(ValueError, match="insufficient"): ...           # Bad
with pytest.raises(InsufficientFunds) as e: settle(entries)
assert (e.value.account, e.value.needed) == ("alice", 101)         # Good
```

### `tests-are-deterministic` · MUST

**Rule:** A test MUST give the same result on every run. It MUST NOT read the real clock, unseeded `random`, the network, or state left by another test.

**Why:** Flaky tests teach the team to "just rerun", and then real failures get rerun into green too.

```python
def test_expiry(): assert not is_expired(token)       # Bad: fails once the token's real expiry passes
def test_expiry(): assert not is_expired(token, now=datetime(2026, 1, 1, tzinfo=UTC))   # Good
```

### `property-test-the-laws` · SHOULD

**Rule:** When code obeys a law, such as round-tripping, idempotence, conservation, or ordering, the law SHOULD be tested with hypothesis.

**Why:** Generated inputs find edge cases you'd never write by hand: empty strings, unicode, huge numbers, the same account twice.

```python
@given(st.text())
def test_roundtrip(s): assert decode(encode(s)) == s

@given(ledgers())
def test_transfers_conserve_money(ledger):
    assert sum(settle(ledger).values()) == deposits(ledger) - withdrawals(ledger)
```

### `one-behavior-per-test` · SHOULD

**Rule:** Each test function SHOULD check one behavior and be named for it, as in `test_settle_refuses_to_overdraw`. Variations of one behavior SHOULD use `pytest.mark.parametrize`.

**Why:** When `test_settle_refuses_to_overdraw` fails, you know what broke from the name alone. When `test_ledger_2` fails, you read 80 lines.

```python
def test_ledger(): ...   # Bad: 12 asserts across 4 behaviors
def test_settle_refuses_to_overdraw(): ...   # Good
```

### `mutate-changed-code-on-each-change` · SHOULD

**Rule:** CI SHOULD run mutmut on the modules a change touches, run it on the whole source tree nightly, and report surviving mutants without failing the build.

**Why:** A full mutmut run tests every mutant of every function, which is too slow for each change. mutmut has no diff mode, but it accepts module patterns, so a PR job can mutate only the modules the change touches. A pass/fail gate on survivors would block correct changes, because equivalent mutants survive no matter what the tests do.

```sh
# PR job: only the modules this change touches
changed=$(git diff --name-only origin/main...HEAD -- 'src/*.py' | sed 's#^src/##; s#/__init__\.py$##; s#\.py$##; s#/#.#g')
for m in $changed; do uv run mutmut run "$m.*"; done
uv run mutmut results | grep ': survived' || true    # report survivors; never fail the job
```

### `mutation-exclusions-need-a-reason` · MUST

**Rule:** A `# pragma: no mutate` comment or a `do_not_mutate_patterns` entry MUST give its reason on the same line and MUST cover only code whose effect no test can observe, such as a log call.

**Why:** `# pragma: no mutate` hides a line from mutation testing for good. A reason lets a reviewer tell a log call, which no test can observe, from a branch someone found hard to test.

```python
if amount > limit:  # pragma: no mutate                     # Bad: no reason, and this branch is testable
    raise LimitExceeded(amount)

log.info("settled %s", order_id)  # pragma: no mutate  log text is not behavior
```

### `fuzz-code-that-parses-outside-input` · SHOULD

**Rule:** A function that parses bytes or text from outside the program SHOULD have a hypothesis test that feeds it generated input, from `st.binary()`, `st.text()`, or a strategy for the format it reads.

**Why:** A parser's inputs come from someone else. Hand-written examples cover the inputs the author pictured. Generated ones also reach empty input, truncated input, invalid UTF-8, and deep nesting.

```python
@given(st.binary())
def test_parse_header_rejects_or_round_trips(raw: bytes) -> None:
    try:
        header = parse_header(raw)
    except HeaderError:
        return
    assert parse_header(render_header(header)) == header
```

### `fuzz-failures-become-seed-cases` · MUST

**Rule:** An input that made a hypothesis test fail MUST be added to that test with `@example(...)` in the same change as the fix.

**Why:** Hypothesis reports the failing input once. The example database in `.hypothesis/` remembers it on one machine, but CI starts with an empty one. `@example` makes the input part of the test everywhere.

```python
@given(st.text())
@example("x00!")            # found by the nightly run on 2026-12-03; fixed in the same change
def test_parse_count_never_raises(s: str) -> None:
    assert parse_count(s) >= 0
```

### `long-fuzzing-runs-on-a-schedule` · SHOULD

**Rule:** CI SHOULD run the hypothesis tests nightly under a profile with far more examples, as in `settings.register_profile("nightly", max_examples=200_000, deadline=None)` selected with `HYPOTHESIS_PROFILE=nightly`.

**Why:** Each change runs 100 examples per test, which keeps the suite fast and misses inputs that need a rare combination of values. The same tests with 200,000 examples overnight find those inputs, without a second fuzzing harness to maintain. A planted bug that needed `s[0] == "x"` and `s[3] == "!"` took this profile 7 seconds to find. Atheris, a coverage-guided fuzzer, ran the same test for 2 minutes without finding it.

```python
# tests/conftest.py
import os
from hypothesis import settings

settings.register_profile("nightly", max_examples=200_000, deadline=None)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "default"))
```

```sh
HYPOTHESIS_PROFILE=nightly uv run pytest -x
```

---

## Concurrency

### `concurrent-work-is-scoped` · MUST

**Rule:** Concurrent async work MUST run inside an `asyncio.TaskGroup`, and threads inside an executor used as a `with` block. Code MUST NOT call `asyncio.create_task` without keeping the task and awaiting it.

**Why:** A dropped task can fail with nobody seeing it, or outlive the request that started it and write to a closed connection.

```python
asyncio.create_task(send_receipt(order))       # Bad: an error vanishes; the task may outlive the request

async with asyncio.TaskGroup() as tg:          # Good
    tg.create_task(send_receipt(order))
    tg.create_task(update_stats(order))
```

**Also:** The event loop keeps only a weak reference to tasks (it's in the asyncio docs). An unreferenced task can be garbage-collected mid-run, and its exceptions are never seen.

```python
asyncio.create_task(audit_log(event))         # Bad: may disappear; errors are lost
```

### `task-group-errors-use-except-star` · MUST

**Rule:** Code that handles errors from an `asyncio.TaskGroup` MUST use `except*` for each exception class.

**Why:** A TaskGroup raises an `ExceptionGroup`. A plain `except Timeout` never matches the group, so your handler silently never runs.

```python
try:
    async with asyncio.TaskGroup() as tg: ...
except* PricingUnavailable as eg:
    for e in eg.exceptions: ...
```

### `no-blocking-calls-on-the-event-loop` · MUST

**Rule:** An `async def` function MUST NOT call blocking I/O, such as `requests`, `time.sleep`, or a synchronous database driver, or run long CPU-bound work. That work MUST go through `asyncio.to_thread` or an executor.

**Why:** One `requests.get()` or `time.sleep(2)` inside `async def` freezes every other request on that loop for 2 seconds.

```python
async def handler(): r = requests.get(url)                          # Bad: blocks the whole loop
async def handler(): r = await httpx.AsyncClient().get(url)         # Good
async def handler(): img = await asyncio.to_thread(resize, data)    # Good for CPU work
```

### `cancellation-leaves-state-consistent` · SHOULD

**Rule:** Code SHOULD leave state consistent if `CancelledError` is raised at any `await`. Updates that must happen together SHOULD sit in one transaction, and code SHOULD NOT swallow `CancelledError`.

**Why:** Timeouts and shutdowns cancel at arbitrary points. "Debit A, await, credit B" cancelled in the middle loses money.

```python
await debit(a, 100); await credit(b, 100)           # Bad: cancel between them = money gone
async with db.transaction(): ...both...             # Good: all or nothing
```

### `every-wait-has-a-timeout` · MUST

**Rule:** Every network call, lock acquisition, and wait on another task or process MUST have an explicit timeout: `timeout=` on HTTP clients (`requests` has none by default), `asyncio.timeout()` around awaits, and `timeout=` on `Lock.acquire`, `Queue.get`, and `subprocess.run`.

**Why:** Many defaults are infinite (`requests` has no default timeout). One hung dependency then holds every worker thread forever, and your service goes down because theirs is slow.

```python
requests.get(url)                       # Bad: can hang forever
requests.get(url, timeout=(3, 10))      # Good: connect 3 s, read 10 s
lock.acquire(timeout=5)
```

### `queues-and-pools-are-bounded` · MUST

**Rule:** Queues, pools, and caches MUST have a size limit: `asyncio.Queue(maxsize=...)`, `queue.Queue(maxsize=...)`, `max_workers=` on executors, and `lru_cache(maxsize=...)` with a number, never `None`.

**Why:** An unbounded queue turns a traffic spike into an out-of-memory crash, instead of back-pressure ("slow down", 429s).

```python
q = asyncio.Queue()                     # Bad: unbounded
q = asyncio.Queue(maxsize=1000)         # Good: put() waits when full
@lru_cache(maxsize=10_000)              # Good: not maxsize=None
```

### `processes-shut-down-gracefully` · SHOULD

**Rule:** A long-running process SHOULD handle `SIGTERM` by stopping new work, finishing or checkpointing work in progress within a deadline, and then exiting. An asyncio program SHOULD do this with `loop.add_signal_handler`, setting an event or cancelling the main task.

**Why:** Every deploy sends SIGTERM. A worker that dies instantly loses the job it was halfway through, perhaps a half-sent batch of emails.

```python
signal.signal(signal.SIGTERM, lambda *_: stop.set())
while not stop.is_set():
    job = queue.get(timeout=1)
    process(job); queue.ack(job)       # finish the current job, then exit the loop
```

---

## Observability

### `logs-are-structured-events` · SHOULD

**Rule:** A log call SHOULD pass a stable event name and key-value fields, through structlog or `logging` with `extra=`, not an f-string with the values inside the message.

**Why:** "Show all `payment_failed` events where `reason=timeout` grouped by `gateway`" is one query on fields. On prose, it's a fragile regex.

```python
log.info(f"User {uid} paid {amt} for order {oid}")                      # Bad
log.info("payment_succeeded", user_id=uid, cents=amt, order_id=oid)     # Good
```

### `use-the-logger-not-print` · MUST

**Rule:** Shipped code MUST write diagnostics through `logging` or the project's logger, not `print` or `sys.stderr.write`. Output a CLI produces on purpose, written to stdout, is exempt.

**Why:** `print` has no level, timestamp or request context, and can't be filtered, routed or turned off.

```python
print("retrying", attempt)                          # Bad
log.warning("retrying", attempt=attempt)            # Good
sys.stdout.write(f"{account}\t{cents}\n")           # Fine: the CLI's actual output
```

### `requests-carry-a-correlation-id` · SHOULD

**Rule:** A request or job SHOULD bind one correlation id to all its log entries, through a `contextvars.ContextVar` or the logger's bound context, and SHOULD pass it to downstream calls in a header.

**Why:** When one checkout fails among 10,000 per minute, the id is how you pull exactly its 14 log lines across 4 services.

```python
log = log.bind(request_id=req.headers.get("X-Request-Id") or new_id())
http.post(url, headers={"X-Request-Id": request_id})
```

---

## Security

### `compare-secrets-in-constant-time` · MUST

**Rule:** Code that compares secrets, tokens, or signatures MUST use `hmac.compare_digest`, not `==`.

**Why:** `==` stops at the first wrong byte, so a guess with a correct first byte takes slightly longer. Attackers measure that to recover the secret byte by byte.

```python
if sig == expected: ...                              # Bad
if hmac.compare_digest(sig, expected): ...           # Good
```

### `use-vetted-crypto-and-secure-randomness` · MUST

**Rule:** Tokens, keys, and nonces MUST come from the `secrets` module, never `random`. Cryptography MUST use a vetted library such as `cryptography`, and passwords MUST be hashed with argon2 or bcrypt, never a bare `hashlib` digest.

**Why:** `random` is predictable: seen enough outputs, you can predict the next "reset token". Home-made encryption fails in ways tests never show.

```python
token = "".join(random.choices(string.ascii_letters, k=32))   # Bad: predictable
token = secrets.token_urlsafe(32)                             # Good
hashlib.md5(password).hexdigest()                             # Bad: use argon2 / bcrypt
```

### `never-build-commands-from-strings` · MUST

**Rule:** SQL MUST be passed to the driver with parameters, as in `cur.execute(sql, params)`, never built with an f-string or `%` formatting. A subprocess MUST receive an argument list, without `shell=True`.

**Why:** It's SQL and shell injection. A name like `x'; DROP TABLE users;--`, or a filename like `a.txt; rm -rf ~`, runs as code.

```python
db.execute(f"SELECT * FROM users WHERE email = '{email}'")          # Bad
db.execute("SELECT * FROM users WHERE email = ?", (email,))         # Good
subprocess.run(f"convert {name} out.png", shell=True)              # Bad
subprocess.run(["convert", name, "out.png"], check=True)           # Good
```

### `no-unsafe-deserialization` · MUST

**Rule:** Untrusted data MUST NOT be loaded with `pickle`, `marshal`, `shelve`, `yaml.load` with an unsafe loader, or `eval`. It MUST be loaded with a data-only format such as `json` or `yaml.safe_load`.

**Why:** A pickle payload can run any command on load, by design. Unpickling a user's upload means letting them run code on your server.

```python
pickle.loads(request.body)                          # Bad: remote code execution
yaml.load(text, Loader=yaml.Loader)                 # Bad
yaml.safe_load(text); json.loads(text)              # Good
```

### `confine-paths-from-input` · MUST

**Rule:** A path built from input MUST be resolved with `Path.resolve()` and checked with `is_relative_to(base.resolve())` before it is used.

**Why:** `GET /files?name=../../etc/passwd` is path traversal, which reads any file the process can.

```python
open(UPLOADS / name)                                      # Bad
p = (UPLOADS / name).resolve()
if not p.is_relative_to(UPLOADS.resolve()): raise Forbidden()   # Good
```

### `limit-untrusted-input-size` · MUST

**Rule:** Untrusted input MUST have a size limit enforced before parsing: a request-body limit in the web framework or server, a bounded `read(n)` on other streams, and a cap on decompressed bytes when unpacking archives.

**Why:** One 2-GB JSON body, or a 10-KB zip that expands to 10 GB (a "zip bomb"), runs the server out of memory.

```python
data = await request.body(); json.loads(data)          # Bad: any size
if int(request.headers.get("content-length", 0)) > 1_000_000: raise TooLarge()
# also cap bytes actually read, and cap decompressed size
```

### `never-disable-tls-verification` · MUST

**Rule:** Code MUST NOT pass `verify=False`, use `ssl._create_unverified_context`, or set `CERT_NONE`. A private certificate authority MUST be trusted explicitly, as in `verify="/path/to/ca.pem"`.

**Why:** Without verification, anyone on the network path can read and change traffic. A "temporary" `verify=False` for a dev cert tends to ship.

```python
requests.get(url, verify=False)                       # Bad
requests.get(url, verify="/etc/ssl/internal-ca.pem")  # Good: trust your internal CA explicitly
```
