# Agent guide: switchlang (python-switch)

Guidance for AI agents working in this repository. `GEMINI.md` and `AGENTS.md`
are symlinks to this file — edit this one.

## What this is

`switchlang` adds an explicit **switch statement to Python without changing the
language**. It is implemented as a context manager: you open a `with switch(value)`
block, register cases as method calls, and read the matched case's return value
from `s.result`. The whole library is ~200 lines with **zero runtime dependencies**.

- **Repo name** is `python-switch`; the **PyPI / import name** is `switchlang`.
  Don't confuse the two — `import switchlang`, `pip install switchlang`.
- The package ships type hints and a `py.typed` marker (PEP 561). It is
  `Typing :: Typed`.
- **The default git branch is `master`, not `main`.** Several tools (and
  `docs-source/great-docs.yml`) hard-code this.

## Repository layout

| Path | What it is |
|------|------------|
| [switchlang/__init__.py](switchlang/__init__.py) | Public package: re-exports `switch` and `closed_range`, sets `__version__`/`__author__`/`__all__`. |
| [switchlang/__switchlang_impl.py](switchlang/__switchlang_impl.py) | **The entire implementation** — `switch` class and `closed_range()`. Make code changes here. |
| [switchlang/py.typed](switchlang/py.typed) | PEP 561 marker so type checkers read our hints. |
| [tests/test_core.py](tests/test_core.py) | The whole test suite (30 `unittest`-style tests). |
| [docs-source/user_guide/](docs-source/user_guide/) | The **User Guide**: hand-written Quarto `.qmd` pages (page order set under `user_guide:` in `great-docs.yml` beside it). Their ```` ```{python} ```` cells are **executed at build time** on every build (Quarto's freeze cache is disabled via `freeze: false` there), so examples show real output and a behavior change breaks the build rather than going stale. |
| [pyproject.toml](pyproject.toml) | Packaging (hatchling), metadata, version, `[dev]` extra. |
| [ruff.toml](ruff.toml) | Lint + format config. |
| [docs-source/great-docs.yml](docs-source/great-docs.yml) | Docs site config (Great Docs / Quarto). |
| [scripts/build_docs.py](scripts/build_docs.py) | Builds docs and mirrors them into `docs/`. |
| [scripts/postprocess_site.py](scripts/postprocess_site.py) | Post-build fix-ups on `docs/`: rewrites the navbar version badge from `pyproject.toml` + `CHANGELOG.md`, and appends the User Guide pages to `llms.txt` (Great Docs lists only the API reference there). |
| [scripts/serve_docs.py](scripts/serve_docs.py) | Local preview that mimics the nginx subpath. |
| [docs/](docs/) | **Generated** static site (committed, served at `mkennedy.codes/docs/python-switch`). Do not hand-edit. |
| [README.md](README.md) | The narrative/marketing docs and rationale. Keep in sync with behavior. |

Generated / ignored artifacts you should not edit or commit by hand: `docs/`
(regenerate it), `docs-source/_quarto/`, `docs-source/_site/` and
`docs-source/changelog/` (ephemeral build output, gitignored), `dist/`,
`*.egg-info/`, `venv/`.

## The public API and its semantics

Only two names are public (`switchlang.__all__`): **`switch`** and **`closed_range`**.

```python
from switchlang import switch, closed_range

with switch(value) as s:
    s.case('a', process_a)  # key == value -> run process_a
    s.case(['v', 'b'], view_bookings)  # list key: each item is a case
    s.case(range(1, 6), handler)  # range key: each item is a case
    s.case(closed_range(1, 5), handler)  # inclusive range: 1,2,3,4,5
    s.case(2, do_two, fallthrough=True)  # opt into running the next case too
    s.default(unknown_command)  # runs if nothing else matched
print(s.result)  # return value of the executed case
```

Behaviors that are easy to get wrong — preserve all of these (they are pinned by tests):

- **Cases run on block exit, not at registration.** `case()`/`default()` only
  *register*; the matched function(s) execute in `__exit__`. So `s.result` is only
  valid *after* the `with` block. Reading it inside the block raises.
- **Matching is equality-based** (`key == value`). Keys are also stored in a `set`,
  so case keys must be **hashable**. Any hashable value works as a key, including
  `None` and arbitrary objects.
- **`default()` is just a case** keyed on a private sentinel, and **ordering is not
  enforced**: a default registered *before* a matching case will also run. **Always
  register `default()` last.**
- **`result` uses identity, not equality, against its "no result" sentinel.** A
  computed result with a permissive `__eq__` (e.g. a NumPy array) must not be
  mistaken for "nothing computed." `None` is a valid computed result and is
  distinct from "not computed."
- **`case()` returns `bool`** — `True` if the case (or any item of a list/range
  key) matched.
- **Fall-through is opt-in** per case via `fallthrough=True`; the next registered
  case then runs whether or not its key matches, and so on until a case without
  fall-through. When falling through, `result` is the **last** function executed.
  The `fallthrough=None` value is **reserved for internal recursion** (list/range
  expansion) and must not be used by callers.
- **`closed_range(start, stop, step=1)`** is inclusive on **both** ends and never
  overshoots `stop`: `closed_range(1, 5)` -> `1,2,3,4,5`; `closed_range(1, 6, 2)`
  -> `1,3,5`; `closed_range(1, 7, 2)` -> `1,3,5,7`. Note adjacent closed ranges
  **overlap** (`closed_range(1,5)` and `closed_range(5,9)` both contain 5) and will
  raise a duplicate-case error.

Validation (all raise on registration/exit):

- Duplicate case key -> `ValueError`.
- `func` that is `None` or not callable -> `ValueError`.
- Empty list/range key (`[]`) -> `ValueError` (it could never match).
- `closed_range` with `start >= stop` or `step < 1` -> `ValueError`.
- No case matched **and** no `default()` registered -> `Exception` on block exit.
- An **exception raised inside the `with` block** propagates and aborts the switch:
  `__exit__` re-raises it before any case actions run, so **no case actions run**.
  This holds for any exception (the guard is `if exc_val is not None:`, so an
  exception whose `__bool__` is falsy still aborts — see *Implementation notes*).

## Implementation notes (don't refactor naively)

- The implementation lives in a deliberately **private module**,
  `__switchlang_impl.py` (leading dunder); `__init__.py` re-exports `switch` and
  `closed_range`. Import via the package (`from switchlang import ...`), never the
  impl module directly.
- The `switch` class's `__no_result` and `__default` are **name-mangled class
  attributes** assigned `uuid.uuid4()` at class-load time (mangled to
  `_switch__no_result` / `_switch__default`) — unique, opaque sentinels. Don't
  rename the class or hoist these to module level, and **keep the `result` check
  identity-based** (`is`, not `==`); that identity check is what stops a result with
  a permissive `__eq__` (e.g. a NumPy array) from being read as "no result."
- `__exit__` guards exception re-raise with `if exc_val is not None:` — an identity
  check, **not** truthiness. This is deliberate (fixed in #15): testing
  `if exc_val:` would invoke the exception's `__bool__`/`__len__`, so a falsy
  exception would slip past and let the matched case run. Keep it `is not None`.

## Development workflow

There is a **local, gitignored** uv-managed `venv/` — it is **not** in the repo, so
on a fresh checkout it is absent (and even on the maintainer's machine its symlinks may
be broken). **Never rely on `venv/bin/python` existing**; use `uv run`, which provisions
the environment on demand. Note that the tracked [.vscode/tasks.json](.vscode/tasks.json)
and [.vscode/launch.json](.vscode/launch.json) (Build Docs) hard-code
`venv/bin/python`, so that IDE config only works once such a
venv exists at that path — prefer `uv run` from the CLI.

```bash
# Run the test suite — fast path, no extra deps (tests are unittest-based):
uv run python -m unittest discover -s tests

# Or with pytest + the full dev environment (adds what the guide's cells need to run):
uv run --extra dev pytest -q

# Lint and format (config in ruff.toml):
uvx ruff check .
uvx ruff format .
```

Coding constraints — match the existing style:

- **Python 3.9+** is supported (classifiers go through 3.15). **Do not use syntax
  that breaks 3.9.** The impl uses `from __future__ import annotations` so it can
  write modern annotation syntax (`set[Any]`, `X | None`) while still importing on
  3.9. Ruff's `target-version` is pinned to `py39` to enforce this.
- Ruff config: **line length 120**, **single-quoted** strings, import sorting on
  (`I`), error/pyflakes rules (`E`, `F`), McCabe max complexity **10**.
- Keep the public API fully type-hinted (the package is `py.typed`). Note **no static
  type checker is wired into the project** — ruff only does lint/format/import-sort
  (`E`/`F`/`I`). Validate hints ad hoc if you want, e.g. `uvx mypy switchlang` or
  `uvx ty check switchlang`; there is no CI gate for types.
- When you change behavior, update **all four** places that document it:
  the **docstrings** in `__switchlang_impl.py` (source of the API reference),
  the **README**, the **User Guide** pages in `docs-source/user_guide/`, and the **tests**. Then
  rebuild the docs; the guide's executed code cells will fail the build if a page's
  example no longer behaves as written.
- **Docs voice.** The README and User Guide are deliberately written with a narrative,
  engaging tone (a story about one small command-line app, the "spot the bug" device,
  the C fall-through folklore). Keep that voice when editing them, but every technical
  claim must stay exact and pinned by a test or an executed cell. Docstrings stay
  plain reference prose.

## Versioning and release

- The version of record is `[project].version` in [pyproject.toml](pyproject.toml)
  (currently `0.1.3`). `__version__` is read at runtime from installed package
  metadata via `importlib.metadata`, falling back to `'0.0.0'` when not installed.
  Because it reflects *installed* metadata, after a bump you must reinstall
  (`uv pip install -e .`) before `__version__` or the introspected docs show the new
  number. `uv.lock` is gitignored, so there is no committed lockfile.
  - **Gotcha:** a stale `switchlang.egg-info/` in the repo root (left by an old
    `setup.py`-era build) shadows the venv's `*.dist-info` on `sys.path` and makes
    `importlib.metadata` report an old version no matter what you reinstall. If
    `__version__` looks wrong, `rm -rf switchlang.egg-info` (it's gitignored).
- To cut a release: bump `[project].version`, rename `## [Unreleased]` in
  `CHANGELOG.md` to `## [X.Y.Z] - <date>` (add a fresh empty `[Unreleased]` and a
  new compare-link line in the footer), reinstall, then rebuild docs. The docs
  **version badge** is rewritten by `scripts/postprocess_site.py` from
  `[project].version` plus the matching dated `## [X.Y.Z] - YYYY-MM-DD` heading in
  `CHANGELOG.md`, so date the changelog heading *before* building. (Great Docs itself
  sources the badge from the latest **GitHub Release**, not PyPI, which is why an
  un-patched build shows the previous version until you release and rebuild.)
- Build backend is **hatchling**; the wheel packages the `switchlang/` directory.
- The changelog is **hand-maintained** in the repo-root [CHANGELOG.md](CHANGELOG.md)
  ([Keep a Changelog](https://keepachangelog.com/) format). Record every
  user-facing change there under the `## [Unreleased]` heading; on release, rename
  that heading to the new version. The docs site renders this file —
  `scripts/build_docs.py` stages `CHANGELOG.md` into `docs-source/changelog/index.qmd`
  before each build (configured in `docs-source/great-docs.yml`), so the generated `docs/changelog/`
  output is **not** a source you edit.

## Documentation pipeline

Docs are built with **Great Docs** (Quarto) and **dynamically introspect** the
installed package, so the docstrings in `__switchlang_impl.py` are the real source
of the API reference. The flow:

1. `scripts/build_docs.py` builds `docs-source/` with the latest Great Docs release,
   through `uvx --with-editable .` (never one from the venv; output -> `docs-source/_site`,
   which is ephemeral/gitignored), **mirrors it into the committed `docs/`
   folder** (full replace, so deleted pages don't linger), then runs the
   `scripts/postprocess_site.py` fix-ups on `docs/` (version badge; see above). It
   prints the badge replacement count — **0 after a Great Docs upgrade means the badge
   markup changed** and the regex in `postprocess_site.py` needs updating.
2. `scripts/serve_docs.py` serves `docs/` locally on port **8099** under the
   `/docs/python-switch` subpath to mirror production nginx and catch
   absolute-path asset bugs.
3. Production serves the committed `docs/` at `https://mkennedy.codes/docs/python-switch/`.

Quarto runs the User Guide's cells on `venv/bin/python` when that exists, so the venv needs
`ipykernel`, `nbclient` and `pyyaml` (they are in the `[dev]` extra).

`docs-source/great-docs.yml` has documented gotchas (subpath `site_url` needs a trailing
slash; SEO `canonical.base_url` must be set explicitly or the sitemap points at
the wrong domain; `mcp.enabled` is disabled; `source.branch` is `master`). The
generated site also includes agent-skill descriptors under
[docs/.well-known/](docs/.well-known/) and `llms.txt`/`llms-full.txt` — these are
**build output** (produced from the docstrings and `docs-source/`), so edit the
sources and rebuild rather than hand-editing them.

## Quick checklist for a typical change

1. Edit [switchlang/__switchlang_impl.py](switchlang/__switchlang_impl.py).
2. Update/extend [tests/test_core.py](tests/test_core.py) and run
   `uv run python -m unittest discover -s tests`.
3. Keep docstrings, [README.md](README.md) and the [docs-source/user_guide/](docs-source/user_guide/) pages in sync with the new behavior.
4. Add a `## [Unreleased]` entry to [CHANGELOG.md](CHANGELOG.md) for any user-facing change.
5. `uvx ruff format . && uvx ruff check .`
6. If docs-visible, rebuild: `GH_TOKEN=$(gh auth token) uv run --extra dev python scripts/build_docs.py`.
7. Bump `[project].version` in [pyproject.toml](pyproject.toml) if releasing.
