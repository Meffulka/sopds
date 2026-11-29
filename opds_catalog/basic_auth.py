"""OPDS HTTP Basic authentication with an in-process verification cache.

OPDS readers resend ``Authorization: Basic`` on every request and keep no cookies.
Verifying the password (PBKDF2, ~1M iterations) and creating a session row each time
made every catalog page cost >100 ms and grew ``django_session`` without bound.

Successful verifications are cached for ``CACHE_TTL`` seconds, keyed by
sha256(header). Each entry stores the user pk and a fingerprint of the stored
password hash; a hit re-reads the user (one indexed query) and is honoured only if
the user is still active and the hash is unchanged, so a password change or
deactivation takes effect immediately. Failed attempts are never cached.
"""
import base64
import binascii
import hashlib
import threading
import time
from collections import OrderedDict

from constance import config
from django.contrib import auth
from django.contrib.auth import get_user_model
from django.http import HttpResponse

CACHE_TTL = 300
CACHE_MAX_ENTRIES = 1024

_cache: "OrderedDict[str, tuple[int, str, float]]" = OrderedDict()
_lock = threading.Lock()


def clear_cache():
    with _lock:
        _cache.clear()


def unauthorized():
    response = HttpResponse(
        "<html><title>Auth required</title><body><h1>Authorization Required</h1></body></html>",
        content_type="text/html",
        status=401,
    )
    response["WWW-Authenticate"] = 'Basic realm="OPDS"'
    return response


def parse_basic(header):
    """Return (username, password) or None for anything that is not well-formed Basic."""
    method, _, data = (header or "").partition(" ")
    if method.lower() != "basic" or not data.strip():
        return None
    try:
        decoded = base64.b64decode(data.strip(), validate=True).decode("utf-8")
    except (binascii.Error, ValueError):  # UnicodeDecodeError is a ValueError
        return None
    username, sep, password = decoded.partition(":")
    if not sep or not username:
        return None
    return username, password


def _fingerprint(user):
    return hashlib.sha256(user.password.encode()).hexdigest()


def _cached_user(key):
    with _lock:
        entry = _cache.get(key)
        if entry is None:
            return None
        pk, fingerprint, expires = entry
        if expires <= time.monotonic():
            del _cache[key]
            return None
        _cache.move_to_end(key)
    user = get_user_model()._default_manager.filter(pk=pk).first()
    if user is None or not user.is_active or _fingerprint(user) != fingerprint:
        with _lock:
            _cache.pop(key, None)
        return None
    return user


def _remember(key, user):
    with _lock:
        _cache[key] = (user.pk, _fingerprint(user), time.monotonic() + CACHE_TTL)
        _cache.move_to_end(key)
        while len(_cache) > CACHE_MAX_ENTRIES:
            _cache.popitem(last=False)


def authenticate_basic(request):
    """Return the active user named by the request's Basic credentials, or None."""
    header = request.META.get("HTTP_AUTHORIZATION", "")
    credentials = parse_basic(header)
    if credentials is None:
        return None
    key = hashlib.sha256(header.encode("utf-8", "surrogateescape")).hexdigest()
    user = _cached_user(key)
    if user is not None:
        return user
    username, password = credentials
    user = auth.authenticate(request, username=username, password=password)
    if user is None or not user.is_active:
        return None
    _remember(key, user)
    return user


def require_opds_auth(request):
    """Ensure the request is authenticated when SOPDS_AUTH is on.

    Returns None on success (``request.user`` is set, no session is created) or a
    401 response. A logged-in web session is accepted as-is.
    """
    if not config.SOPDS_AUTH:
        return None
    if request.user.is_authenticated:
        return None
    user = authenticate_basic(request)
    if user is None:
        return unauthorized()
    request.user = user
    return None
