import os

from django.conf import settings
from django.http import FileResponse, Http404
from django.shortcuts import render

from .models import Document


def index(request):
    return render(request, "documents/index.html", {"documents": Document.objects.all()})


def download(request):
    name = request.GET.get("file", "")
    path = os.path.join(settings.DOCUMENTS_DIR, name)
    try:
        handle = open(path, "rb")
    except OSError:
        raise Http404("Document not found")
    return FileResponse(handle)
