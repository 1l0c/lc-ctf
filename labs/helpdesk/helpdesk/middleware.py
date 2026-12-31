import logging

audit = logging.getLogger("audit")

SKIP_PATHS = {"/healthz"}


class RequestLogMiddleware:
    """Writes one audit line per request: who asked for what, and the outcome."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path not in SKIP_PATHS:
            user = request.user.username if request.user.is_authenticated else "-"
            audit.info("request method=%s path=%s status=%s user=%s ip=%s",
                       request.method, request.path, response.status_code, user,
                       request.META.get("REMOTE_ADDR", "-"))
        return response
