import io
import os
import zipfile

import pytest
from constance import config

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "opds_catalog", "tests", "data")


@pytest.fixture
def data_dir():
    return DATA_DIR


@pytest.fixture
def no_auth(db):
    config.SOPDS_AUTH = False
    yield
    config.SOPDS_AUTH = True


@pytest.fixture
def scanned_library(db, no_auth):
    """Scan the bundled test library (fb2, epub, mobi, zip) into the DB."""
    from opds_catalog.models import Counter
    from opds_catalog.sopdscan import opdsScanner

    config.SOPDS_ROOT_LIB = DATA_DIR
    scanner = opdsScanner()
    scanner.scan_all()
    Counter.objects.update_known_counters()
    return scanner


def make_inpx_library(root, fb2_bytes, fb2_name="1001"):
    """Create root/lib.inpx describing root/lib.zip with one fb2 book."""
    with zipfile.ZipFile(os.path.join(root, "lib.zip"), "w") as z:
        z.writestr(fb2_name + ".fb2", fb2_bytes)
    fields = ["Толстой,Лев,Николаевич:", "prose_classic:", "Война и мир", "Эпопея", "2",
              fb2_name, str(len(fb2_bytes)), "1", "0", "fb2", "2001-01-01", "ru"]
    line = "\x04".join(fields + [""]).encode("utf-8") + b"\r\n"  # real inp: trailing sep
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("lib.inp", line)
    with open(os.path.join(root, "lib.inpx"), "wb") as f:
        f.write(buf.getvalue())
