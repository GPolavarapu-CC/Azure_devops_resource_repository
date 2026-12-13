"""Export Azure costs, resources, resource write activity, and Entra users to CSV."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests
from azure.identity import DefaultAzureCredential
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ARM = "https://management.azure.com"
GRAPH = "https://graph.microsoft.com/v1.0"
ARM_SCOPE = "https://management.azure.com/.default"
GRAPH_SCOPE = "https://graph.microsoft.com/.default"
ACTIVITY_LOG_RETENTION_DAYS = 90


class AzureReporter:
    def __init__(self, credential: DefaultAzureCredential) -> None:
        self.credential = credential
        self.session = requests.Session()
        retries = Retry(
            total=4,
            backoff_factor=1,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset(("GET", "POST")),
            respect_retry_after_header=True,
        )
        self.session.mount("https://", HTTPAdapter(max_retries=retries))
        self.errors: list[dict[str, str]] = []

    def request_json(
        self,
        method: str,
        url: str,
        scope: str,
        *,
        params: dict[str, Any] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        token = self.credential.get_token(scope).token
        response = self.session.request(
            method,
            url,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            params=params,
            json=payload,
            timeout=90,
        )
        response.raise_for_status()
        return response.json()

    def record_error(self, report: str, message: str, subscription_id: str = "") -> None:
        self.errors.append(
            {
                "report": report,
                "subscription_id": subscription_id,
                "error": message,
                "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
            }
        )

    def list_subscriptions(self) -> list[dict[str, Any]]:
        result = self.request_json(
            "GET",
            f"{ARM}/subscriptions",
            ARM_SCOPE,
            params={"api-version": "2022-12-01"},
        )
        return result.get("value", [])

    def query_costs(self, subscription_id: str, start: date, end: date) -> list[dict[str, Any]]:
        scope = quote(f"/subscriptions/{subscription_id}", safe="/")
        result = self.request_json(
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

    def query_resources(self, subscription_ids: list[str]) -> list[dict[str, Any]]:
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
            result = self.request_json(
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

    def query_activity(
        self, subscription_id: str, start: datetime, end: datetime
    ) -> list[dict[str, Any]]:
        scope = quote(f"/subscriptions/{subscription_id}", safe="/")
        url = f"{ARM}{scope}/providers/microsoft.insights/eventtypes/management/values"
        params: dict[str, Any] = {
            "api-version": "2015-04-01",
            "$filter": (
                f"eventTimestamp ge '{start.isoformat()}' and "
                f"eventTimestamp le '{end.isoformat()}' and category eq 'Administrative'"
            ),
        }
        events: list[dict[str, Any]] = []
        while url:
            result = self.request_json("GET", url, ARM_SCOPE, params=params)
            events.extend(result.get("value", []))
            url = result.get("nextLink", "")
            params = None  # nextLink already contains its query parameters
        return events

    def list_users(self) -> list[dict[str, Any]]:
        url = f"{GRAPH}/users"
        params: dict[str, Any] | None = {
            "$select": (
                "id,displayName,userPrincipalName,mail,accountEnabled,userType,"
                "createdDateTime,department,jobTitle"
            ),
            "$top": "999",
        }
        users: list[dict[str, Any]] = []
        while url:
            result = self.request_json("GET", url, GRAPH_SCOPE, params=params)
            users.extend(result.get("value", []))
            url = result.get("@odata.nextLink", "")
            params = None
        return users


def event_value(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("value", ""))
    return "" if value is None else str(value)


def csv_value(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return value


def write_csv(path: Path, rows: list[dict[str, Any]], preferred: list[str] | None = None) -> None:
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


def parse_args() -> argparse.Namespace:
    today = date.today()
    parser = argparse.ArgumentParser(
        description="Export Azure costs, resource inventory, resource write events, and Entra users."
    )
    parser.add_argument("--start-date", type=date.fromisoformat, default=today - timedelta(days=365))
    parser.add_argument("--end-date", type=date.fromisoformat, default=today)
    parser.add_argument("--output-dir", type=Path, default=Path("azure-report"))
    parser.add_argument(
        "--subscriptions",
        help="Optional comma-separated subscription IDs; by default, use all accessible subscriptions.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.start_date > args.end_date:
        print("Error: --start-date must be on or before --end-date.", file=sys.stderr)
        return 2

    try:
        credential = DefaultAzureCredential()
        reporter = AzureReporter(credential)
        subscriptions = reporter.list_subscriptions()
    except Exception as exc:
        print(f"Azure sign-in or subscription discovery failed: {exc}", file=sys.stderr)
        return 1

    requested_ids = (
        {item.strip() for item in args.subscriptions.split(",") if item.strip()}
        if args.subscriptions
        else None
    )
    if requested_ids is not None:
        subscriptions = [s for s in subscriptions if s.get("subscriptionId") in requested_ids]
        found_ids = {s.get("subscriptionId") for s in subscriptions}
        for missing_id in sorted(requested_ids - found_ids):
            reporter.record_error("subscriptions", "Subscription not found or not accessible", missing_id)

    subscription_ids = [s["subscriptionId"] for s in subscriptions if s.get("subscriptionId")]
    subscription_names = {s["subscriptionId"]: s.get("displayName", "") for s in subscriptions}
    costs: list[dict[str, Any]] = []
    activity_events: list[dict[str, Any]] = []

    for subscription_id in subscription_ids:
        try:
            for row in reporter.query_costs(subscription_id, args.start_date, args.end_date):
                row["subscription_name"] = subscription_names.get(subscription_id, "")
                costs.append(row)
        except Exception as exc:
            reporter.record_error("billing_costs", str(exc), subscription_id)

        # Azure Activity Log API exposes only the most recent 90 days unless logs were archived.
        requested_start = datetime.combine(args.start_date, time.min, timezone.utc)
        requested_end = datetime.combine(args.end_date, time.max, timezone.utc)
        retention_start = datetime.now(timezone.utc) - timedelta(days=ACTIVITY_LOG_RETENTION_DAYS)
        activity_start = max(requested_start, retention_start)
        activity_end = min(requested_end, datetime.now(timezone.utc))
        if activity_start <= activity_end:
            try:
                events = reporter.query_activity(subscription_id, activity_start, activity_end)
                for event in events:
                    operation = event_value(event.get("operationName")).casefold()
                    status = event_value(event.get("status")).casefold()
                    if not operation.endswith("/write") or status not in {"succeeded", "success"}:
                        continue
                    claims = event.get("claims") or {}
                    activity_events.append(
                        {
                            "subscription_id": subscription_id,
                            "subscription_name": subscription_names.get(subscription_id, ""),
                            "event_timestamp": event.get("eventTimestamp", ""),
                            "caller": event.get("caller", ""),
                            "operation": event_value(event.get("operationName")),
                            "status": event_value(event.get("status")),
                            "resource_id": event.get("resourceId", ""),
                            "resource_group": event.get("resourceGroupName", ""),
                            "correlation_id": event.get("correlationId", ""),
                            "caller_claims": claims,
                        }
                    )
            except Exception as exc:
                reporter.record_error("resource_write_activity", str(exc), subscription_id)

    resources: list[dict[str, Any]] = []
    if subscription_ids:
        try:
            resources = reporter.query_resources(subscription_ids)
        except Exception as exc:
            reporter.record_error("resource_inventory", str(exc))

    users: list[dict[str, Any]] = []
    try:
        users = reporter.list_users()
    except Exception as exc:
        reporter.record_error("entra_users", str(exc))

    output = args.output_dir
    write_csv(output / "billing_costs.csv", costs)
    write_csv(
        output / "resource_inventory.csv",
        resources,
        ["id", "name", "type", "resourceGroup", "subscriptionId", "location", "kind", "managedBy", "tags"],
    )
    write_csv(
        output / "resource_write_activity.csv",
        activity_events,
        [
            "subscription_id", "subscription_name", "event_timestamp", "caller", "operation",
            "status", "resource_id", "resource_group", "correlation_id", "caller_claims",
        ],
    )
    write_csv(
        output / "user_activity.csv",
        summarize_activity(activity_events),
        [
            "caller", "write_event_count", "distinct_resource_count", "operations",
            "first_event_utc", "last_event_utc",
        ],
    )
    write_csv(
        output / "entra_users.csv",
        users,
        [
            "id", "displayName", "userPrincipalName", "mail", "accountEnabled", "userType",
            "createdDateTime", "department", "jobTitle",
        ],
    )
    write_csv(
        output / "report_errors.csv",
        reporter.errors,
        ["report", "subscription_id", "error", "recorded_at_utc"],
    )

    print(f"Reports written to: {output.resolve()}")
    print(
        f"Subscriptions: {len(subscription_ids)} | Cost rows: {len(costs)} | "
        f"Current resources: {len(resources)} | Write events: {len(activity_events)} | "
        f"Entra users: {len(users)} | Errors: {len(reporter.errors)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
