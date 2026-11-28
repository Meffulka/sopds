#!/usr/bin/env python3
"""Stub manage.py for chart rehearsal: emulates sopds_init/sopds_scanner/sopds_telebot/clearsessions."""
import os
import sys
import time

cmd = sys.argv[1:]
lib = os.environ.get("SOPDS_ROOT_LIB", "/library")


def ro_check():
    print("library listing:", sorted(os.listdir(lib)), flush=True)
    try:
        open(os.path.join(lib, ".write-test"), "w").close()
        print("LIBRARY WRITABLE (BAD)", flush=True)
        return False
    except OSError as e:
        print("library read-only OK:", e, flush=True)
        return True


print("manage.py", cmd, "secrets present:",
      all(k in os.environ for k in ("DB_PASS", "SECRET_KEY")), flush=True)

if cmd[:1] == ["sopds_init"]:
    if os.environ.get("STUB_FAIL_INIT"):
        print("init failing on purpose", flush=True)
        sys.exit(1)
    ro_check()
    open("/sopds/tmp/x", "w").close()
    print("init done", flush=True)
elif cmd[:1] == ["clearsessions"]:
    print("sessions cleared", flush=True)
elif cmd[:1] in (["sopds_scanner"], ["sopds_telebot"]):
    ro_check()
    if cmd[0] == "sopds_telebot":
        print("token present:", "TELEGRAM_BOT_TOKEN" in os.environ, flush=True)
    while True:
        time.sleep(3600)
else:
    print("unknown", cmd)
    sys.exit(2)
