"""Authentication guard for book content endpoints (security-hardening)."""
from functools import wraps

from opds_catalog.basic_auth import require_opds_auth


def content_auth_required(view):
    """Require a web session or OPDS Basic credentials when SOPDS_AUTH is on.

    Must be the outermost decorator so that cached responses (cache_page)
    are never served to anonymous clients.
    """

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        denied = require_opds_auth(request)
        if denied is not None:
            return denied
        return view(request, *args, **kwargs)

    return wrapper
