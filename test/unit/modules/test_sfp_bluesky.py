import json
import pytest
import unittest

from modules.sfp_bluesky import sfp_bluesky
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget


@pytest.mark.usefixtures
class TestModuleBluesky(unittest.TestCase):

    def test_opts(self):
        module = sfp_bluesky()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_bluesky()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        self.assertIsInstance(sfp_bluesky().watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        self.assertIsInstance(sfp_bluesky().producedEvents(), list)

    def _run(self, answer, event_type, data):
        """Runs the module with fetchUrl answering answer(url) -> (code, content)."""
        sf = SpiderFoot(self.default_options)
        calls = []

        def fake_fetch(url, **kwargs):
            calls.append(url)
            code, content = answer(url)
            return {"code": code, "content": content}

        sf.fetchUrl = fake_fetch
        module = sfp_bluesky()
        module.setup(sf, dict(self.default_options))
        module.setTarget(SpiderFootTarget('example.com', 'INTERNET_NAME'))
        out = []
        module.notifyListeners = lambda evt: out.append(evt)
        root = SpiderFootEvent('ROOT', 'example.com', '', '')
        module.handleEvent(SpiderFootEvent(event_type, data, 'sfp_social', root))
        return out, calls

    def test_username_found_gives_social_media(self):
        profile = {"did": "did:plc:abc", "handle": "jane.bsky.social", "displayName": "Jane"}
        out, calls = self._run(lambda url: ("200", json.dumps(profile)), 'USERNAME', 'jane')
        self.assertIn("actor=jane.bsky.social", calls[0])
        self.assertEqual(out[0].eventType, 'SOCIAL_MEDIA')
        self.assertEqual(out[0].data, "Bluesky: <SFURL>https://bsky.app/profile/jane.bsky.social</SFURL>")
        self.assertFalse(out[0].confidenceSet)
        self.assertEqual(out[1].eventType, 'RAW_RIR_DATA')

    def test_domain_handle_is_trusted(self):
        profile = {"did": "did:plc:abc", "handle": "example.com"}
        out, calls = self._run(lambda url: ("200", json.dumps(profile)), 'DOMAIN_NAME', 'example.com')
        self.assertIn("actor=example.com", calls[0])
        self.assertEqual(out[0].confidence, 90)

    def test_unknown_or_invalid_names_give_nothing(self):
        out, _ = self._run(lambda url: ("400", '{"error":"InvalidRequest"}'), 'USERNAME', 'nobody')
        self.assertEqual(out, [])
        out, calls = self._run(lambda url: ("200", "{}"), 'USERNAME', 'not valid!')
        self.assertEqual((out, calls), ([], []))
