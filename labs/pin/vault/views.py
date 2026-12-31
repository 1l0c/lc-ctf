import json
import time
from collections import defaultdict

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie
from graphene_django.views import GraphQLView
from graphql import parse
from graphql.error import GraphQLError
from graphql.language import ast

# The account API is rate limited so the PIN cannot be guessed by hammering it.
RATE_LIMIT_PER_MINUTE = 20
# Maximum number of login mutations accepted in one request. Raised to 10000 while load-testing
# the endpoint and never lowered again.
MAX_LOGINS_PER_REQUEST = 10000

_recent_requests = defaultdict(list)


def _request_query(request):
    try:
        return json.loads(request.body.decode("utf-8")).get("query") or ""
    except (ValueError, AttributeError):
        return ""


def _login_count(query):
    """How many times the login mutation is selected in the request."""
    try:
        document = parse(query)
    except GraphQLError:
        return 0
    count = 0
    for definition in document.definitions:
        if not isinstance(definition, ast.OperationDefinition):
            continue
        selection_set = getattr(definition, "selection_set", None)
        for selection in (selection_set.selections if selection_set else []):
            if isinstance(selection, ast.Field) and selection.name.value == "login":
                count += 1
    return count


class AccountGraphQLView(GraphQLView):
    """GraphQLView that rate limits requests to the account API."""

    def dispatch(self, request, *args, **kwargs):
        if request.method == "POST":
            ip = request.META.get("REMOTE_ADDR", "")
            now = time.monotonic()
            recent = [t for t in _recent_requests[ip] if now - t < 60]
            if len(recent) >= RATE_LIMIT_PER_MINUTE:
                return JsonResponse(
                    {"errors": [{"message": "Too many requests. Try again in a minute."}]},
                    status=429,
                )
            recent.append(now)
            _recent_requests[ip] = recent

            if _login_count(_request_query(request)) > MAX_LOGINS_PER_REQUEST:
                return JsonResponse(
                    {"errors": [{"message": "Too many login attempts in a single request."}]},
                    status=429,
                )
        return super().dispatch(request, *args, **kwargs)


@ensure_csrf_cookie
def index(request):
    return render(request, "vault/index.html")
