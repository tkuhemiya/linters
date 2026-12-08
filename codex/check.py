"""Check every codex statement file against the format in README.md.

Run with `python3 codex/check.py`. Exits 1 and lists every problem if any file is wrong.
Run with `--write` to regenerate the rules sections that other documents copy from the codex.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent
SHARED = "shared"
PLATFORM = "platform"
REQUIRED = {"slug", "area", "section", "level", "status", "stages", "text", "why"}
OPTIONAL = {"refines"}
LEVELS = {"MUST", "SHOULD"}
STATUSES = {"approved", "enforced", "retired"}
STAGES = {"design", "implementation", "test", "operations"}
SLUG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
KEYWORD = re.compile(r"\b(MUST|SHOULD)\b")
EXPLAINED_ENTRY = re.compile(r"^### `([^`]+)` · ", re.MULTILINE)
# A document outside the codex copies statements between these markers, so it can be
# read on its own. The opening marker lists the sources: `folder/area` for a whole file,
# or `folder/area:slug,slug` for some of its statements.
GENERATED = re.compile(
    r"(?P<open><!-- codex:begin (?P<sources>[^>]*?) -->\n).*?(?P<close><!-- codex:end -->)",
    re.DOTALL,
)


def check_set(folder: Path, problems: list[str]) -> dict[str, list[str]]:
    """Check one folder's files. Returns each slug's location and refines targets."""
    slugs: dict[str, list[str]] = {}
    for path in sorted(folder.glob("*.jsonl")):
        lines = path.read_text(encoding="utf-8").splitlines()
        for number, line in enumerate(lines, start=1):
            where = f"{folder.name}/{path.name}:{number}"
            try:
                raw: object = json.loads(line)
            except json.JSONDecodeError as err:
                problems.append(f"{where}: not valid JSON ({err.msg})")
                continue
            if not isinstance(raw, dict):
                problems.append(f"{where}: expected a JSON object")
                continue
            fields: dict[str, object] = {str(k): v for k, v in raw.items()}
            keys = set(fields)
            if missing := REQUIRED - keys:
                problems.append(f"{where}: missing {sorted(missing)}")
                continue
            if extra := keys - REQUIRED - OPTIONAL:
                problems.append(f"{where}: unknown fields {sorted(extra)}")
            slug, text, why = fields["slug"], fields["text"], fields["why"]
            if fields["area"] != path.stem:
                problems.append(f"{where}: area {fields['area']!r} != {path.stem!r}")
            level = fields["level"]
            if level not in LEVELS:
                problems.append(f"{where}: level must be one of {sorted(LEVELS)}")
            if fields["status"] not in STATUSES:
                problems.append(f"{where}: status must be one of {sorted(STATUSES)}")
            stages = fields["stages"]
            if not isinstance(stages, list) or not stages or not set(stages) <= STAGES:
                problems.append(
                    f"{where}: stages must be a non-empty subset of {sorted(STAGES)}"
                )
            if not isinstance(text, str) or not isinstance(why, str) or not why:
                problems.append(f"{where}: text and why must be non-empty strings")
                continue
            # One level per statement: blocking applies to MUST, so a mixed
            # statement would make that decision ambiguous.
            used = set(KEYWORD.findall(text))
            if used != {level}:
                problems.append(f"{where}: level {level} but text uses {sorted(used)}")
            refines = fields.get("refines", [])
            if not isinstance(refines, list):
                problems.append(f"{where}: refines must be a list of slugs")
                refines = []
            if not isinstance(slug, str) or not SLUG.fullmatch(slug):
                problems.append(f"{where}: slug {slug!r} is not kebab-case")
            elif slug in slugs:
                problems.append(
                    f"{where}: slug {slug} already used at {slugs[slug][0]}"
                )
            else:
                slugs[slug] = [where, *(str(t) for t in refines)]
    return slugs


def check_explained(
    folder: Path, slugs: dict[str, list[str]], problems: list[str]
) -> None:
    """Require one EXPLAINED.md entry per statement, when the folder has the file."""
    path = folder / "EXPLAINED.md"
    if not path.exists():
        return
    entries = EXPLAINED_ENTRY.findall(path.read_text(encoding="utf-8"))
    where = f"{folder.name}/EXPLAINED.md"
    problems += [f"{where}: no entry for {s}" for s in slugs if s not in entries]
    problems += [
        f"{where}: entry for unknown slug {s}" for s in entries if s not in slugs
    ]
    problems += [
        f"{where}: {s} has more than one entry"
        for s in set(entries)
        if entries.count(s) > 1
    ]


def render_sources(sources: str, problems: list[str], where: str) -> str:
    """Render the statements a codex:begin marker names, as Markdown."""
    blocks: list[str] = []
    for source in sources.split():
        name, _, picked = source.partition(":")
        path = ROOT / f"{name}.jsonl"
        if not path.exists():
            problems.append(f"{where}: codex source {name} does not exist")
            continue
        rows = [
            json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
        ]
        rows = [r for r in rows if r["status"] != "retired"]
        if picked:
            wanted = picked.split(",")
            found = {r["slug"] for r in rows}
            problems += [
                f"{where}: {name} has no statement {s}"
                for s in wanted
                if s not in found
            ]
            rows = [r for r in rows if r["slug"] in wanted]
        lines = [f"### `{name}`"]
        sections = list(dict.fromkeys(r["section"] for r in rows))
        for section in sections:
            lines += ["", f"#### {section}", ""]
            for r in rows:
                if r["section"] == section:
                    lines.append(f"- **`{r['slug']}`** · {r['level']}. {r['text']}")
                    lines.append(f"  *Why:* {r['why']}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


def sync_generated(problems: list[str], *, write: bool) -> None:
    """Regenerate or check the codex sections copied into documents next to the codex."""
    for doc in sorted(ROOT.parent.glob("*/*.md")):
        if doc.parent == ROOT:
            continue
        text = doc.read_text(encoding="utf-8")
        where = str(doc.relative_to(ROOT.parent))
        new = GENERATED.sub(
            lambda m: (
                m["open"]
                + "\n"
                + render_sources(m["sources"], problems, where)
                + "\n"
                + m["close"]
            ),
            text,
        )
        if new == text:
            continue
        if write:
            doc.write_text(new, encoding="utf-8")
            sys.stdout.write(f"rewrote the codex section in {where}\n")
        else:
            problems.append(
                f"{where}: codex section is out of date; run python3 codex/check.py --write"
            )


def main() -> int:
    write = sys.argv[1:] == ["--write"]
    problems = [
        f"{p.name}: statement files belong in a folder, not the codex root"
        for p in ROOT.glob("*.jsonl")
    ]
    folders = sorted(p for p in ROOT.iterdir() if p.is_dir() and any(p.glob("*.jsonl")))
    sets = {folder.name: check_set(folder, problems) for folder in folders}
    shared = sets.get(SHARED, {})
    for name, slugs in sets.items():
        for slug, (where, *refines) in slugs.items():
            if name != SHARED and slug in shared:
                problems.append(f"{where}: slug {slug} is already a shared statement")
            problems += [
                f"{where}: refines unknown slug {t}"
                for t in refines
                if t not in slugs and t not in shared
            ]
    for folder in folders:
        check_explained(folder, sets[folder.name], problems)
    # Rendering reads the statement files again, so it runs only once they are valid.
    if not problems:
        sync_generated(problems, write=write)
    for problem in problems:
        sys.stderr.write(problem + "\n")
    for name, slugs in sets.items():
        sys.stdout.write(f"{name}: {len(slugs)} statements\n")

    # A slug in one language and not another is either a trap that only one
    # language has, or a gap. Print them so each one is a visible decision.
    languages = {n: set(s) for n, s in sets.items() if n not in {SHARED, PLATFORM}}
    for name, slugs in languages.items():
        others = set().union(*(s for n, s in languages.items() if n != name))
        if only := sorted(slugs - others):
            sys.stdout.write(f"only in {name}: {', '.join(only)}\n")
    sys.stdout.write(f"{len(problems)} problems\n")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
