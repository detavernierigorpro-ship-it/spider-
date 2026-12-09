import json
import pytest
import unittest

from modules.sfp_shodaninternetdb import sfp_shodaninternetdb
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget


ANSWER = {
    "cpes": ["cpe:/a:apache:http_server:2.4.7", "cpe:/o:canonical:ubuntu_linux"],
    "hostnames": ["www.example.com", "other.org"],
    "ip": "45.33.32.156",
    "ports": [22, 80],
    "tags": ["cloud"],
    "vulns": ["CVE-2014-0226"],
}


@pytest.mark.usefixtures
class TestModuleShodanInternetDB(unittest.TestCase):

    def test_opts(self):
        module = sfp_shodaninternetdb()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_shodaninternetdb()
        module.setup(sf, dict())

    def test_setup_does_not_change_class_defaults(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_shodaninternetdb()
        module.setup(sf, {'cvedetails': False})
        self.assertTrue(sfp_shodaninternetdb.opts['cvedetails'])

    def test_watchedEvents_should_return_list(self):
        self.assertIsInstance(sfp_shodaninternetdb().watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        self.assertIsInstance(sfp_shodaninternetdb().producedEvents(), list)

    def _run(self, code, content, ip='45.33.32.156', opts=None):
        sf = SpiderFoot(self.default_options)
        calls = []

        def fake_fetch(url, **kwargs):
            calls.append((url, kwargs))
            return {"code": code, "content": content}

        sf.fetchUrl = fake_fetch
        sf.cveInfo = lambda cve: ("VULNERABILITY_CVE_HIGH", f"{cve}\nScore: 7.5")
        module = sfp_shodaninternetdb()
        options = dict(self.default_options)
        options.update(opts or {})
        module.setup(sf, options)
        module.setTarget(SpiderFootTarget('example.com', 'INTERNET_NAME'))
        out = []
        module.notifyListeners = lambda evt: out.append(evt)
        root = SpiderFootEvent('ROOT', 'example.com', '', '')
        module.handleEvent(SpiderFootEvent('IP_ADDRESS', ip, 'sfp_dnsresolve', root))
        return out, calls

    def test_known_address_gives_ports_software_names_and_cves(self):
        out, calls = self._run("200", json.dumps(ANSWER))
        self.assertEqual(calls[0][0], "https://internetdb.shodan.io/45.33.32.156")
        self.assertIn(404, calls[0][1]['expectedCodes'])
        found = [(e.eventType, e.data) for e in out]
        self.assertEqual(found[0][0], "RAW_RIR_DATA")
        self.assertIn(("TCP_PORT_OPEN", "45.33.32.156:22"), found)
        self.assertIn(("TCP_PORT_OPEN", "45.33.32.156:80"), found)
        self.assertIn(("SOFTWARE_USED", "apache http_server 2.4.7"), found)
        self.assertIn(("OPERATING_SYSTEM", "canonical ubuntu_linux"), found)
        self.assertIn(("INTERNET_NAME", "www.example.com"), found)
        self.assertNotIn(("INTERNET_NAME", "other.org"), found)
        self.assertIn(("VULNERABILITY_CVE_HIGH", "CVE-2014-0226\nScore: 7.5"), found)

    def test_without_cve_details_the_cve_is_general(self):
        out, _ = self._run("200", json.dumps(ANSWER), opts={'cvedetails': False})
        vulns = [e for e in out if e.eventType.startswith("VULNERABILITY")]
        self.assertEqual(vulns[0].eventType, "VULNERABILITY_GENERAL")
        self.assertTrue(vulns[0].data.startswith("CVE-2014-0226\n"))

    def test_unknown_address_is_not_an_error(self):
        out, calls = self._run("404", '{"detail":"No information available"}')
        self.assertEqual(out, [])
        self.assertEqual(len(calls), 1)

    def test_private_address_is_not_queried(self):
        out, calls = self._run("200", json.dumps(ANSWER), ip='10.0.0.1')
        self.assertEqual((out, calls), ([], []))

    def test_cpe_text(self):
        self.assertEqual(sfp_shodaninternetdb.cpeText("cpe:/a:ntp:ntp:3"), "ntp ntp 3")
        self.assertEqual(sfp_shodaninternetdb.cpeText("weird"), "weird")
