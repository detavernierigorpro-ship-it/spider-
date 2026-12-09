import pytest
import unittest

from modules.sfp_stevenblack_hosts import sfp_stevenblack_hosts
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget


@pytest.mark.usefixtures
class TestModuleStevenblackHosts(unittest.TestCase):

    def test_opts(self):
        module = sfp_stevenblack_hosts()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_stevenblack_hosts()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        module = sfp_stevenblack_hosts()
        self.assertIsInstance(module.watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        module = sfp_stevenblack_hosts()
        self.assertIsInstance(module.producedEvents(), list)

    def test_parseBlocklist_reads_current_hosts_format(self):
        """Format de 2026 : commentaires en fin de ligne et lignes de commentaire indentées."""
        blocklist = "\n".join([
            "# Title: StevenBlack/hosts",
            "127.0.0.1 localhost",
            "::1 ip6-localhost",
            "0.0.0.0 0.0.0.0",
            "",
            "0.0.0.0 ad-assets.futurecdn.net",
            "0.0.0.0 Docs.Pipenv.org # https://github.com/StevenBlack/hosts/issues/1635",
            "0.0.0.0 www.ad-groups.com #[Ban Man Pro Banner Code]",
            "                                # mistyped URLs to search engines. They",
            "\t\t\t\t#",
            "0.0.0.0 tracker.example\r",
        ])
        hosts = sfp_stevenblack_hosts().parseBlocklist(blocklist)
        self.assertEqual(hosts, {"ad-assets.futurecdn.net", "docs.pipenv.org", "www.ad-groups.com", "tracker.example"})

    def test_listed_host_gives_malicious_and_blacklisted(self):
        sf = SpiderFoot(self.default_options)
        sf.cacheGet = lambda *args, **kwargs: None
        sf.cachePut = lambda *args, **kwargs: None
        sf.fetchUrl = lambda url, **kwargs: {"code": "200", "content": "0.0.0.0 bad.example # tracking\n"}
        module = sfp_stevenblack_hosts()
        module.setup(sf, dict(self.default_options))
        module.setTarget(SpiderFootTarget('bad.example', 'INTERNET_NAME'))
        out = []
        module.notifyListeners = lambda evt: out.append(evt)
        root = SpiderFootEvent('ROOT', 'bad.example', '', '')
        module.handleEvent(SpiderFootEvent('INTERNET_NAME', 'bad.example', 'test', root))
        self.assertEqual([e.eventType for e in out], ["MALICIOUS_INTERNET_NAME", "BLACKLISTED_INTERNET_NAME"])
