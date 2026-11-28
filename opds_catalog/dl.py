# -*- coding: utf-8 -*-
"""Book download / conversion / cover views.

File handling lives in ``opds_catalog.services.book_files``; views only do
auth/bookshelf bookkeeping and map service errors to HTTP responses.
"""

import io
import logging
import os

from django.http import FileResponse, Http404, HttpResponse, HttpResponseServerError
from django.shortcuts import get_object_or_404
from functools import wraps

from django.views.decorators.cache import cache_page

from opds_catalog.models import Book, bookshelf
from opds_catalog import settings
from opds_catalog.services import book_files

from book_tools.format import create_bookfile, mime_detector
from book_tools.format.mimetype import Mimetype

from constance import config
from PIL import Image

from opds_catalog.middleware import BasicAuthMiddleware
from opds_catalog.auth import content_auth_required

logger = logging.getLogger(__name__)

HTML_VIEW_STYLE = """
            <style>
            body {
                max-width: 900px;
                margin: auto;
                padding: 20px;
                font-size: 1.1rem;
                line-height: 1.6;
                color: #ddd;
                background-color: #1b1b1b;
            }

            a {
                color: #8ecfff;
            }
            </style>
            </head>
            """


def getFileName(book):
    """Kept for callers (Telegram bot); see ``book_files.file_name``."""
    return book_files.file_name(book)


def _attachment(stream, filename, content_type, size):
    response = FileResponse(stream)
    response["Content-Type"] = '%s; name="%s"' % (content_type, filename)
    response["Content-Disposition"] = 'attachment; filename="%s"' % filename
    response["Content-Transfer-Encoding"] = 'binary'
    response["Content-Length"] = str(size)
    return response


def Download(request, book_id, zip_flag):
    """ Загрузка файла книги """
    book = get_object_or_404(Book, id=book_id)

    if config.SOPDS_AUTH:
        if not request.user.is_authenticated:
            bau = BasicAuthMiddleware()
            request = bau.process_request(request)
            if not hasattr(request, 'user'):
                return request
        if request.user.is_authenticated:
            bookshelf.objects.get_or_create(user=request.user, book=book)

    transname = book_files.file_name(book)
    try:
        if zip_flag == '1':
            stream = book_files.zip_stream(book)
            size = book_files.stream_size(stream)
            content_type = Mimetype.FB2_ZIP if book.format == 'fb2' else Mimetype.ZIP
            return _attachment(stream, transname + '.zip', content_type, size)
        size = book_files.resolve(book).size
        stream = book_files.open_stream(book)
        return _attachment(stream, transname, mime_detector.fmt(book.format), size)
    except book_files.BookFileNotFound:
        raise Http404


@content_auth_required
def ViewHtml(request, book_id):
    book = get_object_or_404(Book, id=book_id)

    if book.format.lower() != "fb2":
        raise Http404

    try:
        html = book_files.render_html(book)
    except book_files.BookFileNotFound:
        raise Http404
    except book_files.ConversionError:
        logger.exception("fb2->html failed for book %s", book.id)
        return HttpResponseServerError("Conversion failed")

    return HttpResponse(html.replace("</head>", HTML_VIEW_STYLE), content_type="text/html; charset=utf-8")


def lazy_cache_page(view):
    """cache_page whose timeout is read from constance per request, not at import time.

    Reading constance at import hits the database while the URLconf is imported
    (system checks, migrate on an empty database).
    """
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        return cache_page(config.SOPDS_CACHE_TIME)(view)(request, *args, **kwargs)

    return wrapper


# Новая версия (0.42) процедуры извлечения обложек из файлов книг fb2, epub, mobi
@content_auth_required
@lazy_cache_page
def Cover(request, book_id, thumbnail=False):
    """ Загрузка обложки """
    book = get_object_or_404(Book, id=book_id)
    response = HttpResponse()

    try:
        with book_files.open_stream(book) as fo:
            image = create_bookfile(fo, book.filename).extract_cover_memory()
    except Exception:
        image = None

    if image:
        response["Content-Type"] = 'image/jpeg'
        if thumbnail:
            thumb = Image.open(io.BytesIO(image)).convert('RGB')
            thumb.thumbnail((settings.THUMB_SIZE, settings.THUMB_SIZE), Image.LANCZOS)
            tfile = io.BytesIO()
            thumb.save(tfile, 'JPEG')
            image = tfile.getvalue()
        response.write(image)

    if not image:
        if os.path.exists(config.SOPDS_NOCOVER_PATH):
            response["Content-Type"] = 'image/jpeg'
            with open(config.SOPDS_NOCOVER_PATH, "rb") as f:
                response.write(f.read())
        else:
            raise Http404

    return response

@content_auth_required
def Thumbnail(request, book_id):
    return Cover(request, book_id, True)


@content_auth_required
def ConvertFB2(request, book_id, convert_type):
    """ Выдача файла книги после конвертации в EPUB или mobi """
    book = get_object_or_404(Book, id=book_id)

    if book.format != 'fb2' or convert_type not in book_files.CONVERT_FORMATS:
        raise Http404

    if config.SOPDS_AUTH and request.user.is_authenticated:
        bookshelf.objects.get_or_create(user=request.user, book=book)

    name, _ = os.path.splitext(book_files.file_name(book))
    dlfilename = "%s.%s" % (name, convert_type)

    try:
        stream = book_files.convert(book, convert_type)
    except (book_files.BookFileNotFound, book_files.ConverterUnavailable):
        raise Http404
    except book_files.ConversionError:
        logger.exception("fb2->%s failed for book %s", convert_type, book.id)
        return HttpResponseServerError("Conversion failed")

    return _attachment(stream, dlfilename, mime_detector.fmt(convert_type), book_files.stream_size(stream))
