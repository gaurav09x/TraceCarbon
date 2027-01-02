"""Catch broken relative documentation links before readers or contributors do."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)")


def _markdown_files() -> list[Path]:
    return sorted(ROOT.glob("*.md")) + sorted((ROOT / "docs").glob("*.md"))


def test_relative_markdown_links_resolve():
    broken: list[str] = []
    for path in _markdown_files():
        text = path.read_text(encoding="utf-8")
        for target in LINK.findall(text):
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            relative = target.split("#", 1)[0]
            if not relative:
                continue
            if not (path.parent / relative).exists():
                broken.append(f"{path.relative_to(ROOT)} -> {target}")
    assert not broken, "Broken relative links:\n" + "\n".join(broken)


def test_documented_screenshots_exist():
    # Also catch HTML images, reference definitions and paths shown in prose.
    screenshot = re.compile(r"""docs/screenshots/[^"'<>\s)]+?\.png\b""")
    missing: list[str] = []
    for path in [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]:
        text = path.read_text(encoding="utf-8")
        for target in sorted(set(screenshot.findall(text))):
            if not (ROOT / target).is_file():
                missing.append(f"{path.relative_to(ROOT)} -> {target}")
    assert not missing, "Missing screenshots:\n" + "\n".join(missing)


def test_released_version_matches_readme_and_changelog():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    version = project["project"]["version"]

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    status = re.search(r"Status: v([0-9][^ *]*) alpha\.", readme)
    assert status, "README is missing the 'Status: vX.Y.Z alpha.' line"
    assert status.group(1) == version, (
        f"README status version {status.group(1)} does not match pyproject.toml version {version}"
    )
    pins = set(re.findall(r"tracecarbon-otel\[[^\]]+\]==([0-9][^\"'\s`]*)", readme))
    assert pins == {version}, f"README install pins {sorted(pins)} do not match version {version}"

    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert re.search(rf"^## \[{re.escape(version)}\] - \d{{4}}-\d{{2}}-\d{{2}}$", changelog, re.M), (
        f"CHANGELOG.md has no dated [{version}] section"
    )


def test_operator_guides_show_the_online_backup_command():
    for filename in ("SECURITY.md", "RETENTION.md"):
        text = (ROOT / "docs" / filename).read_text(encoding="utf-8")
        assert re.search(r"^\s*tracecarbon backup \S+ --db \S+\s*$", text, re.M), (
            f"{filename} is missing a tracecarbon backup example with an explicit database path"
        )
