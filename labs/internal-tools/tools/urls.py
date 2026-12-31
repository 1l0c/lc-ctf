from django.urls import path

from . import views

app_name = "tools"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("continue/", views.continue_to, name="continue"),
    path("console/", views.console, name="console"),
]
