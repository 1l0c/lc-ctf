from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("", views.home, name="home"),
    path("login/", auth_views.LoginView.as_view(template_name="accounts/login.html"),
         name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("password-reset/", views.forgot_password, name="forgot_password"),
    path("password-reset/confirm/", views.reset_confirm, name="reset_confirm"),
    path("account/", views.account, name="account"),
    path("account/password/", views.change_password, name="change_password"),
    path("ops/logs/", views.log_viewer, name="logs"),
]
