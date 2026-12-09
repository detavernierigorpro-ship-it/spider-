import json
import urllib.parse
import pytest
import unittest

from modules.sfp_wikidata import sfp_wikidata
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget


def claim(value, rank="normal", ended=False):
    if isinstance(value, str) and value.startswith("Q") and value[1:].isdigit():
        datavalue = {"id": value}
    else:
        datavalue = value
    c = {"rank": rank, "mainsnak": {"datavalue": {"value": datavalue}}}
    if ended:
        c["qualifiers"] = {"P582": [{}]}
    return c


COMPANY = {
    "id": "Q1",
    "labels": {"fr": {"value": "Exemple SA"}},
    "descriptions": {"en": {"value": "French company"}},
    "claims": {
        "P856": [claim("https://www.example.com/fr/")],
        "P159": [claim("Q10")],
        "P17": [claim("Q11")],
        "P749": [claim("Q12")],
        "P127": [claim("Q13")],
        "P169": [claim("Q14", ended=True), claim("Q13")],
        "P571": [claim({"time": "+1989-01-26T00:00:00Z", "precision": 11})],
        "P1128": [claim({"amount": "+4477"})],
        "P1278": [claim("96950029IN3GW457GG90")],
        "P6375": [claim("1 rue de l'Exemple", rank="deprecated"), claim("2 rue de l'Exemple")],
    },
}
OTHER = {
    "id": "Q2", "labels": {"fr": {"value": "Exemple SA"}},
    "claims": {"P856": [claim("https://exemple-homonyme.org")]},
}
LABELS = {
    "Q10": "Chambéry", "Q11": "France", "Q12": "Groupe Mère", "Q13": "Jeanne Martin", "Q14": "Ancien Patron",
}


class FakeWikidata:
    """Answers the Wikidata API and query service like the real ones."""

    def __init__(self, humans_code="200"):
        self.calls = []
        self.humans_code = humans_code

    def __call__(self, url, **kwargs):
        self.calls.append(url)
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        if "query" in query:
            sparql = query["query"][0]
            if "wdt:P856" in sparql:
                found = "<https://www.example.com/fr/>" in sparql
                rows = [{"o": {"value": "http://www.wikidata.org/entity/Q1"}}] if found else []
            else:
                if self.humans_code != "200":
                    return {"code": self.humans_code, "content": None}
                rows = [{"x": {"value": "http://www.wikidata.org/entity/Q13"}}] if "wd:Q13" in sparql else []
            return {"code": "200", "content": json.dumps({"results": {"bindings": rows}})}
        action = query["action"][0]
        if action == "wbsearchentities":
            return {"code": "200", "content": json.dumps({"search": [{"id": "Q2"}, {"id": "Q1"}]})}
        ids = query["ids"][0].split("|")
        if query["props"][0] == "labels":
            entities = {q: {"id": q, "labels": {"fr": {"value": LABELS[q]}}} for q in ids}
        else:
            entities = {q: {"Q1": COMPANY, "Q2": OTHER}[q] for q in ids}
        return {"code": "200", "content": json.dumps({"entities": entities})}


@pytest.mark.usefixtures
class TestModuleWikidata(unittest.TestCase):

    def test_opts(self):
        module = sfp_wikidata()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_wikidata()
        module.setup(sf, dict())

    def test_setup_does_not_change_class_defaults(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_wikidata()
        module.setup(sf, {'language': "de"})
        self.assertEqual(sfp_wikidata.opts['language'], "fr")

    def test_watchedEvents_should_return_list(self):
        self.assertIsInstance(sfp_wikidata().watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        self.assertIsInstance(sfp_wikidata().producedEvents(), list)

    def _run(self, event_type, data, fake=None):
        sf = SpiderFoot(self.default_options)
        fake = fake or FakeWikidata()
        sf.fetchUrl = fake
        module = sfp_wikidata()
        module.setup(sf, dict(self.default_options))
        module.setTarget(SpiderFootTarget('example.com', 'INTERNET_NAME'))
        out = []
        module.notifyListeners = lambda evt: out.append(evt)
        root = SpiderFootEvent('ROOT', 'example.com', '', '')
        module.handleEvent(SpiderFootEvent(event_type, data, 'sfp_dnsresolve', root))
        return out, fake.calls

    def test_domain_gives_the_company_card(self):
        out, _ = self._run('DOMAIN_NAME', 'example.com')
        found = [(e.eventType, e.data) for e in out]
        card = [d for t, d in found if t == "DESCRIPTION_ABSTRACT"][0]
        self.assertIn("Wikidata: Exemple SA (Q1)", card)
        self.assertIn("Headquarters: Chambéry", card)
        self.assertIn("Inception: 1989-01-26", card)
        self.assertIn("Employees: 4477", card)
        self.assertIn("Chief executive: Jeanne Martin", card)
        self.assertNotIn("Ancien Patron", card)
        self.assertIn("<SFURL>https://www.wikidata.org/wiki/Q1</SFURL>", card)
        self.assertIn(("COMPANY_NAME", "Exemple SA"), found)
        self.assertIn(("LEI", "96950029IN3GW457GG90"), found)
        self.assertIn(("COUNTRY_NAME", "France"), found)
        self.assertIn(("PHYSICAL_ADDRESS", "2 rue de l'Exemple, Chambéry, France"), found)
        self.assertIn(("AFFILIATE_COMPANY_NAME", "Groupe Mère"), found)
        self.assertIn(("HUMAN_NAME", "Jeanne Martin"), found)
        self.assertNotIn(("AFFILIATE_COMPANY_NAME", "Jeanne Martin"), found)
        self.assertEqual(json.loads([d for t, d in found if t == "RAW_RIR_DATA"][0])["Wikidata"], "Q1")

    def test_unknown_domain_gives_nothing(self):
        out, calls = self._run('DOMAIN_NAME', 'nothing.org')
        self.assertEqual(out, [])
        self.assertEqual(len(calls), 1)

    def test_name_keeps_only_the_entry_whose_website_is_the_target(self):
        out, calls = self._run('COMPANY_NAME', 'Exemple SA')
        self.assertTrue(any("wbsearchentities" in c for c in calls))
        cards = [e.data for e in out if e.eventType == "DESCRIPTION_ABSTRACT"]
        self.assertEqual(len(cards), 1)
        self.assertIn("(Q1)", cards[0])
        # The searched name is not given back as a new company name
        self.assertNotIn("COMPANY_NAME", [e.eventType for e in out])

    def test_people_unknown_owners_are_not_reported(self):
        out, _ = self._run('DOMAIN_NAME', 'example.com', fake=FakeWikidata(humans_code="500"))
        types = [(e.eventType, e.data) for e in out]
        self.assertIn(("AFFILIATE_COMPANY_NAME", "Groupe Mère"), types)
        self.assertNotIn(("AFFILIATE_COMPANY_NAME", "Jeanne Martin"), types)
        self.assertNotIn(("HUMAN_NAME", "Jeanne Martin"), types)

    def test_site_variants_cover_language_paths(self):
        variants = sfp_wikidata.siteVariants("example.com")
        self.assertIn("https://www.example.com/fr/", variants)
        self.assertIn("http://example.com", variants)
