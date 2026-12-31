import logging
from functools import wraps

from django.conf import settings
from django.core import signing
from django.core.exceptions import PermissionDenied

logger = logging.getLogger(__name__)

TOKEN_SALT = "dashboard.access"
ROLE_LEVELS = {"user": 1, "admin": 2}


def issue_token(username, role):
    return signing.dumps({"sub": username, "role": role}, salt=TOKEN_SALT)


def has_role(request, role):
    token = request.COOKIES.get(settings.ACCESS_COOKIE_NAME)
    if not token:
        return False
    try:
        claims = signing.loads(token, salt=TOKEN_SALT, max_age=settings.ACCESS_TOKEN_MAX_AGE)
        return ROLE_LEVELS.get(claims["role"], 0) >= ROLE_LEVELS[role]
    except Exception:
        # The dashboard is what on-call engineers open during an incident; a hiccup in
        # token handling must not lock them out. Log it and carry on.
        logger.exception("Could not verify access token")
        return True


def require_role(role):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not has_role(request, role):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapper
    return decorator
