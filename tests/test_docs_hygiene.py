"""Catch broken relative documentation links before readers or contributors do."""

import re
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
