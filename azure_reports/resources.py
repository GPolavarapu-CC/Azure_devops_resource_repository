"""Azure Resource Graph inventory and Activity Log report collection."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from urllib.parse import quote

from .azure_client import ARM, ARM_SCOPE, AzureClient

ACTIVITY_LOG_RETENTION_DAYS = 90


def event_value(value: Any) -> str:
    """Normalize Activity Log fields that may be plain strings or value objects."""
    if isinstance(value, dict):
        return str(value.get("value", ""))
    return "" if value is None else str(value)


def collect_resource_inventory(
    client: AzureClient, subscription_ids: list[str]
) -> list[dict[str, Any]]:
    """Return the current resource inventory across the selected subscriptions."""
    if not subscription_ids:
        return []

    query = (
        "Resources | project id, name, type, resourceGroup, subscriptionId, "
        "location, kind, managedBy, tags | order by id asc"
    )
    resources: list[dict[str, Any]] = []
    skip_token: str | None = None
    while True:
        options: dict[str, Any] = {"$top": 1000}
        if skip_token:
            options["$skipToken"] = skip_token
        result = client.request_json(
            "POST",
            f"{ARM}/providers/Microsoft.ResourceGraph/resources",
            ARM_SCOPE,
            params={"api-version": "2022-10-01"},
            payload={"subscriptions": subscription_ids, "query": query, "options": options},
        )
        resources.extend(result.get("data", []))
        skip_token = result.get("$skipToken")
        if not skip_token:
            break
    return resources


def collect_resource_write_activity(
    client: AzureClient,
    subscription_id: str,
    start_date: date,
    end_date: date,
) -> list[dict[str, Any]]:
    """Return successful administrative write events within Azure's retained window."""
    now = datetime.now(timezone.utc)
    requested_start = datetime.combine(start_date, time.min, timezone.utc)
    requested_end = datetime.combine(end_date, time.max, timezone.utc)
    activity_start = max(
        requested_start,
        now - timedelta(days=ACTIVITY_LOG_RETENTION_DAYS),
    )
    activity_end = min(requested_end, now)
    if activity_start > activity_end:
        return []

    scope = quote(f"/subscriptions/{subscription_id}", safe="/")
    url = f"{ARM}{scope}/providers/microsoft.insights/eventtypes/management/values"
    params: dict[str, Any] | None = {
        "api-version": "2015-04-01",
        "$filter": (
            f"eventTimestamp ge '{activity_start.isoformat()}' and "
            f"eventTimestamp le '{activity_end.isoformat()}' and category eq 'Administrative'"
        ),
    }
    events: list[dict[str, Any]] = []
    while url:
        result = client.request_json("GET", url, ARM_SCOPE, params=params)
        events.extend(result.get("value", []))
        url = result.get("nextLink", "")
        params = None  # The nextLink already contains its query parameters.

    write_events = []
    for event in events:
        operation = event_value(event.get("operationName"))
        status = event_value(event.get("status"))
        if not operation.casefold().endswith("/write"):
            continue
        if status.casefold() not in {"succeeded", "success"}:
            continue

        write_events.append(
            {
                "subscription_id": subscription_id,
                "event_timestamp": event.get("eventTimestamp", ""),
                "caller": event.get("caller", ""),
                "operation": operation,
                "status": status,
                "resource_id": event.get("resourceId", ""),
                "resource_group": event.get("resourceGroupName", ""),
                "correlation_id": event.get("correlationId", ""),
                "caller_claims": event.get("claims") or {},
            }
        )
    return write_events
