import logging
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.mail import send_mail
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from .forms import ForgotPasswordForm, ProfileForm
from .models import ConsoleNote, PasswordResetToken, Ticket

audit = logging.getLogger("audit")

RESET_LINK_LIFETIME = timedelta(minutes=30)
LOG_VIEWER_LINES = 200


def home(request):
    if request.user.is_authenticated:
        return redirect("helpdesk:dashboard")
    return render(request, "helpdesk/home.html")


def forgot_password(request):
    form = ForgotPasswordForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        username = form.cleaned_data["username"]
        # Only customers can reset their own password here; agents and admins use the
        # internal identity provider.
        user = (get_user_model().objects
                .filter(username=username, is_active=True,
                        profile__is_agent=False, profile__is_admin=False)
                .first())
        if user is not None:
            token = secrets.token_urlsafe(32)
            PasswordResetToken.objects.create(user=user, token=token)
            reset_url = request.build_absolute_uri(
                reverse("helpdesk:reset_confirm") + "?" + urlencode({"token": token})
            )
            body = render_to_string("helpdesk/reset_email.txt", {
                "user": user,
                "reset_url": reset_url,
                "minutes": int(RESET_LINK_LIFETIME.total_seconds() // 60),
            })
            send_mail("Reset your Helpdesk password", body, None, [user.email])
            audit.info("password reset email sent user=%s to=%s link=%s",
                       user.username, user.email, reset_url)
        # Same answer whether or not the account exists.
        messages.success(request, "If that account exists, we have emailed it a reset link.")
        return redirect("helpdesk:login")
    return render(request, "helpdesk/forgot_password.html", {"form": form})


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
        return redirect("helpdesk:forgot_password")

    reset.used_at = timezone.now()
    reset.save(update_fields=["used_at"])
    login(request, reset.user)
    audit.info("password reset link used user=%s", reset.user.username)
    messages.success(request, "You are signed in to your account.")
    return redirect("helpdesk:dashboard")


@login_required
def dashboard(request):
    return render(request, "helpdesk/dashboard.html", {
        "profile": request.user.profile,
        "tickets": Ticket.objects.filter(requester=request.user),
    })


@login_required
def ticket_detail(request, pk):
    ticket = get_object_or_404(Ticket, pk=pk)
    return render(request, "helpdesk/ticket_detail.html", {"ticket": ticket})


@login_required
def profile_edit(request):
    form = ProfileForm(request.POST or None, instance=request.user.profile)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your profile has been updated.")
        return redirect("helpdesk:dashboard")
    return render(request, "helpdesk/profile.html", {"form": form})


@login_required
def console(request):
    if not request.user.profile.is_admin:
        raise PermissionDenied
    return render(request, "helpdesk/console.html", {"notes": ConsoleNote.objects.all()})


def log_viewer(request):
    try:
        with open(settings.AUDIT_LOG_FILE, encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()[-LOG_VIEWER_LINES:]
    except FileNotFoundError:
        lines = []
    return render(request, "helpdesk/logs.html", {
        "lines": [line.rstrip("\n") for line in reversed(lines)],
        "limit": LOG_VIEWER_LINES,
    })
