import pytest
import unittest

from modules.sfp_isc import sfp_isc
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent


@pytest.mark.usefixtures
class TestModuleisc(unittest.TestCase):

    def test_opts(self):
        module = sfp_isc()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_isc()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        module = sfp_isc()
        self.assertIsInstance(module.watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        module = sfp_isc()
        self.assertIsInstance(module.producedEvents(), list)

    HOSTILE = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<ip><number>89.248.163.200</number><count></count><attacks></attacks>'
        '<threatfeeds><blocklistde443><lastseen>2026-11-13</lastseen><firstseen>2024-08-02</firstseen></blocklistde443>'
        '<ciarmy><lastseen>2026-11-13</lastseen><firstseen>2022-09-21</firstseen></ciarmy>'
        '<recyber><lastseen>2026-11-13</lastseen><firstseen>2022-02-21</firstseen></recyber></threatfeeds></ip>'
    )
    NEUTRAL = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<ip><number>8.8.8.8</number><count></count><attacks></attacks><comment>Google public recursive name server</comment>'
        '<threatfeeds><mastodon><lastseen>2026-11-10</lastseen><firstseen>2026-10-03</firstseen></mastodon>'
        '<miner><lastseen>2026-12-07</lastseen><firstseen>2022-02-04</firstseen></miner>'
        '<openresolver><lastseen>2026-12-07</lastseen><firstseen>2022-02-04</firstseen></openresolver></threatfeeds></ip>'
    )

    def _run(self, content):
        sf = SpiderFoot(self.default_options)
        calls = []

        def fake_fetch(url, **kwargs):
            calls.append(kwargs)
            return {"code": "200", "content": content}

        sf.fetchUrl = fake_fetch
        module = sfp_isc()
        module.setup(sf, dict(self.default_options))
        out = []
        module.notifyListeners = lambda evt: out.append(evt)
        root = SpiderFootEvent('ROOT', '89.248.163.200', '', '')
        module.handleEvent(SpiderFootEvent('IP_ADDRESS', '89.248.163.200', 'test', root))
        return out, calls

    def test_ip_in_hostile_threatfeeds_is_malicious(self):
        out, calls = self._run(self.HOSTILE)
        self.assertEqual([e.eventType for e in out], ['MALICIOUS_IPADDR', 'BLACKLISTED_IPADDR'])
        self.assertIn('(blocklistde443, ciarmy)', out[0].data)
        # the API asks for a contact in the User-Agent: the project address, nothing personal
        self.assertEqual(calls[0]['useragent'], 'SpiderFoot (+https://github.com/smicallef/spiderfoot)')

    def test_ip_only_in_neutral_feeds_gives_nothing(self):
        out, _ = self._run(self.NEUTRAL)
        self.assertEqual(out, [])

    def test_attacks_count_still_read(self):
        self.assertEqual(sfp_isc().maliciousFeeds('<ip><attacks>12</attacks></ip>'), ['attacks'])
        self.assertEqual(sfp_isc().maliciousFeeds('<ip><attacks>0</attacks></ip>'), [])
