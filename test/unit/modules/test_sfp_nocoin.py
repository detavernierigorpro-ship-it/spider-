import pytest
import unittest

from modules.sfp_nocoin import sfp_nocoin
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget

LIST = """# NoCoin Filter List
# License: https://mit-license.org/
0.0.0.0 localhost
0.0.0.0 coinhive.com
0.0.0.0 abc.pema.cl   # comment
"""


@pytest.mark.usefixtures
class TestModuleNocoin(unittest.TestCase):

    def module(self, opts=None):
        sf = SpiderFoot(self.default_options)
        module = sfp_nocoin()
        module.setup(sf, dict({'_fetchtimeout': 5, '_useragent': 'test'}, **(opts or {})))
        module.__name__ = "sfp_nocoin"
        module.setTarget(SpiderFootTarget("example.com", "INTERNET_NAME"))
        module.sf.cacheGet = lambda *a, **k: None
        module.sf.cachePut = lambda *a, **k: None
        module.sf.fetchUrl = lambda url, **k: {'code': "200", 'content': LIST}
        module.produced = []
        module.notifyListeners = lambda evt: module.produced.append(evt)
        return module

    def event(self, eventType, data):
        root = SpiderFootEvent("ROOT", "example.com", "", "")
        return SpiderFootEvent(eventType, data, "test", root)

    def test_opts(self):
        module = sfp_nocoin()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_nocoin()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        self.assertIsInstance(sfp_nocoin().watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        self.assertIsInstance(sfp_nocoin().producedEvents(), list)

    def test_parse_hosts_format(self):
        self.assertEqual(sfp_nocoin.parseBlocklist(LIST), {"coinhive.com", "abc.pema.cl"})

    def test_subdomain_of_a_listed_domain_is_listed(self):
        hosts = {"coinhive.com"}
        self.assertEqual(sfp_nocoin.listedAs("miner.coinhive.com", hosts), "coinhive.com")
        self.assertIsNone(sfp_nocoin.listedAs("notcoinhive.com", hosts))
        self.assertIsNone(sfp_nocoin.listedAs("com", hosts))

    def test_listed_host_is_reported(self):
        module = self.module()
        module.handleEvent(self.event("INTERNET_NAME", "www.coinhive.com"))
        self.assertEqual([e.eventType for e in module.produced],
                         ["MALICIOUS_INTERNET_NAME", "BLACKLISTED_INTERNET_NAME"])
        self.assertIn("NoCoin [coinhive.com]", module.produced[0].data)

    def test_cohost_type_is_spelled_right(self):
        module = self.module()
        module.handleEvent(self.event("CO_HOSTED_SITE", "coinhive.com"))
        self.assertEqual([e.eventType for e in module.produced], ["MALICIOUS_COHOST", "BLACKLISTED_COHOST"])

    def test_clean_host_gives_nothing(self):
        module = self.module()
        module.handleEvent(self.event("INTERNET_NAME", "example.com"))
        self.assertEqual(module.produced, [])

    def test_affiliates_off(self):
        module = self.module({'checkaffiliates': False})
        module.handleEvent(self.event("AFFILIATE_INTERNET_NAME", "coinhive.com"))
        self.assertEqual(module.produced, [])
