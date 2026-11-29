"""Deferred annotations of INPX books.

The INPX index has no annotation, so INPX books are stored with ``NotYet`` and the
annotation is extracted from the book file later - by the scanner (when
``settings.SOPDS_INPX_FILL_ANNOTATIONS`` is on) or by ``sopds_util fill_annotations`` -
never while rendering a page.
"""
import logging

from django.db import transaction

from book_tools.format import create_bookfile
from opds_catalog.models import SIZE_BOOK_ANNOTATION, Book
from opds_catalog.services import book_files

ANNOTATION_NOT_YET = "NotYet"
_STRIP = " '\\&\n-.#\\`"

logger = logging.getLogger(__name__)


def clean_annotation(raw):
    if not raw:
        return ""
    text = raw if isinstance(raw, str) else raw.decode("utf8", "replace")
    return text.strip(_STRIP)


def extract_annotation(book):
    """Read the book file (archive member) and return its annotation; files are always closed."""
    with book_files.open_stream(book) as f:
        book_data = create_bookfile(f, book.filename)
    return clean_annotation(book_data.description)


def fill_annotations(queryset=None, batch_size=500):
    """Extract annotations for ``NotYet`` books. Returns ``(filled, failed)``.

    A book whose file cannot be read gets an empty annotation so it is not retried forever.
    """
    from opds_catalog.opdsdb import p

    qs = Book.objects.filter(annotation=ANNOTATION_NOT_YET) if queryset is None else queryset
    filled = failed = 0
    last_id = 0
    while True:
        books = list(qs.filter(id__gt=last_id).order_by("id")[:batch_size])
        if not books:
            break
        last_id = books[-1].id
        for book in books:
            try:
                book.annotation = p(extract_annotation(book), SIZE_BOOK_ANNOTATION)
                filled += 1
            except Exception as err:  # corrupt/missing file: log, store empty, keep going
                logger.warning("Annotation of book %s (%s/%s) not extracted: %s",
                               book.id, book.path, book.filename, err)
                book.annotation = ""
                failed += 1
        with transaction.atomic():
            Book.objects.bulk_update(books, ["annotation"])
    return filled, failed
