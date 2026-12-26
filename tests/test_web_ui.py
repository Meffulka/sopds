"""Web UI refresh: HTMX partials, live search, bookshelf POST + CSRF, login errors."""
import pytest
from constance import config
from django.contrib.auth.models import User
from django.test import Client

from opds_catalog.models import Book, bookshelf

from .catalog_factory import make_books

HX = {"HTTP_HX_REQUEST": "true"}
PASSWORD = "s3cret-pass"


@pytest.fixture
def library(no_auth):
    make_books(5, prefix="Golden")


@pytest.fixture
def reader(db):
    config.SOPDS_AUTH = True
    user = User.objects.create_user("reader", "r@example.com", PASSWORD)
    make_books(3, prefix="Shelf")
    for book in Book.objects.all():
        bookshelf.objects.create(user=user, book=book)
    return user


def test_full_page_has_chrome(client, library):
    body = client.get("/web/search/books/", {"searchtype": "m", "searchterms": "Golden"}).content.decode()
    assert "<!DOCTYPE html>" in body and 'class="tabbar"' in body
    assert "Golden 0000" in body


def test_hx_request_returns_partial(client, library):
    response = client.get("/web/search/books/", {"searchtype": "m", "searchterms": "Golden"}, **HX)
    body = response.content.decode()
    assert response.status_code == 200
    assert "<!DOCTYPE html>" not in body and 'class="tabbar"' not in body
    assert 'class="card"' in body and "Golden 0000" in body
    assert "HX-Request" in response["Vary"]


@pytest.mark.parametrize("scope, marker", [("all", 'class="card"'), ("title", 'class="card"'),
                                           ("author", 'class="list"'), ("series", 'class="list"')])
def test_scope_switch(client, library, scope, marker):
    term = {"author": "Author", "series": "Saga"}.get(scope, "Golden")
    body = client.get("/web/search/books/", {"scope": scope, "searchterms": term}, **HX).content.decode()
    assert marker in body


def test_scope_all_matches_author_name(client, library):
    body = client.get("/web/search/books/", {"scope": "all", "searchterms": "Author A0001"}).content.decode()
    assert "Golden 0001" in body and "Golden 0002" not in body


def test_live_search_min_length(client, library, django_assert_max_num_queries):
    with django_assert_max_num_queries(3):  # counters/random book only; no book search
        response = client.get("/web/search/books/", {"scope": "all", "searchterms": "Go"}, **HX)
    body = response.content.decode()
    assert response.status_code == 200
    assert "at least 3 characters" in body and 'class="card"' not in body


def test_short_query_without_htmx_still_searches(client, library):
    # alphabet links and old bookmarks use 1-2 char terms with a full page load
    body = client.get("/web/search/books/", {"searchtype": "b", "searchterms": "G"}).content.decode()
    assert "Golden 0000" in body


def test_load_more_link_points_to_next_page(client, no_auth):
    config.SOPDS_MAXITEMS = 2
    try:
        make_books(5, prefix="Paged")
        body = client.get("/web/search/books/", {"searchtype": "m", "searchterms": "Paged"}).content.decode()
    finally:
        config.SOPDS_MAXITEMS = 60
    assert 'hx-select=".cards &gt; *"' in body or 'hx-select=".cards > *"' in body
    assert "page=2" in body


def test_book_detail(client, library):
    book = Book.objects.first()
    body = client.get("/web/search/books/", {"searchtype": "i", "searchterms": book.id}).content.decode()
    assert "<dialog" in body and "<dl" in body and book.title in body


def test_book_detail_compact_mobile_downloads(client, library, settings):
    """Phone download bar: one primary button; other formats + read online in a <details> menu."""
    import re

    settings.SOPDS_FB2_CONVERTER = "/usr/bin/true"
    book = Book.objects.filter(format="fb2").first()
    body = client.get("/web/search/books/", {"searchtype": "i", "searchterms": book.id}).content.decode()
    side = re.search(r'<aside class="side".*?</aside>', body, re.S).group(0)
    menu = re.search(r'<details class="more-formats".*?</details>', side, re.S).group(0)
    assert side.count("btn primary") == 1 and "btn primary" not in menu
    assert "<summary" in menu
    for fmt in ("epub", "kepub", "azw3"):
        assert "/convert/%d/%s/" % (book.id, fmt) in menu
    assert "/download/%d/0/" % book.id in menu  # plain fb2 is a secondary format
    assert "view_html" in menu or "/read/" in menu or "Read online" in menu or "Читать" in menu


def test_title_is_not_injected_into_script(client, no_auth):
    make_books(1, prefix="x');alert(1)//")
    body = client.get("/web/search/books/", {"searchtype": "m", "searchterms": "alert"}).content.decode()
    assert "alert(1)" not in body.replace("&#x27;);alert(1)//", "")
    assert "<script>" not in body


def test_bookshelf_get_is_not_allowed(reader):
    client = Client()
    client.login(username="reader", password=PASSWORD)
    book = Book.objects.first()
    assert client.get("/web/bs/delete/", {"book": book.id}).status_code == 405
    assert client.get("/web/bs/clear/").status_code == 405
    assert bookshelf.objects.filter(user=reader).count() == 3


def test_bookshelf_post_requires_csrf(reader):
    client = Client(enforce_csrf_checks=True)
    client.login(username="reader", password=PASSWORD)
    book = Book.objects.first()
    assert client.post("/web/bs/delete/", {"book": book.id}).status_code == 403
    assert bookshelf.objects.filter(user=reader).count() == 3


def test_bookshelf_delete_and_clear(reader):
    client = Client(enforce_csrf_checks=True)
    client.login(username="reader", password=PASSWORD)
    page = client.get("/web/search/books/", {"searchtype": "u"})
    assert page.status_code == 200 and 'class="shelf"' in page.content.decode()
    token = client.cookies["csrftoken"].value
    book = Book.objects.first()

    response = client.post("/web/bs/delete/", {"book": book.id, "csrfmiddlewaretoken": token})
    assert response.status_code == 302
    assert not bookshelf.objects.filter(user=reader, book=book).exists()

    response = client.post("/web/bs/delete/", {"book": Book.objects.last().id}, HTTP_X_CSRFTOKEN=token, **HX)
    assert response.status_code == 200 and response.content == b""

    response = client.post("/web/bs/clear/", HTTP_X_CSRFTOKEN=token, **HX)
    assert response.status_code == 200 and response["HX-Refresh"] == "true"
    assert not bookshelf.objects.filter(user=reader).exists()


def test_login_form_and_error(db):
    config.SOPDS_AUTH = True
    User.objects.create_user("reader", "r@example.com", PASSWORD)
    client = Client()
    body = client.get("/web/login/").content.decode()
    assert 'action="/web/login/"' in body
    assert 'autocomplete="username"' in body and 'autocomplete="current-password"' in body

    response = client.post("/web/login/", {"username": "reader", "password": "wrong"})
    body = response.content.decode()
    assert response.status_code == 403
    assert 'role="alert"' in body and 'value="reader"' in body

    response = client.post("/web/login/?next=https://evil.example/", {"username": "reader", "password": PASSWORD})
    assert response.status_code == 302 and response["Location"] == "/web/"


def test_html_lang_follows_active_language(client, no_auth):
    saved = config.SOPDS_LANGUAGE
    config.SOPDS_LANGUAGE = "ru-RU"
    try:
        body = client.get("/web/").content.decode()
    finally:
        config.SOPDS_LANGUAGE = saved
    assert '<html lang="ru-ru">' in body
