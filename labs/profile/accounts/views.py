import json
import os
import urllib.error
import urllib.request

from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .credentials import admin_password
from .forms import RegisterForm
from .models import Secret

User = get_user_model()

BOT_URL = "http://bot.internal:8080"


def home(request):
    return render(request, "accounts/home.html")


def register(request):
    if request.user.is_authenticated:
        return redirect("accounts:share")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = User.objects.create_user(
            username=form.cleaned_data["username"],
            password=form.cleaned_data["password"],
        )
        login(request, user)
        messages.success(request, "Welcome! Your account is ready.")
        return redirect("accounts:share")
    return render(request, "accounts/register.html", {"form": form})


def login_view(request):
    error = None
    if request.method == "POST":
        user = authenticate(
            request,
            username=request.POST.get("username", ""),
            password=request.POST.get("password", ""),
        )
        if user is not None:
            login(request, user)
            return redirect("accounts:share")
        error = "Wrong name or password."
    return render(request, "accounts/login.html", {"error": error})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("accounts:home")


def public_origin(request):
    """The host:port the participant reaches this instance on (its public port)."""
    host = request.get_host().split(":")[0]
    port = os.environ.get("CTF_PUBLIC_PORT")
    if not port:
        _, _, port = request.get_host().partition(":")
        port = port or "8000"
    return f"{host}:{port}"


@login_required
def share(request):
    if request.method == "POST":
        url = request.POST.get("url", "").strip()
        payload = json.dumps({
            "url": url,
            "origin": public_origin(request),
            "login": {"password": admin_password()},
        }).encode()
        req = urllib.request.Request(
            BOT_URL + "/visit", data=payload, method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                ok = 200 <= resp.status < 300
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = json.loads(exc.read()).get("message", "")
            except (ValueError, OSError):
                pass
            ok = False
            messages.error(request, "The link could not be sent: " + (detail or "rejected."))
        except OSError:
            ok = False
            messages.error(request, "The review service is unavailable right now.")
        if ok:
            messages.success(request, "Your link was sent to the administrator for review.")
        return redirect("accounts:share")
    return render(request, "accounts/share.html")


@login_required
def dashboard(request):
    if not request.user.is_staff:
        return HttpResponseForbidden("Administrators only.")
    secret = Secret.objects.get()
    members = User.objects.order_by("username")
    return render(request, "accounts/dashboard.html", {"flag": secret.flag, "members": members})


@login_required
def promote(request):
    if not request.user.is_staff:
        return HttpResponseForbidden("Administrators only.")
    username = request.GET.get("user", "")
    User.objects.filter(username=username).update(is_staff=True)
    messages.success(request, f"{username} is now an administrator.")
    return redirect("accounts:dashboard")


def api_me(request):
    if request.user.is_authenticated:
        return JsonResponse({"user": request.user.username, "staff": request.user.is_staff})
    return JsonResponse({"user": None}, status=401)


@login_required
def api_bot_status(request):
    try:
        with urllib.request.urlopen(BOT_URL + "/status", timeout=5) as resp:
            return JsonResponse(json.loads(resp.read()))
    except OSError:
        return JsonResponse({"state": "idle", "reason": "unavailable", "visits": []}, status=502)
