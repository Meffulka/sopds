"""uz1.3 / uz1.4: cover disk cache, ETag/304, single zip open, bounded caches."""
import base64
import io
import zipfile

import pytest
from constance import config
from django.conf import settings as django_settings
from django.contrib.auth.models import AnonymousUser, User
from django.core.cache import cache
from django.test import Client, RequestFactory
from PIL import Image

from opds_catalog import models
from opds_catalog.models import Book, Counter
from opds_catalog.services import book_files, covers

PASSWORD = "pw-123456"


@pytest.fixture
def cover_dir(tmp_path, settings):
    settings.SOPDS_COVER_CACHE_DIR = str(tmp_path / "covers")
    return tmp_path / "covers"


@pytest.fixture
def epub(scanned_library, cover_dir):
    config.SOPDS_AUTH = True
    yield Book.objects.get(filename="mirer.epub")
    config.SOPDS_AUTH = True


@pytest.fixture
def reader(db):
    return User.objects.create_user("reader", "r@example.com", PASSWORD)


def _basic():
    token = base64.b64encode(f"reader:{PASSWORD}".encode()).decode()
    return {"HTTP_AUTHORIZATION": f"Basic {token}"}


def _count_extractions(monkeypatch):
    calls = []
    real = covers.create_bookfile

    def counting(*args, **kwargs):
        calls.append(args)
        return real(*args, **kwargs)

    monkeypatch.setattr(covers, "create_bookfile", counting)
    return calls


@pytest.mark.parametrize("url", ["/opds/cover/%d/", "/opds/thumb/%d/"])
def test_disk_cache_hit_skips_parsing(client, epub, reader, monkeypatch, cover_dir, url):
    calls = _count_extractions(monkeypatch)
    first = client.get(url % epub.id, **_basic())
    assert first.status_code == 200 and first.content
    assert len(calls) == 1
    second = client.get(url % epub.id, **_basic())
    assert second.content == first.content
    assert len(calls) == 1, "second request must be served from disk"
    assert list(cover_dir.rglob("%d-*.jpg" % epub.id))
    assert not list(cover_dir.rglob("*.tmp"))


def test_default_cover_dir_under_temp_dir(settings, tmp_path):
    settings.SOPDS_COVER_CACHE_DIR = ""
    settings.SOPDS_TEMP_DIR = str(tmp_path)
    assert covers.cache_dir() == str(tmp_path / "covers")


def test_thumbnail_is_downscaled(client, epub, reader):
    data = client.get("/opds/thumb/%d/" % epub.id, **_basic()).content
    img = Image.open(io.BytesIO(data))
    assert img.format == "JPEG" and max(img.size) <= 300


def test_regenerates_when_filesize_changes(epub, monkeypatch):
    calls = _count_extractions(monkeypatch)
    covers.get(epub)
    covers.get(epub)
    assert len(calls) == 1
    epub.filesize += 1
    covers.get(epub)
    assert len(calls) == 2


def test_coverless_book_parsed_once(scanned_library, cover_dir, monkeypatch):
    book = Book.objects.get(filename="262001.fb2")
    monkeypatch.setattr(covers, "_extract", lambda b: b"")
    assert covers.get(book) == b""
    monkeypatch.setattr(covers, "_extract", lambda b: pytest.fail("parsed again"))
    assert covers.get(book) == b""


def test_cache_write_failure_still_serves(epub, settings, tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    settings.SOPDS_COVER_CACHE_DIR = str(blocker / "covers")  # cannot mkdir under a file
    assert covers.get(epub)


def test_etag_and_304(client, epub, reader):
    r = client.get("/opds/cover/%d/" % epub.id, **_basic())
    assert r["ETag"] == '"%d-%d-cover"' % (epub.id, epub.filesize)
    assert r["Cache-Control"] == "private, max-age=86400"
    r2 = client.get("/opds/cover/%d/" % epub.id, HTTP_IF_NONE_MATCH=r["ETag"], **_basic())
    assert r2.status_code == 304 and not r2.content
    thumb = client.get("/opds/thumb/%d/" % epub.id, HTTP_IF_NONE_MATCH=r["ETag"], **_basic())
    assert thumb.status_code == 200, "variants have distinct ETags"


@pytest.mark.parametrize("url", ["/opds/cover/%d/", "/opds/thumb/%d/"])
def test_anonymous_gets_401_even_with_matching_etag(client, epub, reader, url):
    etag = client.get(url % epub.id, **_basic())["ETag"]
    r = Client().get(url % epub.id, HTTP_IF_NONE_MATCH=etag)  # fresh client: no session
    assert r.status_code == 401
    assert b"JFIF" not in r.content


def test_nocover_fallback(client, scanned_library, cover_dir, monkeypatch, tmp_path):
    book = Book.objects.get(filename="262001.fb2")
    monkeypatch.setattr(covers, "_extract", lambda b: b"")
    nocover = tmp_path / "nocover.jpg"
    nocover.write_bytes(b"NOCOVER")
    config.SOPDS_NOCOVER_PATH = str(nocover)
    r = client.get("/opds/cover/%d/" % book.id)
    assert r.status_code == 200 and r.content == b"NOCOVER"
    config.SOPDS_NOCOVER_PATH = str(tmp_path / "absent.jpg")
    assert client.get("/opds/cover/%d/" % book.id).status_code == 404


def _count_zip_opens(monkeypatch):
    opens = []
    real = zipfile.ZipFile.__init__

    def counting(self, file, mode="r", *args, **kwargs):
        if mode == "r":
            opens.append(file)
        return real(self, file, mode, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, "__init__", counting)
    return opens


def test_open_book_single_zip_open(scanned_library, monkeypatch):
    book = Book.objects.get(filename="539273.fb2")
    opens = _count_zip_opens(monkeypatch)
    stream, size = book_files.open_book(book)
    with stream:
        assert len(stream.read()) == size
    assert len(opens) == 1


def test_download_single_zip_open(client, scanned_library, monkeypatch):
    book = Book.objects.get(filename="539273.fb2")
    opens = _count_zip_opens(monkeypatch)
    r = client.get("/opds/download/%d/0/" % book.id)
    assert r.status_code == 200
    assert int(r["Content-Length"]) == len(b"".join(r.streaming_content))
    assert len(opens) == 1


def test_open_book_missing_raises(scanned_library):
    book = Book.objects.get(filename="539273.fb2")
    book.filename = "missing.fb2"
    with pytest.raises(book_files.BookFileNotFound):
        book_files.open_book(book)


def test_create_bookfile_buffers_only_unseekable(data_dir):
    from book_tools.format import _needs_buffer

    with open("%s/262001.fb2" % data_dir, "rb") as f:
        assert not _needs_buffer(f)

    class Pipe(io.RawIOBase):
        def readable(self):
            return True

    assert _needs_buffer(Pipe())
    with zipfile.ZipFile("%s/books.zip" % data_dir) as z, z.open(z.namelist()[0]) as member:
        assert _needs_buffer(member)


def test_caches_bounded():
    default = django_settings.CACHES["default"]
    assert default["BACKEND"].endswith("LocMemCache")
    assert default["OPTIONS"]["MAX_ENTRIES"] > 0
    assert default["TIMEOUT"] > 0


def test_cache_vary_changes_after_scan(db):
    from sopds_web_backend.views import sopds_processor

    cache.clear()
    request = RequestFactory().get("/web/")
    request.user = AnonymousUser()
    before = sopds_processor(request)["cache_vary"]
    Counter.objects.update(models.counter_allbooks, 1)
    Counter.objects.filter(name=models.counter_allbooks).update(
        update_time=Counter.objects.get(name=models.counter_allbooks).update_time.replace(year=2030))
    cache.clear()  # the memoized version expires after CATALOG_VERSION_TTL
    after = sopds_processor(request)["cache_vary"]
    assert after != before
    assert models.catalog_version() > 0
    cache.clear()
