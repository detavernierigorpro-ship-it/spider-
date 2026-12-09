import pytest
import unittest

from modules.sfp_social import sfp_social
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget


@pytest.mark.usefixtures
class TestModuleSocial(unittest.TestCase):

    def test_opts(self):
        module = sfp_social()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_social()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        module = sfp_social()
        self.assertIsInstance(module.watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        module = sfp_social()
        self.assertIsInstance(module.producedEvents(), list)

    def test_handleEvent_event_data_url_containing_social_media_profile_should_return_event(self):
        sf = SpiderFoot(self.default_options)

        module = sfp_social()
        module.setup(sf, dict())

        target_value = 'spiderfoot.net'
        target_type = 'INTERNET_NAME'
        target = SpiderFootTarget(target_value, target_type)
        module.setTarget(target)

        def new_notifyListeners(self, event):
            expected = 'SOCIAL_MEDIA'
            if str(event.eventType) != expected:
                raise Exception(f"{event.eventType} != {expected}")

            expected = "LinkedIn (Individual): <SFURL>https://linkedin.com/in/spiderfoot</SFURL>"
            if str(event.data) != expected:
                raise Exception(f"{event.data} != {expected}")

            raise Exception("OK")

        module.notifyListeners = new_notifyListeners.__get__(module, sfp_social)

        event_type = 'ROOT'
        event_data = 'https://linkedin.com/in/spiderfoot'
        event_module = ''
        source_event = ''

        evt = SpiderFootEvent(event_type, event_data, event_module, source_event)

        with self.assertRaises(Exception) as cm:
            module.handleEvent(evt)

        self.assertEqual("OK", str(cm.exception))

    def test_handleEvent_event_data_url_not_containing_social_media_profile_should_not_return_event(self):
        sf = SpiderFoot(self.default_options)

        module = sfp_social()
        module.setup(sf, dict())

        target_value = 'spiderfoot.net'
        target_type = 'INTERNET_NAME'
        target = SpiderFootTarget(target_value, target_type)
        module.setTarget(target)

        def new_notifyListeners(self, event):
            raise Exception(f"Raised event {event.eventType}: {event.data}")

        module.notifyListeners = new_notifyListeners.__get__(module, sfp_social)

        event_type = 'ROOT'
        event_data = 'example data'
        event_module = ''
        source_event = ''

        evt = SpiderFootEvent(event_type, event_data, event_module, source_event)
        result = module.handleEvent(evt)

        self.assertIsNone(result)

    def _emitted(self, url):
        sf = SpiderFoot(self.default_options)
        module = sfp_social()
        module.setup(sf, dict())
        module.setTarget(SpiderFootTarget('example.com', 'INTERNET_NAME'))
        out = []
        module.notifyListeners = lambda evt: out.append((evt.eventType, evt.data))
        root = SpiderFootEvent('ROOT', 'example.com', '', '')
        module.handleEvent(SpiderFootEvent('LINKED_URL_EXTERNAL', url, 'sfp_spider', root))
        return out

    def test_handleEvent_recognises_2026_networks(self):
        cases = {
            "https://www.tiktok.com/@jane.doe": ("TikTok", "jane.doe"),
            "https://bsky.app/profile/jane.bsky.social": ("Bluesky", "jane.bsky.social"),
            "https://www.threads.net/@jane_doe": ("Threads", "jane_doe"),
            "https://mastodon.social/@jane": ("Mastodon", "jane"),
            "https://t.me/janedoe_news": ("Telegram", "janedoe_news"),
            "https://x.com/janedoe": ("X (Twitter)", "janedoe"),
            "https://twitter.com/janedoe/": ("X (Twitter)", "janedoe"),
            "https://www.youtube.com/@JaneDoe": ("YouTube", "JaneDoe"),
            "https://www.reddit.com/user/jane_doe": ("Reddit (User)", "jane_doe"),
            "https://www.instagram.com/jane.doe/": ("Instagram", "jane.doe"),
            "https://www.linkedin.com/in/jane-doe-123/": ("LinkedIn (Individual)", "jane-doe-123"),
            "https://github.com/janedoe/some-repo": ("Github", "janedoe"),
        }
        for url, (network, username) in cases.items():
            with self.subTest(url=url):
                out = self._emitted(url)
                self.assertEqual(out[0], ("SOCIAL_MEDIA", f"{network}: <SFURL>{url}</SFURL>"))
                self.assertEqual(out[1], ("USERNAME", username))
                self.assertEqual(len(out), 2)

    def test_handleEvent_links_without_username(self):
        for url, network in {
            "https://discord.gg/abcDEF12": "Discord",
            "https://www.reddit.com/r/osint/": "Reddit (Community)",
            "https://www.youtube.com/channel/UC1234567890abcdef": "YouTube",
        }.items():
            with self.subTest(url=url):
                out = self._emitted(url)
                self.assertEqual(out, [("SOCIAL_MEDIA", f"{network}: <SFURL>{url}</SFURL>")])

    def test_handleEvent_ignores_share_buttons_posts_and_dead_networks(self):
        for url in [
            "https://twitter.com/intent/tweet?text=hello",
            "https://x.com/share",
            "https://www.facebook.com/sharer/sharer.php?u=example.com",
            "https://www.instagram.com/p/ABC123/",
            "https://medium.example.org/@jane",
            "https://plus.google.com/123456789",
            "https://myspace.com/janedoe",
            "https://t.me/+AbCdEfGh",
        ]:
            with self.subTest(url=url):
                self.assertEqual(self._emitted(url), [])
