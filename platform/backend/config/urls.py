"""URL configuration: Django admin (facilitator login), the GraphQL API and the CSRF endpoint."""

from django.contrib import admin
from django.urls import path

from ctf.graphql.view import csrf_token, graphql_view

# The facilitator's admin pages carry the platform's name.
admin.site.site_header = "L&C CTF"
admin.site.site_title = "L&C CTF"
admin.site.index_title = "Facilitator admin"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("graphql", graphql_view(), name="graphql"),
    path("api/csrf/", csrf_token, name="csrf"),
]
