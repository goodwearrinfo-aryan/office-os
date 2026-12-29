"""Demo workspace for Office OS agency."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

_BUSINESS_NAME = "Kirana General Store"
_OFFERINGS = [
    "accounting close",
    "GST check",
    "WhatsApp orders",
    "pipelines",
]


def get_business_name() -> str:
    """Return the sample business name."""
    return _BUSINESS_NAME


def list_offerings() -> list[str]:
    """Return the names of the four offerings."""
    return list(_OFFERINGS)


def build(dest: Path) -> None:
    """Fill dest with a throwaway business and one sample report per offering."""
    dest.mkdir(parents=True, exist_ok=True)

    # Business name file
    (dest / "business.txt").write_text(_BUSINESS_NAME)

    # One sample report per offering
    for offering in _OFFERINGS:
        report_path = dest / f"{offering.replace(' ', '_')}.json"
        data = _sample_report_data(offering)
        report_path.write_text(json.dumps(data, indent=2))


def get_report(offering: str, dest: Path) -> dict:
    """Return the sample report dict for an offering from dest folder."""
    report_path = dest / f"{offering.replace(' ', '_')}.json"
    return json.loads(report_path.read_text())


def _sample_report_data(offering: str) -> dict:
    """Build a minimal sample report dict for a given offering."""
    return {
        "sample": True,
        "offering": offering,
        "generated": date.today().isoformat(),
        "data": {
            offering: {
                "total": 0,
                "count": 0,
            }
        },
    }
