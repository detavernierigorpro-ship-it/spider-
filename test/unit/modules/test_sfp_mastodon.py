import json
import pytest
import unittest

from modules.sfp_mastodon import sfp_mastodon
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget


@pytest.mark.usefixtures
class TestModuleMastodon(unittest.TestCase):

    def test_opts(self):
        module = sfp_mastodon()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_mastodon()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        self.assertIsInstance(sfp_mastodon().watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        self.assertIsInstance(sfp_mastodon().producedEvents(), list)

    def _run(self, answer, event_type, data):
        """Runs the module with fetchUrl answering answer(url) -> (code, content)."""
        sf = SpiderFoot(self.default_options)
        calls = []

        def fake_fetch(url, **kwargs):
            calls.append(url)
            code, content = answer(url)
            return {"code": code, "content": content}

        sf.fetchUrl = fake_fetch
        module = sfp_mastodon()
        module.setup(sf, dict(self.default_options))
        module.setTarget(SpiderFootTarget('example.com', 'INTERNET_NAME'))
        out = []
        module.notifyListeners = lambda evt: out.append(evt)
        root = SpiderFootEvent('ROOT', 'example.com', '', '')
        module.handleEvent(SpiderFootEvent(event_type, data, 'sfp_social', root))
        return out, calls

    def test_account_found_on_some_instances(self):
        def answer(url):
            if url.startswith("https://mastodon.social/"):
                return ("200", json.dumps({"acct": "jane", "url": "https://mastodon.social/@jane"}))
            if url.startswith("https://piaille.fr/"):
                # remote account cached by the instance: not an account on it
                return ("200", json.dumps({"acct": "jane@elsewhere.org", "url": "https://elsewhere.org/@jane"}))
            return ("404", '{"error":"Record not found"}')

        out, calls = self._run(answer, 'USERNAME', 'jane')
        social = [e.data for e in out if e.eventType == 'SOCIAL_MEDIA']
        self.assertEqual(social, ["Mastodon: <SFURL>https://mastodon.social/@jane</SFURL>"])
        self.assertEqual(len(calls), len(sfp_mastodon().opts["instances"].split(",")))
        self.assertIn("acct=jane", calls[0])

    def test_invalid_username_is_not_looked_up(self):
        out, calls = self._run(lambda url: ("200", "{}"), 'USERNAME', 'jane.doe')
        self.assertEqual((out, calls), ([], []))
