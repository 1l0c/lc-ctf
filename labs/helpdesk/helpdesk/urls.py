from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "helpdesk"

urlpatterns = [
    path("", views.home, name="home"),
    path("login/", auth_views.LoginView.as_view(template_name="helpdesk/login.html"),
         name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("password-reset/", views.forgot_password, name="forgot_password"),
    path("password-reset/confirm/", views.reset_confirm, name="reset_confirm"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("tickets/<int:pk>/", views.ticket_detail, name="ticket_detail"),
    path("profile/", views.profile_edit, name="profile"),
    path("ops/logs/", views.log_viewer, name="logs"),
    path("console/", views.console, name="console"),
]
