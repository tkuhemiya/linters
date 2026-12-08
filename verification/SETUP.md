# Testing and verification setup

This file tells an agent how to set up testing and verification in a Go, Python, or Kubernetes repository. It holds everything the agent needs: the steps, the tool versions, the scripts, the CI jobs, and the rules the result must follow. Give it to an agent with:

> Set up testing and verification in this repo by following SETUP.md.

The rules at the end are copied from the codex in this repository. `python3 codex/check.py` fails if the copy is out of date, and `python3 codex/check.py --write` refreshes it.

## How to follow this file

You are the agent doing the setup. Follow these instructions in order.

1. Do the survey in step 0, then each later step that applies to the repository. A step that does not apply is skipped, and the report says why.
2. Use the versions in [Versions](#versions). Do not upgrade them. If one no longer installs, use the newest release that is at least 14 days old, and name it in the report.
3. Keep the repository's existing tools. Add to its pytest setup, its `.golangci.yml`, and its CI workflows. Do not replace them.
4. This setup adds tooling and tests. Do not change production code to make a new check pass.
5. A new check that fails on existing code starts as non-blocking: in GitHub Actions, `continue-on-error: true` on that step. List what it found in the report. Making it blocking is the owner's decision.
6. Each step ends with **Done when**. Run that check and record its output. A step is done only when its check passed.
7. Decide everything this file decides. Stop and ask the user only at points marked **Ask**.
8. End with the report described in [Report](#report).

## Versions

Checked on 2026-12-04.

| Tool | Version | Used for |
|---|---|---|
| golangci-lint | v2.15.0 (`golangci/golangci-lint-action@v9.3.0`) | `exhaustive` and `gochecksumtype` |
| nilaway | `v0.0.0-20261112030514-ccd005690d1e` | nil dereferences in Go |
| Gremlins | v0.7.0 | Go mutation testing. Earlier versions are broken: `--diff` skipped every mutant in a module below the repository root and reported a pass. |
| mutmut | 3.10.0 | Python mutation testing |
| hypothesis | 6.170.27 | Python property tests and fuzzing |
| ty | 1.1.0 | Python type checking, when the repository has no checker |
| Kyverno CLI | v1.20.0 | Kubernetes policies |
| kubeconform | v0.8.0 | Kubernetes schema validation |
| Helm | v4.2.4 (`azure/setup-helm@v5.1.0`) | rendering charts |
| CodeQL | `github/codeql-action@v4.39.5` | taint analysis, option 1 |
| Semgrep | 1.188.0 | taint analysis, option 2 |
| `actions/checkout` | v7.0.1 | |
| `actions/setup-go` | v7.1.0 | |
| `astral-sh/setup-uv` | v10.4.2 | |
| `actions/upload-artifact` | v7.0.2 | |

Go fuzzing and `testing/synctest` come with Go. `synctest` needs Go 1.25 or later.

## Step 0: Survey the repository

Find these facts and put them at the top of the report:

- **Languages.** `go.mod` means Go. `pyproject.toml` means Python. Note the Go version in `go.mod` and Python's `requires-python`.
- **Kubernetes.** Any `Chart.yaml`, or YAML files with `apiVersion:` and `kind:` at the top level.
- **CI system.** `.github/workflows/` means GitHub Actions. The CI snippets below are for GitHub Actions. For another CI system, write the same jobs in its format.
- **Default branch.** `git symbolic-ref --short refs/remotes/origin/HEAD`, or `main` if that fails.
- **Existing tools.** Test runner, linters, type checker, and any mutation, fuzzing, or policy tools already present.
- **Untrusted input.** HTTP handlers, queue consumers, CLI arguments, and file or network readers. List each function that parses bytes or text from outside the program. Steps 1 and 3 use this list.

**Done when:** the report starts with these facts.

## Step 1: Types and static checks

### Go

Add the two linters that prove every `switch` handles every case. Merge this into `.golangci.yml`, or create the file:

```yaml
version: "2"
linters:
  enable:
    - exhaustive
    - gochecksumtype
  settings:
    exhaustive:
      default-signifies-exhaustive: false
```

`gochecksumtype` checks only interfaces marked as sum types. Each sealed interface (an interface with an unexported marker method that only the package's own types implement) gets the comment `//sumtype:decl` on the line above its declaration. Add the comment to each sealed interface you find.

Add nilaway as its own CI step. It does not run inside golangci-lint:

```sh
go run go.uber.org/nilaway/cmd/nilaway@v0.0.0-20261112030514-ccd005690d1e ./...
```

**Done when:** both commands run clean or list only findings in existing code. Then add a temporary `switch` over an enum in one package that leaves out one constant, and confirm `exhaustive` reports it. Remove the temporary code.

### Python

If the repository has a type checker (mypy, pyright, or ty), keep it. If it has none, add `ty==1.1.0` as a dev dependency and run `uv run ty check` in CI.

The rule `branch-over-every-variant` relies on the checker: a `match` over a union or `Enum` ends with `case _: assert_never(x)`, and the checker reports any variant the cases miss.

**Done when:** the checker runs in CI. Add a temporary `match` over a two-member union that handles one member and ends in `assert_never`, and confirm the checker reports it. Remove the temporary code.

### Taint analysis

This applies when step 0 found untrusted input. Choose the tool this way:

1. Run `gh api repos/{owner}/{repo} --jq '{visibility, security_and_analysis}'`.
2. If the repository is public, or `advanced_security` or `code_security` shows `"status": "enabled"`, use CodeQL. CodeQL follows tainted data across functions and files.
3. Otherwise use Semgrep. The free Semgrep engine follows tainted data only inside one function, so it misses input that passes through a helper. Say this in the report.

CodeQL in GitHub Actions:

```yaml
  codeql:
    runs-on: ubuntu-latest
    permissions:
      security-events: write
      contents: read
    steps:
      - uses: actions/checkout@v7.0.1
      - uses: github/codeql-action/init@v4.39.5
        with:
          languages: go, python          # the languages this repo has
      - uses: github/codeql-action/analyze@v4.39.5
```

Semgrep:

```sh
uvx semgrep@1.188.0 scan --metrics=off --error --config p/python --config p/golang
```

**Done when:** the job runs on a pull request and its findings, or the absence of findings, are in the report.

## Step 2: Mutation testing

Mutation testing changes the code in small ways, such as `<` to `<=`, and reruns the tests. A change the tests do not notice is a surviving mutant: a line whose behavior no test checks. The jobs below report survivors and never fail the build. A reviewer decides each survivor under `survivors-are-killed-or-explained`.

### Go

Install Gremlins from its release binary with `scripts/install-verify-tools.sh` (see [Scripts](#scripts)). `go install` also works, but it needs Go 1.27.

Pull request job. `--diff` needs the full git history:

```yaml
  go-mutation:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7.0.1
        with:
          fetch-depth: 0
      - uses: actions/setup-go@v7.1.0
        with:
          go-version-file: go.mod
      - run: scripts/install-verify-tools.sh
      - run: bin/gremlins unleash --diff "origin/$GITHUB_BASE_REF" --output-statuses l
```

The nightly job runs `bin/gremlins unleash --output-statuses l` with no `--diff`.

Mark generated files with `--exclude-files` in `.gremlins.yaml`. Exclude nothing else.

**Done when:** on a branch that changes a line some test covers, `gremlins unleash --diff <default branch>` reports at least one mutant as KILLED or LIVED. If every mutant is SKIPPED, the diff matched nothing and the setup is wrong.

### Python

Add `mutmut==3.10.0` as a dev dependency, then add this to `pyproject.toml`:

```toml
[tool.mutmut]
source_paths = ["src/"]                          # where the package lives
pytest_add_cli_args_test_selection = ["tests/"]  # where the tests live
```

Add `mutants/` to `.gitignore`. mutmut writes its copies of the code and its results there.

mutmut has no diff mode, and it exits 0 even when mutants survive. `scripts/mutate-changed-python.sh` runs it on the modules a change touches and prints the survivors. Pull request job:

```yaml
  python-mutation:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7.0.1
        with:
          fetch-depth: 0
      - uses: astral-sh/setup-uv@v10.4.2
      - run: uv sync --locked
      - run: scripts/mutate-changed-python.sh "origin/$GITHUB_BASE_REF"
```

The nightly job runs `uv run mutmut run` and then `uv run mutmut results | grep ': survived' || true`.

mutmut mutates only code inside functions. A test that walks `vars()` or `dir()` of a module sees mutmut's generated names and fails the run. Filter those names with `mutmut.is_mutmut_generated_name`.

**Done when:** `uv run mutmut run` completes, and `uv run mutmut results` lists mutants. Put the survivors in the report.

## Step 3: Fuzzing

This applies to each function step 0 listed as parsing outside input. If there are none, skip the step and say so.

Write one fuzz test per parser. With more than five, start with the ones that read from the network or files, and list the rest in the report. Each fuzz test follows the Fuzzing rules under [Rules](#rules): it asserts a property of the result, not only that nothing crashed (`fuzz-tests-check-more-than-crashes`), and it keeps no state between inputs (`fuzz-targets-keep-no-state`).

### Go

Write `func FuzzX(f *testing.F)` with `f.Add` seeds taken from real inputs: fixtures, examples in docs, or values in existing tests. Plain `go test` runs the seeds, so each change checks them at no extra cost.

The nightly job runs `scripts/fuzz-go.sh 10m`, which fuzzes each fuzz test for 10 minutes, one at a time. When a run fails, Go writes the input to `testdata/fuzz/FuzzX/`. Upload that folder so the input can be committed with the fix (`fuzz-failures-become-seed-cases`):

```yaml
  go-fuzz:
    runs-on: ubuntu-latest
    timeout-minutes: 240
    steps:
      - uses: actions/checkout@v7.0.1
      - uses: actions/setup-go@v7.1.0
        with:
          go-version-file: go.mod
      - run: scripts/fuzz-go.sh 10m
      - if: failure()
        uses: actions/upload-artifact@v7.0.2
        with:
          name: fuzz-failures
          path: "**/testdata/fuzz/"
```

### Python

Python fuzzing uses the hypothesis tests the repository already runs, with more examples at night. No separate fuzzing tool is needed. Measured on 2026-12-03: this approach found a planted bug in 7 seconds. Atheris, a coverage-guided fuzzer, ran the same test for 2 minutes without finding it. HypoFuzz 25.11.1 crashes with hypothesis 6.170.27.

Add `hypothesis==6.170.27` as a dev dependency if it is missing, and add the profile to `tests/conftest.py`:

```python
import os

from hypothesis import settings

settings.register_profile("nightly", max_examples=200_000, deadline=None)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "default"))
```

Write a hypothesis test per parser that feeds it `st.binary()`, `st.text()`, or a strategy for its format. The nightly job:

```yaml
  python-fuzz:
    runs-on: ubuntu-latest
    timeout-minutes: 240
    steps:
      - uses: actions/checkout@v7.0.1
      - uses: astral-sh/setup-uv@v10.4.2
      - run: uv sync --locked
      - run: uv run pytest -x
        env:
          HYPOTHESIS_PROFILE: nightly
```

A failure prints the falsifying input. Add it to the test as `@example(...)` in the same change as the fix.

**Done when:** each new fuzz test passes. Then break the property it checks: change one line in the parser, as in `see-a-new-test-fail`. Confirm the fuzz test fails (Go: `go test -run='^$' -fuzz='^FuzzX$' -fuzztime=30s`; Python: the test under `HYPOTHESIS_PROFILE=nightly`), then restore the line.

## Step 4: Differential testing

A differential test runs two implementations on the same generated inputs and checks that they agree. It applies only when the repository already has a second implementation:

- a rewrite whose old code is still in the repository,
- a fast path next to a simple version of the same function, or
- a function that the standard library also implements.

If none exists, skip the step and say so. Do not write a new reference implementation as part of the setup. List the functions where one would be cheap and useful.

For each pair, write one test with generated inputs (hypothesis in Python, a fuzz test in Go). The test follows the Differential testing rules under [Rules](#rules). Its comparison function says what counts as equal: order, float tolerance, and which errors on each side count as the same outcome.

**Done when:** each differential test passes, and fails when one side is broken on purpose.

## Step 5: Go tests that wait

This applies to Go repositories on Go 1.25 or later. Search the tests for `time.Sleep` and for loops that poll until a condition holds. List them in the report as candidates for `test-timing-with-synctest`. Do not rewrite existing tests as part of the setup.

**Done when:** the list is in the report.

## Step 6: Kubernetes policies

This applies when step 0 found charts or manifests. Each platform standard that can be decided from one rendered resource becomes a policy, and CI checks every rendered manifest against the policies.

**Ask:** If the repository contains Gatekeeper `ConstraintTemplate` resources or OPA Rego policies, stop. Ask the user whether to use Gatekeeper instead of Kyverno before writing any policy. Otherwise use Kyverno.

**Ask:** Find the Kubernetes version the clusters run, in `Chart.yaml`'s `kubeVersion`, in CI config, or in infrastructure code. If you cannot find it, ask the user.

**Ask:** Ask the user whether the company has platform standards beyond the ones below, and for their slugs. Write a policy for each one that can be decided from one resource.

### Which policies

Write one policy per standard below. Their full text is under `platform/kubernetes` in [Rules](#rules).

| Slug | The policy checks |
|---|---|
| `k8s-no-server-set-fields` | no `status`, `metadata.uid`, `resourceVersion`, `creationTimestamp`, `generation`, or `managedFields` |
| `k8s-recommended-labels` | `app.kubernetes.io/name` and `app.kubernetes.io/instance` labels on every resource |
| `k8s-selectors-use-stable-labels` | no `app.kubernetes.io/version` or `helm.sh/chart` key in a workload's selector |
| `k8s-no-mutable-image-tags` | every image has a tag or digest, and no tag is `latest` |
| `k8s-pin-images-by-digest` | every image has `@sha256:`. It is a SHOULD, so this policy stays in audit mode in the cluster. |
| `k8s-set-requests-and-memory-limit` | cpu and memory requests and a memory limit on every container |
| `k8s-restricted-pod-security` | `runAsNonRoot: true`, `allowPrivilegeEscalation: false`, `capabilities.drop: [ALL]`, seccomp `RuntimeDefault` |
| `k8s-read-only-root-filesystem` | `readOnlyRootFilesystem: true` on every container |
| `k8s-secrets-by-reference` | no `Secret` with `data` or `stringData` in the rendered output |

### Layout

```
policies/
  k8s-no-mutable-image-tags.yaml          one policy per file, named by slug
  tests/
    k8s-no-mutable-image-tags/
      kyverno-test.yaml
      resources.yaml                      at least one resource that passes and one that fails
```

Keep the fixtures out of the folder that holds the policies. `kyverno apply` crashes when that folder contains YAML that is not a policy.

### Writing a policy

Kyverno 1.20 rejects the older `ClusterPolicy` format in `kyverno apply` and `kyverno test`. Write each policy as a CEL `ValidatingPolicy` (`apiVersion: policies.kyverno.io/v1`). Start every policy with `validationActions: [Audit]` (`new-policies-audit-before-enforce`). CI blocks on violations anyway, because `kyverno apply` exits 1 on any failure, whatever the action.

This policy and its test were run with Kyverno v1.20.0. Use them as the pattern:

```yaml
# policies/k8s-no-mutable-image-tags.yaml
apiVersion: policies.kyverno.io/v1
kind: ValidatingPolicy
metadata:
  name: k8s-no-mutable-image-tags
spec:
  validationActions: [Audit]
  matchConstraints:
    resourceRules:
      - apiGroups: ['']
        apiVersions: [v1]
        operations: [CREATE, UPDATE]
        resources: [pods]
      - apiGroups: [apps]
        apiVersions: [v1]
        operations: [CREATE, UPDATE]
        resources: [deployments, statefulsets, daemonsets]
  variables:
    - name: podSpec
      expression: "has(object.spec.template) ? object.spec.template.spec : object.spec"
    - name: images
      expression: >-
        (variables.podSpec.containers + variables.podSpec.?initContainers.orValue([]))
        .map(c, c.image)
  validations:
    - expression: >-
        variables.images.all(image, image.contains('@') ||
        (image.substring(image.lastIndexOf('/') + 1).contains(':') && !image.endsWith(':latest')))
      messageExpression: >-
        'k8s-no-mutable-image-tags: image ' +
        variables.images.filter(image, !image.contains('@') &&
        (!image.substring(image.lastIndexOf('/') + 1).contains(':') || image.endsWith(':latest')))[0] +
        ' has no tag or uses latest'
```

```yaml
# policies/tests/k8s-no-mutable-image-tags/kyverno-test.yaml
apiVersion: cli.kyverno.io/v1alpha1
kind: Test
metadata:
  name: k8s-no-mutable-image-tags
policies:
- ../../k8s-no-mutable-image-tags.yaml
resources:
- resources.yaml
results:
- isValidatingPolicy: true
  policy: k8s-no-mutable-image-tags
  kind: Pod
  resources: [pinned]
  result: pass
- isValidatingPolicy: true
  policy: k8s-no-mutable-image-tags
  kind: Pod
  resources: [latest-tag]
  result: fail
```

`resources.yaml` holds a Pod named `pinned` with image `registry.example:5000/app:1.4.2` and a Pod named `latest-tag` with image `nginx:latest`. The registry port in the first image is why the tag check looks only after the last `/`.

The failure message starts with the slug and names the offending value (`policy-message-starts-with-slug`). An exception is a Kyverno `PolicyException` that matches resources by name (`policy-exceptions-are-scoped-and-explained`).

### CI

`scripts/check-manifests.sh` runs `kyverno test` on the fixtures. Then it renders every chart with every values file it ships and runs `helm lint --strict`, `kubeconform -strict`, and `kyverno apply` on each rendered file. Fill in its `k8s_version` and `renders` list. For plain manifests with no chart, replace the render loop with one `kubeconform` and one `kyverno apply` per manifest directory. If the manifests use CRDs, give kubeconform a `-schema-location` for them; `-strict` fails on a kind it has no schema for.

```yaml
  policies:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7.0.1
      - uses: azure/setup-helm@v5.1.0
        with:
          version: v4.2.4
      - run: scripts/install-verify-tools.sh
      - run: scripts/check-manifests.sh
```

**Done when:**

1. `bin/kyverno test policies/tests` passes.
2. Changing one expected `result` in a `kyverno-test.yaml` to the wrong value makes it exit 1. Restore it.
3. `scripts/check-manifests.sh` runs. Every violation it reports in existing manifests is listed in the report. Those violations are findings, not setup failures, so this step starts non-blocking under rule 5 of [How to follow this file](#how-to-follow-this-file).

## Scripts

Add the scripts the steps use under `scripts/`, mark them executable, and add `bin/` to `.gitignore`. All of them were run on 2026-12-04: the installer on macOS arm64 and on Debian amd64 and arm64, the others on macOS.

`scripts/install-verify-tools.sh`. Delete the `fetch` lines for tools this repository does not use.

```bash
#!/usr/bin/env bash
# Installs the pinned verification tools into ./bin for this machine's OS and CPU,
# checking each download against its release checksums.
set -euo pipefail

os=$(uname -s | tr '[:upper:]' '[:lower:]')   # linux or darwin
case $(uname -m) in
  x86_64 | amd64) arch=amd64 kyverno_arch=x86_64 ;;
  arm64 | aarch64) arch=arm64 kyverno_arch=arm64 ;;
  *) echo "unsupported CPU: $(uname -m)" >&2; exit 1 ;;
esac

mkdir -p bin
cd bin

fetch() {
  local repo=$1 tag=$2 asset=$3 sums=$4 binary=$5
  curl -fsSLO "https://github.com/$repo/releases/download/$tag/$asset"
  curl -fsSL "https://github.com/$repo/releases/download/$tag/$sums" |
    grep -E "[[:space:]]\*?$asset\$" | sha256sum -c -
  tar -xzf "$asset" "$binary"
  rm "$asset"
}

fetch go-gremlins/gremlins v0.7.0 "gremlins_0.7.0_${os}_${arch}.tar.gz" checksums.txt gremlins
fetch kyverno/kyverno v1.20.0 "kyverno-cli_v1.20.0_${os}_${kyverno_arch}.tar.gz" checksums.txt kyverno
fetch yannh/kubeconform v0.8.0 "kubeconform-${os}-${arch}.tar.gz" CHECKSUMS kubeconform
```

`scripts/mutate-changed-python.sh`. Set `src` to the directory `source_paths` names.

```bash
#!/usr/bin/env bash
# Runs mutmut on the Python modules changed since the given base ref and prints the surviving mutants.
# It never fails on survivors: a reviewer decides each one.
set -euo pipefail

base=$1
src=src

modules=$(git diff --name-only --diff-filter=d "$base"...HEAD -- "$src/*.py" |
  sed "s#^$src/##; s#/__init__\.py\$##; s#\.py\$##; s#/#.#g")
if [[ -z $modules ]]; then
  echo "no Python modules changed under $src/"
  exit 0
fi
for module in $modules; do
  uv run mutmut run "$module.*"
done
uv run mutmut results | grep ': survived' || echo "no surviving mutants"
```

`scripts/fuzz-go.sh`:

```bash
#!/usr/bin/env bash
# Fuzzes each Go fuzz test in the module for the given time, one test per run,
# and exits 1 if any of them finds a failing input.
set -euo pipefail

fuzztime=${1:-10m}
status=0
for pkg in $(go list ./...); do
  for name in $(go test -list '^Fuzz' "$pkg" | grep '^Fuzz' || true); do
    echo "fuzzing $pkg $name for $fuzztime"
    go test -run='^$' -fuzz="^${name}\$" -fuzztime="$fuzztime" "$pkg" || status=1
  done
done
exit "$status"
```

`scripts/check-manifests.sh`:

```bash
#!/usr/bin/env bash
# Tests the policies against their fixtures, then renders each chart with each values file
# it ships, lints and validates the output, and checks it against the policies.
set -euo pipefail

# The Kubernetes version of the clusters these charts deploy to.
k8s_version=1.33.0

# One line per render: a chart directory and one values file it ships. List every values file.
renders=(
  "charts/api charts/api/values.yaml"
  "charts/api deploy/prod/values.yaml"
)

bin/kyverno test policies/tests --remove-color

out=$(mktemp -d)
status=0
for render in "${renders[@]}"; do
  read -r chart values <<<"$render"
  rendered="$out/$(tr '/' '_' <<<"$values")"
  echo "== $chart with $values"
  helm lint --strict "$chart" -f "$values" || status=1
  helm template release "$chart" -f "$values" >"$rendered"
  bin/kubeconform -strict -summary -kubernetes-version "$k8s_version" "$rendered" || status=1
  # One rendered file per run: kyverno apply crashes when two inputs hold resources with the same name.
  bin/kyverno apply policies/*.yaml --resource "$rendered" --remove-color || status=1
done
exit "$status"
```

## CI layout

Put the pull request jobs in `.github/workflows/verify.yml`, triggered by `pull_request`. Put the nightly jobs in `.github/workflows/verify-nightly.yml`, triggered by `schedule` (`cron: "0 2 * * *"`) and `workflow_dispatch`. Include only the jobs for what step 0 found. Give both workflows `permissions: contents: read`, and widen it only for the CodeQL job as shown above.

| Job | Pull request | Nightly |
|---|---|---|
| golangci-lint and nilaway | yes | |
| `go test -race ./...` (runs the fuzz seeds) | yes, if CI does not run it already | |
| Gremlins | `--diff` | full |
| `go-fuzz` | | yes |
| mutmut | changed modules | full |
| `python-fuzz` | | yes |
| type checker | yes | |
| CodeQL or Semgrep | yes | |
| `policies` | yes | |

## Report

End with one report, in the pull request description if you opened one, or as your final message otherwise:

1. **Survey:** the facts from step 0.
2. **Steps:** for each step, one of done, skipped, or blocked, with the reason for a skip or block and the output of its **Done when** check.
3. **Findings:** what the new checks found in existing code: lint and nilaway findings, surviving mutants, fuzz failures, policy violations. Give each finding its slug and location. These are for the owner to fix or accept.
4. **Not blocking yet:** each check that runs with `continue-on-error` and what must be fixed before it can block.
5. **Versions changed:** any tool whose version differs from [Versions](#versions), and why.
6. **Candidates:** tests that sleep (step 5), and functions where a differential test would help (step 4).

## Rules

The setup and the tests it adds must follow these rules. A reviewer checks them by slug.

<!-- codex:begin shared/testing python/testing go/testing python/type-design:branch-over-every-variant go/type-design:branch-over-every-variant,nil-safety-is-checked shared/security:trace-untrusted-input-to-sinks platform/policy platform/kubernetes:k8s-no-server-set-fields,k8s-recommended-labels,k8s-selectors-use-stable-labels,k8s-no-mutable-image-tags,k8s-pin-images-by-digest,k8s-set-requests-and-memory-limit,k8s-restricted-pod-security,k8s-read-only-root-filesystem,k8s-secrets-by-reference,k8s-validate-against-the-cluster-version platform/helm:helm-lint-and-validate-every-values-file -->

### `shared/testing`

#### What to assert

- **`test-observable-behavior`** · MUST. A test MUST assert on what callers can observe: return values, raised errors, state they can read back, and effects on outside systems. It MUST NOT assert on private helpers or on the order of internal calls.
  *Why:* A test that is coupled to internals fails on every refactor and passes when the behavior is actually broken.
- **`expected-values-come-from-the-requirement`** · MUST. Expected values in a test MUST come from the requirement, not from running the code and copying its output.
  *Why:* Copying the output into the test turns a bug into a requirement the test now protects.

#### Trusting tests

- **`see-a-new-test-fail`** · SHOULD. After writing a test, the author SHOULD break the line it protects and confirm the test fails, then restore the line.
  *Why:* A test that passes whether or not the code works protects nothing, and nothing else reveals that.
- **`bug-fixes-include-a-failing-test`** · SHOULD. A bug fix SHOULD include a test that fails without the fix and passes with it.
  *Why:* Without the test, nothing stops the same bug from coming back.

#### Property tests

- **`generated-cases-reach-the-assertion`** · MUST. A property test MUST NOT throw away most of its generated cases before reaching the assertion.
  *Why:* A property test that exits early on 90% of its inputs reports a pass while testing almost nothing.
- **`measure-property-test-coverage`** · SHOULD. The author of a property test SHOULD measure what fraction of generated cases reach the assertion, and SHOULD change the generator when the fraction is low.
  *Why:* Discarded cases look the same as passing ones in the test report.

#### Test doubles

- **`run-real-code-over-mocks`** · SHOULD. A test SHOULD run real code (an in-memory or local database, a temporary directory, a local server) instead of mocks. Mocks SHOULD replace only things a test cannot run, such as paid third-party APIs.
  *Why:* A mock encodes the author's belief about a dependency. The test passes even when that belief is wrong.

#### Structure

- **`test-data-is-built-in-the-test`** · SHOULD. A test SHOULD build the minimal data it needs inside the test, not depend on large shared fixtures that other tests also change.
  *Why:* Shared fixtures couple tests together, and the reader cannot see which part of the data matters.
- **`no-test-only-branches-in-production`** · MUST. Production code MUST NOT contain branches, flags, or modes that exist only to make tests pass.
  *Why:* A test-only branch means tests exercise a path that production never takes.

#### Mutation testing

- **`survivors-are-killed-or-explained`** · SHOULD. Each mutant that survives in code a change touches SHOULD be killed by a new test or listed in the change description as equivalent, with the reason it cannot change behavior.
  *Why:* A surviving mutant marks a line whose behavior no test checks. A report nobody acts on throws away the only signal mutation testing gives.

#### Fuzzing

- **`fuzz-tests-check-more-than-crashes`** · SHOULD. A fuzz test SHOULD assert a property of the result, such as a round trip, agreement with a reference implementation, or an invariant of the output, not only that the code does not crash.
  *Why:* A crash-only fuzz test passes a parser that returns the wrong value for every input, as long as it returns something.
- **`fuzz-targets-keep-no-state`** · MUST. A fuzz target MUST NOT keep state between inputs, read the real clock, or reach the network.
  *Why:* The fuzzer saves only the input that failed. If the failure also depended on earlier inputs or on the time, replaying that input passes, and the bug cannot be reproduced.

#### Differential testing

- **`reference-shares-no-code`** · MUST. In a differential test, the reference implementation MUST NOT call or copy the logic of the code under test. Only the input and output types are shared.
  *Why:* Logic that both sides share gives both sides the same bug. They agree on the wrong answer, and the test passes.
- **`reference-is-the-obvious-version`** · SHOULD. The reference implementation SHOULD be the simplest version that is clearly correct, such as a brute-force search, a linear scan, or a standard library function, not a second optimized version.
  *Why:* The reference has no tests of its own. Only code that is clearly correct when read earns that trust.
- **`agreement-is-written-out`** · MUST. A differential test MUST state in its comparison what counts as equal: ordering, float tolerance, and which errors from each side count as the same outcome. It MUST NOT compare string renderings or skip fields without saying so.
  *Why:* The comparison is the specification. Left implicit, it either hides real differences or reports harmless ones until people stop reading the failures.
- **`inputs-are-valid-for-both-sides`** · SHOULD. A differential test SHOULD generate only inputs that both implementations accept, or SHOULD state what it expects when only one side rejects an input.
  *Why:* Inputs outside what both sides define produce disagreements that are not bugs, and the real bugs get lost among them. This was the main lesson of Csmith, the C compiler differential tester.
- **`old-implementation-leaves-with-the-migration`** · SHOULD. When a differential test compares a rewrite with the code it replaces, the change that removes the last production caller of the old code SHOULD delete the old code and the differential test with it.
  *Why:* Old code kept alive only by its test becomes a second source of truth that nobody maintains.

### `python/testing`

#### What to assert

- **`test-each-expected-failure`** · SHOULD. Each expected failure SHOULD have a test that triggers it with `pytest.raises(SpecificError)` and asserts on the exception's fields, not on its message with `match=`.
  *Why:* Failure paths run rarely in production, so a test is often the only time they run before a real incident.

#### Trusting tests

- **`tests-are-deterministic`** · MUST. A test MUST give the same result on every run. It MUST NOT read the real clock, unseeded `random`, the network, or state left by another test.
  *Why:* A flaky test teaches people to rerun until green, and then real failures get ignored too.

#### Property tests

- **`property-test-the-laws`** · SHOULD. When code obeys a law, such as round-tripping, idempotence, conservation, or ordering, the law SHOULD be tested with hypothesis.
  *Why:* Generated inputs find edge cases nobody thought to write by hand.

#### Structure

- **`one-behavior-per-test`** · SHOULD. Each test function SHOULD check one behavior and be named for it, as in `test_settle_refuses_to_overdraw`. Variations of one behavior SHOULD use `pytest.mark.parametrize`.
  *Why:* When a test named for a behavior fails, the name says what broke without reading the body.

#### Mutation testing

- **`mutate-changed-code-on-each-change`** · SHOULD. CI SHOULD run mutmut on the modules a change touches, run it on the whole source tree nightly, and report surviving mutants without failing the build.
  *Why:* A full run is too slow for every change. The nightly run catches gaps in code no recent change touched. Equivalent mutants survive on correct code, so a pass/fail gate would block changes that are fine.
- **`mutation-exclusions-need-a-reason`** · MUST. A `# pragma: no mutate` comment or a `do_not_mutate_patterns` entry MUST give its reason on the same line and MUST cover only code whose effect no test can observe, such as a log call.
  *Why:* An exclusion hides mutants for good. Without a reason, a reviewer cannot tell an unobservable log line from a branch someone did not want to test.

#### Fuzzing

- **`fuzz-code-that-parses-outside-input`** · SHOULD. A function that parses bytes or text from outside the program SHOULD have a hypothesis test that feeds it generated input, from `st.binary()`, `st.text()`, or a strategy for the format it reads.
  *Why:* Parsers receive input that nobody chose. Generated input reaches the cases hand-written examples skip: empty, truncated, invalid UTF-8, deeply nested.
- **`fuzz-failures-become-seed-cases`** · MUST. An input that made a hypothesis test fail MUST be added to that test with `@example(...)` in the same change as the fix.
  *Why:* Hypothesis found the input by chance. Without the `@example`, a later run may never generate it again, and the bug can return unnoticed.
- **`long-fuzzing-runs-on-a-schedule`** · SHOULD. CI SHOULD run the hypothesis tests nightly under a profile with far more examples, as in `settings.register_profile("nightly", max_examples=200_000, deadline=None)` selected with `HYPOTHESIS_PROFILE=nightly`.
  *Why:* The default 100 examples keep every run fast, and an input that needs a rare combination of values takes far more tries than that to appear.

### `go/testing`

#### What to assert

- **`test-each-expected-failure`** · SHOULD. Each expected failure SHOULD have a test that triggers it and checks it with `errors.Is` or `errors.As`, asserting on the error's fields, not on `err.Error()`.
  *Why:* Failure paths run rarely in production, so a test is often the only time they run before a real incident.

#### Trusting tests

- **`tests-are-deterministic`** · MUST. A test MUST give the same result on every run. It MUST NOT read the real clock, use unseeded randomness, reach the network, depend on map iteration order, or depend on the order tests run in.
  *Why:* A flaky test teaches people to rerun until green. Go randomizes map iteration order on purpose, so a test that depends on it fails only some of the time.
- **`tests-run-with-the-race-detector`** · MUST. Tests of code that uses goroutines MUST run with `go test -race` in CI.
  *Why:* A data race gives a wrong result only some of the time. The race detector reports a race whenever a test executes it, even when the result looks right.
- **`test-timing-with-synctest`** · SHOULD. A test of code that waits on timers, tickers, or other goroutines SHOULD run inside `synctest.Test` and wait with `synctest.Wait`, not with `time.Sleep`.
  *Why:* A sleep long enough for a slow CI machine makes every run slow, and a shorter one makes the test flaky. Inside a `synctest` bubble the clock is fake and moves only when every goroutine is blocked, so the test is fast and gives the same result every run.

#### Property tests

- **`property-test-the-laws`** · SHOULD. When code obeys a law, such as round-tripping, idempotence, conservation, or ordering, the law SHOULD be tested with generated inputs, through native fuzzing (`func FuzzX(f *testing.F)`) or a property library such as `rapid`.
  *Why:* Generated inputs find edge cases nobody thought to write by hand.

#### Structure

- **`one-behavior-per-test`** · SHOULD. Each test SHOULD check one behavior. Variations of one behavior SHOULD be rows in a table-driven test, each run with `t.Run` under a name that says what the row checks.
  *Why:* When a test named for a behavior fails, the name says what broke without reading the body.

#### Mutation testing

- **`mutate-changed-code-on-each-change`** · SHOULD. CI SHOULD run `gremlins unleash --diff` against the target branch on each change, run a full `gremlins unleash` nightly, and report lived mutants without failing the build.
  *Why:* A full run is too slow for every change. The nightly run catches gaps in code no recent change touched. Equivalent mutants live on correct code, so a pass/fail gate would block changes that are fine.
- **`mutation-exclusions-need-a-reason`** · MUST. A `//nomutant:` directive MUST name the mutant types it turns off, give the reason after them, as in `//nomutant:arithmetic-base offset is always 0, see #42`, and cover only code whose effect no test can observe.
  *Why:* A directive hides mutants for good. Without a reason, a reviewer cannot tell an unobservable line from a branch someone did not want to test.

#### Fuzzing

- **`fuzz-code-that-parses-outside-input`** · SHOULD. A function that parses bytes or text from outside the program SHOULD have a native fuzz test, `func FuzzX(f *testing.F)`, seeded with `f.Add` from real examples.
  *Why:* Parsers receive input that nobody chose. Coverage-guided fuzzing reaches the cases hand-written examples skip: empty, truncated, invalid UTF-8, deeply nested.
- **`fuzz-failures-become-seed-cases`** · MUST. The file that `go test -fuzz` writes to `testdata/fuzz/FuzzX/` for a failing input MUST be committed in the same change as the fix.
  *Why:* Plain `go test` replays every file in that directory, so the committed file is a regression test. The generated corpus in `$GOCACHE/fuzz` is local to one machine.
- **`long-fuzzing-runs-on-a-schedule`** · SHOULD. CI SHOULD run each fuzz test nightly with `go test -run='^$' -fuzz='^FuzzX$' -fuzztime=10m`, one invocation per fuzz test.
  *Why:* Plain `go test` runs only the seed corpus, which finds nothing new. `go test -fuzz` accepts one fuzz test per run, so a job that names a pattern matching two fails instead of fuzzing both.

### `python/type-design`

#### Variants

- **`branch-over-every-variant`** · MUST. A `match` over a union or an `Enum` MUST end with `case _: assert_never(x)`, so the type checker reports every variant that is not handled.
  *Why:* Without `assert_never`, ty and pyright accept a `match` that skips a variant, and the new case falls through silently.

### `go/type-design`

#### Variants

- **`branch-over-every-variant`** · MUST. A type switch over a sealed interface, and a `switch` over enum constants, MUST handle every case, checked by the `gochecksumtype` and `exhaustive` linters. A `default` branch MUST NOT stand in for cases that are not handled.
  *Why:* The Go compiler does not check that a switch is exhaustive. Without these linters, a new variant compiles and lands in `default` or in no branch at all.

#### Primitives

- **`nil-safety-is-checked`** · SHOULD. CI SHOULD run `nilaway` on every change, and each finding SHOULD be fixed or suppressed under `escape-hatches-need-a-reason`.
  *Why:* A nil pointer dereference compiles and then panics at run time. nilaway follows nil values across functions and reports the path from where a nil comes from to where it is dereferenced.

### `shared/security`

#### Injection

- **`trace-untrusted-input-to-sinks`** · SHOULD. A service that reads untrusted input SHOULD run taint analysis in CI that traces that input to SQL queries, shell commands, file paths, and HTML templates.
  *Why:* Tests check the paths someone thought to test. Taint analysis checks every path from input to a dangerous call, including one added three functions away from the handler.

### `platform/policy`

#### Coverage

- **`policy-per-checkable-standard`** · SHOULD. Each platform standard whose pass or fail can be decided from a rendered manifest SHOULD have a policy named with the standard's slug.
  *Why:* A standard that only a reviewer checks gets missed when the reviewer is busy. A policy checks every manifest on every change.

#### Writing policies

- **`policy-message-starts-with-slug`** · MUST. A policy's failure message MUST start with the slug of the standard it enforces and name the offending value, as in `k8s-no-mutable-image-tags: image nginx:latest has no tag or uses latest`.
  *Why:* The slug links the failure to the rule and its reason. The value tells the author what to change without rerunning anything.
- **`policy-exceptions-are-scoped-and-explained`** · MUST. A policy exception MUST name the policy, match only the resources it excuses by name, and give its reason in a comment or annotation. It MUST NOT excuse a whole namespace or cluster.
  *Why:* A broad exception switches the policy off for everything that later lands in its scope, without anyone deciding that.

#### Testing policies

- **`policy-has-passing-and-failing-fixtures`** · MUST. Each policy MUST have test fixtures with at least one resource it passes and one it fails, checked in CI by the policy engine's test command, such as `kyverno test`.
  *Why:* A policy whose expression is always true passes every manifest and looks the same as one that works. Only a fixture that must fail shows the difference.
- **`policies-check-rendered-manifests`** · MUST. CI MUST run the policies on the output of `helm template` for each values file the chart ships, never on the templates themselves.
  *Why:* Templates are not manifests. A value set only in the production values file can cause the violation, and CI sees it only if it renders that file.

#### Rollout

- **`one-policy-file-for-ci-and-cluster`** · SHOULD. The policy that admission control enforces in a cluster SHOULD be the same file that CI runs, deployed from the same repository.
  *Why:* Two copies drift. CI then passes changes the cluster rejects, or the cluster admits what CI was meant to catch.
- **`new-policies-audit-before-enforce`** · SHOULD. A new policy SHOULD run in the cluster in audit mode, such as Kyverno's `validationActions: [Audit]`, until its reports show no false positives, and only then move to deny.
  *Why:* A policy that blocks on its first day blocks deploys it was never meant to catch. Audit mode shows what it would reject while nothing is blocked. This is the codex's own approved-then-enforced rollout.

### `platform/kubernetes`

#### Layout

- **`k8s-no-server-set-fields`** · MUST. A manifest MUST NOT contain fields the API server sets: status, metadata.uid, metadata.resourceVersion, metadata.creationTimestamp, metadata.generation, or metadata.managedFields.
  *Why:* These fields come from pasting kubectl get -o yaml output. They bury the fields someone chose, and applying a stale resourceVersion fails.

#### Labels

- **`k8s-recommended-labels`** · MUST. Every resource MUST carry the app.kubernetes.io/name and app.kubernetes.io/instance labels.
  *Why:* kubectl -l, dashboards, and cost tools group resources by these labels. Without them, nobody can list what belongs to one app.
- **`k8s-selectors-use-stable-labels`** · MUST. A workload's selector MUST use only labels that stay fixed for the life of the workload, such as app.kubernetes.io/name and app.kubernetes.io/instance. It MUST NOT include a version or chart label.
  *Why:* A Deployment's selector cannot be changed after creation. A selector with a version label makes the next upgrade fail.

#### Images

- **`k8s-no-mutable-image-tags`** · MUST. An image reference MUST NOT use the latest tag or omit the tag.
  *Why:* The image behind latest changes while pods run, so two pods of one Deployment can run different code, and a rollback does not bring back the old code.
- **`k8s-pin-images-by-digest`** · SHOULD. An image that runs in production SHOULD be pinned by digest, as in image@sha256:....
  *Why:* Anyone with push access can move a tag to a new image. A digest always names the same image.

#### Resources and health

- **`k8s-set-requests-and-memory-limit`** · MUST. Every container MUST set cpu and memory requests and a memory limit.
  *Why:* Without requests the scheduler places pods without knowing their size. Without a memory limit, one leaking pod puts the node under memory pressure and gets its neighbors evicted.

#### Security

- **`k8s-restricted-pod-security`** · MUST. Every pod MUST meet the restricted Pod Security Standard: runAsNonRoot: true, allowPrivilegeEscalation: false, capabilities that drop ALL, and a RuntimeDefault seccomp profile.
  *Why:* These settings cost most apps nothing and limit what an attacker can do from inside a container. A namespace that enforces the standard rejects pods without them.
- **`k8s-read-only-root-filesystem`** · SHOULD. A container SHOULD set readOnlyRootFilesystem: true and mount an emptyDir at each path it writes to.
  *Why:* An attacker who gets in cannot drop tools or change the app's files, and the mounts list every place the app writes.
- **`k8s-secrets-by-reference`** · MUST. A manifest committed to a repository MUST NOT contain secret values, including base64 values in a Secret's data. Pods read secrets from a Secret that a secret manager creates in the cluster.
  *Why:* base64 is an encoding, not encryption. Anyone who can read the repository can read the secret.

#### Validation

- **`k8s-validate-against-the-cluster-version`** · MUST. Every manifest MUST pass strict schema validation for the Kubernetes version it deploys to, such as kubeconform -strict -kubernetes-version 1.33.0.
  *Why:* Strict mode rejects misspelled fields and removed API versions in CI, before a deploy fails or silently drops the field.

### `platform/helm`

#### Review and testing

- **`helm-lint-and-validate-every-values-file`** · MUST. helm lint --strict MUST pass for every values file the chart ships, and the rendered output for each one MUST pass strict schema validation.
  *Why:* Each values file renders a different set of resources. A branch that only one environment takes is checked only if that environment's file is rendered.

<!-- codex:end -->
