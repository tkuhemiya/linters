# Bash rules explained

Each rule in `bash/` with the failure it prevents and a before/after example. A bash review loads these together with `shared/`. The **Rule** line is the statement's text.

Every behavior described here was run on bash 3.2.57 (macOS `/bin/bash`) and bash 5.3.9 unless a version is named. ShellCheck codes were checked with ShellCheck 0.11.0.

## Decisions

- **Bash 4.4 or later.** Pipelines run on Linux images that ship 4.4 or newer. 4.4 is the first version with `inherit_errexit` and with empty arrays that work under `set -u`. Scripts check the version and stop on anything older, so nobody has to ask which bash to target. On macOS, `brew install bash`.
- **Bash only, not POSIX `sh`.** A script that must run where bash is missing, such as an Alpine container, is out of scope for now. If those become common they get their own `sh/` folder.
- **About 100 lines.** Past that, or once the script needs records, maps, or JSON handling, it moves to Python or Go (`bash-is-for-glue`).

## Shared rules that matter most in bash

These live in `shared/` and apply unchanged:

- `prefer-structured-sources-over-text`: read JSON with `jq` and use `--output json` from CLIs, rather than `grep` and `awk` over human-readable output.
- `file-replacements-are-atomic`: write to `mktemp` in the target's directory, then `mv` over the target.
- `state-changing-operations-converge`: a deploy script run twice leaves the same result as running it once.
- `retry-only-transient-failures-of-safe-operations`: `curl --retry` retries only transient errors. Wrapping a non-idempotent command in a retry loop is not safe.
- `no-secrets-in-source` and `no-secrets-or-personal-data-in-telemetry`.

## Starting point

A script that follows every rule below. It passes ShellCheck and `shfmt -i 2 -ci`, refuses to run on bash 3.2, and removes its temp directory whether it succeeds or fails.

```bash
#!/usr/bin/env bash
if ((BASH_VERSINFO[0] < 4 || (BASH_VERSINFO[0] == 4 && BASH_VERSINFO[1] < 4))); then
  printf 'bash %s is too old; this script needs 4.4 or later\n' "$BASH_VERSION" >&2
  exit 1
fi
set -euo pipefail
shopt -s inherit_errexit nullglob

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly SCRIPT_DIR

die() {
  printf 'error: %s\n' "$*" >&2
  exit 1
}

usage() {
  printf 'usage: %s [--dry-run] TARGET\n' "${0##*/}"
}

main() {
  local dry_run=false target=""
  while (($# > 0)); do
    case "$1" in
      -h | --help)
        usage
        return 0
        ;;
      --dry-run) dry_run=true ;;
      --)
        shift
        break
        ;;
      -*)
        usage >&2
        die "unknown flag: $1"
        ;;
      *) break ;;
    esac
    shift
  done
  (($# == 1)) || {
    usage >&2
    die "expected one TARGET, got $#"
  }
  target="$1"

  : "${API_URL:?API_URL must be set}"
  command -v jq >/dev/null || die "jq is not installed"

  local tmp
  tmp="$(mktemp -d)"
  # Expand the path now: the trap runs after main returns, when tmp is gone.
  # shellcheck disable=SC2064
  trap "rm -rf -- $(printf '%q' "$tmp")" EXIT

  if "$dry_run"; then
    printf 'would deploy %s\n' "$target" >&2
    return 0
  fi
  printf 'deploying %s from %s\n' "$target" "$SCRIPT_DIR" >&2
  # ...the work, using "$tmp" for scratch files
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  main "$@"
fi
```

## Contents

1. [Scope](#scope) (1)
2. [Error handling](#error-handling) (6)
3. [Interface](#interface) (5)
4. [State and effects](#state-and-effects) (3)
5. [Quoting and input](#quoting-and-input) (5)
6. [Concurrency](#concurrency) (2)
7. [Security](#security) (4)
8. [Readability](#readability) (2)
9. [Testing and tooling](#testing-and-tooling) (2)

---

## Scope

### `bash-is-for-glue` · SHOULD

**Rule:** A script SHOULD be written in Python or Go instead once it needs a data structure beyond a flat array, reads JSON beyond single `jq` queries, does arithmetic beyond counters, or grows past about 100 lines.

**Why:** Bash has strings and flat arrays, and its error handling is opt-in. The type-design rules for Python and Go depend on types and checked errors, so a bash script that grows into a program has nothing to hold the domain in. Its bugs become quoting and exit-status bugs that no reviewer reliably catches.

```bash
# Bad: a data model in bash
declare -A owner_of team_of
while IFS=, read -r svc owner team; do
  owner_of[$svc]=$owner; team_of[$svc]=$team
done < services.csv
# ...200 more lines joining, filtering and formatting these maps

# Good: bash runs the tools; the logic lives in a program
python3 -m tools.service_report services.csv > report.md
```

Signs a script has crossed the line: parallel arrays standing in for records, more than one `jq` call building up a structure, a function returning values through global variables.

## Error handling

### `strict-mode` · MUST

**Rule:** A script MUST run `set -euo pipefail` and `shopt -s inherit_errexit` before any other command except the version check.

**Why:** By default bash runs the next line after a failed command. Each option closes one gap:

- `-e` stops on a failed command.
- `-u` stops on an unset variable, so a typo in a name does not expand to an empty string.
- `-o pipefail` makes a pipeline fail when any part fails. Without it, the status is the last command's.
- `inherit_errexit` keeps `-e` on inside `$(...)`.

```bash
set -e
curl -s "$url" | jq .version   # curl failed, jq printed nothing, exit 0
x=$(false; echo hi)            # x=hi: -e was off inside $(...)

# Good
set -euo pipefail
shopt -s inherit_errexit
```

### `check-every-returned-error` · MUST

**Rule:** A command whose failure `set -e` does not stop the script MUST have its status checked explicitly. This covers commands inside a function called from `if`, `while`, `&&`, `||`, or `!`. A variable MUST be declared with `local`, `export`, `readonly`, or `declare` in a separate statement from its assignment from `$(...)`.

**Why:** `set -e` has holes, and these two show up in real scripts. When a function is called as a condition, `-e` is off for every line inside it:

```bash
set -e
deploy() { build; push; echo "deployed"; }   # build fails...
if deploy; then notify; fi                    # ...push still runs, then "deployed", then notify
```

And `local`, `export`, `readonly` and `declare` report their own status, which hides the substitution's:

```bash
# Bad: the script carries on with an empty sha
local sha=$(git rev-parse HEAD)

# Good
local sha
sha=$(git rev-parse HEAD)
```

When a function's result is needed as a condition, check each step inside it explicitly (`build || return`), or call it on its own line and test `$?` afterwards.

### `fail-loudly` · MUST

**Rule:** A script MUST exit non-zero after any failure, with a message on stderr that names what failed.

**Why:** CI decides pass or fail from the exit status alone. A script that logs "ERROR" and exits 0 passes, and the next step runs on output that was never written.

```bash
# Bad
if [[ ! -f $artifact ]]; then
  echo "artifact missing"
fi

# Good
die() {
  printf 'error: %s\n' "$*" >&2
  exit 1
}
[[ -f $artifact ]] || die "artifact not found at $artifact; did the build step run?"
```

### `http-errors-fail-the-command` · MUST

**Rule:** `curl` MUST be called with `--fail` or `--fail-with-body`.

**Why:** curl treats any HTTP response as success. A 404 exits 0 and the error page goes into the output file, so strict mode never sees the failure. Checked: without `--fail` a 404 gave exit 0, with it exit 22.

```bash
# Bad: release.tar.gz now holds an HTML error page
curl -sSL -o release.tar.gz "$url"

# Good
curl -sSL --fail --connect-timeout 5 --max-time 120 -o release.tar.gz "$url"
```

Use `--fail-with-body` (curl 7.76 and later) when the response body explains the error and should go into the log.

### `release-resources-on-every-path` · MUST

**Rule:** Temporary files and directories MUST be created with `mktemp` and removed by a `trap ... EXIT` registered on the line after they are created. The trap command MUST contain the path itself, not the name of a `local` variable. A script MUST NOT use a fixed path under `/tmp`.

**Why:** Cleanup at the end of a script is skipped whenever `set -e` stops it early. An EXIT trap runs either way. It also runs after the function that set it has returned, so a trap that names a `local` variable finds it unset. Checked: with `trap 'rm -rf "${tmp:?}"' EXIT` inside `main`, the script exited 1 with "tmp: parameter null or not set" and the directory stayed.

```bash
# Bad: a fixed name, and cleanup only on success
work=/tmp/build
mkdir -p "$work"
...
rm -rf "$work"

# Bad: the trap runs after main returns, when tmp no longer exists
main() {
  local tmp
  tmp="$(mktemp -d)"
  trap 'rm -rf -- "$tmp"' EXIT
}

# Good: the path is expanded, safely quoted, when the trap is set
main() {
  local tmp
  tmp="$(mktemp -d)"
  # Expand the path now: the trap runs after main returns, when tmp is gone.
  # shellcheck disable=SC2064
  trap "rm -rf -- $(printf '%q' "$tmp")" EXIT
}
```

Only one EXIT trap is active at a time. A script that needs to clean up several things collects them in one cleanup function.

### `guard-destructive-paths` · MUST

**Rule:** A variable used in a path passed to `rm -r`, `mv`, `chmod -R`, or another recursive or destructive command MUST be expanded as `${name:?}`.

**Why:** An empty variable turns a path into its parent. With `set -u` an *unset* variable stops the script, but an empty one does not.

```bash
# Bad: build_dir="" deletes from the root
rm -rf "$build_dir/"

# Good: stops with "build_dir: parameter null or not set"
rm -rf -- "${build_dir:?}/"
```

## Interface

### `declare-the-shell-and-version` · MUST

**Rule:** A script MUST start with `#!/usr/bin/env bash` and MUST exit non-zero with a message, before any other code runs, when `BASH_VERSINFO` is older than 4.4.

**Why:** `#!/usr/bin/env bash` finds the first bash on `PATH`, which on a Mac with Homebrew is bash 5 and on a stock Mac is `/bin/bash` 3.2. On 3.2 the script does not fail cleanly. It runs and gets things wrong:

```bash
declare -A m; m[k]=v; m[j]=w; echo "${!m[@]}"
# bash 3.2: "declare: -A: invalid option", then prints 0.
# The keys were read as arithmetic, so both writes went to index 0.
```

4.4 is the floor because it is the first version with `inherit_errexit` (see `strict-mode`) and where `"${a[@]}"` on an empty array works under `set -u`. CI images (Debian, Ubuntu, RHEL 8 and later) all ship 4.4 or newer. A developer on macOS runs `brew install bash`.

```bash
#!/usr/bin/env bash
if ((BASH_VERSINFO[0] < 4 || (BASH_VERSINFO[0] == 4 && BASH_VERSINFO[1] < 4))); then
  printf 'bash %s is too old; this script needs 4.4 or later\n' "$BASH_VERSION" >&2
  exit 1
fi
```

The check uses only syntax that bash 3.2 understands, so an old bash prints the message instead of a parse error.

### `stdout-is-data` · MUST

**Rule:** A script MUST write only its result to stdout. Progress, logs, and errors MUST go to stderr.

**Why:** Scripts get composed: `version=$(./current-version.sh)` or `./list-hosts.sh | xargs ...`. Anything printed to stdout becomes part of the value.

```bash
# Bad: the caller's $version is "Fetching tags...\nv1.4.2"
printf 'Fetching tags...\n'
git describe --tags

# Good
printf 'Fetching tags...\n' >&2
git describe --tags
```

### `parse-arguments-at-the-top` · MUST

**Rule:** A script MUST parse its arguments in one place before doing any work, store them in named variables, reject unknown flags with a usage message, and print usage on `-h`.

**Why:** A positional argument read where it is used has no name, no check and no usage text. Swapping two arguments on the command line then shows up as a wrong action halfway through the run.

```bash
# Bad
deploy() { kubectl --context "$2" apply -f "$1"; }
# ...80 lines later
rollback "$3"

# Good
main() {
  local dry_run=false
  while (($# > 0)); do
    case "$1" in
      -h | --help)
        usage
        return 0
        ;;
      --dry-run) dry_run=true ;;
      --)
        shift
        break
        ;;
      -*)
        usage >&2
        die "unknown flag: $1"
        ;;
      *) break ;;
    esac
    shift
  done
  (($# == 2)) || { usage >&2; die "expected MANIFEST and CONTEXT, got $# arguments"; }
  local -r manifest="$1" context="$2"
  ...
}
```

### `dry-run-for-destructive-scripts` · SHOULD

**Rule:** A script that deletes, deploys, or changes shared state SHOULD accept `--dry-run`, which prints each change it would make and makes none.

**Why:** A cleanup script that matches more than expected deletes it on the first real run. A dry run shows the list first.

```bash
# Good
for bucket in "${stale[@]}"; do
  if "$dry_run"; then
    printf 'would delete %s\n' "$bucket" >&2
  else
    aws s3 rb --force -- "s3://$bucket"
  fi
done
```

### `independent-of-the-callers-directory` · MUST

**Rule:** A script MUST resolve its own files relative to `${BASH_SOURCE[0]}`, not the current directory.

**Why:** CI runs `scripts/build.sh` from the repo root. A developer runs `./build.sh` from `scripts/`. A path like `../config.yaml` points at different files in the two cases.

```bash
# Bad
source ./lib.sh

# Good
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly SCRIPT_DIR
source "$SCRIPT_DIR/lib.sh"
```

## State and effects

### `no-global-mutable-state` · MUST

**Rule:** Every variable set inside a function MUST be declared `local`. Global variables MUST be `readonly` and set before `main` runs.

**Why:** Without `local`, a function's variables are globals, and two functions that both use `i` or `result` overwrite each other.

```bash
# Bad: never ends, because inner() leaves i at 3 every time
inner() { for ((i = 0; i < 3; i++)); do :; done; }
for ((i = 0; i < 10; i++)); do inner; done

# Good
readonly MAX_RETRIES=5

inner() {
  local i
  for ((i = 0; i < 3; i++)); do :; done
}
```

### `no-side-effects-on-import` · SHOULD

**Rule:** All code other than constants and function definitions SHOULD be inside functions, and the last line SHOULD run `main "$@"` only when the file is executed, not sourced.

**Why:** A test can only call one function of a script if sourcing the script does nothing else. Wrapping the work in `main` also means a truncated download runs nothing, since the call is on the last line.

```bash
# Good
main() {
  ...
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  main "$@"
fi
```

### `validate-environment-at-the-top` · MUST

**Rule:** Required environment variables and tools MUST be checked before the script changes anything, with `: "${NAME:?message}"` for variables and `command -v` for tools.

**Why:** Checking up front turns "failed after creating the database, before running migrations" into "failed before doing anything".

```bash
# Good
: "${API_URL:?API_URL must be set}"
: "${DEPLOY_ENV:?DEPLOY_ENV must be set to staging or production}"
[[ $DEPLOY_ENV == staging || $DEPLOY_ENV == production ]] \
  || die "DEPLOY_ENV must be staging or production, got '$DEPLOY_ENV'"
for tool in jq kubectl; do
  command -v "$tool" >/dev/null || die "$tool is not installed"
done
```

## Quoting and input

### `quote-every-expansion` · MUST

**Rule:** Every variable expansion and command substitution MUST be double-quoted, unless splitting or globbing is the intent and a comment says so.

**Why:** An unquoted expansion goes through word splitting and then glob expansion. Checked: `f="my file *"; set -- $f` gave three arguments, `my`, `file`, and `a b`, a file in the directory that the `*` matched.

```bash
# Bad
cp $src $dest
for f in $(find . -name '*.log'); do ...

# Good
cp -- "$src" "$dest"
while IFS= read -r -d '' f; do ...; done < <(find . -name '*.log' -print0)
```

Splitting on purpose is rare. When it is the intent, say so:

```bash
# EXTRA_FLAGS is a space-separated list from CI settings; split it on purpose.
# shellcheck disable=SC2086
tool $EXTRA_FLAGS
```

### `read-lines-safely` · MUST

**Rule:** Lines MUST be read with `while IFS= read -r line || [[ -n $line ]]`.

**Why:** Each part of the idiom fixes one way `read` changes the input. Checked: without `-r`, `a\tb` came back as `atb`. Without the `||` test, input ending in `2` with no newline gave one line instead of two.

```bash
# Bad
while read line; do ...; done < hosts.txt

# Good
while IFS= read -r line || [[ -n $line ]]; do
  ...
done < hosts.txt
```

To read a whole file into an array, `mapfile -t lines < hosts.txt` does all of this.

### `no-state-from-a-piped-loop` · MUST

**Rule:** A loop that sets variables used after it MUST read from `< <(command)` or a file, not from a pipe.

**Why:** Each side of a pipe runs in its own subshell. Checked: a counter incremented in `printf '1\n2\n' | while read` was 0 after the loop. With `< <(...)` it was 2.

```bash
# Bad: failed is always 0 after the loop
failed=0
check_all | while IFS= read -r host; do
  ping -c1 -- "$host" >/dev/null || failed=$((failed + 1))
done

# Good
failed=0
while IFS= read -r host; do
  ping -c1 -- "$host" >/dev/null || failed=$((failed + 1))
done < <(check_all)
```

### `end-options-before-user-values` · MUST

**Rule:** A command given a file name or pattern from a variable MUST receive it after `--`, or through the option that takes it, such as `grep -e`.

**Why:** Commands read anything starting with `-` as an option. A file named `-rf` in a directory turns `rm *` into `rm -rf ...`, and a search for `-v` turns `grep "$pattern"` into an inverted match.

```bash
# Bad
rm "$file"
grep "$pattern" log.txt

# Good
rm -- "$file"
grep -e "$pattern" -- log.txt
```

### `iterate-files-with-globs-not-ls` · MUST

**Rule:** Scripts MUST list files with globs under `shopt -s nullglob`, or with `find -print0` read by a NUL-delimited reader, and MUST NOT parse the output of `ls`.

**Why:** `ls` output is meant for people. A name with a space becomes two names, and a name with a newline becomes two lines. Globs hand bash the names directly. Checked: without `nullglob`, `for f in /nonexistent/*.txt` ran once with `f` set to the literal `/nonexistent/*.txt`.

```bash
# Bad
for f in $(ls *.txt); do ...

# Good
shopt -s nullglob
for f in ./*.txt; do ...

# Good: recursive
while IFS= read -r -d '' f; do
  ...
done < <(find . -name '*.txt' -print0)
```

## Concurrency

### `concurrent-work-is-scoped` · MUST

**Rule:** Each background job MUST be waited for by its PID with `wait "$pid"`, and its exit status MUST be checked. Jobs still running when the script exits MUST be stopped by the EXIT trap.

**Why:** `wait` with no arguments waits for every job and returns 0. Checked: a job exiting 3 followed by a bare `wait` gave 0. `wait "$pid"` gave 3.

```bash
# Bad: a failed upload is reported as success
for f in "${files[@]}"; do upload "$f" & done
wait

# Good
pids=()
trap 'kill "${pids[@]}" 2>/dev/null || true' EXIT
for f in "${files[@]}"; do
  upload "$f" &
  pids+=("$!")
done
failed=0
for pid in "${pids[@]}"; do
  wait "$pid" || failed=$((failed + 1))
done
((failed == 0)) || die "$failed of ${#pids[@]} uploads failed"
```

When the number of jobs depends on input, bound it with `xargs -P` instead of starting one job per item.

### `every-wait-has-a-timeout` · MUST

**Rule:** Every network call and every wait for an external condition MUST have a deadline: `curl --connect-timeout` and `--max-time`, `timeout` around other commands, and a maximum number of attempts in polling loops.

**Why:** A connection to a host that drops packets waits for minutes. A polling loop for a condition that never comes waits forever. In CI either one hangs until the runner's limit, and the log stops at the last line printed.

```bash
# Bad
until curl -s --fail "$health_url"; do sleep 2; done

# Good
for attempt in {1..30}; do
  curl -s --fail --connect-timeout 2 --max-time 5 "$health_url" >/dev/null && break
  ((attempt < 30)) || die "$health_url not healthy after 30 attempts"
  sleep 2
done

timeout 300 terraform apply -auto-approve
```

## Security

### `never-build-commands-from-strings` · MUST

**Rule:** A command with variable arguments MUST be built as an array and run as `"${args[@]}"`. Scripts MUST NOT pass data from variables to `eval`, `bash -c`, or `ssh` as part of the command text.

**Why:** A command kept in a string is split again on whitespace, and run through `eval` or `bash -c` its quotes and `;` are parsed again too. A branch name like `fix; rm -rf ~` becomes a second command.

```bash
# Bad
cmd="helm upgrade $release ./chart --set image.tag=$tag"
[[ $wait == true ]] && cmd="$cmd --wait"
eval "$cmd"

# Good
args=(upgrade "$release" ./chart --set "image.tag=$tag")
[[ $wait == true ]] && args+=(--wait)
helm "${args[@]}"
```

For `ssh`, the remote side parses the command text again. Send the values quoted with `printf '%q'`, or pass them on stdin.

### `no-secrets-in-argv` · MUST

**Rule:** Secrets MUST be passed to commands on stdin, in a file with mode 600, or in an environment variable the command reads, never as a command-line argument. `set -x` MUST NOT be on while a secret is expanded.

**Why:** Command-line arguments are visible to every user on the host through `ps`, and CI logs keep the commands they echo. `set -x` prints each command with its variables already expanded.

```bash
# Bad
curl -H "Authorization: Bearer $TOKEN" "$url"
psql "postgresql://app:$DB_PASSWORD@db/app" ...

# Good: curl reads the header from stdin
printf 'Authorization: Bearer %s\n' "$TOKEN" | curl -H @- --fail "$url"
# Good: the client reads the variable itself
PGPASSWORD="$DB_PASSWORD" psql ...
```

`printf` is a bash builtin, so the token in its arguments never appears in `ps`.

### `verify-downloads-before-running` · MUST

**Rule:** A script MUST NOT run downloaded code, such as `curl ... | bash`, unless it first checks the download against a pinned checksum or signature.

**Why:** `curl | bash` runs whatever the server sends at that moment, with the pipeline's credentials. A pinned checksum makes a changed download fail instead.

```bash
# Bad
curl -sSL https://example.com/install.sh | bash

# Good
curl -sSL --fail -o "$tmp/tool.tar.gz" "https://example.com/tool-${VERSION}.tar.gz"
printf '%s  %s\n' "$TOOL_SHA256" "$tmp/tool.tar.gz" | sha256sum -c -
```

### `never-disable-tls-verification` · MUST

**Rule:** Scripts MUST NOT pass `-k`, `--insecure`, `--no-check-certificate`, or an equivalent flag.

**Why:** `-k` is usually added to get past one broken certificate and then copied into every script. With verification off, anyone on the network path can impersonate the server and read the credentials sent to it.

```bash
# Bad
curl -k "$internal_url"

# Good: trust the internal CA explicitly
curl --cacert /etc/ssl/internal-ca.pem --fail "$internal_url"
```

## Readability

### `brackets-and-arithmetic` · SHOULD

**Rule:** Tests SHOULD use `[[ ]]` instead of `[ ]` or `test`, and arithmetic SHOULD use `(( ))` instead of `expr` or `let`.

**Why:** `[` is an ordinary command, so its operands are split and globbed like any other arguments. `[[` is syntax, so they are not.

```bash
# Bad: fails with "too many arguments" when name has a space
if [ $name = "release" -a $count -gt 0 ]; then

# Good
if [[ $name == release ]] && ((count > 0)); then
```

### `printf-for-data` · SHOULD

**Rule:** A variable's value SHOULD be printed with `printf '%s\n' "$value"`, not `echo`.

**Why:** Checked: with `x=-n`, `echo "$x"` printed nothing, and `printf '%s\n' "$x"` printed `-n`. `echo` also handles backslashes differently between shells and settings.

```bash
# Bad
echo "$commit_message" > msg.txt

# Good
printf '%s\n' "$commit_message" > msg.txt
```

`echo` with a fixed string, such as `echo "done" >&2`, is fine.

## Testing and tooling

### `shellcheck-clean` · MUST

**Rule:** Every script MUST pass `shellcheck` with no findings. Each `# shellcheck disable=` directive MUST carry a comment saying why the finding does not apply.

**Why:** Most rules in this folder have a ShellCheck check: SC2086 for unquoted expansions, SC2155 for `local x=$(...)`, SC2162 for `read` without `-r`, SC2045 for iterating over `ls`. Running it is cheaper than reviewing for them. A disable without a reason cannot be told apart from one that hides a bug.

```bash
# Bad
# shellcheck disable=SC2086
tool $FLAGS

# Good
# FLAGS is a space-separated list from CI settings; split it on purpose.
# shellcheck disable=SC2086
tool $FLAGS
```

When a linter step runs ShellCheck, it takes over these checks under the same slugs.

### `formatted-with-shfmt` · SHOULD

**Rule:** Scripts SHOULD be formatted with `shfmt`.

**Why:** Indentation and `case` layout come up in every review where nobody has agreed on them. `shfmt -d` in CI makes them stop coming up.

```sh
shfmt -i 2 -ci -d scripts/
```
