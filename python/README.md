# Python

Ruff lints and formats. ty type-checks. Both are already installed with uv.

[STANDARD.md](STANDARD.md) says what code should look like under these settings, and which of its rules the settings enforce.

These two files are the fallback for a directory that has no setup of its own. Ruff keeps its defaults and adds the rules in `ruff.toml`. ty keeps its defaults and enables `missing-type-argument`.

Link them once. Run this again if the repo moves, because the old links stop working without any error:

```sh
ln -sfn /Users/themiya/linters/python/ruff.toml ~/.config/ruff/ruff.toml
ln -sfn /Users/themiya/linters/python/ty.toml ~/.config/ty/ty.toml
```

Then, in any directory:

```sh
ruff check .
ruff format .
ty check
```

`ruff format` writes. `ruff format --check` only reports.

Run them from the project root. With this fallback, ruff takes the working directory as the root for first-party imports, so running from a parent directory changes how `I` sorts them.

If the directory (or a parent) has its own config, that config is what runs.

Ruff looks for `ruff.toml`, `.ruff.toml`, or a `[tool.ruff]` table. The nearest one replaces this file entirely. A project that only sets a line length does not keep rules added here later. To keep them, that project can set `extend = "~/.config/ruff/ruff.toml"`.

ty looks for `ty.toml`, or a `[tool.ty]` table. A `pyproject.toml` with no `[tool.ty]` table adds no ty settings, but ty still treats its directory as the project root, takes the Python version from its `requires-python`, and finds the `.venv` there. Project settings merge over this file, and the project value wins.

Ruff's defaults stay in force: `E4`, `E7`, `E9`, and `F`. Format is Black-compatible at 88 columns. `target-version` is `py310` unless the project's `requires-python` says otherwise. `UP` follows that version, so it will not suggest syntax from a newer Python than the project declares.
