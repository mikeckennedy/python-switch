#!/usr/bin/env python3
"""Build the docs with Great Docs and mirror the static site into the committed docs/ folder.

The docs sources (great-docs.yml, user_guide/) live in docs-source/. The build output in
docs-source/_site/ is ephemeral (regenerated every build and gitignored).
The mirrored repo-root docs/ folder is what gets committed and served by nginx at
https://mkennedy.codes/docs/python-switch/.

Run it with a GitHub token. Without one the anonymous API rate limit can silently cost the site
its version badge::

    GH_TOKEN=$(gh auth token) python3 scripts/build_docs.py
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from postprocess_site import append_llms_user_guide, rewrite_version_badges, version_badge

REPO_ROOT = Path(__file__).resolve().parent.parent  # pyproject.toml lives here
SITE = REPO_ROOT / 'docs-source' / '_site'
DEST = REPO_ROOT / 'docs'
CHANGELOG = REPO_ROOT / 'CHANGELOG.md'  # hand-maintained, single source of truth
CHANGELOG_SECTION = REPO_ROOT / 'docs-source' / 'changelog'  # great-docs "Changelog" section (gitignored, staged here)


def stage_changelog() -> None:
    """Render the repo-root CHANGELOG.md into the great-docs "Changelog" section.

    Great Docs has no "source the changelog from a file" option — its built-in
    changelog is generated from GitHub Releases (disabled in docs-source/great-docs.yml).
    So we treat CHANGELOG.md as the single source of truth and stage it into a
    one-page section (docs-source/changelog/index.qmd) on every build. The leading "# Changelog"
    H1 is dropped in favor of a real page title + a version-level table of contents.
    """
    if not CHANGELOG.is_file():
        print(f'CHANGELOG.md not found at {CHANGELOG}, skipping changelog section', file=sys.stderr)
        return

    body = CHANGELOG.read_text(encoding='utf-8')
    lines = body.splitlines()
    if lines and lines[0].lstrip().startswith('# '):  # drop the top-level "# Changelog" heading
        lines = lines[1:]
    body = '\n'.join(lines).lstrip('\n')

    front_matter = '---\ntitle: "Changelog"\ntoc: true\ntoc-depth: 2\n---\n\n'
    CHANGELOG_SECTION.mkdir(parents=True, exist_ok=True)
    (CHANGELOG_SECTION / 'index.qmd').write_text(front_matter + body, encoding='utf-8')
    print(f'Staged CHANGELOG.md -> {CHANGELOG_SECTION / "index.qmd"}')


def main() -> int:
    stage_changelog()

    # Always build with the *latest* Great Docs release, not whatever the project venv
    # happens to pin: a stale copy silently drops/changes generated files under docs/.
    # `--with-editable` installs switchlang alongside it so `dynamic: true` introspection
    # works.
    cmd = [
        'uvx',
        '--python',
        '3.14',
        '--from',
        'great-docs@latest',
        '--with-editable',
        str(REPO_ROOT),
        'great-docs',
        'build',
        '--config',
        'docs-source/great-docs.yml',
    ]
    if subprocess.run(cmd, cwd=REPO_ROOT).returncode != 0:
        return 1

    if not SITE.is_dir():
        print(f'build output missing: {SITE}', file=sys.stderr)
        return 1

    # Full replace so deleted pages don't linger in the committed site.
    if DEST.exists():
        shutil.rmtree(DEST)
    shutil.copytree(SITE, DEST)

    file_count = sum(1 for p in DEST.rglob('*') if p.is_file())
    print(f'Mirrored -> {DEST} ({file_count} files)')

    # Great Docs derives the navbar version badge from the latest GitHub Release, which
    # doesn't exist yet when we build for a new version. Rewrite it from pyproject.toml
    # + CHANGELOG.md (see postprocess_site.py for the full story).
    badge = version_badge()
    count = rewrite_version_badges(DEST, badge)
    print(f'Rewrote {count} version badge(s) -> {badge}')
    if count == 0:
        print('WARNING: no version badges found in the built site (badge markup changed?)', file=sys.stderr)

    # Great Docs writes llms.txt before the User Guide exists; list the guide pages there too.
    if append_llms_user_guide(DEST):
        print('llms.txt: appended User Guide and skill links')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
