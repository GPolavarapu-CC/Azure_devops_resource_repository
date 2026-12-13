"""CSV serialization and activity aggregation helpers."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Any


def csv_value(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return value


def write_csv(
    path: Path,
    rows: list[dict[str, Any]],
    preferred: list[str] | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    columns = list(preferred or [])
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: csv_value(value) for key, value in row.items()})


def summarize_activity(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"write_event_count": 0, "resources": set(), "operations": set(), "timestamps": []}
    )
    for event in events:
        caller = event.get("caller") or "(unknown)"
        summary = grouped[caller]
        summary["write_event_count"] += 1
        if event.get("resource_id"):
            summary["resources"].add(event["resource_id"])
        if event.get("operation"):
            summary["operations"].add(event["operation"])
        if event.get("event_timestamp"):
            summary["timestamps"].append(event["event_timestamp"])

    return [
        {
            "caller": caller,
            "write_event_count": summary["write_event_count"],
            "distinct_resource_count": len(summary["resources"]),
            "operations": sorted(summary["operations"]),
            "first_event_utc": min(summary["timestamps"], default=""),
            "last_event_utc": max(summary["timestamps"], default=""),
        }
        for caller, summary in sorted(grouped.items())
    ]
