"""Read zip archives whose member names may use a legacy codepage (SOPDS_ZIPCODEPAGE)."""
import zipfile

from constance import config

BadZipFile = zipfile.BadZipFile
ZIP_DEFLATED = zipfile.ZIP_DEFLATED


def open_zip(file):
    """Open ``file`` (path or binary file object) for reading.

    Names without the UTF-8 flag are decoded with ``config.SOPDS_ZIPCODEPAGE``.
    """
    encoding = config.SOPDS_ZIPCODEPAGE or "cp437"
    return zipfile.ZipFile(file, "r", allowZip64=True, metadata_encoding=encoding)

