import pytest
import unittest

from modules.sfp_whois import sfp_whois
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget


@pytest.mark.usefixtures
class TestModuleWhois(unittest.TestCase):

    def test_opts(self):
        module = sfp_whois()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_whois()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        module = sfp_whois()
        self.assertIsInstance(module.watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        module = sfp_whois()
        self.assertIsInstance(module.producedEvents(), list)

    def _module_with_fake_web(self, answers):
        """sfp_whois whose fetchUrl answers from a dict {url: (code, content)}."""
        sf = SpiderFoot(self.default_options)
        calls = []

        def fake_fetch(url, **kwargs):
            calls.append(url)
            code, content = answers.get(url, ("404", None))
            return {"code": code, "content": content}

        sf.fetchUrl = fake_fetch
        sf.cacheGet = lambda label, hours: None
        sf.cachePut = lambda label, data: None

        module = sfp_whois()
        module.setup(sf, dict(self.default_options))
        module.setTarget(SpiderFootTarget('example.com', 'INTERNET_NAME'))
        emitted = []
        module.notifyListeners = lambda evt: emitted.append(evt)
        return module, emitted, calls

    BOOTSTRAP = '{"services": [[["com", "net"], ["https://rdap.example-registry.test/v1/"]], [["fr"], ["https://rdap.nic.test"]]]}'

    def test_rdapServerFor_reads_iana_bootstrap(self):
        module, _, _ = self._module_with_fake_web({
            "https://data.iana.org/rdap/dns.json": ("200", self.BOOTSTRAP),
        })
        self.assertEqual(module.rdapServerFor("www.Example.COM"), "https://rdap.example-registry.test/v1/")
        self.assertEqual(module.rdapServerFor("example.fr"), "https://rdap.nic.test/")
        self.assertIsNone(module.rdapServerFor("example.io"))

    def test_domain_rdap_gives_whois_text_registrar_and_follows_registrar(self):
        import json
        registry = {
            "objectClassName": "domain", "ldhName": "EXAMPLE.COM", "handle": "123_DOMAIN_COM",
            "events": [{"eventAction": "registration", "eventDate": "2000-01-01T00:00:00Z"}],
            "status": ["active"],
            "nameservers": [{"ldhName": "NS1.EXAMPLE.NET"}],
            "entities": [{
                "roles": ["registrar"],
                "vcardArray": ["vcard", [["version", {}, "text", "4.0"], ["fn", {}, "text", "Example Registrar SARL"]]],
                "publicIds": [{"type": "IANA Registrar ID", "identifier": "9999"}],
                "entities": [{"roles": ["abuse"], "vcardArray": ["vcard", [["email", {}, "text", "abuse@registrar.test"]]]}],
            }],
            "links": [{"rel": "related", "type": "application/rdap+json", "href": "https://rdap.registrar.test/domain/example.com"}],
        }
        registrar = {
            "objectClassName": "domain", "ldhName": "example.com",
            "entities": [{"roles": ["registrant"], "vcardArray": ["vcard", [
                ["fn", {}, "text", "Jane Example"], ["org", {}, "text", "Example Corp"],
                ["adr", {}, "text", ["", "", "1 Main St", "Paris", "", "75001", "France"]],
                ["email", {}, "text", "jane@example.com"]]]}],
        }
        module, emitted, calls = self._module_with_fake_web({
            "https://data.iana.org/rdap/dns.json": ("200", self.BOOTSTRAP),
            "https://rdap.example-registry.test/v1/domain/example.com": ("200", json.dumps(registry)),
            "https://rdap.registrar.test/domain/example.com": ("200", json.dumps(registrar)),
        })

        root = SpiderFootEvent('ROOT', 'example.com', '', '')
        module.handleEvent(SpiderFootEvent('DOMAIN_NAME', 'example.com', 'sfp_dnsresolve', root))

        types = [e.eventType for e in emitted]
        self.assertEqual(types, ['DOMAIN_WHOIS', 'DOMAIN_REGISTRAR'])
        text = emitted[0].data
        for expected in ["Domain Name: EXAMPLE.COM", "Creation Date: 2000-01-01T00:00:00Z",
                         "Name Server: NS1.EXAMPLE.NET", "Registrar: Example Registrar SARL",
                         "Abuse Email: abuse@registrar.test", "Registrant Organization: Example Corp",
                         "Registrant Address: 1 Main St, Paris, 75001, France",
                         "Registrant Email: jane@example.com", "Source: RDAP (registrar)"]:
            self.assertIn(expected, text)
        self.assertEqual(emitted[1].data, "Example Registrar SARL")

    def test_domain_without_rdap_server_falls_back_to_whois(self):
        module, emitted, _ = self._module_with_fake_web({
            "https://data.iana.org/rdap/dns.json": ("200", self.BOOTSTRAP),
        })

        class FakeWhois(dict):
            text = "Domain Name: example.io\n" + "x" * 300

        import modules.sfp_whois as whois_module
        original = whois_module.whois.whois
        whois_module.whois.whois = lambda domain: FakeWhois(registrar="Fallback Registrar")
        try:
            root = SpiderFootEvent('ROOT', 'example.io', '', '')
            module.handleEvent(SpiderFootEvent('DOMAIN_NAME', 'example.io', 'sfp_dnsresolve', root))
        finally:
            whois_module.whois.whois = original

        self.assertEqual([e.eventType for e in emitted], ['DOMAIN_WHOIS', 'DOMAIN_REGISTRAR'])
        self.assertTrue(emitted[0].data.startswith("Domain Name: example.io"))
        self.assertEqual(emitted[1].data, "Fallback Registrar")

    def test_domain_without_rdap_and_without_fallback_emits_nothing(self):
        module, emitted, _ = self._module_with_fake_web({
            "https://data.iana.org/rdap/dns.json": ("200", self.BOOTSTRAP),
        })
        module.opts["whois_fallback"] = False
        root = SpiderFootEvent('ROOT', 'example.io', '', '')
        module.handleEvent(SpiderFootEvent('DOMAIN_NAME', 'example.io', 'sfp_dnsresolve', root))
        self.assertEqual(emitted, [])
