"""Azure Cost Management report collection."""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from typing import Any
from urllib.parse import quote

from .azure_client import ARM, ARM_SCOPE, AzureClient


def collect_billing_costs(
    client: AzureClient,
    subscription_id: str,
    start: date,
    end: date,
) -> list[dict[str, Any]]:
    """Return daily actual costs grouped by resource for one subscription."""
    scope = quote(f"/subscriptions/{subscription_id}", safe="/")
    result = client.request_json(
        "POST",
        f"{ARM}{scope}/providers/Microsoft.CostManagement/query",
        ARM_SCOPE,
        params={"api-version": "2023-03-01"},
        payload={
            "type": "ActualCost",
            "timeframe": "Custom",
            "timePeriod": {
                "from": datetime.combine(start, time.min, timezone.utc).isoformat(),
                "to": datetime.combine(end, time.max, timezone.utc).isoformat(),
            },
            "dataset": {
                "granularity": "Daily",
                "aggregation": {"totalCost": {"name": "PreTaxCost", "function": "Sum"}},
                "grouping": [{"type": "Dimension", "name": "ResourceId"}],
            },
        },
    )
    properties = result.get("properties", {})
    columns = [column.get("name", "") for column in properties.get("columns", [])]
    rows = []
    for values in properties.get("rows", []):
        row = dict(zip(columns, values))
        row["subscription_id"] = subscription_id
        rows.append(row)
    return rows
