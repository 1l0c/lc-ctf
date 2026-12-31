import json
from urllib.error import URLError
from urllib.request import urlopen

from django.conf import settings
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from .forms import PreviewForm
from .models import Post
from .previews import PreviewError, fetch_preview


def index(request):
    """Paste a link to see the preview card it will get when shared in the newsroom."""
    preview = error = None
    form = PreviewForm(request.GET or None)
    if form.is_valid():
        try:
            preview = fetch_preview(form.cleaned_data["url"])
        except PreviewError as exc:
            error = str(exc)

    samples = [settings.SITE_URL + reverse("newsroom:post", args=[post.slug])
               for post in Post.objects.all()[:3]]
    return render(request, "newsroom/index.html", {
        "form": form,
        "preview": preview,
        "error": error,
        "samples": samples,
    })


def post_list(request):
    return render(request, "newsroom/post_list.html", {"posts": Post.objects.all()})


def post_detail(request, slug):
    post = get_object_or_404(Post, slug=slug)
    return render(request, "newsroom/post_detail.html", {"post": post})


def equipment(request):
    """Laptops, screens and accessories the IT desk has in stock."""
    items, error = [], None
    try:
        with urlopen(f"{settings.INVENTORY_API_URL}/api/stock/", timeout=3) as response:
            items = json.load(response)["items"]
    except (URLError, OSError, ValueError, KeyError):
        error = "The inventory service is not answering right now. Try again later."
    return render(request, "newsroom/equipment.html", {"items": items, "error": error})
