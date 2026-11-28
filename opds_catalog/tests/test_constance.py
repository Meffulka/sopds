import os
from io import StringIO
from constance import config

from django.core.management import call_command
from django.test import TestCase


class constanceTestCase(TestCase):
    test_module_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    test_ROOTLIB = os.path.join(test_module_path, 'tests/data')

    def setUp(self):
        pass

    def test_constance_attributes_count(self):
        out = StringIO()
        call_command('constance', 'list', stdout=out)
        out.seek(0)
        self.assertEqual(out.getvalue().count('\n'), 30)  # 6 log/pid keys removed (3.5); +SOPDS_CONVERT_TIMEOUT; telebot: -AUTH +FILES_PER_MIN +SITE_URL; -3 paths moved to env
        out.close()

    def test_constance_set_get_attr(self):
        conf_value = 'cp1251'
        call_command('constance', 'set', 'SOPDS_ZIPCODEPAGE', conf_value)
        self.assertEqual(config.SOPDS_ZIPCODEPAGE, conf_value)
        out = StringIO()
        call_command('constance', 'get', 'SOPDS_ZIPCODEPAGE', stdout=out)
        out.seek(0)
        self.assertEqual(out.getvalue().strip(), conf_value)
        out.close()

