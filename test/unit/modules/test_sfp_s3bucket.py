import pytest
import unittest

from modules.sfp_s3bucket import sfp_s3bucket
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent


@pytest.mark.usefixtures
class TestModuleS3bucket(unittest.TestCase):

    def test_opts(self):
        module = sfp_s3bucket()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_s3bucket()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        module = sfp_s3bucket()
        self.assertIsInstance(module.watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        module = sfp_s3bucket()
        self.assertIsInstance(module.producedEvents(), list)

    def test_batchSites_checks_the_last_incomplete_batch(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_s3bucket()
        module.setup(sf, dict(self.default_options))
        batches = []

        def fake_threadSites(siteList):
            batches.append(len(siteList))
            # every site is a bucket; the first one of each batch has no listed file
            return {site: (0 if i == 0 else 3) for i, site in enumerate(siteList)}

        module.threadSites = fake_threadSites
        sites = [f"https://b{n}.example" for n in range(45)]
        res = module.batchSites(sites)
        self.assertEqual(batches, [20, 20, 5])
        self.assertEqual(len(res), 45)
        self.assertIn("https://b44.example:3", res)
        # a bucket without listed files is still a bucket
        self.assertIn("https://b40.example:0", res)

    def test_batchSites_stops_when_the_scan_stops(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_s3bucket()
        module.setup(sf, dict(self.default_options))
        module.threadSites = lambda siteList: False
        self.assertEqual(module.batchSites(["https://a.example", "https://b.example"]), [])

    def test_default_lists_stay_short(self):
        """About 990 addresses were tried per domain before; 32 now."""
        module = sfp_s3bucket()
        endpoints = module.opts['endpoints'].split(',')
        suffixes = [''] + module.opts['suffixes'].split(',')
        self.assertEqual(endpoints, ['s3.amazonaws.com'])
        self.assertEqual(2 * len(endpoints) * len(suffixes), 32)

    def test_path_style_url_on_a_regional_endpoint_gives_the_bucket(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_s3bucket()
        module.setup(sf, dict(self.default_options))
        out = []
        module.notifyListeners = lambda evt: out.append(evt)
        root = SpiderFootEvent('ROOT', 'example.com', '', '')
        module.handleEvent(SpiderFootEvent('LINKED_URL_EXTERNAL', 'https://s3-eu-west-1.amazonaws.com/mybucket/file.txt', 'test', root))
        module.handleEvent(SpiderFootEvent('LINKED_URL_EXTERNAL', 'https://other.s3.amazonaws.com/file.txt', 'test', root))
        self.assertEqual([e.data for e in out], ['s3-eu-west-1.amazonaws.com/mybucket', 'other.s3.amazonaws.com'])
