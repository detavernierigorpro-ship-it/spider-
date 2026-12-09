import pytest
import unittest

from modules.sfp_googleobjectstorage import sfp_googleobjectstorage
from sflib import SpiderFoot


@pytest.mark.usefixtures
class TestModuleGoogleobjectstorage(unittest.TestCase):

    def test_opts(self):
        module = sfp_googleobjectstorage()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_googleobjectstorage()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        module = sfp_googleobjectstorage()
        self.assertIsInstance(module.watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        module = sfp_googleobjectstorage()
        self.assertIsInstance(module.producedEvents(), list)

    def test_batchSites_checks_the_last_incomplete_batch(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_googleobjectstorage()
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
        module = sfp_googleobjectstorage()
        module.setup(sf, dict(self.default_options))
        module.threadSites = lambda siteList: False
        self.assertEqual(module.batchSites(["https://a.example", "https://b.example"]), [])
