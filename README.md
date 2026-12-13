# Azure billing and resource report

This Python utility exports the following CSV reports for all subscriptions the signed-in identity can access:

- `billing_costs.csv` — daily actual cost grouped by resource for the selected date range (defaults to the previous 365 days).
- `resource_inventory.csv` — current resource inventory from Azure Resource Graph.
- `resource_write_activity.csv` — successful administrative `*/write` activity events, including the caller and resource ID.
- `user_activity.csv` — successful resource write event counts grouped by caller, with distinct resource counts and first/last event times.
- `entra_users.csv` — Microsoft Entra ID directory users.
- `report_errors.csv` — API or permission failures encountered while collecting reports.

## Requirements

- Python 3.10 or later.
- Azure access and the Azure CLI for local sign-in.
- The identity used by `DefaultAzureCredential` needs:
  - Cost Management Reader (or equivalent Cost Management query access) on each subscription to include its costs.
  - Reader access to each subscription for Resource Graph and Activity Log queries.
  - Microsoft Graph `User.Read.All` permission, with the required consent, to list directory users.

Permissions are evaluated independently. A missing permission is recorded in `report_errors.csv`; reports that are accessible can still be generated. Follow your organization’s least-privilege and approval process before granting directory-wide access.

## Run locally

1. Install the requirements in your chosen Python environment.
2. Sign in with `az login` using an identity that has the permissions above.
3. Run `python -m azure_reports` from this folder. The existing `python azure_reporting.py` command remains as a compatibility launcher.

By default, output goes to `azure-report/`. Override the date range or output folder with `--start-date YYYY-MM-DD`, `--end-date YYYY-MM-DD`, and `--output-dir PATH`. Use `--subscriptions ID1,ID2` to limit the run to selected subscription IDs.

## Reporting code layout

The reporting implementation is split into the `azure_reports/` package: Azure authentication and HTTP handling in `azure_client.py`, billing in `billing.py`, resource inventory and activity in `resources.py`, directory users in `users.py`, CSV formatting in `csv_export.py`, and command-line orchestration in `cli.py`. Run it as a module with `python -m azure_reports`; `azure_reporting.py` is retained as a thin compatibility entry point.

## Important date-range limitations

- Cost Management returns data only for the retention period and billing scope available to your account. The default one-year request may be limited by your organization’s cost-data availability or API permissions.
- The Azure Activity Log API normally retains only 90 days. This script clamps activity queries to that window even when the cost report covers one year. Older activity can only be reported if your organization archived logs (for example, in Log Analytics or Storage), which this script does not query.
- A successful `*/write` Activity Log operation can represent either creation or an update. The Activity Log operation name alone cannot reliably distinguish the two, so the activity CSV is deliberately named `resource_write_activity.csv` rather than claiming every row is a confirmed creation.
- The inventory is a current snapshot; it does not reconstruct deleted resources or historical resource state.

## Terraform infrastructure example

The [Terraform configuration](poojesh-mutra/README.md) provisions a private Blob Storage container, virtual network, network security group, and Ubuntu Linux VM. Public IP access is off by default; deployment steps, SSH-key setup, cost notes, and cleanup instructions are in the Terraform guide.
