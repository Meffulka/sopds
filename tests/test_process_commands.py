"""3.5: long-running processes are plain foreground commands (no pid files, no daemonizing)."""
import os

import pytest
from constance import config
from django.core.management import call_command, get_commands
from django.core.management.base import CommandError


class FakeUpdater:
    instances = []

    def __init__(self, token, **kwargs):
        self.token = token
        self.polling = self.idled = False
        self.dispatcher = self
        self.handlers = []
        FakeUpdater.instances.append(self)

    def add_handler(self, handler):
        self.handlers.append(handler)

    def start_polling(self, **kwargs):
        self.polling = True

    def idle(self):
        self.idled = True


def test_sopds_server_command_removed():
    assert "sopds_server" not in get_commands()


@pytest.mark.django_db
def test_telebot_start_runs_in_foreground_without_pidfile(monkeypatch, tmp_path):
    # imported lazily: opds_catalog.dl reads constance (DB) at import time
    from opds_catalog.management.commands import sopds_telebot

    FakeUpdater.instances.clear()
    monkeypatch.setattr(sopds_telebot, "Updater", FakeUpdater)
    monkeypatch.chdir(tmp_path)
    config.SOPDS_TELEBOT_API_TOKEN = "123:abc"
    call_command("sopds_telebot", "start")
    (updater,) = FakeUpdater.instances
    assert updater.token == "123:abc"
    assert updater.polling and updater.idled
    assert list(tmp_path.iterdir()) == []
    from django.conf import settings
    assert not os.path.exists(os.path.join(settings.BASE_DIR, "opds_catalog", "tmp", "sopds_telebot.pid"))


@pytest.mark.parametrize("action", ["stop", "restart"])
def test_telebot_daemon_actions_removed(action):
    with pytest.raises(CommandError):
        call_command("sopds_telebot", action)


@pytest.mark.django_db
def test_log_and_pid_settings_removed():
    from django.conf import settings
    leftovers = [k for k in settings.CONSTANCE_CONFIG if k.endswith(("_LOG", "_PID"))]
    assert leftovers == []


@pytest.mark.django_db
def test_telebot_token_from_env_wins(monkeypatch):
    from opds_catalog.management.commands import sopds_telebot

    FakeUpdater.instances.clear()
    monkeypatch.setattr(sopds_telebot, "Updater", FakeUpdater)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "999:env")
    config.SOPDS_TELEBOT_API_TOKEN = "123:db"
    call_command("sopds_telebot", "start")
    assert FakeUpdater.instances[0].token == "999:env"
