from django.core import signing
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import reverse

from .models import OpsData

# Export download links are signed so they cannot be tampered with in transit; the console
# reads a signed operator token to decide who may see the internal console.
EXPORT_SALT = "ops.export.v1"
CONSOLE_SALT = "ops.console.v1"
CONSOLE_COOKIE = "debug-admin_console"

# Rows available per dataset; the export link records how many rows the archive will contain.
DATASET_ROWS = {
    "incidents": 184,
    "regions": 12,
    "capacity": 96,
}


def _signing_material():
    """Return the material used to sign and verify the operations tooling's tokens."""
    return OpsData.objects.get(name="export_signing").value


# --------------------------------------------------------------------------- public


def home(request):
    return render(request, "ops/home.html", {})


# --------------------------------------------------------------------------- operations


def landing(request):
    notice = OpsData.objects.get(name="operations_notice").value
    return render(request, "ops/landing.html", {"notice": notice})


def _signed_export_link(request, dataset):
    export_material = _signing_material()
    rows = int(request.GET.get("rows", "25"))
    available = DATASET_ROWS[dataset]
    payload = {"dataset": dataset, "rows": min(rows, available)}
    token = signing.dumps(payload, key=export_material, salt=EXPORT_SALT)
    return reverse("ops:download") + "?t=" + token


def export(request):
    selected = request.GET.get("dataset", "incidents")
    link = _signed_export_link(request, selected)
    context = {"datasets": list(DATASET_ROWS), "selected": selected, "link": link}
    return render(request, "ops/export.html", context)


def download(request):
    raw = request.GET.get("t", "")
    try:
        payload = signing.loads(raw, key=_signing_material(), salt=EXPORT_SALT)
    except signing.BadSignature:
        return HttpResponse("Invalid or expired download link.", status=400)
    body = "dataset,rows\n%s,%s\n" % (payload["dataset"], payload["rows"])
    return HttpResponse(body, content_type="text/csv")


def _read_console_token(request):
    raw = request.COOKIES.get(CONSOLE_COOKIE)
    if not raw:
        return None
    material = _signing_material()
    try:
        return signing.loads(raw, key=material, salt=CONSOLE_SALT)
    except signing.BadSignature:
        return None


def console(request):
    token = _read_console_token(request)
    if token is None or token.get("role") != "admin":
        return render(request, "ops/console.html", {"authorized": False})

    secret = OpsData.objects.get(name="console_secret").value
    context = {"authorized": True, "secret": secret, "operator": token.get("user", "operator")}
    return render(request, "ops/console.html", context)
