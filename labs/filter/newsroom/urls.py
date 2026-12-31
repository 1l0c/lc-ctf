from django.urls import path

from . import views

app_name = "newsroom"

urlpatterns = [
    path("", views.release_list, name="list"),
    path("briefing/", views.briefing, name="briefing"),
]
