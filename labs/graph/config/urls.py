from django.http import HttpResponse
from django.urls import include, path
from graphene_django.views import GraphQLView

from .graphiql import graphiql_asset


def healthz(request):
    return HttpResponse("ok", content_type="text/plain")


urlpatterns = [
    path("healthz", healthz),
    path("graphql", GraphQLView.as_view(graphiql=True)),
    path("graphiql/<str:name>", graphiql_asset, name="graphiql-asset"),
    path("", include("notes.urls")),
]
