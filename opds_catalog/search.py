"""Search-string normalization shared by the scanner, OPDS, web and bot.

Stored search columns (``search_title``, ``search_full_name``, ``search_ser``)
and every query string go through :func:`normalize_search`, so matching is
case-insensitive and treats "е"/"ё" as the same letter.
"""
import unicodedata


def normalize_search(s):
    """NFC -> upper case -> 'Ё' to 'Е'. Whitespace is kept as is (alphabet prefixes)."""
    return unicodedata.normalize("NFC", s or "").upper().replace("Ё", "Е")


# searchtype -> ORM lookup: m = substring, b = prefix, e = exact match.
SEARCH_LOOKUPS = dict(m="contains", b="startswith", e="exact")


def search_q(field, searchtype, terms):
    """Q object matching ``field`` (a normalized search column) against ``terms``.

    Django escapes ``%``/``_`` for contains/startswith, so terms are literal.
    Unknown searchtype raises ValueError.
    """
    lookup = SEARCH_LOOKUPS.get(searchtype)
    if lookup is None:
        raise ValueError("unknown searchtype %r" % (searchtype,))
    from django.db.models import Q
    return Q(("%s__%s" % (field, lookup), normalize_search(terms)))


def search_books(searchtype, terms):
    from opds_catalog.models import Book
    return Book.objects.filter(search_q("search_title", searchtype, terms)).order_by("search_title", "-docdate")


def search_authors(searchtype, terms):
    from opds_catalog.models import Author
    return Author.objects.filter(search_q("search_full_name", searchtype, terms)).order_by("search_full_name")


def search_series(searchtype, terms):
    from opds_catalog.models import Series
    return Series.objects.filter(search_q("search_ser", searchtype, terms))


def book_doubles(book):
    """Books with the same normalized title sharing an author with ``book`` (mode ``d``)."""
    from opds_catalog.models import Book
    return (Book.objects.filter(search_title=book.search_title, authors__in=book.authors.all())
            .exclude(id=book.id).distinct().order_by("search_title", "-docdate"))
