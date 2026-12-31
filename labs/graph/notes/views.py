from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie


@ensure_csrf_cookie
def index(request):
    # The page loads the notes from the GraphQL API in the browser.
    return render(request, "notes/index.html")
