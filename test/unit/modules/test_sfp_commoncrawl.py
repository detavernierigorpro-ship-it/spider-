import json

import pytest
import unittest

from modules.sfp_commoncrawl import sfp_commoncrawl
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget


@pytest.mark.usefixtures
class TestModuleCommoncrawl(unittest.TestCase):

    def test_opts(self):
        module = sfp_commoncrawl()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_commoncrawl()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        module = sfp_commoncrawl()
        self.assertIsInstance(module.watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        module = sfp_commoncrawl()
        self.assertIsInstance(module.producedEvents(), list)

    def live_module(self, answers):
        """The module with fetchUrl answering from a dict url-part -> (code, content)."""
        sf = SpiderFoot(self.default_options)
        module = sfp_commoncrawl()
        module.opts = dict(module.opts)
        module.setup(sf, {'_useragent': 'test', 'indexes': 2})
        module.__name__ = "sfp_commoncrawl"
        module.setTarget(SpiderFootTarget("example.com", "INTERNET_NAME"))

        def fetch(url, **kwargs):
            for part, (code, content) in answers.items():
                if part in url:
                    return {'code': code, 'content': content}
            return {'code': "404", 'content': None}

        module.sf.fetchUrl = fetch
        module.produced = []
        module.notifyListeners = lambda evt: module.produced.append(evt)
        return module

    def test_indexes_read_from_collinfo(self):
        module = self.live_module({"collinfo.json": ("200", json.dumps([
            {"id": "CC-MAIN-2026-47"}, {"id": "CC-MAIN-2026-43"}, {"id": "CC-MAIN-2026-38"}]))})
        self.assertEqual(module.getLatestIndexes(), ["CC-MAIN-2026-47", "CC-MAIN-2026-43"])

    def test_pages_found_and_no_capture_is_not_an_error(self):
        module = self.live_module({
            "collinfo.json": ("200", json.dumps([{"id": "CC-MAIN-2026-47"}, {"id": "CC-MAIN-2026-43"}])),
            "CC-MAIN-2026-47-index": ("200", json.dumps({"url": "https://example.com/a"}) + "\n"),
            "CC-MAIN-2026-43-index": ("404", '{"message": "No Captures found for: example.com/"}'),
        })
        root = SpiderFootEvent("ROOT", "example.com", "", "")
        module.handleEvent(SpiderFootEvent("INTERNET_NAME", "example.com", "test", root))
        self.assertEqual([e.data for e in module.produced], ["https://example.com/a"])
        self.assertFalse(module.errorState)
