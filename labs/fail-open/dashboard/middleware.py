from django.conf import settings

from .access import issue_token


class AccessTokenMiddleware:
    """Gives every visitor without an access token a standard "user" token."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        issued = None
        if not request.COOKIES.get(settings.ACCESS_COOKIE_NAME):
            issued = issue_token("visitor", "user")
            request.COOKIES[settings.ACCESS_COOKIE_NAME] = issued
        response = self.get_response(request)
        if issued:
            response.set_cookie(settings.ACCESS_COOKIE_NAME, issued,
                                max_age=settings.ACCESS_TOKEN_MAX_AGE, samesite="Lax")
        return response
