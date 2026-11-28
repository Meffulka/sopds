"""Per-request memoisation of constance settings.

``config.X`` with the database backend costs one query per access; a catalog page reads
15-20 keys. Inside a request scope (``ConstanceRequestCacheMiddleware``) the first access
loads every key with one query and later reads are served from a dict that lives only
for that request, so admin changes are visible on the next request. Outside a request
(scanner, management commands) the backend behaves exactly like ``DatabaseBackend``.
"""
from contextlib import contextmanager
from contextvars import ContextVar

from constance import settings as constance_settings
from constance.backends.database import DatabaseBackend

_request_values = ContextVar("sopds_constance_request_values", default=None)
_LOADED = object()


class RequestCachedDatabaseBackend(DatabaseBackend):
    def get(self, key):
        values = _request_values.get()
        if values is None:
            return super().get(key)
        if not values:
            values.update(self.mget(constance_settings.CONFIG))
            values[_LOADED] = True  # marks the dict as loaded even if the table is empty
        if key in values:
            return values[key]
        # Not stored yet: serve the default without persisting it, so GET requests never write.
        return constance_settings.CONFIG[key][0]

    def set(self, key, value):
        super().set(key, value)
        values = _request_values.get()
        if values:
            values[key] = value


@contextmanager
def request_scope():
    token = _request_values.set({})
    try:
        yield
    finally:
        _request_values.reset(token)


class ConstanceRequestCacheMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        with request_scope():
            return self.get_response(request)
