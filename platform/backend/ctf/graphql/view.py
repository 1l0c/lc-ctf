"""HTTP layer of the GraphQL API: ``POST /graphql`` and ``GET /api/csrf/``.

- POST with ``application/json`` only; a JSON array (batched request) is rejected.
- GraphiQL (and GET) only when ``DEBUG`` is on.
- CSRF is enforced by Django's CsrfViewMiddleware (the view is not exempt).
- Limits (depth, aliases, introspection, size) are checked before execution.
- Errors from resolvers are logged and returned as a generic message; expected failures are
  returned in mutation payloads instead.
"""

import json
import logging

from django.conf import settings
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET
from graphene_django.views import GraphQLView, HttpError
from graphql import parse
from graphql.error import GraphQLError
from graphql.error import format_error as format_graphql_error
from graphql.execution import ExecutionResult

from ctf.graphql.context import RequestContext
from ctf.graphql.limits import MAX_QUERY_LENGTH, LimitError, check_document

logger = logging.getLogger("ctf.graphql")

GENERIC_ERROR = "Internal server error."


class _JsonError(HttpResponse):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(json.dumps({"errors": [{"message": message}]}), status=status, content_type="application/json")


def _invalid(message: str) -> ExecutionResult:
    return ExecutionResult(errors=[GraphQLError(message)], invalid=True)


class CtfGraphQLView(GraphQLView):
    """GraphQLView with the platform's request rules and limits."""

    def dispatch(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        """Allow POST (and GET only for GraphiQL in debug mode)."""
        if request.method != "POST" and not (request.method == "GET" and self.graphiql):
            return _JsonError(405, "Use POST.")
        try:
            response = super().dispatch(request, *args, **kwargs)
        except Exception:
            logger.exception("GraphQL request failed")
            return _JsonError(500, GENERIC_ERROR)
        response["Cache-Control"] = "no-store"
        return response

    def parse_body(self, request: HttpRequest) -> dict:
        """Accept one JSON object; reject batches and other content types."""
        if request.method == "GET":
            return {}
        if self.get_content_type(request) != "application/json":
            raise HttpError(HttpResponse(status=415), "Send application/json.")
        try:
            data = json.loads(request.body.decode("utf-8"))
        except ValueError:  # includes UnicodeDecodeError
            raise HttpError(HttpResponseBadRequest(), "The body is not valid JSON.") from None
        if isinstance(data, list):
            raise HttpError(HttpResponseBadRequest(), "Batched requests are not supported.")
        if not isinstance(data, dict):
            raise HttpError(HttpResponseBadRequest(), "The body must be a JSON object.")
        return data

    def get_context(self, request: HttpRequest) -> HttpRequest:
        """Attach the per-request context (viewer and caches)."""
        request.ctf = RequestContext(request)
        return request

    def execute_graphql_request(self, request, data, query, variables, operation_name, show_graphiql=False):
        """Parse, check the limits, then execute."""
        if show_graphiql and not query:
            return None
        if not isinstance(query, str) or not query.strip():
            raise HttpError(HttpResponseBadRequest(), "Must provide a query string.")
        if len(query) > MAX_QUERY_LENGTH:
            return _invalid(f"The query is too large: at most {MAX_QUERY_LENGTH} characters.")
        if variables is not None and not isinstance(variables, dict):
            return _invalid("Variables must be a JSON object.")
        if operation_name is not None and not isinstance(operation_name, str):
            return _invalid("operationName must be a string.")
        try:
            document = parse(query)
        except GraphQLError as exc:
            return ExecutionResult(errors=[exc], invalid=True)
        except RecursionError:
            return _invalid("The query is too deeply nested.")
        try:
            check_document(document, allow_introspection=settings.DEBUG)
        except LimitError as exc:
            return _invalid(str(exc))
        return super().execute_graphql_request(request, data, document, variables, operation_name, show_graphiql)

    @staticmethod
    def format_error(error) -> dict:
        """Show validation and limit errors; hide anything raised by resolvers."""
        if isinstance(error, HttpError):
            return {"message": error.message or "Bad request."}
        if isinstance(error, GraphQLError):
            original = getattr(error, "original_error", None)
            if original is None or isinstance(original, GraphQLError):
                return format_graphql_error(error)
            logger.error("GraphQL resolver error", exc_info=(type(original), original, original.__traceback__))
            formatted = format_graphql_error(error)
            formatted["message"] = GENERIC_ERROR
            return formatted
        logger.error("GraphQL error", exc_info=(type(error), error, error.__traceback__))
        return {"message": GENERIC_ERROR}


@never_cache
@require_GET
@ensure_csrf_cookie
def csrf_token(request: HttpRequest) -> JsonResponse:
    """Return the CSRF token and set the ``ctf_platform_csrf`` cookie."""
    return JsonResponse({"csrfToken": get_token(request)})


def graphql_view():
    """The view served at /graphql (GraphiQL only in debug mode)."""
    return CtfGraphQLView.as_view(graphiql=settings.DEBUG)
