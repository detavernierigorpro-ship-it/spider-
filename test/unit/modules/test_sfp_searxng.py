import pytest
import unittest

from modules.sfp_searxng import sfp_searxng
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget


@pytest.mark.usefixtures
class TestModuleSearxng(unittest.TestCase):

    def test_opts(self):
        module = sfp_searxng()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_searxng()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        module = sfp_searxng()
        self.assertIsInstance(module.watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        module = sfp_searxng()
        self.assertIsInstance(module.producedEvents(), list)

    def test_handleEvent_no_searxng_address_should_set_errorState(self):
        sf = SpiderFoot(self.default_options)

        module = sfp_searxng()
        module.setup(sf, {'_searxng': ''})

        target = SpiderFootTarget('example.com', 'INTERNET_NAME')
        module.setTarget(target)

        evt = SpiderFootEvent('ROOT', 'example.com', '', '')
        result = module.handleEvent(evt)

        self.assertIsNone(result)
        self.assertTrue(module.errorState)

    def test_handleEvent_emits_internal_links_only(self):
        sf = SpiderFoot(self.default_options)
        seen = {}

        def fake_iterate(searchString, opts):
            seen['query'] = searchString
            seen['url'] = opts['url']
            return {
                'urls': ['https://www.example.com/page', 'https://other.org/example.com'],
                'webSearchUrl': 'http://searx/search?q=site%3Awww.example.com',
            }

        sf.searxngIterate = fake_iterate

        module = sfp_searxng()
        opts = dict(self.default_options)
        module.setup(sf, opts)
        module.setTarget(SpiderFootTarget('example.com', 'INTERNET_NAME'))

        emitted = []
        module.notifyListeners = lambda evt: emitted.append(evt)

        root = SpiderFootEvent('ROOT', 'example.com', '', '')
        evt = SpiderFootEvent('INTERNET_NAME', 'www.example.com', 'sfp_dnsresolve', root)
        module.handleEvent(evt)

        self.assertEqual(seen['query'], 'site:www.example.com')
        self.assertEqual(seen['url'], self.default_options['_searxng'])
        links = [e.data for e in emitted if e.eventType == 'LINKED_URL_INTERNAL']
        self.assertEqual(links, ['https://www.example.com/page'])
        self.assertIn('RAW_RIR_DATA', [e.eventType for e in emitted])
