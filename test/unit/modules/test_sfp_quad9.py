import pytest
import unittest
from unittest import mock

import dns.exception
import dns.resolver

from modules.sfp_quad9 import sfp_quad9
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget, modulestatus


@pytest.mark.usefixtures
class TestModuleQuad9(unittest.TestCase):

    def test_opts(self):
        module = sfp_quad9()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_quad9()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        module = sfp_quad9()
        self.assertIsInstance(module.watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        module = sfp_quad9()
        self.assertIsInstance(module.producedEvents(), list)

    def _module(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_quad9()
        module.__name__ = "sfp_quad9"
        module.setup(sf, dict())
        module.setTarget(SpiderFootTarget("spiderfoot.net", "INTERNET_NAME"))
        return module

    def test_query_refused_is_a_failure_not_a_block(self):
        module = self._module()
        with mock.patch('dns.resolver.Resolver.resolve', side_effect=dns.resolver.NoNameservers()):
            self.assertIsNone(module.query("www.spiderfoot.net"))
        self.assertEqual(module.moduleStatusResult()[0], modulestatus.FAILED)

    def test_query_timeout_is_a_failure_not_a_block(self):
        module = self._module()
        with mock.patch('dns.resolver.Resolver.resolve', side_effect=dns.exception.Timeout()):
            self.assertIsNone(module.query("www.spiderfoot.net"))
        self.assertEqual(module.moduleStatus.errors, 1)

    def test_query_nxdomain_is_a_block(self):
        module = self._module()
        with mock.patch('dns.resolver.Resolver.resolve', side_effect=dns.resolver.NXDOMAIN()):
            self.assertFalse(module.query("www.spiderfoot.net"))
        self.assertEqual(module.moduleStatus.errors, 0)

    def test_query_no_answer_is_not_a_block(self):
        module = self._module()
        with mock.patch('dns.resolver.Resolver.resolve', side_effect=dns.resolver.NoAnswer()):
            self.assertTrue(module.query("www.spiderfoot.net"))

    def test_handleEvent_refused_produces_no_alert(self):
        module = self._module()
        root = SpiderFootEvent("ROOT", "spiderfoot.net", "", None)
        evt = SpiderFootEvent("INTERNET_NAME", "www.spiderfoot.net", "sfp_dnsresolve", root)
        produced = []
        with mock.patch.object(module.sf, 'resolveHost', return_value=["1.2.3.4"]), \
                mock.patch.object(module.sf, 'resolveHost6', return_value=[]), \
                mock.patch.object(module, 'notifyListeners', side_effect=produced.append), \
                mock.patch('dns.resolver.Resolver.resolve', side_effect=dns.resolver.NoNameservers()):
            module.handleEvent(evt)
        self.assertEqual(produced, [])

    def test_handleEvent_nxdomain_produces_alert(self):
        module = self._module()
        root = SpiderFootEvent("ROOT", "spiderfoot.net", "", None)
        evt = SpiderFootEvent("INTERNET_NAME", "www.spiderfoot.net", "sfp_dnsresolve", root)
        produced = []
        with mock.patch.object(module.sf, 'resolveHost', return_value=["1.2.3.4"]), \
                mock.patch.object(module.sf, 'resolveHost6', return_value=[]), \
                mock.patch.object(module, 'notifyListeners', side_effect=produced.append), \
                mock.patch('dns.resolver.Resolver.resolve', side_effect=dns.resolver.NXDOMAIN()):
            module.handleEvent(evt)
        self.assertEqual([e.eventType for e in produced], ["BLACKLISTED_INTERNET_NAME", "MALICIOUS_INTERNET_NAME"])
