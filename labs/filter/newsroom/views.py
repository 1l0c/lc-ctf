from django.core.exceptions import FieldError, ValidationError
from django.db import Error as DatabaseError
from django.shortcuts import render

from .models import Briefing, Release

TEAMS = ["Engineering", "Facilities", "Finance", "People", "Security"]


def release_list(request):
    try:
        releases = list(Release.objects.filter(**request.GET.dict()))
        error = None
    except (FieldError, ValidationError, ValueError, TypeError, DatabaseError):
        releases = []
        error = "Those filters could not be applied."
    return render(request, "newsroom/list.html", {
        "releases": releases,
        "teams": TEAMS,
        "error": error,
    })


def briefing(request):
    context = {"attempted": False, "briefing": None}
    if request.method == "POST":
        code = request.POST.get("code", "").strip().upper()
        context["attempted"] = True
        embargoed = Release.objects.exclude(embargo_code="").first()
        if embargoed and code == embargoed.embargo_code:
            context["briefing"] = Briefing.objects.get()
    return render(request, "newsroom/briefing.html", context)
