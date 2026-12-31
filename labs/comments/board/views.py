import json
import mimetypes
import os
import secrets
import urllib.error
import urllib.request

from django.conf import settings
from django.http import FileResponse, HttpResponse, HttpResponseNotAllowed, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from .models import Comment, Secret

BOT_URL = os.environ.get("BOT_URL", "http://bot.internal:8080")


def _is_admin(request):
    return request.session.get("user") == "admin"


def _comment_json(c):
    return {
        "id": c.id,
        "author": c.author,
        "body": c.body,
        "created": c.created.strftime("%Y-%m-%d %H:%M"),
    }


@csrf_exempt
def comments(request):
    if request.method == "GET":
        return JsonResponse([_comment_json(c) for c in Comment.objects.all()], safe=False)
    if request.method == "POST":
        try:
            data = json.loads(request.body or b"{}")
        except ValueError:
            return JsonResponse({"error": "invalid json"}, status=400)
        body = str(data.get("body", "")).strip()
        author = str(data.get("author", "")).strip() or "guest"
        if not body:
            return JsonResponse({"error": "empty comment"}, status=400)
        c = Comment.objects.create(author=author[:40], body=body[:2000])
        return JsonResponse(_comment_json(c), status=201)
    return HttpResponseNotAllowed(["GET", "POST"])


def me(request):
    if _is_admin(request):
        return JsonResponse({"user": "admin"})
    return JsonResponse({"user": None}, status=401)


def secret(request):
    """The moderators-only value. Only an authenticated admin session may read it."""
    if not _is_admin(request):
        return JsonResponse({"error": "moderators only"}, status=403)
    row = Secret.objects.first()
    return JsonResponse({"flag": row.value if row else ""})


@csrf_exempt
def report(request):
    """Ask the moderator (the admin bot) to come and read this thread."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    password = os.environ.get("COMMENTS_ADMIN_PASSWORD", "")
    payload = json.dumps({
        "url": "/",
        "origin": request.get_host(),
        "login": {"password": password},
    }).encode()
    req = urllib.request.Request(
        BOT_URL + "/visit", data=payload, method="POST",
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return HttpResponse(r.read(), status=r.status, content_type="application/json")
    except urllib.error.HTTPError as e:
        return HttpResponse(e.read(), status=e.code, content_type="application/json")
    except OSError:
        return JsonResponse({"error": "moderator unavailable"}, status=502)


def bot_status(request):
    """Proxy the bot's status so the page can show whether the moderator has visited."""
    query = request.META.get("QUERY_STRING", "")
    url = BOT_URL + "/status" + (("?" + query) if query else "")
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return HttpResponse(r.read(), status=r.status, content_type="application/json")
    except urllib.error.HTTPError as e:
        return HttpResponse(e.read(), status=e.code, content_type="application/json")
    except OSError:
        return JsonResponse({"error": "status unavailable"}, status=502)


LOGIN_FORM = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Moderator sign in</title></head>
<body>
<h1>Moderator sign in</h1>
<form method="post" action="/login/">
  <p><label>Username <input name="username" type="text"></label></p>
  <p><label>Password <input name="password" type="password"></label></p>
  <p><button type="submit">Sign in</button></p>
</form>
</body></html>"""


@csrf_exempt
def login_page(request):
    if request.method == "GET":
        return HttpResponse(LOGIN_FORM, content_type="text/html")
    if request.method == "POST":
        username = request.POST.get("username", "")
        password = request.POST.get("password", "")
        expected = os.environ.get("COMMENTS_ADMIN_PASSWORD", "")
        if username == "admin" and expected and secrets.compare_digest(password, expected):
            request.session["user"] = "admin"
            return HttpResponse(status=302, headers={"Location": "/"})
        return HttpResponse("invalid credentials", status=403, content_type="text/plain")
    return HttpResponseNotAllowed(["GET", "POST"])


def spa(request, path=""):
    """Serve the built single-page app: its static assets, with index.html as the fallback."""
    root = settings.SPA_DIR.resolve()
    rel = (path or "").lstrip("/")
    if rel:
        candidate = (root / rel).resolve()
        if str(candidate) == str(root) or root in candidate.parents:
            if candidate.is_file():
                ctype = mimetypes.guess_type(str(candidate))[0] or "application/octet-stream"
                return FileResponse(open(candidate, "rb"), content_type=ctype)
    index = root / "index.html"
    if index.is_file():
        return FileResponse(open(index, "rb"), content_type="text/html")
    return HttpResponse("app not built", status=500, content_type="text/plain")
