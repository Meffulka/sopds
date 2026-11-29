"""Book covers and thumbnails with a disk cache shared by all web workers.

Layout: ``<cache_dir>/<id % 1000>/<id>-<filesize>[-thumb].jpg``. The book's file size is
part of the name, so a re-scanned book with a changed file gets a fresh cover. A
zero-byte file records "this book has no cover" so coverless books are parsed once.
Files are written to a temp name and renamed, so readers never see partial JPEGs.
"""
import io
import logging
import os
import tempfile

from django.conf import settings
from PIL import Image

from book_tools.format import create_bookfile
from opds_catalog import settings as opds_settings
from opds_catalog.services import book_files

logger = logging.getLogger(__name__)

COVER = "cover"
THUMB = "thumb"


def cache_dir():
    return settings.SOPDS_COVER_CACHE_DIR or os.path.join(settings.SOPDS_TEMP_DIR, "covers")


def etag(book, variant):
    return '"%s-%s-%s"' % (book.id, book.filesize, variant)


def _path(book, variant):
    suffix = "-thumb" if variant == THUMB else ""
    return os.path.join(cache_dir(), str(book.id % 1000), "%s-%s%s.jpg" % (book.id, book.filesize, suffix))


def _read(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:  # missing, or the cache dir is unusable
        return None


def _write(path, data):
    """Atomic write (temp file + rename); cache failures never break the response."""
    try:
        directory = os.path.dirname(path)
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, path)
        except BaseException:
            os.unlink(tmp)
            raise
    except OSError:
        logger.warning("cover cache write failed: %s", path, exc_info=True)


def _extract(book):
    try:
        with book_files.open_stream(book) as fo:
            return create_bookfile(fo, book.filename).extract_cover_memory() or b""
    except Exception:
        logger.debug("cover extraction failed for book %s", book.id, exc_info=True)
        return b""


def _thumbnail(image):
    try:
        img = Image.open(io.BytesIO(image))
        size = (opds_settings.THUMB_SIZE, opds_settings.THUMB_SIZE)
        img.draft("RGB", size)  # JPEG: decode at a reduced scale (DCT scaling), much cheaper
        img = img.convert("RGB")
        img.thumbnail(size, Image.LANCZOS)
        out = io.BytesIO()
        img.save(out, "JPEG")
        return out.getvalue()
    except Exception:
        logger.debug("thumbnail failed", exc_info=True)
        return b""


def get(book, variant=COVER):
    """Cover (or thumbnail) JPEG bytes; ``b""`` when the book has none."""
    path = _path(book, variant)
    data = _read(path)
    if data is not None:
        return data
    cover = get(book, COVER) if variant == THUMB else _extract(book)
    data = _thumbnail(cover) if variant == THUMB and cover else cover
    _write(path, data)
    return data
