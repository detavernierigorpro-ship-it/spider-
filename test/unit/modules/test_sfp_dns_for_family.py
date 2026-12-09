import pytest
import unittest

from modules.sfp_dns_for_family import sfp_dns_for_family
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent


@pytest.mark.usefixtures
class TestModuleDnsForFamily(unittest.TestCase):

    def test_opts(self):
        module = sfp_dns_for_family()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_dns_for_family()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        module = sfp_dns_for_family()
        self.assertIsInstance(module.watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        module = sfp_dns_for_family()
        self.assertIsInstance(module.producedEvents(), list)

    def _run(self, answers):
        sf = SpiderFoot(self.default_options)
        module = sfp_dns_for_family()
        module.setup(sf, dict())
        module.queryAddr = lambda qaddr: answers
        out = []
        module.notifyListeners = lambda evt: out.append(evt)
        root = SpiderFootEvent('ROOT', 'example.com', '', '')
        module.handleEvent(SpiderFootEvent('INTERNET_NAME', 'blocked.example', 'test', root))
        return out

    def test_blocked_host_answers_zero_address_or_old_block_page(self):
        for answer in ('0.0.0.0', '159.69.10.249'):
            with self.subTest(answer=answer):
                out = self._run([answer])
                self.assertEqual([e.eventType for e in out], ['BLACKLISTED_INTERNET_NAME'])

    def test_normal_address_gives_nothing(self):
        self.assertEqual(self._run(['93.184.215.14']), [])
