"""Microsoft Entra ID user directory report collection."""

from __future__ import annotations

from typing import Any

from .azure_client import GRAPH, GRAPH_SCOPE, AzureClient


def collect_entra_users(client: AzureClient) -> list[dict[str, Any]]:
    """Return all directory users, following Microsoft Graph pagination links."""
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
        result = client.request_json("GET", url, GRAPH_SCOPE, params=params)
        users.extend(result.get("value", []))
        url = result.get("@odata.nextLink", "")
        params = None
    return users
