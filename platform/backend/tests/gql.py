"""A GraphQL client over Django's test client, with CSRF enforced like a browser."""

import json
from typing import Any

from django.test import Client


class Api:
    """Posts GraphQL documents to /graphql with the session and CSRF token of one browser."""

    def __init__(self, client: Client | None = None, **defaults: Any) -> None:
        self.client = client or Client(enforce_csrf_checks=True, **defaults)
        self.token: str | None = None

    def csrf(self) -> str:
        """Fetch a CSRF token (and cookie) from /api/csrf/."""
        response = self.client.get("/api/csrf/")
        assert response.status_code == 200
        self.token = response.json()["csrfToken"]
        return self.token

    def post(self, body: Any, *, csrf: bool = True, content_type: str = "application/json", **extra: Any):
        """POST a raw body (dict/list is JSON-encoded) and return the response."""
        if csrf and self.token is None:
            self.csrf()
        headers = {"HTTP_X_CSRFTOKEN": self.token} if csrf else {}
        data = json.dumps(body) if not isinstance(body, (str, bytes)) else body
        return self.client.post("/graphql", data=data, content_type=content_type, **headers, **extra)

    def run(self, query: str, variables: dict | None = None, **extra: Any) -> dict:
        """Run a document and return the whole JSON response (data and errors)."""
        response = self.post({"query": query, "variables": variables or {}}, **extra)
        return response.json()

    def __call__(self, query: str, variables: dict | None = None, **extra: Any) -> dict:
        """Run a document that must succeed and return ``data``."""
        result = self.run(query, variables, **extra)
        assert "errors" not in result, result
        return result["data"]

    def create_team(self, name: str) -> dict:
        """Create a team and join it in this browser."""
        data = self(
            "mutation($n: String!) { createTeam(name: $n) { ok error team { id name joinCode } } }",
            {"n": name},
        )
        assert data["createTeam"]["ok"], data
        return data["createTeam"]["team"]
