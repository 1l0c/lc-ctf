from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("", views.home, name="home"),
    path("register/", views.register, name="register"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("share/", views.share, name="share"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("promote/", views.promote, name="promote"),
    path("api/me", views.api_me, name="api_me"),
    path("api/bot-status", views.api_bot_status, name="api_bot_status"),
]
