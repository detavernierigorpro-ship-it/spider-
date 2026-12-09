import pytest
import unittest
from unittest import mock

from modules.sfp_opennic import sfp_opennic
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget


@pytest.mark.usefixtures
class TestModuleOpenNic(unittest.TestCase):

    def test_opts(self):
        module = sfp_opennic()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_opennic()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        module = sfp_opennic()
        self.assertIsInstance(module.watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        module = sfp_opennic()
        self.assertIsInstance(module.producedEvents(), list)

    def test_opennic_name_resolved_by_listed_servers(self):
        seen = {}

        class FakeResolver:
            nameservers = []

            def resolve(self, qaddr):
                seen['nameservers'] = list(self.nameservers)
                seen['qaddr'] = qaddr
                return ['195.201.99.61']

        sf = SpiderFoot(self.default_options)
        module = sfp_opennic()
        module.setup(sf, dict())
        module.setTarget(SpiderFootTarget('opennic.glue', 'INTERNET_NAME'))
        out = []
        module.notifyListeners = lambda evt: out.append(evt)
        root = SpiderFootEvent('ROOT', 'opennic.glue', '', '')
        with mock.patch('modules.sfp_opennic.dns.resolver.Resolver', FakeResolver):
            module.handleEvent(SpiderFootEvent('INTERNET_NAME', 'opennic.glue', 'test', root))
        self.assertEqual(seen['qaddr'], 'opennic.glue')
        # servers checked alive on 2026-12-07; the dead 2021 ones are gone
        self.assertIn('194.36.144.87', seen['nameservers'])
        self.assertNotIn('192.3.165.37', seen['nameservers'])
        self.assertEqual([(e.eventType, e.data) for e in out], [('IP_ADDRESS', '195.201.99.61')])

    def test_icann_name_is_not_queried(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_opennic()
        module.setup(sf, dict())
        module.queryOpenNIC = mock.Mock()
        root = SpiderFootEvent('ROOT', 'example.com', '', '')
        module.handleEvent(SpiderFootEvent('INTERNET_NAME', 'example.com', 'test', root))
        module.queryOpenNIC.assert_not_called()
