import pytest
import unittest

from modules.sfp_keybase import sfp_keybase
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent


@pytest.mark.usefixtures
class TestModuleKeybase(unittest.TestCase):

    def test_opts(self):
        module = sfp_keybase()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_keybase()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        module = sfp_keybase()
        self.assertIsInstance(module.watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        module = sfp_keybase()
        self.assertIsInstance(module.producedEvents(), list)

    def _module(self, answer):
        sf = SpiderFoot(self.default_options)
        calls = []

        def fetch(url, **kwargs):
            calls.append(url)
            return {"code": "200", "content": answer}

        sf.fetchUrl = fetch
        module = sfp_keybase()
        module.__name__ = "sfp_keybase"
        # own copy of the options: setup() writes into them
        module.opts = dict(module.opts)
        module.setup(sf, dict(self.default_options))
        errors = []
        module.error = lambda message: errors.append(message)
        return module, calls, errors

    def _send(self, module, eventType, data):
        root = SpiderFootEvent('ROOT', 'cible', '', '')
        module.handleEvent(SpiderFootEvent(eventType, data, 'sfp_example', root))

    def test_impossible_username_is_not_asked(self):
        module, calls, errors = self._module('{"status": {"code": 0}, "them": []}')
        for name in ["Jean Devernois", "jean.devernois", "a", "un_pseudo_beaucoup_trop_long"]:
            self._send(module, 'USERNAME', name)
        self.assertEqual(calls, [])
        self._send(module, 'USERNAME', 'pixoune')
        self.assertEqual(len(calls), 1)

    def test_refused_name_is_not_an_error(self):
        module, calls, errors = self._module(
            '{"status": {"code": 100, "desc": "bad list value", "name": "INPUT_ERROR"}}')
        self._send(module, 'USERNAME', 'pixoune')
        self.assertEqual(len(calls), 1)
        self.assertEqual(errors, [])
