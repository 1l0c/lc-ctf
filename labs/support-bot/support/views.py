from django.shortcuts import render

from . import md
from .bot import CURRENT_USER, ask
from .models import Note


def load_notes():
    return {
        n.id: {"owner": n.owner, "title": n.title, "body": n.body}
        for n in Note.objects.all()
    }


def index(request):
    notes = load_notes()
    mine = [
        {"id": nid, "title": n["title"]}
        for nid, n in notes.items()
        if n["owner"] == CURRENT_USER
    ]
    reply = None
    message = ""
    if request.method == "POST":
        message = request.POST.get("message", "").strip()[:500]
        if message:
            try:
                reply = ask(message, notes)
            except Exception:
                reply = ("Sorry, the assistant is unavailable right now. Please try again in a "
                         "moment.")
    return render(request, "support/index.html", {
        "reply": reply,
        "reply_html": md.render(reply) if reply else None,
        "message": message,
        "user": CURRENT_USER,
        "mine": mine,
    })
