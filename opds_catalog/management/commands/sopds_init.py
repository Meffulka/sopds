"""Idempotent, non-destructive database bootstrap.

1. ``migrate``
2. ``loaddata genre`` only when there are no genres
3. superuser from SOPDS_SU_NAME / SOPDS_SU_EMAIL / SOPDS_SU_PASS only when that user is absent
4. base runtime settings only when the key was never stored
"""
import os

from constance import config
from constance.models import Constance
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand

from opds_catalog.models import Counter, Genre
from sopds.env import env_bool

CONVERTERS = {
    "SOPDS_FB2TOEPUB": "convert/fb2c/fb2epub",
    "SOPDS_FB2TOMOBI": "convert/fb2c/fb2mobi",
}


class Command(BaseCommand):
    help = "Prepare the database: migrations, genres, administrator, base settings (idempotent)."
    # On an empty database the URLconf cannot be imported yet (opds_catalog.dl reads
    # constance at import time for @cache_page), so the implicit URL check would fail
    # before `migrate` has created the constance table.
    requires_system_checks = []

    def handle(self, *args, **options):
        verbosity = options.get("verbosity", 1)
        call_command("migrate", interactive=False, verbosity=verbosity)
        self._load_genres(verbosity)
        self._create_superuser()
        self._base_settings()
        Counter.objects.update_known_counters()

    def _log(self, message):
        self.stdout.write(message)

    def _load_genres(self, verbosity):
        if Genre.objects.exists():
            return
        call_command("loaddata", "genre.json", verbosity=verbosity)
        self._log("Genres loaded.")

    def _create_superuser(self):
        name = os.environ.get("SOPDS_SU_NAME")
        password = os.environ.get("SOPDS_SU_PASS")
        if not (name and password):
            self._log("SOPDS_SU_NAME/SOPDS_SU_PASS not set: superuser not managed.")
            return
        User = get_user_model()
        if User.objects.filter(username=name).exists():
            return
        User.objects.create_superuser(name, os.environ.get("SOPDS_SU_EMAIL", ""), password)
        self._log(f"Superuser {name} created.")

    def _base_settings(self):
        wanted = dict(CONVERTERS)
        for key in ("SOPDS_ROOT_LIB", "SOPDS_LANGUAGE"):
            if os.environ.get(key):
                wanted[key] = os.environ[key]
        if "SOPDS_INPX_ENABLE" in os.environ:
            wanted["SOPDS_INPX_ENABLE"] = env_bool("SOPDS_INPX_ENABLE")

        stored = set(Constance.objects.filter(key__in=wanted).values_list("key", flat=True))
        for key, value in wanted.items():
            if key not in stored:
                setattr(config, key, value)
                self._log(f"Setting {key} initialized.")
