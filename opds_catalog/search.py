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


def parse_lang_code(value):
    """Alphabet ``lang`` parameter -> int; anything outside ``lang_menu`` is a 404."""
    from django.http import Http404
    from opds_catalog.models import lang_menu
    try:
        code = int(value)
    except (TypeError, ValueError):
        raise Http404("unknown lang") from None
    if code not in lang_menu:
        raise Http404("unknown lang")
    return code


class AlphabetItem:
    """One alphabet bucket: ``id`` = prefix, ``cnt`` = rows, ``l`` = prefix length requested."""

    __slots__ = ("id", "cnt", "l")

    def __init__(self, id, cnt, l):  # noqa: E741 - names kept for templates/feeds
        self.id, self.cnt, self.l = id, cnt, l


def alphabet(model, field, chars, lang_code=0):
    """Group ``model`` rows by the first ``len(chars)+1`` chars of normalized ``field``.

    ``chars`` is normalized and used only as a literal (escaped) prefix parameter.
    """
    from django.db.models import Count, Q
    from django.db.models.functions import Substr
    prefix = normalize_search(chars)
    length = len(prefix) + 1
    qs = model.objects.filter(Q(("%s__startswith" % field, prefix)))
    if lang_code:
        qs = qs.filter(lang_code=lang_code)
    rows = (qs.annotate(prefix=Substr(field, 1, length)).values("prefix")
            .annotate(cnt=Count("id")).order_by("prefix"))
    return [AlphabetItem(r["prefix"], r["cnt"], length) for r in rows]
