from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("", views.index, name="index"),
    path("reset/", views.reset_request, name="reset"),
    path("reset/confirm/", views.reset_confirm, name="reset_confirm"),
]
