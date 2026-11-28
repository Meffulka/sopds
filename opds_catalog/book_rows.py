"""Book listing pages for OPDS feeds and the web UI with a fixed number of queries.

One page = the slice query + one prefetch query per relation (authors, genres, series,
series numbers, optionally the user's bookshelf), independent of the page size.
Pages never read archives or write: an annotation that was not extracted yet
(``NotYet``, INPX books) is rendered empty.
"""
from django.db.models import Prefetch
from django.utils.html import strip_tags

from opds_catalog.annotations import ANNOTATION_NOT_YET
from opds_catalog.models import bauthor, bookshelf
from opds_catalog.pagination import PageWindow

# Rows fetched per query while pulling the doubles of the last item from the next page.
DOUBLES_LOOKAHEAD = 60


def _values(objs):
    """Same dicts as ``QuerySet.values()`` (all concrete fields by attname)."""
    return [{f.attname: getattr(o, f.attname) for f in o._meta.concrete_fields} for o in objs]


def with_relations(books, user=None):
    """Prefetch everything a book row needs; ``user`` adds that user's bookshelf entries."""
    books = books.prefetch_related("authors", "genres", "series", "bseries_set")
    if user is not None:
        books = books.prefetch_related(
            Prefetch("bookshelf_set", queryset=bookshelf.objects.filter(user=user), to_attr="user_shelf"))
    return books


def annotation_text(book):
    return "" if book.annotation == ANNOTATION_NOT_YET else strip_tags(book.annotation)


def book_item(row, web=False, with_readtime=False):
    item = {
        "lang_code": row.lang_code, "filename": row.filename, "path": row.path,
        "registerdate": row.registerdate, "id": row.id, "annotation": annotation_text(row),
        "docdate": row.docdate, "format": row.format, "title": row.title,
        "filesize": row.filesize if web else row.filesize // 1000,
        "authors": _values(row.authors.all()), "genres": _values(row.genres.all()),
        "series": _values(row.series.all()),
        "ser_no": [{"ser_no": bs.ser_no} for bs in row.bseries_set.all()],
    }
    if web:
        item["shortpath"] = row.path[row.path.rfind("/") + 1:]
        item["lang"] = row.lang
        item["readtime"] = ([{"readtime": s.readtime} for s in row.user_shelf] if with_readtime else None)
    return item


def _authors_by_book(book_ids):
    result = {book_id: set() for book_id in book_ids}
    for book_id, author_id in bauthor.objects.filter(book_id__in=book_ids).values_list("book_id", "author_id"):
        result[book_id].add(author_id)
    return result


def book_page(books, page_num, per_page, hide_doubles, same_title, half_pages_link=3,
              web=False, user=None):
    """Return ``(items, PageWindow)`` for one page of ``books``.

    With ``hide_doubles`` consecutive books with the same title (``same_title(a, b)``)
    and the same author set collapse into the first one, whose ``doubles`` counts the
    rest - including doubles that continue on the next page. A page starts one row
    early so the previous page's last book can absorb this page's leading doubles.
    """
    books = books.exclude(avail=0)  # logically deleted (SOPDS_DELETE_LOGICAL)
    total = books.count()
    op = PageWindow(total, page_num, per_page, half_pages_link)
    start = op.start - 1 if (hide_doubles and op.start > 0) else op.start
    rows = with_relations(books, user)[start:op.stop]
    items = []
    prev_title, prev_authors = "", set()
    for row in rows:
        p = book_item(row, web=web, with_readtime=user is not None)
        p["doubles"] = 0
        if hide_doubles:
            authors = {a["id"] for a in p["authors"]}
            if items and same_title(p["title"], prev_title) and authors == prev_authors:
                items[-1]["doubles"] += 1
            else:
                items.append(p)
            prev_title, prev_authors = p["title"], authors
        else:
            items.append(p)

    if hide_doubles and items:
        pos = op.stop
        while pos < total:
            chunk = list(books[pos:pos + DOUBLES_LOOKAHEAD].values_list("id", "title"))
            authors = _authors_by_book([book_id for book_id, _ in chunk])
            for book_id, title in chunk:
                if not (same_title(title, prev_title) and authors[book_id] == prev_authors):
                    pos = total
                    break
                items[-1]["doubles"] += 1
            else:
                pos += DOUBLES_LOOKAHEAD
        if op.start != 0:
            items.pop(0)
    return items, op
