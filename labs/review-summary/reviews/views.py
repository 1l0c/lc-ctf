from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from . import md
from .bot import run_summary
from .models import Review, Summary


def index(request):
    error = None
    if request.method == "POST":
        author = request.POST.get("author", "").strip()[:50] or "anonymous"
        body = request.POST.get("body", "").strip()[:2000]
        if body:
            Review.objects.create(author=author, body=body)
            return redirect("reviews:index")
        error = "Please write a review."
    summary = Summary.objects.first()
    return render(request, "reviews/index.html", {
        "reviews": Review.objects.all(),
        "summary": summary,
        "summary_html": md.render(summary.text) if summary else None,
        "error": error,
    })


@require_POST
def summarize(request):
    try:
        run_summary()
    except Exception:
        # Leave the previous summary in place if the model is unavailable.
        pass
    return redirect("reviews:index")
