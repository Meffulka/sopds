"""Single place for locating, streaming, zipping and converting book files.

Used by the web views (``opds_catalog.dl``) and the Telegram bot. Views keep
their auth / bookshelf logic and only translate exceptions from here into HTTP
responses:

* ``BookFileNotFound``  -> 404
* ``ValueError``        -> 404 (unsupported format / not an fb2)
* ``ConverterUnavailable`` -> 404 (converter not configured)
* ``ConversionError``   -> 500
"""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass

from constance import config
from django.conf import settings

from opds_catalog import opdsdb, utils
from opds_catalog.ziputil import open_zip

CHUNK = 64 * 1024
SPOOL_MAX = 8 * 1024 * 1024
# Public format name -> ``fbc convert --to`` target (rupor-github/fb2cng).
CONVERT_FORMATS = {"epub": "epub3", "kepub": "kepub", "azw3": "azw3"}
# Legacy names still accepted in URLs / bot callbacks: mobi is served as azw3.
FORMAT_ALIASES = {"mobi": "azw3"}
# Download file extension and MIME type per public format.
OUTPUT_EXTENSIONS = {"epub": "epub", "kepub": "kepub.epub", "azw3": "azw3"}
HTML_CONVERTER = os.path.join(settings.BASE_DIR, "convert", "fb2_to_html.py")


class BookFileNotFound(Exception):
    """The book's file (or its archive / archive member) is missing."""


class ConversionError(Exception):
    """The converter failed, timed out or produced no output."""


class ConverterUnavailable(ConversionError):
    """No converter is configured for the requested format."""


@dataclass(frozen=True)
class BookLocation:
    path: str                  # plain file path, or the archive path
    archive: str | None        # archive path for zip/inpx books, else None
    member: str | None         # member name inside the archive
    size: int


def _base_path(book):
    full_path = os.path.normpath(os.path.join(config.SOPDS_ROOT_LIB, book.path))
    if book.cat_type == opdsdb.CAT_INP:
        # <dir>/<x.inpx>/<y.inp>/<z.zip> -> <dir>/<z.zip>
        inp_path, zip_name = os.path.split(full_path)
        inpx_path, _ = os.path.split(inp_path)
        root, _ = os.path.split(inpx_path)
        full_path = os.path.join(root, zip_name)
    return full_path


def resolve(book):
    """Return the ``BookLocation`` of a book or raise ``BookFileNotFound``."""
    base = _base_path(book)
    if book.cat_type == opdsdb.CAT_NORMAL:
        path = os.path.join(base, book.filename)
        if not os.path.isfile(path):
            raise BookFileNotFound(path)
        return BookLocation(path=path, archive=None, member=None, size=os.path.getsize(path))
    if book.cat_type in (opdsdb.CAT_ZIP, opdsdb.CAT_INP):
        if not os.path.isfile(base):
            raise BookFileNotFound(base)
        try:
            with open(base, "rb") as fz, open_zip(fz) as z:
                info = z.getinfo(book.filename)
        except (KeyError, zipfile.BadZipFile) as exc:
            raise BookFileNotFound("%s:%s" % (base, book.filename)) from exc
        return BookLocation(path=base, archive=base, member=book.filename, size=info.file_size)
    raise BookFileNotFound("unknown cat_type %r" % book.cat_type)


class _ArchiveMemberStream:
    """Readable stream of a zip member that closes the archive with itself."""

    def __init__(self, archive_path, member):
        self._fz = open(archive_path, "rb")
        try:
            self._z = open_zip(self._fz)
            self.size = self._z.getinfo(member).file_size
            self._fo = self._z.open(member)
        except Exception:
            self._fz.close()
            raise

    def __getattr__(self, name):
        # readline/readinto/peek/... used by parsers (covers) are delegated.
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._fo, name)

    def read(self, size=-1):
        return self._fo.read(size)

    def seek(self, *args):
        return self._fo.seek(*args)

    def tell(self):
        return self._fo.tell()

    def seekable(self):
        return self._fo.seekable()

    def close(self):
        for f in (self._fo, self._z, self._fz):
            try:
                f.close()
            except Exception:
                pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def open_book(book):
    """Open the original book bytes; return ``(stream, size)`` (caller closes the stream).

    The file / zip central directory is opened exactly once (no separate ``resolve``).
    """
    base = _base_path(book)
    if book.cat_type == opdsdb.CAT_NORMAL:
        path = os.path.join(base, book.filename)
        try:
            f = open(path, "rb")
        except (FileNotFoundError, IsADirectoryError, NotADirectoryError) as exc:
            raise BookFileNotFound(path) from exc
        return f, os.fstat(f.fileno()).st_size
    if book.cat_type in (opdsdb.CAT_ZIP, opdsdb.CAT_INP):
        try:
            stream = _ArchiveMemberStream(base, book.filename)
        except (FileNotFoundError, IsADirectoryError, NotADirectoryError,
                KeyError, zipfile.BadZipFile) as exc:
            raise BookFileNotFound("%s:%s" % (base, book.filename)) from exc
        return stream, stream.size
    raise BookFileNotFound("unknown cat_type %r" % book.cat_type)


def open_stream(book):
    """Open the original book bytes as a binary stream (caller closes it)."""
    return open_book(book)[0]


def file_name(book):
    """ASCII download name: transliterated title (SOPDS_TITLE_AS_FILENAME) or stored name."""
    if config.SOPDS_TITLE_AS_FILENAME:
        name = utils.translit(book.title + "." + book.format)
    else:
        name = utils.translit(book.filename)
    return utils.to_ascii(name).replace("/", "_").replace("\\", "_")


def zip_stream(book):
    """Zip containing only this book; returned spooled file is positioned at 0."""
    out = tempfile.SpooledTemporaryFile(max_size=SPOOL_MAX)
    try:
        with open_stream(book) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
            with zo.open(file_name(book), "w") as dst:
                shutil.copyfileobj(src, dst, CHUNK)
        out.seek(0)
        return out
    except Exception:
        out.close()
        raise


def zip_bytes(book):
    with zip_stream(book) as f:
        return f.read()


def stream_size(f):
    """Size of a seekable stream without consuming it."""
    pos = f.tell()
    f.seek(0, os.SEEK_END)
    size = f.tell()
    f.seek(pos)
    return size


def normalize_format(fmt):
    """Canonical conversion format for ``fmt`` (aliases resolved) or ``None`` if unsupported."""
    fmt = FORMAT_ALIASES.get(fmt, fmt)
    return fmt if fmt in CONVERT_FORMATS else None


def _abs(path):
    if path and not os.path.isabs(path):
        path = os.path.join(settings.BASE_DIR, path)
    return path


def converter_path(fmt=None):
    """Configured fbc binary ('' if none); relative paths are under BASE_DIR."""
    return _abs(getattr(settings, "SOPDS_FB2_CONVERTER", "") or "")


def converter_config():
    """Optional fbc YAML configuration ('' if none)."""
    return _abs(getattr(settings, "SOPDS_FB2_CONVERTER_CONFIG", "") or "")


def converter_available(fmt):
    return normalize_format(fmt) is not None and bool(converter_path())


def output_filename(name, fmt):
    """Download name for a converted book: ``<stem>.<ext>`` (kepub -> .kepub.epub)."""
    fmt = normalize_format(fmt)
    return "%s.%s" % (os.path.splitext(name)[0], OUTPUT_EXTENSIONS[fmt])


def _work_dir():
    os.makedirs(settings.SOPDS_TEMP_DIR, exist_ok=True)
    return tempfile.TemporaryDirectory(prefix="conv-", dir=settings.SOPDS_TEMP_DIR)


def _run(args, timeout, cwd=None):
    """Run without a shell in its own process group; kill the whole group on timeout.

    ``cwd`` keeps any stray converter files (logs, reports) inside the private work dir.
    """
    proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, start_new_session=True, cwd=cwd)
    try:
        _, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.communicate()
        raise ConversionError("converter timed out after %ss" % timeout) from exc
    if proc.returncode != 0:
        raise ConversionError("converter exited with %s: %s"
                              % (proc.returncode, err.decode("utf-8", "replace")[-500:]))


def _materialize(book, work):
    # Fixed name inside a private directory: the stored (possibly hostile)
    # file name never reaches the converter's argv or a shared directory.
    src = os.path.join(work, "book.fb2")
    with open_stream(book) as fi, open(src, "wb") as fo:
        shutil.copyfileobj(fi, fo, CHUNK)
    return src


def _copy_out(path):
    out = tempfile.TemporaryFile()
    with open(path, "rb") as f:
        shutil.copyfileobj(f, out, CHUNK)
    out.seek(0)
    return out


def convert(book, fmt):
    """Convert an fb2 book to ``fmt`` (epub/kepub/azw3, alias mobi); returns a temp file at 0."""
    canonical = normalize_format(fmt)
    if canonical is None:
        raise ValueError("unsupported format %r" % fmt)
    fmt = canonical
    if book.format != "fb2":
        raise ValueError("only fb2 books can be converted")
    converter = converter_path()
    if not converter:
        raise ConverterUnavailable(fmt)
    with _work_dir() as work:
        src = _materialize(book, work)
        dst = os.path.join(work, "converted." + OUTPUT_EXTENSIONS[fmt])
        args = [converter]
        cfg = converter_config()
        if cfg:
            args += ["-c", cfg]  # global option: must precede the command
        args += ["convert", "--to", CONVERT_FORMATS[fmt], "-o", dst, src]
        _run(args, timeout=config.SOPDS_CONVERT_TIMEOUT, cwd=work)
        if not os.path.isfile(dst):
            raise ConversionError("converter produced no output")
        return _copy_out(dst)


def render_html(book):
    """Render an fb2 book to HTML via convert/fb2_to_html.py."""
    if book.format.lower() != "fb2":
        raise ValueError("only fb2 books can be rendered")
    with _work_dir() as work:
        src = _materialize(book, work)
        dst = os.path.join(work, "book.html")
        _run([sys.executable, HTML_CONVERTER, src, "-o", dst], timeout=config.SOPDS_CONVERT_TIMEOUT)
        if not os.path.isfile(dst):
            raise ConversionError("html converter produced no output")
        with open(dst, encoding="utf-8") as f:
            return f.read()
