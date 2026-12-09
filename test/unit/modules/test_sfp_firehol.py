import pytest
import unittest

from modules.sfp_firehol import sfp_firehol
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget


NETSET = """#
# firehol_level1
#
# Entries         : 3 subnets
#
10.0.0.0/8
45.33.32.0/24
185.220.101.7
"""


@pytest.mark.usefixtures
class TestModuleFirehol(unittest.TestCase):

    def test_opts(self):
        module = sfp_firehol()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_firehol()
        module.setup(sf, dict())

    def test_setup_does_not_change_class_defaults(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_firehol()
        module.setup(sf, {'cacheperiod': 1})
        self.assertEqual(sfp_firehol.opts['cacheperiod'], 18)

    def test_watchedEvents_should_return_list(self):
        self.assertIsInstance(sfp_firehol().watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        self.assertIsInstance(sfp_firehol().producedEvents(), list)

    def _run(self, events, code="200", content=NETSET):
        sf = SpiderFoot(self.default_options)
        calls = []

        def fake_fetch(url, **kwargs):
            calls.append(url)
            return {"code": code, "content": content}

        sf.fetchUrl = fake_fetch
        sf.cacheGet = lambda key, period: None
        sf.cachePut = lambda key, data: None
        module = sfp_firehol()
        module.setup(sf, dict(self.default_options))
        module.setTarget(SpiderFootTarget('example.com', 'INTERNET_NAME'))
        out = []
        module.notifyListeners = lambda evt: out.append(evt)
        root = SpiderFootEvent('ROOT', 'example.com', '', '')
        for eventType, data in events:
            module.handleEvent(SpiderFootEvent(eventType, data, 'sfp_dnsresolve', root))
        return out, calls

    def test_listed_address_is_malicious_and_blacklisted(self):
        out, calls = self._run([('IP_ADDRESS', '45.33.32.156')])
        self.assertEqual(calls, ["https://iplists.firehol.org/files/firehol_level1.netset"])
        self.assertEqual([e.eventType for e in out], ["MALICIOUS_IPADDR", "BLACKLISTED_IPADDR"])
        self.assertIn("in 45.33.32.0/24", out[0].data)
        self.assertIn("<SFURL>https://iplists.firehol.org/?ipset=firehol_level1</SFURL>", out[0].data)

    def test_list_is_downloaded_once_per_scan(self):
        out, calls = self._run([('IP_ADDRESS', '185.220.101.7'), ('IP_ADDRESS', '8.8.8.8'),
                                ('AFFILIATE_IPADDR', '45.33.32.1')])
        self.assertEqual(len(calls), 1)
        self.assertEqual([e.eventType for e in out], ["MALICIOUS_IPADDR", "BLACKLISTED_IPADDR",
                                                       "MALICIOUS_AFFILIATE_IPADDR", "BLACKLISTED_AFFILIATE_IPADDR"])

    def test_netblock_overlapping_the_list(self):
        out, _ = self._run([('NETBLOCK_OWNER', '45.33.0.0/16'), ('NETBLOCK_MEMBER', '9.9.9.0/24')])
        self.assertEqual([e.eventType for e in out], ["MALICIOUS_NETBLOCK", "BLACKLISTED_NETBLOCK"])
        self.assertIn("in 45.33.32.0/24", out[0].data)

    def test_private_address_is_not_reported(self):
        out, calls = self._run([('IP_ADDRESS', '10.1.2.3')])
        self.assertEqual((out, calls), ([], []))

    def test_failed_download_stops_the_module(self):
        out, calls = self._run([('IP_ADDRESS', '45.33.32.156'), ('IP_ADDRESS', '185.220.101.7')], code="503", content=None)
        self.assertEqual(out, [])
        self.assertEqual(len(calls), 1)
