"""3.5: long-running processes are plain foreground commands (no pid files, no daemonizing).

Telegram bot command tests live in telebot/tests/test_command.py.
"""
import pytest
from django.core.management import get_commands


def test_sopds_server_command_removed():
    assert "sopds_server" not in get_commands()


@pytest.mark.django_db
def test_log_and_pid_settings_removed():
    from django.conf import settings
    leftovers = [k for k in settings.CONSTANCE_CONFIG if k.endswith(("_LOG", "_PID"))]
    assert leftovers == []
