import hashlib
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.shortcuts import render
from django.utils import timezone

from .forms import ResetConfirmForm, ResetRequestForm
from .models import ResetRequest

User = get_user_model()

RESET_WINDOW = timedelta(minutes=30)


def make_reset_token(username, issued_at):
    return hashlib.md5(f"{username}{int(issued_at.timestamp())}".encode()).hexdigest()


def token_is_valid(user, token):
    since = timezone.now() - RESET_WINDOW
    issued = ResetRequest.objects.filter(user=user, requested_at__gte=since)
    return any(make_reset_token(user.username, r.requested_at) == token for r in issued)


def index(request):
    return render(request, "accounts/index.html")


def reset_request(request):
    form = ResetRequestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        username = form.cleaned_data["username"].strip()
        requested_at = timezone.now().replace(microsecond=0)
        user = User.objects.filter(username=username, is_active=True).first()
        reference = None
        if user:
            reset = ResetRequest.objects.create(user=user, requested_at=requested_at)
            reference = reset.pk
            token = make_reset_token(user.username, requested_at)
            send_mail(
                "Your password reset token",
                f"Hello {user.username},\n\nUse this token on the reset page within "
                f"{int(RESET_WINDOW.total_seconds() // 60)} minutes.\n\nToken: {token}\n",
                None,
                [user.email],
            )
        return render(request, "accounts/reset_sent.html", {
            "username": username,
            "requested_at": requested_at,
            "unix_time": int(requested_at.timestamp()),
            "reference": reference,
        })
    return render(request, "accounts/reset_request.html", {"form": form})


def reset_confirm(request):
    form = ResetConfirmForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        username = form.cleaned_data["username"].strip()
        token = form.cleaned_data["token"].strip()
        user = User.objects.filter(username=username, is_active=True).select_related("profile").first()
        if user and token_is_valid(user, token):
            return render(request, "accounts/reset_done.html", {
                "account": user,
                "code": user.profile.recovery_code,
            })
        messages.error(request, "That token is not valid or has expired.")
    return render(request, "accounts/reset_confirm.html", {"form": form})
