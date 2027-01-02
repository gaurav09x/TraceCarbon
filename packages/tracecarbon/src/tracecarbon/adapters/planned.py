"""Register integrations that are identified but not implemented in this release."""

from __future__ import annotations

from .base import AdapterInfo, register


def _planned(
    *,
    id: str,
    name: str,
    source: str,
    source_version: str,
    license_name: str,
    capabilities: list[str],
    limitations: list[str],
    required_permissions: list[str],
    documentation_url: str,
) -> None:
    register(
        AdapterInfo(
            id=id,
            name=name,
            kind="planned",
            status="planned",
            source=source,
            source_version_checked=source_version,
            license=license_name,
            capabilities=capabilities,
            limitations=limitations,
            required_permissions=required_permissions,
            sample_command=None,
            documentation_url=documentation_url,
        )
    )


_planned(
    id="spanergy",
    name="Spanergy post-processing",
    source="Spanergy research artifact (CCGrid 2026)",
    source_version="arXiv:2607.24902 (checked 2026-12-27)",
    license_name="See artifact (Zenodo record 18677258)",
    capabilities=[
        "Research prior art for the concurrent-equal-share allocation implemented here",
        "Planned: optional import of Spanergy-enriched span attributes for comparison",
    ],
    limitations=[
        "Not integrated. Spanergy is a research pipeline that pairs Scaphandre power series with exported traces; "
        "TraceCarbon implements the same equal-share sweep directly and documents it as a policy, not a measurement.",
    ],
    required_permissions=["None currently; no integration is shipped."],
    documentation_url="https://arxiv.org/abs/2607.24902",
)
