import base64
import json

from django.contrib import messages
from django.contrib.auth import authenticate
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .forms import LoginForm
from .models import SiteSetting

REMEMBER_COOKIE = "remember-me_user"
REMEMBER_MAX_AGE = 30 * 24 * 60 * 60  # 30 days

GUEST = {"id": None, "username": "guest", "role": "guest"}


def encode_profile(profile):
    data = json.dumps(profile).encode()
    # Without the "=" padding the value needs no quoting in the Set-Cookie header.
    return base64.b64encode(data).decode().rstrip("=")


def decode_profile(value):
    data = base64.b64decode(value + "=" * (-len(value) % 4))
    return json.loads(data)


def current_profile(request):
    """The visitor remembered by the cookie, or a guest."""
    value = request.COOKIES.get(REMEMBER_COOKIE)
    if not value:
        return GUEST
    try:
        profile = decode_profile(value)
    except ValueError:
        return GUEST
    if not isinstance(profile, dict):
        return GUEST
    return profile


def home(request):
    return render(request, "portal/home.html", {"profile": current_profile(request)})


def login_view(request):
    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = authenticate(
            request,
            username=form.cleaned_data["username"],
            password=form.cleaned_data["password"],
        )
        if user is not None:
            profile = {
                "id": user.pk,
                "username": user.username,
                "role": "admin" if user.is_staff else "member",
            }
            response = redirect("portal:home")
            response.set_cookie(
                REMEMBER_COOKIE,
                encode_profile(profile),
                max_age=REMEMBER_MAX_AGE,
                samesite="Lax",
            )
            messages.success(request, f"Welcome back, {user.username}.")
            return response
        messages.error(request, "Wrong username or password.")
    return render(request, "portal/login.html", {
        "form": form,
        "profile": current_profile(request),
    })


@require_POST
def logout_view(request):
    response = redirect("portal:home")
    response.delete_cookie(REMEMBER_COOKIE, samesite="Lax")
    messages.success(request, "You have been signed out.")
    return response


def console(request):
    profile = current_profile(request)
    if profile.get("role") != "admin":
        return render(request, "portal/forbidden.html", {"profile": profile}, status=403)
    return render(request, "portal/console.html", {
        "profile": profile,
        "site_settings": SiteSetting.objects.all(),
    })
