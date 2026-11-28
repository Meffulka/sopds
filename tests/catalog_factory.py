"""Deterministic synthetic catalog data for pagination / query-budget tests."""
from opds_catalog import opdsdb
from opds_catalog.models import Author, Book, Catalog, Genre, Series, bauthor, bgenre, bseries


def make_catalog(name="synthetic", parent=None):
    return Catalog.objects.create(cat_name=name, path=name, parent=parent, cat_type=opdsdb.CAT_NORMAL)


def make_books(n, catalog=None, prefix="Book", doubles_every=0):
    """Create ``n`` books, each with 2 authors, 1 genre and 1 series (ser_no = index).

    ``doubles_every=k`` makes every k-th book a double (same title/authors) of the previous one.
    """
    catalog = catalog or make_catalog()
    genre = Genre.objects.create(genre="sf", section="Fiction", subsection="Science fiction")
    series = Series.objects.create(ser="Saga", search_ser="SAGA", lang_code=2)
    books = []
    authors = None
    title = None
    for i in range(n):
        is_double = doubles_every and i and i % doubles_every == 0
        if not is_double:
            title = "%s %04d" % (prefix, i)
            authors = [
                Author.objects.create(full_name="Author A%04d" % i, search_full_name="AUTHOR A%04d" % i,
                                      lang_code=2),
                Author.objects.create(full_name="Author B%04d" % i, search_full_name="AUTHOR B%04d" % i,
                                      lang_code=2),
            ]
        book = Book.objects.create(
            filename="%s_%04d.fb2" % (prefix.lower(), i), path=catalog.path, filesize=12345, format="fb2",
            catalog=catalog, cat_type=opdsdb.CAT_NORMAL, docdate="2020-01-%02d" % (i % 28 + 1), lang="en",
            title=title, search_title=title.upper(), annotation="Annotation %d" % i, lang_code=2, avail=2,
        )
        for a in authors:
            bauthor.objects.create(book=book, author=a)
        bgenre.objects.create(book=book, genre=genre)
        bseries.objects.create(book=book, ser=series, ser_no=i)
        books.append(book)
    return catalog, books
