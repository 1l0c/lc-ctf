"""Serves the GraphiQL console's JavaScript and CSS from this project.

graphene-django's stock GraphiQL template loads them from a public CDN, which some
networks block. The files in vendor/graphiql/ are the exact versions graphene-django 2.16.0
pins (the template keeps the same integrity hashes).
"""
from django.conf import settings
from django.http import FileResponse, Http404

VENDOR_DIR = settings.BASE_DIR / "vendor" / "graphiql"

ASSETS = {
    "graphiql.min.css": "text/css",
    "graphiql.min.js": "text/javascript",
    "react.production.min.js": "text/javascript",
    "react-dom.production.min.js": "text/javascript",
    "fetch.umd.js": "text/javascript",
    "subscriptions-transport-ws.js": "text/javascript",
    "graphene-graphiql.js": "text/javascript",
}


def graphiql_asset(request, name):
    content_type = ASSETS.get(name)
    if content_type is None:
        raise Http404("No such asset")
    response = FileResponse(open(VENDOR_DIR / name, "rb"), content_type=content_type)
    response["Cache-Control"] = "public, max-age=86400"
    return response
