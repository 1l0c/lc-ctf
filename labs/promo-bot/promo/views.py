from django.shortcuts import render

from . import md
from .bot import ask


def index(request):
    reply = None
    message = ""
    if request.method == "POST":
        message = request.POST.get("message", "").strip()[:500]
        if message:
            try:
                reply = ask(message)
            except Exception:
                reply = "Sorry, the assistant is unavailable right now. Please try again in a moment."
    return render(request, "promo/index.html", {
        "reply": reply,
        "reply_html": md.render(reply) if reply else None,
        "message": message,
    })
