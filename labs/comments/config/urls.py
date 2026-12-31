from django.http import HttpResponse
from django.urls import include, path, re_path

from board import views


def healthz(request):
    return HttpResponse("ok", content_type="text/plain")


urlpatterns = [
    path("healthz", healthz),
    path("api/", include("board.urls")),
    path("login/", views.login_page),
    # Everything else is the single-page app (its routes and its static assets).
    re_path(r"^(?P<path>.*)$", views.spa),
]
