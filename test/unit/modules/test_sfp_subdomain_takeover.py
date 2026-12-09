import pytest
import unittest

from modules.sfp_subdomain_takeover import sfp_subdomain_takeover
from sflib import SpiderFoot


@pytest.mark.usefixtures
class TestModuleSubdomain_takeover(unittest.TestCase):

    def test_opts(self):
        module = sfp_subdomain_takeover()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_subdomain_takeover()
        # own copy of the options: setup() writes into them
        module.opts = dict(module.opts)
        module.setup(sf, {'_useragent': self.default_options['_useragent']})

    def test_watchedEvents_should_return_list(self):
        module = sfp_subdomain_takeover()
        self.assertIsInstance(module.watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        module = sfp_subdomain_takeover()
        self.assertIsInstance(module.producedEvents(), list)

    def test_parse_fingerprints_keeps_the_vulnerable_services(self):
        data = [
            {"service": "Exemple Pages", "cname": ["pages.example"], "fingerprint": "There isn't a site here",
             "nxdomain": False, "vulnerable": True},
            {"service": "Exemple DNS", "cname": ["dns.example"], "fingerprint": "NXDOMAIN",
             "nxdomain": True, "vulnerable": True},
            {"service": "Sûr", "cname": ["sur.example"], "fingerprint": "Not found",
             "nxdomain": False, "vulnerable": False},
            {"service": "Sans empreinte", "cname": ["vide.example"], "fingerprint": "",
             "nxdomain": False, "vulnerable": True},
            {"service": "Sans CNAME", "cname": [], "fingerprint": "x", "nxdomain": False, "vulnerable": True},
        ]
        kept = sfp_subdomain_takeover.parseFingerprints(data)
        self.assertEqual(kept, [
            {"service": "Exemple Pages", "cname": ["pages.example"],
             "fingerprint": ["There isn't a site here"], "nxdomain": False},
            {"service": "Exemple DNS", "cname": ["dns.example"], "fingerprint": [], "nxdomain": True},
        ])

    def test_parse_fingerprints_refuses_a_wrong_list(self):
        with self.assertRaises(ValueError):
            sfp_subdomain_takeover.parseFingerprints({"404": "Not Found"})
