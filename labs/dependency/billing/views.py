from acme_auth import InvalidToken, sign, verify
from django.conf import settings
from django.contrib.auth.hashers import check_password
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .models import Account, Secret

# The portal keeps no server-side session: after sign-in it stores the account in an acme-auth
# signed token cookie and verifies it on every request.
TOKEN_COOKIE = "dependency_token"


def read_account(request):
    raw = request.COOKIES.get(TOKEN_COOKIE)
    if not raw:
        return None
    try:
        return verify(raw, settings.TOKEN_SECRET)
    except InvalidToken:
        return None


def index(request):
    if read_account(request):
        return redirect("billing:dashboard")
    return render(request, "billing/index.html", {})


@require_POST
def login(request):
    username = request.POST.get("username", "")
    password = request.POST.get("password", "")
    account = Account.objects.filter(username=username).first()
    if account is None or not check_password(password, account.password):
        return render(request, "billing/index.html", {"error": "Unknown username or password."})

    token = sign({"user": account.username, "role": account.role}, settings.TOKEN_SECRET)
    response = redirect("billing:dashboard")
    response.set_cookie(TOKEN_COOKIE, token, httponly=True, samesite="Lax")
    return response


def logout(request):
    response = redirect("billing:index")
    response.delete_cookie(TOKEN_COOKIE)
    return response


def dashboard(request):
    account = read_account(request)
    if account is None:
        return redirect("billing:index")

    context = {"username": account.get("user"), "role": account.get("role")}
    if account.get("role") == "admin":
        context["secrets"] = Secret.objects.all()
    return render(request, "billing/dashboard.html", context)
