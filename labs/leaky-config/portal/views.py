from django.contrib.auth.hashers import check_password
from django.core import signing
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from .models import Account, Secret

# The portal is stateless: after signing in, the account and its role are packed into a signed
# cookie and read back on every request. The cookie is tamper-proof as long as the signing key
# stays secret, so there is no server-side session to keep.
TOKEN_COOKIE = "leaky-config_token"
TOKEN_SALT = "portal.access"


def issue_token(account):
    return signing.dumps({"username": account.username, "role": account.role}, salt=TOKEN_SALT)


def read_token(request):
    raw = request.COOKIES.get(TOKEN_COOKIE)
    if not raw:
        return None
    try:
        return signing.loads(raw, salt=TOKEN_SALT)
    except signing.BadSignature:
        return None


def index(request):
    if read_token(request):
        return redirect("portal:console")
    return render(request, "portal/index.html", {})


@require_POST
def login(request):
    username = request.POST.get("username", "")
    password = request.POST.get("password", "")
    account = Account.objects.filter(username=username).first()
    if account is None or not check_password(password, account.password):
        return render(request, "portal/index.html", {"error": "Unknown username or password."})

    response = redirect("portal:console")
    response.set_cookie(TOKEN_COOKIE, issue_token(account), httponly=True, samesite="Lax")
    return response


@require_http_methods(["GET"])
def logout(request):
    response = redirect("portal:index")
    response.delete_cookie(TOKEN_COOKIE)
    return response


def console(request):
    token = read_token(request)
    if token is None:
        return redirect("portal:index")

    context = {"username": token.get("username"), "role": token.get("role")}
    if token.get("role") == "admin":
        context["secrets"] = Secret.objects.all()
    return render(request, "portal/console.html", context)
