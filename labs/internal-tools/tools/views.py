from django.conf import settings
from django.core import signing
from django.http import HttpResponseRedirect
from django.shortcuts import render

from .fetchers import CheckError, fetch_status
from .forms import CheckForm
from .models import AdminNote


def dashboard(request):
    """The internal tools dashboard: check the status page of an intranet service."""
    result = error = None
    form = CheckForm(request.GET or None)
    if form.is_valid():
        try:
            result = fetch_status(form.cleaned_data["url"])
        except CheckError as exc:
            error = str(exc)
    return render(request, "tools/dashboard.html", {
        "form": form,
        "result": result,
        "error": error,
    })


def continue_to(request):
    """Return the user to the page they came from after the SSO round-trip."""
    target = request.GET.get("next", "/")
    return HttpResponseRedirect(target)


def _admin_key():
    """The admin token signing key, written at deploy time by the provisioning service."""
    with open(settings.ADMIN_KEY_FILE) as fh:
        return fh.read().strip()


def console(request):
    """Admin console. Access is decided by a signed token cookie, not a server session."""
    raw = request.COOKIES.get(settings.ADMIN_TOKEN_COOKIE)
    token = None
    if raw:
        try:
            token = signing.loads(raw, key=_admin_key())
        except signing.BadSignature:
            token = None

    is_admin = bool(token) and token.get("role") == "admin"
    notes = AdminNote.objects.all() if is_admin else []
    return render(request, "tools/console.html", {
        "username": token.get("username") if token else None,
        "is_admin": is_admin,
        "notes": notes,
    })
