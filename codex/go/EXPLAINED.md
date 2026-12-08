# Go rules explained

Each rule in `go/` with the failure it prevents and a before/after example. A Go review loads these together with `shared/`. The **Rule** line is the statement's text.

## Contents

1. [Error handling](#error-handling) (16)
2. [Type design](#type-design) (21)
3. [Interface design](#interface-design) (6)
4. [State and effects](#state-and-effects) (4)
5. [Boundaries](#boundaries) (5)
6. [Readability](#readability) (3)
7. [Testing](#testing) (11)
8. [Concurrency](#concurrency) (9)
9. [Observability](#observability) (3)
10. [Security](#security) (6)

---

## Error handling

### `separate-expected-failures-from-defects` · MUST

**Rule:** Expected failures (not found, invalid input, conflict, permission denied, timeout) MUST be returned as the function's last result, of type `error`. Defects (broken invariants, impossible branches, programmer mistakes) MUST `panic`.

**Why:** Callers can handle a returned error. Nobody can handle a bug. If a broken invariant comes back as an ordinary `error`, a caller's `if err != nil { return 404 }` turns the bug into a normal-looking response, and the program keeps running on bad state.

```go
// Bad: a defect returned as an ordinary error
if l.balances == nil {
    return errors.New("ledger not initialized") // a bug in whoever built the Ledger
}

// Good: the expected failure is returned, the defect panics
if l.balances[id] < c {
    return &InsufficientFundsError{Account: id, Balance: l.balances[id], Needed: c}
}
if l.balances == nil {
    panic("ledger: balances is nil; build a Ledger with NewLedger")
}
```

### `normal-absence-is-not-an-error` · SHOULD

**Rule:** A lookup where finding nothing is normal SHOULD return `(T, bool)`, like a map lookup, instead of an error.

**Why:** Absence is an ordinary outcome of a lookup. A `(T, bool)` result reads like a map lookup and needs no error matching. Keep `ErrNotFound` for calls where the caller expected the thing to exist, such as loading the user named in a URL.

```go
// Bad: every caller needs errors.Is for an ordinary miss
func (c *Cache) Get(key string) (Value, error) // returns ErrNotFound

// Good
func (c *Cache) Get(key string) (Value, bool)

if v, ok := cache.Get(key); ok { ... }
```

### `make-failures-impossible-before-handling-them` · SHOULD

**Rule:** Before adding an error return for a failure, a change SHOULD try to make the failure impossible through types, for example a parsed struct with unexported fields that cannot hold the bad value, or a parameter type that rules the case out.

**Why:** Every error return needs a check at each caller, a test, and a message. A failure the types rule out needs none of that.

```go
// Bad: every caller must handle the empty case
func Average(xs []float64) (float64, error) {
    if len(xs) == 0 {
        return 0, ErrEmpty
    }
    ...
}

// Good: the signature requires at least one value
func Average(first float64, rest ...float64) float64
```

### `never-catch-defects-to-continue` · MUST

**Rule:** Code MUST NOT call `recover` to keep running after a panic. `recover` MUST appear only at the outer edge, where it reports the panic and fails that one unit of work.

**Why:** A panic means the program's assumptions are already false. A `recover` that keeps a loop going turns one loud crash into silently dropped data.

```go
// Bad: a schema change now drops every row without a sound
for _, row := range rows {
    func() {
        defer func() { _ = recover() }()
        totals[row.Account] += row.Amount
    }()
}

// Good: no recover here. A panic is a bug, so let it crash and fix it.
for _, row := range rows {
    totals[row.Account] += row.Amount
}
```

### `errors-carry-data-not-strings` · MUST

**Rule:** Expected failures MUST be exported sentinel values, as in `var ErrNotFound = errors.New("not found")`, or error struct types whose fields carry the data a handler needs, as in `type NotFoundError struct{ UserID UserID }`. A handler MUST NOT inspect `err.Error()` to decide what to do.

**Why:** Someone will reword the message, and every `strings.Contains(err.Error(), ...)` breaks without a sound. A sentinel or an error struct is part of the API, and the compiler checks every use of its fields.

```go
// Bad
return fmt.Errorf("insufficient funds: has %d, needs %d", bal, amt)
...
if strings.Contains(err.Error(), "insufficient") { ... }

// Good
type InsufficientFundsError struct {
    Account         AccountID
    Balance, Needed Cents
}

func (e *InsufficientFundsError) Error() string {
    return fmt.Sprintf("account %s has %d cents, needs %d", e.Account, e.Balance, e.Needed)
}
...
var insufficient *InsufficientFundsError
if errors.As(err, &insufficient) {
    offerTopUp(insufficient.Needed - insufficient.Balance)
}
```

### `return-the-error-interface` · MUST

**Rule:** A function MUST declare its error result as `error`, never as a concrete type such as `*NotFoundError`.

**Why:** This is the typed-nil trap. An interface value is nil only when both its type and its value are nil. A nil `*ValidationError` returned as `error` has a type, so it is not nil.

```go
// Bad
func validate(o Order) *ValidationError {
    if o.Total < 0 {
        return &ValidationError{Field: "total"}
    }
    return nil
}

func Save(o Order) error {
    err := validate(o) // a nil *ValidationError
    if err != nil {    // false here, so this looks fine...
        return err
    }
    return err // ...but this returns a non-nil error: Save(goodOrder) != nil
}

// Good
func validate(o Order) error
```

### `declare-exactly-the-failures-produced` · MUST

**Rule:** A function's doc comment MUST name every sentinel and error type the function can return, and no others.

**Why:** Every Go function that can fail says `error`, so the signature tells callers nothing about which failures to expect. The doc comment is where callers learn what to match with `errors.Is` and `errors.As`.

```go
// Bad
// Charge charges the card. It may return an error.

// Good
// Charge charges card for amount.
//
// It returns ErrCardExpired if the card's expiry date has passed, and an
// *InsufficientFundsError if the issuer declines for balance.
func Charge(ctx context.Context, card Card, amount Cents) error
```

### `check-every-returned-error` · MUST

**Rule:** Code MUST check every returned error. Discarding one, with `_ =` or by ignoring the result, MUST carry a comment saying why the error cannot matter.

**Why:** Go reports failures only through return values. An ignored error means the program runs on whatever zero value came back.

```go
// Bad
f.Write(data)            // a full disk goes unnoticed
json.Unmarshal(b, &cfg)  // cfg stays zero; the program runs on defaults

// Good
if _, err := f.Write(data); err != nil {
    return fmt.Errorf("write %s: %w", path, err)
}
_ = os.Remove(tmp) // best-effort cleanup; a leftover temp file is harmless
```

### `handle-errors-where-a-decision-is-made` · MUST

**Rule:** Code MUST handle an error only where it can decide something: retry, fall back, ask the user, or map it to a response. Everywhere else it MUST return the error to its caller.

**Why:** A layer that cannot decide anything ends up logging and returning a zero value, and its caller gets `nil, nil`, which it never expected.

```go
// Bad: the store cannot decide, so it guesses
func (s *Store) Order(ctx context.Context, id OrderID) (*Order, error) {
    o, err := s.q.GetOrder(ctx, id)
    if err != nil {
        log.Printf("order lookup failed: %v", err)
        return nil, nil // callers now dereference nil
    }
    return o, nil
}

// Good: return it. The HTTP handler decides it is a 404.
if err != nil {
    return nil, err
}
```

### `match-errors-with-is-and-as` · MUST

**Rule:** Code MUST match errors with `errors.Is` and `errors.As`, never with `==` or a type assertion on the error value.

**Why:** `errors.Is` and `errors.As` walk the chain of wrapped errors. `==` and a type assertion look only at the outermost one, so they break as soon as a layer adds context with `%w`.

```go
// Bad
if err == sql.ErrNoRows { ... }
if nf, ok := err.(*NotFoundError); ok { ... }

// Good
if errors.Is(err, sql.ErrNoRows) { ... }
var nf *NotFoundError
if errors.As(err, &nf) { ... }
```

### `translate-external-errors-at-the-boundary` · MUST

**Rule:** Errors from libraries, I/O, and remote services, such as `*url.Error`, `sql.ErrNoRows`, or a driver's error types, MUST be translated into the package's own sentinels or error types where the call enters the program.

**Why:** If `sql.ErrNoRows` leaks into the billing package, swapping the database driver means editing billing code. Business code should say "user not found", not name a driver.

```go
// Bad: in the billing package
if errors.Is(err, sql.ErrNoRows) { ... }

// Good: the store translates once
func (s *Store) User(ctx context.Context, id UserID) (User, error) {
    row, err := s.q.GetUser(ctx, string(id))
    if errors.Is(err, sql.ErrNoRows) {
        return User{}, &NotFoundError{UserID: id}
    }
    if err != nil {
        return User{}, fmt.Errorf("get user %s: %w", id, err)
    }
    return parseUser(row)
}
```

### `keep-the-original-error-as-cause` · MUST

**Rule:** Code that wraps or translates an error MUST keep the original reachable through `%w` in `fmt.Errorf` or an `Unwrap` method, except that `%v` is allowed when the cause is an internal detail that callers must not match on.

**Why:** The cause holds the real detail ("connection refused on 10.0.3.7:5432"). Choose `%w` or `%v` on purpose: `%w` makes the cause part of your API, because callers can now match it.

```go
return fmt.Errorf("load config %s: %v", path, err) // Bad when callers need errors.Is(err, fs.ErrNotExist)
return fmt.Errorf("load config %s: %w", path, err) // Good

// A custom error type keeps its cause with Unwrap
type PricingUnavailableError struct {
    SKU   SKU
    cause error
}

func (e *PricingUnavailableError) Unwrap() error { return e.cause }
```

### `add-context-without-hiding-the-error` · SHOULD

**Rule:** Code SHOULD wrap a propagating error with `fmt.Errorf` only to add context its caller lacks, such as the id being loaded. It SHOULD NOT wrap at every layer.

**Why:** A wrap is worth adding when it says something the caller cannot know, such as which id failed. Wrapping at every layer only repeats the same story.

```go
// Bad: every layer wraps
// "handle profile: get profile: load user: get user 42: sql: no rows in result set"

// Good: wrap where the context is new, pass through elsewhere
func (s *Store) User(ctx context.Context, id UserID) (User, error) {
    ...
    return User{}, fmt.Errorf("get user %s: %w", id, err)
}

func (svc *Service) Profile(ctx context.Context, id UserID) (Profile, error) {
    u, err := svc.store.User(ctx, id)
    if err != nil {
        return Profile{}, err // the message already names the user
    }
    ...
}
```

### `map-errors-to-outcomes-at-the-outer-edge` · MUST

**Rule:** The outer edge (HTTP handler, `main`, job runner, the top of a goroutine) MUST turn errors into a status code, exit code, or user message. Handling that treats every error the same way, including `recover`, MUST appear only there.

**Why:** One place decides what the outside world sees, so responses stay consistent. Everywhere else, errors flow up unchanged.

```go
func (h *Handler) Pay(w http.ResponseWriter, r *http.Request) {
    err := h.payments.Pay(r.Context(), orderID)
    var insufficient *InsufficientFundsError
    switch {
    case err == nil:
        w.WriteHeader(http.StatusNoContent)
    case errors.Is(err, ErrOrderNotFound):
        http.Error(w, "order not found", http.StatusNotFound)
    case errors.As(err, &insufficient):
        writeJSON(w, http.StatusPaymentRequired, map[string]Cents{"needed": insufficient.Needed})
    default:
        h.log.ErrorContext(r.Context(), "pay_failed", "order_id", orderID, "err", err)
        http.Error(w, "internal error", http.StatusInternalServerError)
    }
}
```

### `release-resources-on-every-path` · MUST

**Rule:** A resource MUST be released with `defer`, placed right after the error check of the call that acquired it: `defer f.Close()`, `defer resp.Body.Close()`, `defer rows.Close()`, `defer mu.Unlock()`. For a file that was written to, the error from `Close` MUST be checked.

**Why:** A manual `Close` at the end is skipped by every early `return` above it. After enough requests you hit "too many open files", or a mutex stays locked forever.

```go
// Bad
f, err := os.Open(path)
if err != nil {
    return err
}
data, err := io.ReadAll(f)
if err != nil {
    return err // f leaks
}
f.Close()

// Good
f, err := os.Open(path)
if err != nil {
    return err
}
defer f.Close()

// Writing: Close is where buffered data can fail to reach the disk
func writeFile(path string, data []byte) (err error) {
    f, err := os.Create(path)
    if err != nil {
        return err
    }
    defer func() { err = errors.Join(err, f.Close()) }()
    _, err = f.Write(data)
    return err
}
```

### `no-defer-in-loops` · SHOULD

**Rule:** Code SHOULD NOT `defer` a release inside a loop. The loop body SHOULD move into a function, so each iteration releases its resource when that function returns.

**Why:** `defer` belongs to the function, not the loop body. Every iteration's resource stays open until the whole loop finishes.

```go
// Bad
for _, p := range paths {
    f, err := os.Open(p)
    if err != nil {
        return err
    }
    defer f.Close() // every file stays open until the function returns
    ...
}

// Good
for _, p := range paths {
    if err := process(p); err != nil {
        return err
    }
}

func process(p string) error {
    f, err := os.Open(p)
    if err != nil {
        return err
    }
    defer f.Close()
    ...
}
```

---

## Type design

### `make-illegal-states-unrepresentable` · MUST

**Rule:** Types MUST be shaped so invalid combinations cannot be constructed: a sealed interface with one struct per state instead of one struct with fields that only some states use, and unexported fields behind a checking constructor for constraints a type cannot express.

**Why:** A runtime check can be forgotten at one call site. A value that cannot be built needs no check anywhere.

```go
// Bad: nothing stops Shipped: true with no tracking number
type Order struct {
    Shipped        bool
    TrackingNumber string
}

// Good: a tracking number exists exactly when the order has shipped
//sumtype:decl
type OrderStatus interface{ isOrderStatus() }

type Pending struct{}
type Shipped struct{ TrackingNumber TrackingNumber }

func (Pending) isOrderStatus() {}
func (Shipped) isOrderStatus() {}
```

### `one-state-field-not-several-booleans` · MUST

**Rule:** Stateful data MUST use one state field, a typed enum constant or a sealed interface, instead of several `bool` fields or nil-able pointers that must agree with each other.

**Why:** Three booleans give 8 combinations. If only 4 are valid, every reader must defend against the other 4.

```go
// Bad
type Order struct{ IsPaid, IsCancelled, IsRefunded bool }

// Good
type OrderState int

const (
    Pending OrderState = iota + 1
    Paid
    Cancelled
    Refunded
)

type Order struct{ State OrderState }
```

### `variants-are-tagged-unions` · MUST

**Rule:** Data that comes in several kinds MUST be a sealed interface, meaning an interface with an unexported marker method and a `//sumtype:decl` comment, with one struct per kind. It MUST NOT be one struct with fields that only some kinds use.

**Why:** With optional fields, every reader must know which field goes with which kind. Go has no union type, so a sealed interface is the closest thing. The unexported marker method means no other package can add a variant, and `gochecksumtype` can check that switches over it are complete.

```go
// Bad
type Payment struct {
    Method    string
    CardLast4 string // only for cards
    IBAN      string // only for bank transfers
    WalletID  string // only for wallets
}

// Good
//sumtype:decl
type PaymentMethod interface{ isPaymentMethod() }

type Card struct{ Last4 string }
type BankTransfer struct{ IBAN IBAN }
type Wallet struct{ ID WalletID }

func (Card) isPaymentMethod()         {}
func (BankTransfer) isPaymentMethod() {}
func (Wallet) isPaymentMethod()       {}
```

### `branch-over-every-variant` · MUST

**Rule:** A type switch over a sealed interface, and a `switch` over enum constants, MUST handle every case, checked by the `gochecksumtype` and `exhaustive` linters. A `default` branch MUST NOT stand in for cases that are not handled.

**Why:** With a `default` branch, a new `Crypto` payment method silently gets the card fee. With the linters on, adding `Crypto` fails the build at every switch that needs a decision.

```go
// Bad: Wallet, and any future method, falls into default
switch method.(type) {
case BankTransfer:
    fee = 0
default:
    fee = amount * 29 / 1000
}

// Good: gochecksumtype fails when a variant is missing
switch method.(type) {
case Card:
    fee = amount * 29 / 1000
case BankTransfer:
    fee = 0
case Wallet:
    fee = amount * 15 / 1000
}
```

### `distinct-types-for-meaningful-primitives` · SHOULD

**Rule:** Primitives with domain meaning SHOULD get a defined type, as in `type UserID string`, so a `UserID` cannot be passed where an `OrderID` is expected without a visible conversion.

**Why:** `Refund(ctx, userID, orderID)` and `Refund(ctx, orderID, userID)` both compile when both are `string`. With defined types, the swap is a compile error. Untyped constants still convert silently (`Refund(ctx, "u_1", "o_1")` compiles), which is why types that promise an invariant use a struct instead.

```go
type UserID string
type OrderID string

func Refund(ctx context.Context, order OrderID, by UserID) error

Refund(ctx, user.ID, order.ID) // compile error: cannot use user.ID (UserID) as OrderID
```

### `refined-types-come-from-a-checking-constructor` · MUST

**Rule:** A type that promises an invariant MUST be a struct with unexported fields, as in `type Email struct{ s string }`, built only by a checking constructor such as `ParseEmail(string) (Email, error)`.

**Why:** If any code can write `Email("lol")`, the type promises nothing and every function has to check again.

```go
// Bad: anyone can convert
type Email string

send(Email(form.Get("email")))

// Good
type Email struct{ addr string }

func ParseEmail(raw string) (Email, error) {
    a, err := mail.ParseAddress(raw)
    if err != nil {
        return Email{}, &InvalidEmailError{Value: raw}
    }
    return Email{addr: strings.ToLower(a.Address)}, nil
}

func (e Email) String() string { return e.addr }
```

### `closed-sets-are-enums` · MUST

**Rule:** A closed set of values MUST be a defined type with named constants, as in `type Status int` with `iota`, not a bare `string` or `int`. The constants MUST start at 1, or name 0 as an explicit invalid value, so the zero value is never a real state.

**Why:** With `string`, `"cancled"` compiles and is never equal to anything. Starting at 1 keeps the zero value, from an unset field or a missing JSON key, from passing as a real status.

```go
// Bad
func SetStatus(s string) // SetStatus("cancled") compiles

// Good
type Status int

const (
    StatusPending Status = iota + 1 // 0 is never a real status
    StatusPaid
    StatusCancelled
)
```

### `units-are-in-the-type-or-the-name` · MUST

**Rule:** A duration MUST be a `time.Duration`. Other quantities with units, such as sizes and rates, MUST carry the unit in their type or name, as in `sizeBytes`.

**Why:** `Timeout int` is read as seconds by one person and milliseconds by another. `time.Duration` carries the unit, but watch the literal: an untyped `30` converts to a `Duration` silently and means 30 nanoseconds.

```go
type Config struct{ Timeout int }           // Bad: seconds? milliseconds?
type Config struct{ Timeout time.Duration } // Good

Config{Timeout: 30 * time.Second} // Good
Config{Timeout: 30}               // compiles, and means 30ns
```

### `money-is-not-a-float` · MUST

**Rule:** Money MUST NOT be a `float64` or `float32`. It MUST be an `int64` count of the smallest unit or a decimal type, kept together with its currency.

**Why:** `0.1 + 0.2 != 0.3` in binary floating point. Over a million line items the books drift by cents, and the total depends on the order of addition.

```go
// Bad
var total float64
for _, it := range items {
    total += it.Price
}

// Good
type Money struct {
    Minor    int64 // cents for USD
    Currency Currency
}
```

### `absence-is-explicit-in-the-type` · MUST

**Rule:** In domain types, a value that may be absent MUST say so in its type or return value: `(T, bool)` from a function, or a variant that names the absence. Absence MUST NOT be signaled by a zero value that is also valid, such as `0`, `""`, or `time.Time{}`, or by a nil pointer used only to mean absent.

**Why:** A zero `time.Time` or an empty string looks like a real value, so a forgotten check produces wrong data instead of a compile error. A nil pointer turns the same mistake into a panic.

```go
// Bad
type User struct {
    DeletedAt time.Time // zero means "not deleted"
    Manager   *User     // nil means "no manager"
}
func FindIndex(xs []int, x int) int // -1 when missing, and xs[-1] panics

// Good
func FindIndex(xs []int, x int) (int, bool)

//sumtype:decl
type Deletion interface{ isDeletion() }

type Active struct{}
type Deleted struct{ At time.Time }
```

### `zero-values-are-valid-or-unmistakable` · MUST

**Rule:** The zero value of a type MUST be either ready to use or impossible to mistake for a valid value.

**Why:** Go fills in zero values without asking. Either make zero a useful default, as `sync.Mutex` and `bytes.Buffer` do, or make it clearly invalid.

```go
// Bad: a missing field decodes to 0, which is a real status
const (
    Active Status = iota // 0
    Suspended
)

// Good
const (
    Active Status = iota + 1
    Suspended
)

// Good: ready to use at zero
var buf bytes.Buffer
buf.WriteString("ok")
```

### `nil-versus-empty-is-deliberate` · SHOULD

**Rule:** Code SHOULD create a map with `make` or a literal before writing to it, and SHOULD return an empty slice rather than nil when the result is encoded to JSON for callers that expect an array.

**Why:** Reading a nil map is fine, but writing to one panics. A nil slice and an empty slice behave the same in Go code but encode differently in JSON.

```go
var counts map[string]int
counts["a"]++ // panic: assignment to entry in nil map

counts := make(map[string]int) // Good

var ids []string
json.Marshal(ids) // null
ids = []string{}
json.Marshal(ids) // []
```

### `nil-safety-is-checked` · SHOULD

**Rule:** CI SHOULD run `nilaway` on every change, and each finding SHOULD be fixed or suppressed under `escape-hatches-need-a-reason`.

**Why:** The compiler accepts a nil dereference, and a test finds it only if it takes that path. nilaway follows nil values across function calls and reports the path from where a nil can come from to where it is dereferenced. It runs on its own, not inside golangci-lint.

```go
func First(xs []*Item) string {
    var p *Item
    if len(xs) > 0 {
        p = xs[0]
    }
    return p.Name     // nilaway: unassigned variable `p` dereferenced
}
```

```sh
go run go.uber.org/nilaway/cmd/nilaway@v0.0.0-20261112030514-ccd005690d1e ./...
```

### `instants-are-unambiguous` · MUST

**Rule:** Code MUST compare `time.Time` values with `Equal`, `Before`, or `After`, never `==`, and MUST convert an instant to UTC before storing or serializing it.

**Why:** The same instant can be held in two `time.Time` values that differ in location or monotonic reading, and `==` then reports them unequal.

```go
if a == b { ... }     // Bad: false for the same instant in UTC and in Asia/Colombo
if a.Equal(b) { ... } // Good

row.CreatedAt = time.Now().UTC() // Good: store in UTC
```

### `derive-types-from-the-owning-source` · SHOULD

**Rule:** A type for an external shape SHOULD be generated from the source that owns it: `sqlc` for SQL, `oapi-codegen` for OpenAPI, `protoc-gen-go` for protobuf. It SHOULD NOT be a hand-written struct kept in parallel.

**Why:** A hand-written copy drifts. The API adds `currency`, your struct doesn't have it, and the decoder silently drops it.

```text
Bad:  type StripeCharge struct { ... }  // hand-typed from the docs in 2023
Good: the vendor's Go SDK types; oapi-codegen for an OpenAPI spec; sqlc for queries and row types
```

### `immutable-by-default` · SHOULD

**Rule:** Values SHOULD be treated as immutable: pass and return small structs by value, keep fields unexported when callers must not change them, and copy a slice or map with `slices.Clone` or `maps.Clone` before storing or returning one the caller also holds.

**Why:** Go cannot mark data read-only, so immutability is a habit. The slice trap is the one that bites: storing a caller's slice means storing the caller's memory.

```go
// Bad: the cart keeps the caller's slice
func NewCart(items []Item) *Cart { return &Cart{items: items} }

items := []Item{a, b}
c := NewCart(items)
items[0] = x // the cart changed too

// Good
func NewCart(items []Item) *Cart { return &Cart{items: slices.Clone(items)} }
func (c *Cart) Items() []Item    { return slices.Clone(c.items) }
```

### `signatures-claim-everything-true` · SHOULD

**Rule:** A signature SHOULD state as much as is true: a value rather than a pointer where nil is impossible, a defined type for each domain value, `ctx context.Context` where the call can block, and a doc comment that names the errors returned.

**Why:** Each true claim is a check the compiler runs for every caller.

```go
func Total(items []LineItem) (*float64, error) // Bad: claims nil and failure are possible
func Total(items []LineItem) Cents             // Good: always a value, never fails, unit in the type
```

### `no-unchecked-type-conversions` · MUST

**Rule:** Code past the boundary MUST NOT use `any`, `interface{}`, or `map[string]any`, and MUST NOT use a single-result type assertion `v.(T)` outside a path where a wrong type is a defect.

**Why:** `map[string]any` and single-result assertions move type errors from the compiler to production.

```go
// Bad: panics when count is missing or is a string
var body map[string]any
json.Unmarshal(b, &body)
n := body["count"].(float64)

// Good: decode into a shape, then parse
var in struct {
    Count *int `json:"count"`
}
```

### `narrow-by-checking` · SHOULD

**Rule:** Code SHOULD narrow an interface value with, in order of preference, a type switch over a sealed interface, a comma-ok type assertion, or `errors.As` for errors.

**Why:** A type switch over a sealed interface is checked for completeness by `gochecksumtype`. A comma-ok assertion turns a wrong guess into a branch. `errors.As` also looks through wrapped errors.

```go
switch m := method.(type) { // first choice
case Card:
    ...
case BankTransfer:
    ...
}

if s, ok := v.(fmt.Stringer); ok { ... } // comma-ok

var nf *NotFoundError
if errors.As(err, &nf) { ... } // for errors
```

### `escape-hatches-need-a-reason` · MUST

**Rule:** A `//nolint` directive MUST name the linter and give a reason, as in `//nolint:errcheck // read-only file, Close cannot lose data`. A use of `unsafe` or `reflect` MUST carry a comment saying why it is needed.

**Why:** Each directive turns off a check at that spot. The reason tells the next reader whether it can go.

```go
defer f.Close() //nolint:errcheck                                       // Bad
defer f.Close() //nolint:errcheck // read-only file: Close cannot lose data // Good
```

### `generics-only-for-existing-duplication` · SHOULD

**Rule:** A generic type or function SHOULD be added only to remove duplication that exists today, not for reuse that might come later.

**Why:** A type parameter added for reuse that never comes makes every reader work through constraints for nothing.

```go
// Bad: one entity, one key type, and a generic interface "for later"
type Repository[T Entity, K comparable] interface {
    Get(ctx context.Context, id K) (T, error)
}

// Good: use slices and maps from the standard library, and write a generic
// helper once the same loop has been copied for several types.
```

---

## Interface design

### `name-flags-at-the-call-site` · MUST

**Rule:** A function MUST NOT take a `bool`, or several parameters of the same type, positionally. It MUST take them through a struct with named fields or a defined type with named constants, or be split into separate functions.

**Why:** `Transfer(ctx, alice, bob, 500, true)`: who pays, and is `true` "dry run" or "notify"? Without keyword arguments, a struct literal is how Go names arguments.

```go
Transfer(ctx, alice, bob, 500, true) // Bad

Transfer(ctx, TransferRequest{ // Good
    Source: alice,
    Target: bob,
    Amount: 500,
    DryRun: true,
})
```

### `config-struct-over-functional-options` · SHOULD

**Rule:** A constructor with many settings SHOULD take a config struct with named fields, not functional options such as `WithTimeout(...)`.

**Why:** With options, finding out what a server can be configured with, and what the defaults are, means reading every `With...` function. A struct lists all of it in one place. This is a style choice where Go code differs; the standard library uses config structs (`http.Server`, `tls.Config`).

```go
// Bad
srv := NewServer(WithAddr(":8080"), WithTimeout(5*time.Second), WithLogger(l))

// Good
srv := NewServer(ServerConfig{
    Addr:    ":8080",
    Timeout: 5 * time.Second,
    Logger:  l,
})
```

### `accept-general-return-specific` · SHOULD

**Rule:** A parameter SHOULD be the smallest interface the function uses, such as `io.Reader`, or a concrete value type. A function SHOULD return a concrete type, not an interface.

**Why:** An `io.Reader` parameter accepts files, buffers, HTTP bodies, and test strings. A concrete return type gives callers every method, and they can still assign it to an interface themselves.

```go
func Parse(f *os.File) (Config, error)  // Bad: only files
func Parse(r io.Reader) (Config, error) // Good

func NewStore(db *sql.DB) Storer // Bad: hides the concrete type
func NewStore(db *sql.DB) *Store // Good
```

### `do-not-mutate-arguments` · MUST

**Rule:** A function MUST NOT write into a slice, map, or pointed-to struct it was passed, or `append` to a passed slice the caller still uses, unless that is the function's stated purpose.

**Why:** The caller still holds the slice. A hidden sort reorders it somewhere far from your code.

```go
// Bad: reorders the caller's slice
func Top3(scores []int) []int {
    slices.Sort(scores)
    slices.Reverse(scores)
    return scores[:3]
}

// Good
func Top3(scores []int) []int {
    s := slices.Clone(scores)
    slices.SortFunc(s, func(a, b int) int { return cmp.Compare(b, a) })
    return s[:min(3, len(s))]
}
```

### `interfaces-need-a-second-implementation` · SHOULD

**Rule:** An interface SHOULD be declared in the package that consumes it, and only when a second real implementation exists. A fake for a test that could run the real code does not count.

**Why:** Go interfaces are satisfied implicitly, so the consumer can declare exactly the methods it needs. An interface next to its only implementation is indirection with no choice behind it.

```go
// Bad: declared next to the only implementation, "for testing"
package email

type Sender interface {
    Send(ctx context.Context, m Message) error
}
type SESSender struct{ ... }

// Good: the consumer declares what it uses, once a second sender exists
package billing

type receiptSender interface {
    Send(ctx context.Context, m email.Message) error
}
```

### `pass-dependencies-as-parameters` · SHOULD

**Rule:** Clients, clocks, configuration, and random sources SHOULD be passed in as parameters or as struct fields set by a constructor, not reached through package-level variables.

**Why:** A dependency in a struct field or parameter is visible, and a test can supply a real local one. A package-level variable is invisible and shared by every test.

```go
// Bad
var db *sql.DB // set in main

func SendReminders(ctx context.Context) error {
    rows, err := db.QueryContext(ctx, dueQuery, time.Now())
    ...
}

// Good
type Reminders struct {
    Users  *UserStore
    Mailer *Mailer
    Now    func() time.Time
}

func (r *Reminders) Send(ctx context.Context) error { ... }
```

---

## State and effects

### `no-global-mutable-state` · MUST

**Rule:** A package MUST NOT keep mutable state in package-level variables. A package-level `var` MUST hold only a value that never changes after initialization, such as a sentinel error or a compiled regular expression.

**Why:** Any code anywhere can change a package variable, and goroutines can change it at the same time.

```go
var cache = map[UserID]User{} // Bad: who fills it, who clears it, is it goroutine-safe?

var ErrNotFound = errors.New("not found")       // Fine: never changes
var slugRE = regexp.MustCompile(`^[a-z0-9-]+$`) // Fine
```

### `effects-show-in-the-signature` · MUST

**Rule:** A function that does I/O, blocks, or can be cancelled MUST take `ctx context.Context` as its first parameter. A function without `ctx` MUST be pure or only allocate.

**Why:** In Go, a `ctx` parameter is the convention that marks a call as one that can block, fail on the network, or be cancelled. A loop over 1,000 users calling a function without `ctx` should never make 1,000 network calls.

```go
func DisplayName(u User) string // Bad: calls the profile service inside

func DisplayName(ctx context.Context, u User, p *ProfileClient) (string, error) // Good
func Total(items []LineItem) Cents                                            // no ctx: pure
```

### `do-not-store-context-in-structs` · SHOULD

**Rule:** A `context.Context` SHOULD be passed as a parameter to each call, not stored in a struct field.

**Why:** A context carries one request's deadline and values. A struct usually lives longer than one request.

```go
type Worker struct {
    ctx context.Context // Bad
}

func (w *Worker) Process(ctx context.Context, job Job) error // Good
```

### `no-side-effects-on-import` · MUST

**Rule:** A package MUST NOT have an `init` function or a package-level initializer that performs I/O, starts goroutines, opens connections, or reads environment variables.

**Why:** One `init` that connects to the database runs in every unit test of every package that imports it, and it cannot return an error.

```go
// Bad
func init() {
    db, _ = sql.Open("postgres", os.Getenv("DATABASE_URL"))
}

// Good: main builds dependencies and passes them down
func main() {
    cfg, err := parseConfig(os.Environ())
    ...
    db, err := sql.Open("postgres", cfg.DatabaseURL)
    ...
}
```

---

## Boundaries

### `unparsed-data-is-unknown` · MUST

**Rule:** External data MUST be decoded into a wire struct that mirrors the format, then parsed into domain types. It MUST NOT be decoded into `any` or `map[string]any`.

**Why:** The wire struct is the format; the domain type is what the program means. Keeping them separate lets the parse step check everything once.

```go
// Bad
var raw map[string]any
json.NewDecoder(r.Body).Decode(&raw)

// Good
type transferWire struct {
    Source *string `json:"source"`
    Target *string `json:"target"`
    Cents  *int64  `json:"cents"`
}

var in transferWire
if err := json.NewDecoder(r.Body).Decode(&in); err != nil { ... }
t, err := parseTransfer(in) // returns a domain Transfer
```

### `state-invariants-as-crashing-asserts` · SHOULD

**Rule:** An invariant that the types cannot express SHOULD be checked with an `if` that panics with a message naming the invariant.

**Why:** Go has no `assert`. An `if` with a `panic` documents the assumption and stops a bug where it appears.

```go
func newTransfer(src, dst AccountID, c Cents) Transfer {
    if src == dst {
        panic("transfer: source equals target; parseTransfer rejects self-transfers")
    }
    return Transfer{src: src, dst: dst, cents: c}
}
```

### `one-schema-per-external-shape` · MUST

**Rule:** Each external shape MUST have one wire type, generated from its schema where one exists, and one parse function from it into domain types. Code MUST NOT keep a second struct or a hand-written validator for the same shape.

**Why:** Two structs and a validator for one shape disagree within months, and the type then promises what the check never verified.

```text
Bad:  a hand-written UserJSON struct, a validateUser(map[string]any), and a second struct in the client package
Good: one wire type generated from openapi.yaml, and one parseUser(wire) (User, error)
```

### `required-fields-are-detected` · MUST

**Rule:** A parser MUST detect required fields that are missing. A wire struct MUST use a pointer or another nullable type for each required field, and the parse function MUST reject it when it is nil.

**Why:** This is Go's biggest boundary trap. Nothing in `encoding/json` says "required", so a missing field is indistinguishable from a zero unless the wire type can hold nil.

```go
// Bad: {} decodes without error into Source "" and Cents 0
type transferWire struct {
    Source string `json:"source"`
    Cents  int64  `json:"cents"`
}

// Good
type transferWire struct {
    Source *string `json:"source"`
    Cents  *int64  `json:"cents"`
}

func parseTransfer(in transferWire) (Transfer, error) {
    var missing []string
    if in.Source == nil {
        missing = append(missing, "source")
    }
    if in.Cents == nil {
        missing = append(missing, "cents")
    }
    if len(missing) > 0 {
        return Transfer{}, &MissingFieldsError{Fields: missing}
    }
    ...
}
```

### `no-silent-coercion` · MUST

**Rule:** A parser MUST NOT coerce values silently: no `strconv.Atoi` on a field the format defines as a number, no truncation from float to int, and no `,string` struct tag unless the format documents quoted numbers.

**Why:** A client sending `"qty": "2"` when the contract says a number probably has a bug. Accepting it means you never find out.

```go
type orderWire struct {
    Qty int `json:"qty,string"` // Bad: accepts "2" when the format says qty is a number
}

var in struct{ Cents float64 `json:"cents"` }
cents := int64(in.Cents) // Bad: 12.9 silently becomes 12

type orderWire struct {
    Cents *int64 `json:"cents"` // Good: 12.9 fails to decode
}
```

---

## Readability

### `names-say-what-a-value-means` · SHOULD

**Rule:** A name SHOULD say what a value means in the domain (`unpaidInvoices`), not its type or container (`invoiceList`, `data`, `tmp`). A short name such as `i`, `r`, or `ctx` SHOULD be used only within a few lines of its declaration.

**Why:** The type is already in the declaration. Go uses short names on purpose, but only where the declaration is in view.

```go
data := fetch()               // Bad
list := filter(data)

invoices := fetchInvoices()   // Good
overdue := filterOverdue(invoices, today)
for i, inv := range overdue { // Fine: i and inv live for three lines
    ...
}
```

### `getters-have-no-side-effects` · MUST

**Rule:** A method that reads like a query, named for a value as in `Owner()` or starting with `Is`, `Has`, or `Get`, MUST NOT have side effects.

**Why:** Go getters are named for the value (`Owner()`, not `GetOwner()`), so a reader takes anything shaped like that to be a read. A read that writes breaks caching, reordering, and debugging.

```go
// Bad: a query that writes
func (s *Store) Session(uid UserID) Session {
    sess, ok := s.sessions[uid]
    if !ok {
        sess = newSession(uid)
        s.sessions[uid] = sess
    }
    return sess
}

// Good: the name says it writes
func (s *Store) SessionOrCreate(uid UserID) Session
```

### `docs-describe-contracts-not-implementation` · SHOULD

**Rule:** An exported name's doc comment SHOULD start with the name and describe its contract: what it returns, what it requires, and which errors it returns. It SHOULD NOT describe how it works inside.

**Why:** `go doc` and pkg.go.dev show the doc comment to every caller. They need the contract. Implementation notes go stale with the next refactor.

```go
// Bad
// Loops over items, multiplies, then sums with a running total.

// Good
// Total returns the cart's price in cents, tax included.
// It returns ErrPriceUnavailable if any SKU has no current price.
func Total(ctx context.Context, items []LineItem) (Cents, error)
```

---

## Testing

### `test-each-expected-failure` · SHOULD

**Rule:** Each expected failure SHOULD have a test that triggers it and checks it with `errors.Is` or `errors.As`, asserting on the error's fields, not on `err.Error()`.

**Why:** Failure paths rarely run in production, so a test is often the only time they run before an incident. Matching on the message breaks when it is reworded.

```go
func TestWithdrawRefusesToOverdraw(t *testing.T) {
    l := NewLedger()
    err := l.Withdraw("bob", 5)

    var insufficient *InsufficientFundsError
    if !errors.As(err, &insufficient) {
        t.Fatalf("Withdraw: got %v, want *InsufficientFundsError", err)
    }
    if insufficient.Balance != 0 || insufficient.Needed != 5 {
        t.Errorf("got balance %d, needed %d; want 0, 5", insufficient.Balance, insufficient.Needed)
    }
}

// Bad: if !strings.Contains(err.Error(), "insufficient") { ... }
```

### `tests-are-deterministic` · MUST

**Rule:** A test MUST give the same result on every run. It MUST NOT read the real clock, use unseeded randomness, reach the network, depend on map iteration order, or depend on the order tests run in.

**Why:** Flaky tests teach the team to rerun until green. Map order is the Go-specific trap: it is randomized on purpose, so a test that builds output by ranging over a map passes most of the time.

```go
// Bad: output order follows map iteration
for k, v := range totals {
    fmt.Fprintf(&got, "%s=%d\n", k, v)
}

// Good: sort the keys, or compare the maps directly
for _, k := range slices.Sorted(maps.Keys(totals)) {
    fmt.Fprintf(&got, "%s=%d\n", k, totals[k])
}
```

### `tests-run-with-the-race-detector` · MUST

**Rule:** Tests of code that uses goroutines MUST run with `go test -race` in CI.

**Why:** The race detector slows tests several times over, so it belongs in CI rather than every local run. It finds races only in code that tests execute, which is one more reason to test concurrent paths.

```sh
go test -race ./...
```

### `property-test-the-laws` · SHOULD

**Rule:** When code obeys a law, such as round-tripping, idempotence, conservation, or ordering, the law SHOULD be tested with generated inputs, through native fuzzing (`func FuzzX(f *testing.F)`) or a property library such as `rapid`.

**Why:** Generated inputs find edge cases nobody writes by hand: empty strings, invalid UTF-8, huge numbers, the same account twice.

```go
func FuzzRoundTrip(f *testing.F) {
    f.Add("hello")
    f.Fuzz(func(t *testing.T, s string) {
        got, err := Decode(Encode(s))
        if err != nil || got != s {
            t.Fatalf("Decode(Encode(%q)) = %q, %v", s, got, err)
        }
    })
}
```

### `one-behavior-per-test` · SHOULD

**Rule:** Each test SHOULD check one behavior. Variations of one behavior SHOULD be rows in a table-driven test, each run with `t.Run` under a name that says what the row checks.

**Why:** When `TestParseCents/rejects_bool` fails, the name says what broke. A table keeps variations of one behavior together without one giant test.

```go
func TestParseCents(t *testing.T) {
    tests := []struct {
        name    string
        in      string
        want    Cents
        wantErr bool
    }{
        {"whole number", "500", 500, false},
        {"rejects negative", "-1", 0, true},
        {"rejects bool", "true", 0, true},
    }
    for _, tt := range tests {
        t.Run(tt.name, func(t *testing.T) {
            got, err := ParseCents(tt.in)
            if (err != nil) != tt.wantErr || got != tt.want {
                t.Errorf("ParseCents(%q) = %d, %v", tt.in, got, err)
            }
        })
    }
}
```

### `mutate-changed-code-on-each-change` · SHOULD

**Rule:** CI SHOULD run `gremlins unleash --diff` against the target branch on each change, run a full `gremlins unleash` nightly, and report lived mutants without failing the build.

**Why:** A full Gremlins run tests every mutant in the module, which is too slow for each change. `--diff` limits the run to mutants on lines the change touches. Use v0.7.0 or later: in earlier versions `--diff` skipped every mutant in a module that is not at the repository root and reported a pass, and the threshold flags did nothing. Equivalent mutants live on correct code, so the job reports and does not block.

```sh
# PR job (needs the full history: actions/checkout with fetch-depth: 0)
gremlins unleash --diff "origin/$GITHUB_BASE_REF" --output-statuses l    # print LIVED mutants only

# nightly job
gremlins unleash --output-statuses l
```

### `mutation-exclusions-need-a-reason` · MUST

**Rule:** A `//nomutant:` directive MUST name the mutant types it turns off, give the reason after them, as in `//nomutant:arithmetic-base offset is always 0, see #42`, and cover only code whose effect no test can observe.

**Why:** A directive hides mutants for good. Naming the types keeps the other mutants on that line alive, and the reason lets a reviewer tell an unobservable line from one someone found hard to test. Write it with no space after `//`: `gofmt` turns `// nomutant` into a plain comment that suppresses nothing.

```go
total := base + fee //nomutant:all                                    // Bad: every type, no reason

pad := width - len(s) //nomutant:arithmetic-base width >= len(s) is checked by the caller, see #42
```

### `fuzz-code-that-parses-outside-input` · SHOULD

**Rule:** A function that parses bytes or text from outside the program SHOULD have a native fuzz test, `func FuzzX(f *testing.F)`, seeded with `f.Add` from real examples.

**Why:** A parser's inputs come from someone else. Go's fuzzer mutates the seeds toward inputs that reach new code, so it finds empty, truncated, and malformed inputs that hand-written tables miss. Seeds from real traffic or files give it a head start.

```go
func FuzzParseHeader(f *testing.F) {
    f.Add([]byte("v=1;id=42"))                // a real header from production logs
    f.Fuzz(func(t *testing.T, raw []byte) {
        h, err := ParseHeader(raw)
        if err != nil {
            return
        }
        again, err := ParseHeader(h.Render())
        if err != nil || again != h {
            t.Fatalf("round trip of %q: got %+v, %v; want %+v", raw, again, err, h)
        }
    })
}
```

### `fuzz-failures-become-seed-cases` · MUST

**Rule:** The file that `go test -fuzz` writes to `testdata/fuzz/FuzzX/` for a failing input MUST be committed in the same change as the fix.

**Why:** When `go test -fuzz` finds a failure, it writes the input to `testdata/fuzz/FuzzX/<hash>`. Plain `go test` replays every file there, so committing the file turns the failure into a regression test that runs on every change. The rest of the corpus lives in `$GOCACHE/fuzz` and stays on the machine that found it.

```sh
$ go test -run='^$' -fuzz='^FuzzParseHeader$' -fuzztime=10m
--- FAIL: FuzzParseHeader
    Failing input written to testdata/fuzz/FuzzParseHeader/582528ddfad69eb5
$ git add testdata/fuzz/FuzzParseHeader/582528ddfad69eb5     # same commit as the fix
```

### `long-fuzzing-runs-on-a-schedule` · SHOULD

**Rule:** CI SHOULD run each fuzz test nightly with `go test -run='^$' -fuzz='^FuzzX$' -fuzztime=10m`, one invocation per fuzz test.

**Why:** Without `-fuzz`, `go test` only replays the seeds, which finds nothing new. With `-fuzz`, it refuses a pattern that matches more than one fuzz test (`testing: will not fuzz, -fuzz matches more than one fuzz test`), so a nightly job loops over the fuzz tests and runs each one alone.

```sh
for pkg in $(go list ./...); do
  for name in $(go test -list '^Fuzz' "$pkg" | grep '^Fuzz'); do
    go test -run='^$' -fuzz="^${name}\$" -fuzztime=10m "$pkg"
  done
done
```

### `test-timing-with-synctest` · SHOULD

**Rule:** A test of code that waits on timers, tickers, or other goroutines SHOULD run inside `synctest.Test` and wait with `synctest.Wait`, not with `time.Sleep`.

**Why:** A test that sleeps to let a goroutine finish is either slow or flaky, depending on how long it sleeps. `synctest.Test`, standard since Go 1.25, runs the test in a bubble with a fake clock that jumps forward when every goroutine in the bubble is blocked. `synctest.Wait` returns once they are. The test then runs instantly and gives the same result every time. The Go team maintains the fake clock, so there is no simulator to trust.

```go
// Bad: slow, and flaky on a loaded CI machine
c := NewCache(ttl)
c.Set("k", "v")
time.Sleep(ttl + 50*time.Millisecond)
if _, ok := c.Get("k"); ok { t.Fatal("entry did not expire") }

// Good
func TestCacheExpires(t *testing.T) {
    synctest.Test(t, func(t *testing.T) {
        c := NewCache(time.Minute)
        c.Set("k", "v")
        time.Sleep(time.Minute)   // fake clock: returns immediately
        synctest.Wait()           // the expiry goroutine has run
        if _, ok := c.Get("k"); ok {
            t.Fatal("entry did not expire")
        }
    })
}
```

---

## Concurrency

### `concurrent-work-is-scoped` · MUST

**Rule:** Every goroutine MUST have an owner that waits for it and receives its error, such as an `errgroup.Group` from `errgroup.WithContext`. Code MUST NOT start a goroutine with `go` and drop it.

**Why:** `go f()` gives you no handle: no way to wait, cancel, or see the error.

```go
go sendReceipt(order) // Bad: the error is lost; may outlive the request

g, ctx := errgroup.WithContext(ctx) // Good
g.Go(func() error { return sendReceipt(ctx, order) })
g.Go(func() error { return updateStats(ctx, order) })
if err := g.Wait(); err != nil {
    return err
}
```

### `every-goroutine-can-exit` · MUST

**Rule:** Every goroutine MUST be able to exit once its work is no longer wanted: each blocking send or receive MUST also select on `ctx.Done()` or on a channel that is closed at shutdown.

**Why:** If the reader gives up, for example after a timeout, a goroutine stuck on a send waits forever.

```go
// Bad: if nobody reads results, this blocks forever
g.Go(func() error {
    results <- compute()
    return nil
})

// Good
g.Go(func() error {
    select {
    case results <- compute():
        return nil
    case <-ctx.Done():
        return ctx.Err()
    }
})
```

### `only-the-sender-closes-a-channel` · MUST

**Rule:** A channel MUST be closed only by its sender, and only once.

**Why:** Closing signals "no more values". Only the sender can know that.

```go
// Bad: the consumer closes, and the producer's next send panics
for job := range jobs {
    if job.Last {
        close(jobs)
    }
}

// Good: the producer closes after its last send
g.Go(func() error {
    defer close(jobs)
    for _, j := range all {
        select {
        case jobs <- j:
        case <-ctx.Done():
            return ctx.Err()
        }
    }
    return nil
})
```

### `cancellation-leaves-state-consistent` · SHOULD

**Rule:** Code SHOULD leave state consistent if its `ctx` is cancelled between any two steps. Updates that must happen together SHOULD sit in one transaction, and long loops SHOULD check `ctx.Err()`.

**Why:** Timeouts and shutdowns cancel contexts at arbitrary points. "Debit A, then credit B" cancelled in between loses money.

```go
// Bad
if err := debit(ctx, a, 100); err != nil {
    return err
}
if err := credit(ctx, b, 100); err != nil { // cancelled here: money gone
    return err
}

// Good: all or nothing
tx, err := db.BeginTx(ctx, nil)
if err != nil {
    return err
}
defer tx.Rollback() //nolint:errcheck // no-op after Commit
...
return tx.Commit()
```

### `do-not-copy-locks` · MUST

**Rule:** A struct that contains a `sync.Mutex`, `sync.WaitGroup`, or another `sync` type MUST NOT be copied after first use, and its methods MUST use pointer receivers.

**Why:** A value receiver copies the struct, mutex included, so each call locks its own private copy.

```go
type Counter struct {
    mu sync.Mutex
    n  int
}

func (c Counter) Inc() { c.mu.Lock(); c.n++; c.mu.Unlock() } // Bad: locks and changes a copy

func (c *Counter) Inc() { // Good
    c.mu.Lock()
    defer c.mu.Unlock()
    c.n++
}
```

### `shared-maps-are-guarded` · MUST

**Rule:** A map that more than one goroutine uses, where any of them writes, MUST be guarded by a mutex, or replaced by `sync.Map` or by one goroutine that owns it.

**Why:** Go maps are not safe for concurrent use. The runtime detects some concurrent writes and kills the whole process.

```go
// Bad: fatal error: concurrent map writes
seen := map[string]bool{}
for _, u := range urls {
    g.Go(func() error { seen[u] = true; return nil })
}

// Good
var mu sync.Mutex
for _, u := range urls {
    g.Go(func() error {
        mu.Lock()
        defer mu.Unlock()
        seen[u] = true
        return nil
    })
}
```

### `every-wait-has-a-timeout` · MUST

**Rule:** Every network call, lock wait, and wait on another goroutine or process MUST be bounded by a context deadline or a timeout. An `http.Client` MUST set `Timeout` (`http.DefaultClient` has none), and an `http.Server` MUST set `ReadHeaderTimeout`.

**Why:** `http.Get` uses `http.DefaultClient`, which waits forever. A server without `ReadHeaderTimeout` can be held open by clients that send headers one byte at a time.

```go
resp, err := http.Get(url) // Bad

client := &http.Client{Timeout: 10 * time.Second} // Good

srv := &http.Server{
    Addr:              ":8080",
    ReadHeaderTimeout: 5 * time.Second,
    ReadTimeout:       30 * time.Second,
    WriteTimeout:      30 * time.Second,
}

ctx, cancel := context.WithTimeout(ctx, 3*time.Second)
defer cancel()
```

### `queues-and-pools-are-bounded` · MUST

**Rule:** Fan-out MUST cap how many goroutines run at once, with `errgroup.Group.SetLimit` or a fixed worker pool. In-memory caches and buffers MUST have a size limit and a defined behavior when full.

**Why:** Goroutines are cheap, not free. A million at once, each holding a connection, takes down the process or the service it calls.

```go
// Bad: one goroutine per URL, however many URLs there are
for _, u := range urls {
    g.Go(func() error { return fetch(ctx, u) })
}

// Good: g.Go blocks while 16 are running
g.SetLimit(16)
for _, u := range urls {
    g.Go(func() error { return fetch(ctx, u) })
}
```

### `processes-shut-down-gracefully` · SHOULD

**Rule:** A long-running process SHOULD use `signal.NotifyContext` for `SIGTERM` and `SIGINT`, stop accepting work (for a server, with `http.Server.Shutdown`), finish or checkpoint work in progress within a deadline, and then exit.

**Why:** Every deploy sends `SIGTERM`. A server that exits at once drops every request in flight.

```go
func run() error {
    ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGTERM, os.Interrupt)
    defer stop()

    g, ctx := errgroup.WithContext(ctx)
    g.Go(func() error {
        if err := srv.ListenAndServe(); !errors.Is(err, http.ErrServerClosed) {
            return err
        }
        return nil
    })
    g.Go(func() error {
        <-ctx.Done()
        shutdownCtx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
        defer cancel()
        return srv.Shutdown(shutdownCtx) // stops accepting, waits for requests in flight
    })
    return g.Wait()
}
```

---

## Observability

### `logs-are-structured-events` · SHOULD

**Rule:** A log call SHOULD use `log/slog`, or the repository's structured logger, with a stable message and key-value attributes, as in `slog.Info("payment_failed", "order_id", id)`, not `fmt.Sprintf` inside the message.

**Why:** "Show all `payment_failed` events with `reason=timeout`, grouped by gateway" is one query on attributes, and a fragile regex on prose.

```go
log.Printf("user %s paid %d for order %s", uid, amt, oid) // Bad

slog.InfoContext(ctx, "payment_succeeded", // Good
    "user_id", uid, "cents", amt, "order_id", oid)
```

### `use-the-logger-not-print` · MUST

**Rule:** Shipped code MUST write diagnostics through `log/slog` or the repository's logger, not `fmt.Println`, `println`, or the standard `log` package. Output a CLI produces on purpose, written to stdout, is exempt.

**Why:** `fmt.Println` has no level, no timestamp, and no request context. The standard `log` package has no levels or attributes, and `log.Fatal` exits without running deferred calls.

```go
fmt.Println("retrying", attempt)                   // Bad
logger.Warn("retrying", "attempt", attempt)        // Good
fmt.Fprintf(os.Stdout, "%s\t%d\n", account, cents) // Fine: the CLI's actual output
```

### `requests-carry-a-correlation-id` · SHOULD

**Rule:** A request or job SHOULD carry one correlation id in its `context.Context`, SHOULD attach it to every log entry through `logger.With` or a context-aware `slog` handler, and SHOULD pass it to downstream calls.

**Why:** When one checkout fails among thousands a minute, the id pulls out exactly its log lines across services. `context.Context` already flows through every call, so it is the natural carrier.

```go
func withRequestID(next http.Handler) http.Handler {
    return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
        id := r.Header.Get("X-Request-Id")
        if id == "" {
            id = rand.Text()
        }
        ctx := context.WithValue(r.Context(), requestIDKey{}, id)
        next.ServeHTTP(w, r.WithContext(ctx))
    })
}
// Downstream: req.Header.Set("X-Request-Id", requestID(ctx))
// Logs:       logger.With("request_id", requestID(ctx))
```

---

## Security

### `compare-secrets-in-constant-time` · MUST

**Rule:** Code that compares secrets, tokens, or signatures MUST use `subtle.ConstantTimeCompare` or `hmac.Equal`, not `==` or `bytes.Equal`.

**Why:** `==` and `bytes.Equal` stop at the first differing byte, so a guess with a correct prefix takes measurably longer.

```go
if sig == expected { ... }                           // Bad
if hmac.Equal([]byte(sig), []byte(expected)) { ... } // Good
```

### `use-vetted-crypto-and-secure-randomness` · MUST

**Rule:** Tokens, keys, and nonces MUST come from `crypto/rand`, never `math/rand` or `math/rand/v2`. Cryptography MUST use the standard `crypto` packages or `golang.org/x/crypto`, and passwords MUST be hashed with bcrypt or argon2.

**Why:** `math/rand` is built for speed and simulations, not secrecy. Its outputs are not safe for tokens or keys.

```go
token := strconv.FormatInt(mrand.Int63(), 36) // Bad: math/rand

token := rand.Text() // Good: crypto/rand, Go 1.24+

hash, err := bcrypt.GenerateFromPassword([]byte(pw), bcrypt.DefaultCost) // golang.org/x/crypto/bcrypt
```

### `never-build-commands-from-strings` · MUST

**Rule:** SQL MUST use placeholders with separate arguments, as in `db.QueryContext(ctx, query, args...)`, never `fmt.Sprintf`. A command MUST be run with `exec.CommandContext(ctx, name, args...)`, never through `sh -c` with input inside the string.

**Why:** An email like `x' OR '1'='1`, or a file name like `a.png; rm -rf ~`, runs as code once it is pasted into a string.

```go
db.QueryContext(ctx, fmt.Sprintf("SELECT * FROM users WHERE email = '%s'", email)) // Bad
db.QueryContext(ctx, "SELECT * FROM users WHERE email = $1", email)                // Good

exec.Command("sh", "-c", "convert "+name+" out.png") // Bad
exec.CommandContext(ctx, "convert", name, "out.png") // Good
```

### `confine-paths-from-input` · MUST

**Rule:** A file path built from input MUST be opened through an `os.Root` for the allowed directory, or checked with `filepath.IsLocal` before it is joined to the base directory.

**Why:** `filepath.Join(dir, "../../etc/passwd")` happily leaves `dir`. `os.Root` (Go 1.24) also refuses symbolic links that point outside the directory, which a string check cannot see.

```go
f, err := os.Open(filepath.Join(uploadsDir, name)) // Bad

root, err := os.OpenRoot(uploadsDir) // Good
...
f, err := root.Open(name)

if !filepath.IsLocal(name) { // Good on older Go, ignoring symlinks
    return ErrForbidden
}
```

### `limit-untrusted-input-size` · MUST

**Rule:** Untrusted input MUST have a size limit enforced before parsing: `http.MaxBytesReader` on request bodies, `io.LimitReader` on other streams, and a cap on decompressed bytes.

**Why:** One 2 GB request body, or a small gzip that expands to gigabytes, exhausts memory.

```go
json.NewDecoder(r.Body).Decode(&in) // Bad: any size

r.Body = http.MaxBytesReader(w, r.Body, 1<<20) // Good: reads fail after 1 MiB

gz, err := gzip.NewReader(f)
...
data, err := io.ReadAll(io.LimitReader(gz, 100<<20)) // cap decompressed bytes
```

### `never-disable-tls-verification` · MUST

**Rule:** Code MUST NOT set `InsecureSkipVerify: true` in a `tls.Config`. A private certificate authority MUST be trusted explicitly through `RootCAs`.

**Why:** Without verification, anyone on the network path can read and change the traffic. A "temporary" `InsecureSkipVerify` for a dev certificate tends to ship.

```go
cfg := &tls.Config{InsecureSkipVerify: true} // Bad

pool := x509.NewCertPool()
pool.AppendCertsFromPEM(internalCA)
cfg := &tls.Config{RootCAs: pool} // Good
```
