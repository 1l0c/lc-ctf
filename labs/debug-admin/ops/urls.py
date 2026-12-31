from django.urls import path

from . import views

app_name = "ops"

urlpatterns = [
    path("", views.landing, name="landing"),
    path("export/", views.export, name="export"),
    path("export/download/", views.download, name="download"),
    path("console/", views.console, name="console"),
]
