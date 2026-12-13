"""Command-line orchestration for the Azure CSV reports."""

from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Sequence


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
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
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.start_date > args.end_date:
        print("Error: --start-date must be on or before --end-date.", file=sys.stderr)
        return 2

    try:
        from azure.identity import DefaultAzureCredential

        from .azure_client import AzureClient
        from .billing import collect_billing_costs
        from .csv_export import summarize_activity, write_csv
        from .resources import collect_resource_inventory, collect_resource_write_activity
        from .users import collect_entra_users
    except ImportError as exc:
        print(
            f"Missing reporting dependency: {exc}. Install the packages from requirements.txt.",
            file=sys.stderr,
        )
        return 1

    credential = DefaultAzureCredential()
    client = AzureClient(credential)
    try:
        try:
            subscriptions = client.list_subscriptions()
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
                client.record_error(
                    "subscriptions", "Subscription not found or not accessible", missing_id
                )

        subscription_ids = [s["subscriptionId"] for s in subscriptions if s.get("subscriptionId")]
        subscription_names = {
            s["subscriptionId"]: s.get("displayName", "")
            for s in subscriptions
            if s.get("subscriptionId")
        }
        costs: list[dict] = []
        activity_events: list[dict] = []

        for subscription_id in subscription_ids:
            try:
                rows = collect_billing_costs(
                    client, subscription_id, args.start_date, args.end_date
                )
                for row in rows:
                    row["subscription_name"] = subscription_names.get(subscription_id, "")
                    costs.append(row)
            except Exception as exc:
                client.record_error("billing_costs", str(exc), subscription_id)

            try:
                events = collect_resource_write_activity(
                    client, subscription_id, args.start_date, args.end_date
                )
                for event in events:
                    event["subscription_name"] = subscription_names.get(subscription_id, "")
                    activity_events.append(event)
            except Exception as exc:
                client.record_error("resource_write_activity", str(exc), subscription_id)

        resources: list[dict] = []
        if subscription_ids:
            try:
                resources = collect_resource_inventory(client, subscription_ids)
            except Exception as exc:
                client.record_error("resource_inventory", str(exc))

        users: list[dict] = []
        try:
            users = collect_entra_users(client)
        except Exception as exc:
            client.record_error("entra_users", str(exc))

        output = args.output_dir
        write_csv(output / "billing_costs.csv", costs)
        write_csv(
            output / "resource_inventory.csv",
            resources,
            [
                "id", "name", "type", "resourceGroup", "subscriptionId", "location",
                "kind", "managedBy", "tags",
            ],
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
            client.errors,
            ["report", "subscription_id", "error", "recorded_at_utc"],
        )

        print(f"Reports written to: {output.resolve()}")
        print(
            f"Subscriptions: {len(subscription_ids)} | Cost rows: {len(costs)} | "
            f"Current resources: {len(resources)} | Write events: {len(activity_events)} | "
            f"Entra users: {len(users)} | Errors: {len(client.errors)}"
        )
        return 0
    finally:
        client.close()
        credential.close()
