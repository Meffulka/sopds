"""Synchronous bot services (ORM + files). Call from async code via ``telebot.handlers.run_sync``."""
import hashlib
import logging
from dataclasses import dataclass, field

from constance import config
from django.contrib.postgres.aggregates import StringAgg
from django.core.paginator import Paginator
from django.core.cache import cache
from django.db.models import CharField, Count, F, Func, Max, OuterRef, Subquery, Value

from opds_catalog import annotations, opdsdb
from opds_catalog import settings as opds_settings
from opds_catalog.models import Book, bauthor
from opds_catalog.models import catalog_version
from opds_catalog.search import normalize_search

logger = logging.getLogger("sopds.telebot")

# Hard cap of grouped result rows kept (and cached) per query: a broad 3-letter query can match
# 100k+ books; nobody pages through that, and the user is told to refine the query instead.
MAX_RESULTS = 1000
# Above this many matched books doubles are not grouped: the per-book author-key subquery over
# 100k matches takes ~10 s, so a broad query gets a cheap ungrouped, truncated answer instead.
GROUP_THRESHOLD = 3000


@dataclass(frozen=True)
class BookItem:
    id: int
    title: str
    authors: str
    doubles: int = 1


@dataclass(frozen=True)
class SearchPage:
    query: str
    number: int
    num_pages: int
    count: int
    items: list = field(default_factory=list)
    truncated: bool = False
    grouped: bool = True  # False: too many matches, doubles were not merged


@dataclass(frozen=True)
class BookCard:
    id: int
    title: str
    authors: str
    annotation: str
    format: str
    variants: list


def _match_subqueries(term):
    by_title = Book.objects.filter(search_title__contains=term).values("id")
    by_author = bauthor.objects.filter(author__search_full_name__contains=term).values("book_id")
    return by_title, by_author


def _probe_ids(query):
    """At most ``GROUP_THRESHOLD + 1`` matched ids, cheaply.

    UNION ALL (no dedup) lets PostgreSQL stop at the LIMIT instead of materialising every match;
    duplicates are dropped here.
    """
    by_title, by_author = _match_subqueries(normalize_search(query))
    ids = by_title.union(by_author, all=True)[:GROUP_THRESHOLD + 1]
    return list(dict.fromkeys(row[0] for row in ids.values_list()))


def _matching_books(query):
    term = normalize_search(query)
    # Both lookups stay in SQL: each branch is a plain trigram-index scan (title / author) and the
    # ids are merged by UNION inside "id IN (...)", so no id list ever travels through Python.
    # "title LIKE x OR id IN (subquery)" defeats the trigram index: PostgreSQL falls back to a
    # sequential scan of the whole book table (~3.5 s per query on 1.1M books).
    by_title, by_author = _match_subqueries(term)
    return Book.objects.filter(id__in=by_title.union(by_author))


def _broad_rows(ids):
    """Ungrouped rows of the first ``MAX_RESULTS`` probed ids, ordered by title inside that set."""
    capped = ids[:MAX_RESULTS]
    return list(Book.objects.filter(id__in=capped).order_by("search_title", "-docdate", "id")
                .values_list("id", "title"))


def _author_key():
    """Sorted distinct author surnames of a book (first word of the normalized name).

    Grouping by author ids split doubles: the library stores one author as several rows
    ("Name" / "Name "), and names with/without patronymic. Surnames are what the old bot's
    name-based grouping effectively compared.
    """
    surname = Func(Func(F("author__search_full_name"), function="btrim"), Value(" "), Value(1),
                   function="split_part", output_field=CharField())
    keys = (bauthor.objects.filter(book=OuterRef("pk")).values("book")
            .annotate(k=StringAgg(surname, ",", distinct=True, order_by=surname))
            .values("k"))
    return Subquery(keys, output_field=CharField())


def _rows(query):
    books = _matching_books(query)
    if config.SOPDS_DOUBLES_HIDE:
        # Doubles = same normalized title and same set of authors; newest id represents the group.
        return (books.annotate(auth_key=_author_key())
                .values("search_title", "auth_key")
                .annotate(rep_id=Max("id"), rep_title=Max("title"), doubles=Count("id"))
                .order_by("search_title", "auth_key"))
    return books.values(rep_id=F("id"), rep_title=F("title")).order_by("search_title", "-docdate", "id")


def authors_by_book(book_ids):
    """``{book_id: "A, B"}`` for the given books in one query."""
    names = {}
    rows = (bauthor.objects.filter(book_id__in=book_ids)
            .values_list("book_id", "author__full_name").order_by("author__full_name", "author_id"))
    for book_id, name in rows:
        names.setdefault(book_id, []).append(name)
    return dict((k, ", ".join(v)) for k, v in names.items())


SEARCH_CACHE_TTL = 300  # seconds; a user pages through results within a few minutes


def _cached_rows(query):
    """Capped search result: ``([(rep_id, rep_title, doubles)], truncated, grouped)``, cached per
    normalized query.

    Grouping doubles over thousands of matches is the expensive part of a search; paging
    re-used to run it twice per page (count + slice). New scans show up after the TTL.
    Only the first ``MAX_RESULTS`` rows are fetched and cached; one extra row detects truncation.
    """
    hide = bool(config.SOPDS_DOUBLES_HIDE)
    digest = hashlib.sha1(("%s|%d|%s" % (normalize_search(query), hide, catalog_version())).encode()).hexdigest()
    key = "telebot:search:" + digest
    cached = cache.get(key)
    if cached is None:
        ids = _probe_ids(query) if hide else []
        if len(ids) > GROUP_THRESHOLD:
            rows = [(i, t, 1) for i, t in _broad_rows(ids)]
            cached = (rows, True, False)
        else:
            rows = [(r["rep_id"], r["rep_title"], r.get("doubles", 1))
                    for r in _rows(query)[:MAX_RESULTS + 1]]
            cached = (rows[:MAX_RESULTS], len(rows) > MAX_RESULTS, True)
        cache.set(key, cached, SEARCH_CACHE_TTL)
    return cached


def search_page(query, page, per_page):
    """One page of books whose title or author matches ``query``; ``page`` is clamped to range."""
    all_rows, truncated, grouped = _cached_rows(query)
    paginator = Paginator(all_rows, per_page)
    current = paginator.get_page(max(1, int(page)))
    rows = list(current.object_list)
    authors = authors_by_book([rep_id for rep_id, _, _ in rows]) if rows else {}
    items = [BookItem(id=rep_id, title=title, authors=authors.get(rep_id, ""), doubles=doubles)
             for rep_id, title, doubles in rows]
    return SearchPage(query=query, number=current.number, num_pages=paginator.num_pages,
                      count=paginator.count, items=items, truncated=truncated, grouped=grouped)


def variants_for(fmt):
    """Download variants offered for a book format: orig, zip, epub, kepub, azw3."""
    variants = ["orig"]
    if fmt not in opds_settings.NOZIP_FORMATS:
        variants.append("zip")
    if fmt == "fb2":
        from opds_catalog.services import book_files

        variants += [f for f in book_files.CONVERT_FORMATS if book_files.converter_available(f)]
    return variants


# Variants of buttons sent before fb2cng: mobi is now delivered as azw3.
LEGACY_VARIANTS = {"mobi": "azw3"}


def normalize_variant(variant):
    return LEGACY_VARIANTS.get(variant, variant)


def _inpx_annotation(book):
    """INPX rows carry no annotation; read it from the book file once and store it."""
    try:
        annotation = annotations.extract_annotation(book)
    except Exception as exc:  # missing file or unparsable book: show the card without annotation
        logger.warning("No annotation for book %s: %s", book.id, exc)
        return ""
    Book.objects.filter(id=book.id).update(annotation=annotation[:opdsdb.SIZE_BOOK_ANNOTATION])
    return annotation


def get_book(book_id):
    return Book.objects.filter(id=book_id).first()


def book_card(book_id):
    book = get_book(book_id)
    if book is None:
        return None
    annotation = book.annotation or ""
    if annotation == annotations.ANNOTATION_NOT_YET:
        annotation = _inpx_annotation(book) if book.cat_type == opdsdb.CAT_INP else ""
    return BookCard(id=book.id, title=book.title, authors=authors_by_book([book.id]).get(book.id, ""),
                    annotation=annotation, format=book.format, variants=variants_for(book.format))


def cached_file_id(book_id, variant):
    from telebot.models import TelegramFileCache

    return (TelegramFileCache.objects.filter(book_id=book_id, variant=variant)
            .values_list("file_id", flat=True).first())


def remember_file_id(book_id, variant, file_id):
    from telebot.models import TelegramFileCache

    TelegramFileCache.objects.update_or_create(book_id=book_id, variant=variant, defaults=dict(file_id=file_id))


def forget_file_id(book_id, variant):
    from telebot.models import TelegramFileCache

    TelegramFileCache.objects.filter(book_id=book_id, variant=variant).delete()


# Bot API upload limit for documents.
TELEGRAM_UPLOAD_LIMIT = 50 * 1024 * 1024


class BookNotFound(Exception):
    pass


class VariantUnavailable(Exception):
    pass


@dataclass
class Delivery:
    """Either an open ``stream`` to upload as ``filename`` or, when too large, a web ``url``."""

    stream: object = None
    filename: str = ""
    too_large: bool = False
    url: str = ""


def web_url(site_url, book_id, variant):
    from django.urls import reverse

    if not site_url:
        return ""
    if variant in ("orig", "zip"):
        path = reverse("opds:download", kwargs=dict(book_id=book_id, zip_flag=int(variant == "zip")))
    else:
        path = reverse("opds:convert", kwargs=dict(book_id=book_id, convert_type=variant))
    return site_url.rstrip("/") + path


def prepare_file(book_id, variant, site_url=""):
    """Open the requested variant via ``book_files``; raises BookNotFound / VariantUnavailable /
    ``book_files.BookFileNotFound`` / ``book_files.ConversionError``."""
    from opds_catalog.services import book_files

    from telebot.rendering import variant_file_name

    variant = normalize_variant(variant)
    book = get_book(book_id)
    if book is None:
        raise BookNotFound(book_id)
    if variant not in variants_for(book.format):
        raise VariantUnavailable(variant)

    if variant == "orig" and book_files.resolve(book).size > TELEGRAM_UPLOAD_LIMIT:
        return Delivery(too_large=True, url=web_url(site_url, book.id, variant))  # do not read it at all
    if variant == "orig":
        stream = book_files.open_stream(book)
    elif variant == "zip":
        stream = book_files.zip_stream(book)
    else:
        stream = book_files.convert(book, variant)

    if variant != "orig" and book_files.stream_size(stream) > TELEGRAM_UPLOAD_LIMIT:
        stream.close()
        return Delivery(too_large=True, url=web_url(site_url, book.id, variant))
    return Delivery(stream=stream, filename=variant_file_name(book_files.file_name(book), variant))
