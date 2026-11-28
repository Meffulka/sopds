"""security-hardening 1.1: content endpoints require auth when SOPDS_AUTH is on."""
import base64

import pytest
from constance import config
from django.contrib.auth.models import User
from django.core.cache import cache

from opds_catalog.models import Book

PASSWORD = "pw-123456"


@pytest.fixture
def fb2_book(scanned_library):
    config.SOPDS_AUTH = True
    return Book.objects.filter(format="fb2").first()


@pytest.fixture
def reader(db):
    return User.objects.create_user("reader", "r@example.com", PASSWORD)


@pytest.fixture(autouse=True)
def _stub_converters(monkeypatch):
    """Converters (fb2c, fb2_to_html.py) are image-only; stub the service layer."""
    import tempfile

    from opds_catalog.services import book_files

    def fake_convert(book, fmt):
        out = tempfile.TemporaryFile()
        out.write(b"converted")
        out.seek(0)
        return out

    monkeypatch.setattr(book_files, "render_html", lambda book: "<html><head></head><body>book</body></html>")
    monkeypatch.setattr(book_files, "convert", fake_convert)


@pytest.fixture(autouse=True)
def _clear_cache(db):
    cache.clear()
    yield
    cache.clear()


def _urls(book):
    return {
        "convert": f"/opds/convert/{book.id}/epub/",
        "view_html": f"/opds/view_html/{book.id}/",
        "cover": f"/opds/cover/{book.id}/",
        "thumb": f"/opds/thumb/{book.id}/",
    }


def _basic(username, password):
    token = base64.b64encode(f"{username}:{password}".encode()).decode()
    return {"HTTP_AUTHORIZATION": f"Basic {token}"}


@pytest.mark.parametrize("name", ["convert", "view_html", "cover", "thumb"])
def test_anonymous_denied(client, fb2_book, name):
    assert client.get(_urls(fb2_book)[name]).status_code == 401


@pytest.mark.parametrize("name", ["view_html", "cover", "thumb"])
def test_basic_auth_allowed(client, fb2_book, reader, name):
    response = client.get(_urls(fb2_book)[name], **_basic("reader", PASSWORD))
    assert response.status_code == 200


@pytest.mark.parametrize("name", ["view_html", "cover", "thumb"])
def test_session_allowed(client, fb2_book, reader, name):
    client.login(username="reader", password=PASSWORD)
    assert client.get(_urls(fb2_book)[name]).status_code == 200


def test_wrong_basic_password_denied(client, fb2_book, reader):
    response = client.get(_urls(fb2_book)["cover"], **_basic("reader", "nope"))
    assert response.status_code == 401


@pytest.mark.parametrize("name", ["view_html", "cover", "thumb"])
def test_auth_disabled_allows_anonymous(client, fb2_book, name):
    config.SOPDS_AUTH = False
    assert client.get(_urls(fb2_book)[name]).status_code == 200


def test_cached_cover_not_served_to_anonymous(client, fb2_book, reader):
    url = _urls(fb2_book)["cover"]
    assert client.get(url, **_basic("reader", PASSWORD)).status_code == 200
    client.logout()
    assert client.get(url).status_code == 401
