"""Shared Azure REST client, authentication, and error collection."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import requests
from azure.identity import DefaultAzureCredential
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ARM = "https://management.azure.com"
GRAPH = "https://graph.microsoft.com/v1.0"
ARM_SCOPE = "https://management.azure.com/.default"
GRAPH_SCOPE = "https://graph.microsoft.com/.default"


class AzureClient:
    """Authenticated HTTP client used by the report-specific modules."""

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

    def list_subscriptions(self) -> list[dict[str, Any]]:
        result = self.request_json(
            "GET",
            f"{ARM}/subscriptions",
            ARM_SCOPE,
            params={"api-version": "2022-12-01"},
        )
        return result.get("value", [])

    def record_error(self, report: str, message: str, subscription_id: str = "") -> None:
        self.errors.append(
            {
                "report": report,
                "subscription_id": subscription_id,
                "error": message,
                "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
            }
        )

    def close(self) -> None:
        self.session.close()
