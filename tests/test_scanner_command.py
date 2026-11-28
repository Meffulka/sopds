"""3.4/3.5: sopds_scanner process behaviour (recovery, triggers, foreground start)."""
import logging

import pytest
from constance import config
from django.core.management import call_command

from opds_catalog.management.commands import sopds_scanner
from opds_catalog.models import Book, Counter, counter_allbooks
from opds_catalog.sopdscan import opdsScanner


class FakeScheduler:
    instances = []

    def __init__(self, *args, **kwargs):
        self.jobs = {}
        self.rescheduled = []
        self.started = False
        FakeScheduler.instances.append(self)

    def add_job(self, func, trigger=None, id=None, **kwargs):
        self.jobs[id] = (func, trigger, kwargs)

    def reschedule_job(self, job_id, trigger=None, **kwargs):
        self.rescheduled.append((job_id, trigger, kwargs))

    def start(self):
        self.started = True


@pytest.fixture
def command(db, data_dir, monkeypatch):
    config.SOPDS_ROOT_LIB = data_dir
    cmd = sopds_scanner.Command()
    # Inside the test transaction a real close_old_connections() would drop the connection.
    monkeypatch.setattr(sopds_scanner, "close_old_connections", lambda: None)
    cmd.logger = logging.getLogger("test.scanner")
    return cmd


def test_scan_after_failed_scan_runs_normally(command, monkeypatch, caplog):
    real_scan_all = opdsScanner.scan_all
    calls = {"n": 0}

    def flaky(self):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("disk vanished")
        return real_scan_all(self)

    monkeypatch.setattr(opdsScanner, "scan_all", flaky)
    with caplog.at_level(logging.ERROR):
        command.scan()  # must not raise
    assert "disk vanished" in caplog.text
    assert command.scan_is_active is False
    assert Book.objects.count() == 0

    command.scan()
    assert calls["n"] == 2
    assert command.scan_is_active is False
    assert Book.objects.count() == 6
    assert Counter.objects.get_counter(counter_allbooks) == 6


def test_scan_refreshes_stale_connections(command, monkeypatch):
    closed = []
    monkeypatch.setattr(sopds_scanner, "close_old_connections", lambda: closed.append(1))
    monkeypatch.setattr(opdsScanner, "scan_all", lambda self: None)
    command.scan()
    assert closed, "close_old_connections() must run around a scan"


def test_scan_skipped_while_active(command, monkeypatch):
    called = []
    monkeypatch.setattr(opdsScanner, "scan_all", lambda self: called.append(1))
    command.scan_is_active = True
    command.scan()
    assert called == []


def test_start_is_foreground_and_writes_no_pid(db, monkeypatch, tmp_path):
    FakeScheduler.instances.clear()
    monkeypatch.setattr(sopds_scanner, "BlockingScheduler", FakeScheduler)
    monkeypatch.chdir(tmp_path)
    call_command("sopds_scanner", "start")
    (sched,) = FakeScheduler.instances
    assert sched.started
    assert set(sched.jobs) == {"scan", "check"}
    assert list(tmp_path.iterdir()) == []


def test_manual_trigger_and_schedule_change(db, monkeypatch):
    FakeScheduler.instances.clear()
    monkeypatch.setattr(sopds_scanner, "close_old_connections", lambda: None)
    monkeypatch.setattr(sopds_scanner, "BlockingScheduler", FakeScheduler)
    call_command("sopds_scanner", "start")
    cmd_sched = FakeScheduler.instances[0]
    check = cmd_sched.jobs["check"][0]

    config.SOPDS_SCAN_START_DIRECTLY = True
    config.SOPDS_SCAN_SHED_HOUR = "5"
    check()
    assert config.SOPDS_SCAN_START_DIRECTLY is False
    assert "scan_directly" in cmd_sched.jobs
    assert cmd_sched.rescheduled and cmd_sched.rescheduled[-1][2]["hour"] == "5"


def test_removed_daemon_actions():
    from django.core.management.base import CommandError
    for action in ("stop", "restart"):
        with pytest.raises(CommandError):
            call_command("sopds_scanner", action)

