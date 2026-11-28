"""Authentication guard for book content endpoints (security-hardening)."""
from functools import wraps

from constance import config
from django.http import HttpResponse

from opds_catalog.middleware import BasicAuthMiddleware


def content_auth_required(view):
    """Require a web session or OPDS Basic credentials when SOPDS_AUTH is on.

    Must be the outermost decorator so that cached responses (cache_page)
    are never served to anonymous clients.
    """

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if config.SOPDS_AUTH and not request.user.is_authenticated:
            result = BasicAuthMiddleware().process_request(request)
            if isinstance(result, HttpResponse):
                return result
        return view(request, *args, **kwargs)

    return wrapper
