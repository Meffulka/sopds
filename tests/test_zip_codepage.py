"""2.1: zip archives with legacy (cp866) member names, read via stdlib zipfile."""
import io
import os
import zipfile

from constance import config
from django.urls import reverse

from opds_catalog.models import Book
from opds_catalog.sopdscan import opdsScanner
from opds_catalog.ziputil import open_zip

CYR_NAME = "Книга.fb2"


def make_cp866_zip(path, payload):
    """Write a zip whose member name is cp866 bytes without the UTF-8 flag (like old DOS/Windows tools)."""
    raw = CYR_NAME.encode("cp866")
    placeholder = "X" * (len(raw) - 4) + ".fb2"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(placeholder, payload)
    data = buf.getvalue().replace(placeholder.encode("ascii"), raw)
    with open(path, "wb") as f:
        f.write(data)


def test_open_zip_decodes_member_names_with_configured_codepage(db, tmp_path):
    archive = tmp_path / "cp866.zip"
    make_cp866_zip(str(archive), b"<x/>")
    config.SOPDS_ZIPCODEPAGE = "cp866"
    with open_zip(str(archive)) as z:
        assert z.namelist() == [CYR_NAME]
        assert z.read(CYR_NAME) == b"<x/>"


def test_open_zip_keeps_utf8_flagged_names(db, tmp_path):
    archive = tmp_path / "utf8.zip"
    with zipfile.ZipFile(str(archive), "w") as z:
        z.writestr("Повесть.fb2", b"data")
    with open_zip(str(archive)) as z:
        assert z.namelist() == ["Повесть.fb2"]


def test_scan_and_download_cp866_member(client, no_auth, tmp_path, data_dir):
    with open(os.path.join(data_dir, "262001.fb2"), "rb") as f:
        payload = f.read()
    make_cp866_zip(str(tmp_path / "arch.zip"), payload)
    config.SOPDS_ROOT_LIB = str(tmp_path)
    opdsScanner().scan_all()
    book = Book.objects.get(filename=CYR_NAME)
    response = client.get(reverse("opds:download", kwargs={"book_id": book.id, "zip_flag": 0}))
    assert response.status_code == 200
    assert response.getvalue() == payload
