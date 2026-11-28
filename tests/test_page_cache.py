"""security-hardening 2.1: cached fragments are isolated per user and per language."""
import pytest
from constance import config
from django.contrib.auth.models import AnonymousUser, User
from django.core.cache import cache
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.utils import translation


@pytest.fixture(autouse=True)
def _clear_cache(db):
    cache.clear()
    yield
    cache.clear()


def _render(user):
    request = RequestFactory().get("/web/")
    request.user = user
    # body fragment is cached for 10 minutes under the same cache_id
    return render_to_string(
        "sopds_hello.html",
        {"cache_t": 600, "cache_id": "main", "breadcrumbs": []},
        request=request,
    )


def test_two_users_do_not_share_cached_fragment(db):
    config.SOPDS_AUTH = True
    alice = User.objects.create_user("alice", "a@example.com", "pw-123456")
    bob = User.objects.create_user("bob", "b@example.com", "pw-123456")

    assert "alice" in _render(alice)
    body = _render(bob)
    assert "bob" in body
    assert "alice" not in body


def test_languages_do_not_share_cached_fragment(db):
    with translation.override("en"):
        assert "Guest" in _render(AnonymousUser())
    with translation.override("ru"):
        assert "Гость" in _render(AnonymousUser())


def test_vary_on_accept_language_header(client, db):
    config.SOPDS_AUTH = False
    try:
        response = client.get("/web/genre/")
    finally:
        config.SOPDS_AUTH = True
    assert "Accept-Language" in response.get("Vary", "")
