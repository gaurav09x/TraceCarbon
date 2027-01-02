"""Packaging and discoverability metadata must stay in step with the package."""

import re
import tomllib
from pathlib import Path

from tracecarbon import ENGINE_VERSION, __version__

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/gaurav09x/TraceCarbon"


def _project() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def test_distribution_name_version_and_engine_version():
    project = _project()
    version = project["version"]
    assert project["name"] == "tracecarbon-otel"
    assert version == __version__
    assert f"tracecarbon-core/{version}" == ENGINE_VERSION


def test_project_urls_point_at_the_public_project():
    urls = _project()["urls"]
    assert urls["Repository"] == REPOSITORY
    assert urls["Issues"] == f"{REPOSITORY}/issues"
    assert urls["Changelog"] == f"{REPOSITORY}/blob/main/CHANGELOG.md"
    assert urls["Homepage"] == "https://gaurav09x.github.io/TraceCarbon/"


def test_issue_template_links_stay_in_this_repository():
    config = (ROOT / ".github" / "ISSUE_TEMPLATE" / "config.yml").read_text(encoding="utf-8")
    assert "github.com/tracecarbon/tracecarbon" not in config
    assert f"{REPOSITORY}/security/advisories/new" in config
    assert f"{REPOSITORY}/discussions" in config


def test_landing_page_assets_and_pages_marker_exist():
    docs = ROOT / "docs"
    assert (docs / "index.html").is_file()
    assert (docs / ".nojekyll").is_file()
    html = (docs / "index.html").read_text(encoding="utf-8")
    version = _project()["version"]
    assert f"ghcr.io/gaurav09x/tracecarbon:{version}" in html
    assert f"releases/download/v{version}/tracecarbon_otel-{version}-py3-none-any.whl" in html
    for screenshot in re.findall(r'src="(screenshots/[^"]+)"', html):
        assert (docs / screenshot).is_file(), screenshot


def test_install_docs_point_at_the_live_pypi_project():
    pypi = f"https://pypi.org/project/tracecarbon-otel/{_project()['version']}/"
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    landing = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    release = (ROOT / "docs" / "RELEASE.md").read_text(encoding="utf-8")
    for text in (readme, landing):
        assert pypi in text
        assert "tracecarbon-otel[api,demo]" in text
    assert "pending publisher" in release
    assert "PYPI_PUBLISH_ENABLED" in release


def test_readme_quickstarts_cover_powershell_and_posix_shells():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert ".\\.venv\\Scripts\\python.exe -m pip install" in readme
    assert ".\\.venv\\Scripts\\tracecarbon.exe serve" in readme
    assert ".venv/bin/python -m pip install" in readme
    assert ".venv/bin/tracecarbon serve" in readme
    assert "not executed by the" in readme and "Linux or macOS" in readme
