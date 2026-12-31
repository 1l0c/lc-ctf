from django.urls import path

from . import views

urlpatterns = [
    path("comments", views.comments),
    path("me", views.me),
    path("admin/secret", views.secret),
    path("report", views.report),
    path("bot-status", views.bot_status),
]
