"""
Django settings for sopds.

All deployment configuration comes from environment variables (see sopds/env.py):

  SECRET_KEY            required
  DEBUG                 default false
  ALLOWED_HOSTS         comma list, default "*"
  CSRF_TRUSTED_ORIGINS  comma list, default empty
  DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASS  default localhost/5432/sopds/sopds/""
  TIME_ZONE             default UTC
  STATIC_ROOT           default <repo>/staticfiles
  LOG_LEVEL             default INFO
  SOPDS_FB2_CONVERTER   fbc (rupor-github/fb2cng) binary, default empty (no conversions offered)
  SOPDS_FB2_CONVERTER_CONFIG  optional fbc YAML config, default empty (fbc defaults)
  SOPDS_TEMP_DIR        default $TMPDIR/sopds
  SOPDS_COVER_CACHE_DIR cover/thumbnail disk cache, default <SOPDS_TEMP_DIR>/covers
  SOPDS_CACHE_TIMEOUT / SOPDS_CACHE_MAX_ENTRIES  in-process cache, default 600 s / 2000

Defaults of runtime (constance) settings, used until changed in admin:
  SOPDS_ROOT_LIB        default "books/"
  SOPDS_CONVERT_TIMEOUT default 120 (seconds)
  TELEGRAM_BOT_TOKEN    telebot token; when set it overrides the constance value
  SOPDS_SITE_URL        public base URL used by the bot for links to files too large for Telegram
"""

import os
import tempfile
from collections import OrderedDict

from django.utils.translation import gettext_lazy as _

from sopds.env import env_bool, env_int, env_list, env_str

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SECRET_KEY = env_str("SECRET_KEY")
DEBUG = env_bool("DEBUG", False)
ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", ["*"])
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

# Application definition
INSTALLED_APPS = [
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'opds_catalog',
    'sopds_web_backend',
    'telebot',
    'django.contrib.admin',
    'django.contrib.staticfiles',
    'constance',
]

MIDDLEWARE = [
    'sopds.health.HealthCheckMiddleware',  # /healthz, /readyz: before hosts/session/auth/locale
    'sopds.constance_cache.ConstanceRequestCacheMiddleware',  # one constance query per request
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'opds_catalog.middleware.SOPDSLocaleMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'sopds.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [os.path.join(BASE_DIR, 'templates')],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'sopds_web_backend.views.sopds_processor',
            ],
        },
    },
]

WSGI_APPLICATION = 'sopds.wsgi.application'

DEFAULT_AUTO_FIELD = 'django.db.models.AutoField'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'HOST': env_str("DB_HOST", "localhost"),
        'PORT': env_int("DB_PORT", 5432),
        'NAME': env_str("DB_NAME", "sopds"),
        'USER': env_str("DB_USER", "sopds"),
        'PASSWORD': env_str("DB_PASS", ""),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Internationalization
LOCALE_PATHS = (
    os.path.join(BASE_DIR, 'sopds/locale'),
)

TIME_ZONE = env_str("TIME_ZONE", "UTC")
USE_I18N = True
USE_TZ = True

# Static files: collected at image build time, served by whitenoise.
STATIC_URL = '/static/'
STATIC_ROOT = env_str("STATIC_ROOT", os.path.join(BASE_DIR, "staticfiles"))
STATICFILES_DIRS = [
    os.path.join(BASE_DIR, "static"),
]
WHITENOISE_USE_FINDERS = env_bool("WHITENOISE_USE_FINDERS", DEBUG)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'default': {'format': '%(asctime)s %(levelname)-8s %(name)s %(message)s'},
    },
    'filters': {
        'redact_secrets': {'()': 'sopds.logging_filters.RedactSecretsFilter'},
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'stream': 'ext://sys.stdout',
            'formatter': 'default',
            'filters': ['redact_secrets'],
        },
    },
    'root': {'handlers': ['console'], 'level': env_str("LOG_LEVEL", "INFO")},
    # httpx logs every request URL at INFO; Telegram URLs contain the bot token.
    'loggers': {
        'httpx': {'level': 'WARNING'},
        'httpcore': {'level': 'WARNING'},
    },
}

# Extract INPX book annotations during the scan (slow: opens every archive member);
# otherwise run `manage.py sopds_util fill_annotations` in the background.
SOPDS_INPX_FILL_ANNOTATIONS = env_bool("SOPDS_INPX_FILL_ANNOTATIONS", False)

# Deployment paths (env only, not editable in the admin). Relative converter paths are
# resolved against BASE_DIR, so the app root is never stored in the database.
# One converter (fbc) produces every format: epub (epub3), kepub, azw3 (mobi is an alias).
# The former SOPDS_FB2TOEPUB / SOPDS_FB2TOMOBI (fb2c wrappers, different CLI) are no longer read.
SOPDS_FB2_CONVERTER = env_str("SOPDS_FB2_CONVERTER", "")
SOPDS_FB2_CONVERTER_CONFIG = env_str("SOPDS_FB2_CONVERTER_CONFIG", "")
SOPDS_TEMP_DIR = env_str("SOPDS_TEMP_DIR", os.path.join(tempfile.gettempdir(), "sopds"))
# Disk cache of covers/thumbnails (ephemeral; empty -> <SOPDS_TEMP_DIR>/covers).
SOPDS_COVER_CACHE_DIR = env_str("SOPDS_COVER_CACHE_DIR", "")

# Per-process cache (page fragments, telebot search). Bounded so a busy worker cannot
# grow without limit; fragments are also keyed by the catalog version (last scan).
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'TIMEOUT': env_int("SOPDS_CACHE_TIMEOUT", 600),
        'OPTIONS': {'MAX_ENTRIES': env_int("SOPDS_CACHE_MAX_ENTRIES", 2000)},
    },
}

CONSTANCE_BACKEND = 'sopds.constance_cache.RequestCachedDatabaseBackend'  # DB backend + per-request memo

CONSTANCE_ADDITIONAL_FIELDS = {
    'language_select': ['django.forms.fields.ChoiceField', {
        'widget': 'django.forms.Select',
        'choices': (("ru-RU", "Russian"), ("en-US", "English"))
    }],
}

CONSTANCE_CONFIG = OrderedDict([
    ('SOPDS_LANGUAGE', ('en-US',_('Select language'),'language_select')),
    ('SOPDS_ROOT_LIB', (env_str('SOPDS_ROOT_LIB', 'books/'),_('Absolute path to books collection directory'))),
    ('SOPDS_BOOK_EXTENSIONS', ('.pdf .djvu .fb2 .epub .mobi', _('List of managed book files extensions'))),
    ('SOPDS_SCAN_START_DIRECTLY', (False,_('Turn once scanning directly'))),
    ('SOPDS_CACHE_TIME', (1200, _('Pages cache time'))),

    ('SOPDS_TELEBOT_API_TOKEN', (env_str('TELEGRAM_BOT_TOKEN', ''), _('Telegramm API Token'))),
    ('SOPDS_TELEBOT_MAXITEMS', (10, _('Max items on page'))),
    ('SOPDS_TELEBOT_FILES_PER_MIN', (10, _('Max files sent by the bot to one chat per minute'))),
    ('SOPDS_TELEBOT_SITE_URL', (env_str('SOPDS_SITE_URL', ''), _('Public site URL for download links of files too large for Telegram'))),

    ('SOPDS_AUTH', (True,_('Enable authentication'))),
    ('SOPDS_ALPHABET_MENU', (True,_('Enable alphabet submenu'))),
    ('SOPDS_DOUBLES_HIDE', (True,_('This flag hides found doublicates'))),
    ('SOPDS_COVER_SHOW', (True,_('This flag activate showing cover of books'))),
    ('SOPDS_SPLITITEMS', (300,_('Max subitems count in alphabet menuitem'))),
    ('SOPDS_MAXITEMS', (60,_('Max items on page'))),
    ('SOPDS_TITLE_AS_FILENAME', (True,_('Create downloaded filename from book title'))),
    ('SOPDS_NOCOVER_PATH', (os.path.join(BASE_DIR,'static/images/nocover.jpg'),_('Path to image file showing for book without embedded cover'))),


    ('SOPDS_FB2SAX', (True,_('This flag activate SAX Parser for FB2 instead of lxml.xpath'))),
    ('SOPDS_ZIPSCAN', (True,_('This flag activate zip files scanning'))),
    ('SOPDS_ZIPCODEPAGE', ('cp866',_('Set codepage for filenames inside zipfile'))),
    ('SOPDS_INPX_ENABLE', (False,_('Enables read metadata from inpx-file (and stop scanning deeper from ipx-file place)'))),
    ('SOPDS_INPX_SKIP_UNCHANGED', (True,_('Skip scanning INPX with unchanged size after previous scan'))),
    ('SOPDS_INPX_TEST_ZIP', (False,_('Test avialability zip files listed in INPX before add in collection'))),
    ('SOPDS_INPX_TEST_FILES', (False,_('Test avialability book files listed in INPX before add in collection'))),
    ('SOPDS_DELETE_LOGICAL', (False,_('Logical deleting unavialable files'))),

    ('SOPDS_SCAN_SHED_MIN', ('0',_('sheduled minutes for sopds_scanner (cron syntax)'))),
    ('SOPDS_SCAN_SHED_HOUR', ('03',_('sheduled hours for sopds_scanner (cron syntax)'))),
    ('SOPDS_SCAN_SHED_DAY', ('10',_('sheduled day for sopds_scanner (cron syntax)'))),
    ('SOPDS_SCAN_SHED_DOW', ('*',_('sheduled day of weeks for sopds_scanner (cron syntax)'))),

    ('SOPDS_CONVERT_TIMEOUT', (env_int('SOPDS_CONVERT_TIMEOUT', 120),_('Converter timeout, seconds'))),


])

CONSTANCE_CONFIG_FIELDSETS = {
    '1. General Options': ('SOPDS_LANGUAGE', 'SOPDS_ROOT_LIB', 'SOPDS_BOOK_EXTENSIONS','SOPDS_CACHE_TIME', 'SOPDS_SCAN_START_DIRECTLY'),
    '2. Server Options': ('SOPDS_AUTH', 'SOPDS_ALPHABET_MENU', 'SOPDS_DOUBLES_HIDE', 'SOPDS_COVER_SHOW', 'SOPDS_SPLITITEMS', 'SOPDS_MAXITEMS', 'SOPDS_TITLE_AS_FILENAME', 'SOPDS_NOCOVER_PATH'),
    '3. Scanner Options': ('SOPDS_FB2SAX','SOPDS_ZIPSCAN','SOPDS_ZIPCODEPAGE', 'SOPDS_INPX_ENABLE', 'SOPDS_INPX_SKIP_UNCHANGED', 'SOPDS_INPX_TEST_ZIP', 'SOPDS_INPX_TEST_FILES', 'SOPDS_DELETE_LOGICAL'),
    '4. Scanner Shedule': ('SOPDS_SCAN_SHED_MIN', 'SOPDS_SCAN_SHED_HOUR', 'SOPDS_SCAN_SHED_DAY','SOPDS_SCAN_SHED_DOW'),
    '5. Telegramm Bot Options': ('SOPDS_TELEBOT_API_TOKEN','SOPDS_TELEBOT_MAXITEMS','SOPDS_TELEBOT_FILES_PER_MIN','SOPDS_TELEBOT_SITE_URL'),
    '6. Converters Options': ('SOPDS_CONVERT_TIMEOUT',),
}
