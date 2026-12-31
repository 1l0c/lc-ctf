from django.http import HttpResponse
from django.urls import include, path

from .graphiql import graphiql_asset
from vault.views import AccountGraphQLView


def healthz(request):
    return HttpResponse("ok", content_type="text/plain")


urlpatterns = [
    path("healthz", healthz),
    path("graphql", AccountGraphQLView.as_view(graphiql=True)),
    path("graphiql/<str:name>", graphiql_asset, name="graphiql-asset"),
    path("", include("vault.urls")),
]
