"""Read zip archives whose member names may use a legacy codepage (SOPDS_ZIPCODEPAGE)."""
import sys
import zipfile

from constance import config

BadZipFile = zipfile.BadZipFile
ZIP_DEFLATED = zipfile.ZIP_DEFLATED


def open_zip(file):
    """Open ``file`` (path or binary file object) for reading.

    Names without the UTF-8 flag are decoded with ``config.SOPDS_ZIPCODEPAGE``.
    """
    encoding = config.SOPDS_ZIPCODEPAGE or "cp437"
    if sys.version_info >= (3, 11):
        return zipfile.ZipFile(file, "r", allowZip64=True, metadata_encoding=encoding)
    return _legacy_open(file, encoding)  # pragma: no cover - removed with Python < 3.11


def _legacy_open(file, encoding):  # pragma: no cover
    z = zipfile.ZipFile(file, "r", allowZip64=True)
    for info in z.infolist():
        if info.flag_bits & 0x800:
            continue
        old = info.filename
        info.filename = old.encode("cp437").decode(encoding)
        z.NameToInfo[info.filename] = z.NameToInfo.pop(old)
    return z
