import logging
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm
from django.core.mail import send_mail
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from .forms import ForgotPasswordForm
from .models import PasswordResetToken

audit = logging.getLogger("audit")

RESET_LINK_LIFETIME = timedelta(minutes=30)
LOG_VIEWER_LINES = 200


def home(request):
    if request.user.is_authenticated:
        return redirect("accounts:account")
    return render(request, "accounts/home.html")


def forgot_password(request):
    form = ForgotPasswordForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        username = form.cleaned_data["username"]
        user = get_user_model().objects.filter(username=username, is_active=True).first()
        if user is not None:
            token = secrets.token_urlsafe(32)
            PasswordResetToken.objects.create(user=user, token=token)
            reset_url = request.build_absolute_uri(
                reverse("accounts:reset_confirm") + "?" + urlencode({"token": token})
            )
            body = render_to_string("accounts/reset_email.txt", {
                "user": user,
                "reset_url": reset_url,
                "minutes": int(RESET_LINK_LIFETIME.total_seconds() // 60),
            })
            send_mail("Your password reset link", body, None, [user.email])
            audit.info("password reset email sent user=%s to=%s link=%s",
                       user.username, user.email, reset_url)
        # Same answer whether or not the account exists.
        messages.success(request, "If that account exists, we have emailed it a reset link.")
        return redirect("accounts:login")
    return render(request, "accounts/forgot_password.html", {"form": form})


def reset_confirm(request):
    token = request.GET.get("token", "")
    reset = (
        PasswordResetToken.objects.select_related("user")
        .filter(token=token, used_at__isnull=True,
                created_at__gte=timezone.now() - RESET_LINK_LIFETIME)
        .first()
    )
    if not token or reset is None or not reset.user.is_active:
        messages.error(request, "This reset link is invalid or has expired. Request a new one.")
        return redirect("accounts:forgot_password")

    reset.used_at = timezone.now()
    reset.save(update_fields=["used_at"])
    login(request, reset.user)
    request.session["signed_in_with_reset_link"] = True
    audit.info("password reset link used user=%s", reset.user.username)
    messages.success(request, "You are signed in. Please choose a new password.")
    return redirect("accounts:account")


@login_required
def account(request):
    return render(request, "accounts/account.html", {
        "notes": request.user.notes.all(),
        "must_change_password": request.session.get("signed_in_with_reset_link", False),
    })


@login_required
def change_password(request):
    # After a reset link the user does not know the old password, so do not ask for it.
    from_reset = request.session.get("signed_in_with_reset_link", False)
    form_class = SetPasswordForm if from_reset else PasswordChangeForm
    form = form_class(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        update_session_auth_hash(request, form.user)
        request.session.pop("signed_in_with_reset_link", None)
        audit.info("password changed user=%s", request.user.username)
        messages.success(request, "Your password has been changed.")
        return redirect("accounts:account")
    return render(request, "accounts/change_password.html", {"form": form})


def log_viewer(request):
    try:
        with open(settings.AUDIT_LOG_FILE, encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()[-LOG_VIEWER_LINES:]
    except FileNotFoundError:
        lines = []
    return render(request, "accounts/logs.html", {
        "lines": [line.rstrip("\n") for line in reversed(lines)],
        "limit": LOG_VIEWER_LINES,
    })
