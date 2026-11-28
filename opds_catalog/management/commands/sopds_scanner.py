import logging

from apscheduler.schedulers.blocking import BlockingScheduler
from constance import config
from django.core.management.base import BaseCommand
from django.db import close_old_connections, transaction

from opds_catalog.models import Counter
from opds_catalog.sopdscan import opdsScanner

logger = logging.getLogger("sopds.scanner")


class Command(BaseCommand):
    help = 'Scan Books Collection: "scan" runs once, "start" runs the foreground scheduler.'
    scan_is_active = False

    def add_arguments(self, parser):
        parser.add_argument('command', choices=['scan', 'start'], help='scan | start')
        parser.add_argument('--verbose', action='store_true', dest='verbose', default=False,
                            help='Log scanner details at DEBUG level.')

    def handle(self, *args, **options):
        self.logger = logger
        if options['verbose']:
            logging.getLogger().setLevel(logging.DEBUG)
            self.logger.setLevel(logging.DEBUG)

        if options['command'] == 'scan':
            self.stdout.write('Startup once book-scan.')
            self.scan()
            self.stdout.write('Complete book-scan.')
        else:
            self.start()

    def scan(self):
        if self.scan_is_active:
            self.logger.info('Scan process already active. Skip current job.')
            return

        self.scan_is_active = True
        try:
            close_old_connections()
            scanner = opdsScanner(self.logger)
            with transaction.atomic():
                scanner.scan_all()
            Counter.objects.update_known_counters()
        except Exception:
            self.logger.exception('Book scan failed; next scan will run as scheduled.')
        finally:
            self.scan_is_active = False
            close_old_connections()

    def _read_shedule(self):
        self.SCAN_SHED_DAY = config.SOPDS_SCAN_SHED_DAY
        self.SCAN_SHED_DOW = config.SOPDS_SCAN_SHED_DOW
        self.SCAN_SHED_HOUR = config.SOPDS_SCAN_SHED_HOUR
        self.SCAN_SHED_MIN = config.SOPDS_SCAN_SHED_MIN

    def _shedule_kwargs(self):
        return dict(day=self.SCAN_SHED_DAY, day_of_week=self.SCAN_SHED_DOW,
                    hour=self.SCAN_SHED_HOUR, minute=self.SCAN_SHED_MIN)

    def update_shedule(self):
        self._read_shedule()
        self.logger.info('Reconfigure scheduled book-scan (%s).', self._shedule_kwargs())
        self.sched.reschedule_job('scan', trigger='cron', **self._shedule_kwargs())

    def check_settings(self):
        try:
            close_old_connections()
            if not (self.SCAN_SHED_MIN == config.SOPDS_SCAN_SHED_MIN and
                    self.SCAN_SHED_HOUR == config.SOPDS_SCAN_SHED_HOUR and
                    self.SCAN_SHED_DOW == config.SOPDS_SCAN_SHED_DOW and
                    self.SCAN_SHED_DAY == config.SOPDS_SCAN_SHED_DAY):
                self.update_shedule()
            if config.SOPDS_SCAN_START_DIRECTLY:
                config.SOPDS_SCAN_START_DIRECTLY = False
                self.logger.info('Startup scanning directly by SOPDS_SCAN_START_DIRECTLY flag.')
                self.sched.add_job(self.scan, id='scan_directly')
        except Exception:
            self.logger.exception('Settings check failed; will retry.')

    def start(self):
        self._read_shedule()
        self.logger.info('Startup scheduled book-scan (%s).', self._shedule_kwargs())
        self.sched = BlockingScheduler()
        self.sched.add_job(self.scan, 'cron', id='scan', **self._shedule_kwargs())
        self.sched.add_job(self.check_settings, 'cron', minute='*/10', id='check')
        try:
            self.sched.start()
        except (KeyboardInterrupt, SystemExit):
            pass
