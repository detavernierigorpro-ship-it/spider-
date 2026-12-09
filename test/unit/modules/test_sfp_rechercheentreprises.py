import json
import urllib.parse
import pytest
import unittest
from unittest import mock

from modules.sfp_rechercheentreprises import sfp_rechercheentreprises
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget


def manager(first, last, born, role="Président de SAS"):
    return {"nom": last, "prenoms": first, "date_de_naissance": born, "annee_de_naissance": born[:4],
            "qualite": role, "type_dirigeant": "personne physique"}


CHALET = {
    "siren": "111111111", "nom_complet": "CHALET EXEMPLE", "nom_raison_sociale": "CHALET EXEMPLE",
    "nature_juridique": "5710", "activite_principale": "56.10A", "section_activite_principale": "I",
    "date_creation": "2008-10-02", "etat_administratif": "A", "tranche_effectif_salarie": "11",
    "annee_tranche_effectif_salarie": "2024", "finances": {"2024": {"ca": 853263, "resultat_net": 42154}},
    "nombre_etablissements": 1, "nombre_etablissements_ouverts": 1,
    "siege": {"adresse": "LES COMBES 73550 LES ALLUES", "liste_enseignes": None, "nom_commercial": None},
    "dirigeants": [manager("JEAN PIERRE", "MARTIN", "1978-02"),
                   {"denomination": "HOLDING EXEMPLE", "qualite": "Associé", "type_dirigeant": "personne morale"}],
}
NAMESAKE_PERSON = {
    "siren": "222222222", "nom_complet": "CHALET DEBORD (EXEMPLE)", "siege": {},
    "dirigeants": [manager("EXEMPLE", "CHALET", "1990-01")],
}
SAME_MANAGER = {
    "siren": "333333333", "nom_complet": "SCI DU LAC", "siege": {"adresse": "1 RUE DU LAC 74000 ANNECY"},
    "dirigeants": [manager("JEAN", "MARTIN", "1978-02", role="Gérant")],
}
NAMESAKE_MANAGER = {
    "siren": "444444444", "nom_complet": "MARTIN PLOMBERIE", "siege": {},
    "dirigeants": [manager("JEAN", "MARTIN", "1955-06", role="Gérant")],
}


class FakeApi:
    def __init__(self, code="200", refusals=0):
        self.calls = []
        self.code = code
        # number of first calls answered 429, then the normal answer
        self.refusals = refusals

    def __call__(self, url, **kwargs):
        params = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.calls.append(params)
        if len(self.calls) <= self.refusals:
            return {"code": "429", "content": None, "headers": {"retry-after": "1"}}
        if self.code != "200":
            return {"code": self.code, "content": None}
        if "q" in params:
            found = [CHALET, NAMESAKE_PERSON] if "CHALET" in params["q"][0].upper() else []
        else:
            found = [SAME_MANAGER, NAMESAKE_MANAGER] if params.get("nom_personne") == ["MARTIN"] else []
        return {"code": "200", "content": json.dumps({"results": found, "total_results": len(found)})}


@pytest.mark.usefixtures
class TestModuleRechercheEntreprises(unittest.TestCase):

    def setUp(self):
        # no real pause between the requests during the tests
        patcher = mock.patch('modules.sfp_rechercheentreprises.time.sleep')
        self.sleep = patcher.start()
        self.addCleanup(patcher.stop)

    def test_opts(self):
        module = sfp_rechercheentreprises()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_rechercheentreprises()
        module.setup(sf, dict())

    def test_setup_does_not_change_class_defaults(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_rechercheentreprises()
        module.setup(sf, {'maxmanaged': 1})
        self.assertEqual(sfp_rechercheentreprises.opts['maxmanaged'], 10)

    def test_watchedEvents_should_return_list(self):
        self.assertIsInstance(sfp_rechercheentreprises().watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        self.assertIsInstance(sfp_rechercheentreprises().producedEvents(), list)

    def test_normalise(self):
        self.assertEqual(sfp_rechercheentreprises.normalise("Chalet-Exémple "), "CHALET EXEMPLE")

    def _module(self, fake=None, opts=None):
        sf = SpiderFoot(self.default_options)
        sf.fetchUrl = fake or FakeApi()
        module = sfp_rechercheentreprises()
        # set by the scanner when it loads the module
        module.__name__ = "sfp_rechercheentreprises"
        options = dict(self.default_options)
        options.update(opts or {})
        module.setup(sf, options)
        module.setTarget(SpiderFootTarget('Chalet Exemple', 'HUMAN_NAME'))
        out = []
        module.notifyListeners = lambda evt: out.append(evt)
        return module, out

    def _send(self, module, eventType, data, source='SpiderFoot UI'):
        root = SpiderFootEvent('ROOT', 'Chalet Exemple', '', '')
        evt = SpiderFootEvent(eventType, data, source, root)
        module.handleEvent(evt)

    def test_name_typed_as_target_gives_the_company_card(self):
        fake = FakeApi()
        module, out = self._module(fake)
        self._send(module, 'HUMAN_NAME', 'Chalet Exemple')
        found = [(e.eventType, e.data) for e in out]
        cards = [d for t, d in found if t == "DESCRIPTION_ABSTRACT"]
        self.assertEqual(len(cards), 1)
        card = cards[0]
        self.assertIn("Register: CHALET EXEMPLE (SIREN 111111111)", card)
        self.assertIn("Legal form: SAS", card)
        self.assertIn("Activity: 56.10A (Accommodation and food services)", card)
        self.assertIn("Employees: 10-19 (2024)", card)
        self.assertIn("Accounts 2024: turnover 853 263 EUR, net income 42 154 EUR", card)
        self.assertIn("Manager: Jean Martin (Président de SAS, born 1978)", card)
        self.assertIn("<SFURL>https://annuaire-entreprises.data.gouv.fr/entreprise/111111111</SFURL>", card)
        self.assertIn(("PHYSICAL_ADDRESS", "LES COMBES 73550 LES ALLUES"), found)
        self.assertIn(("HUMAN_NAME", "Jean Martin"), found)
        self.assertIn(("AFFILIATE_COMPANY_NAME", "HOLDING EXEMPLE"), found)
        # The name was the company's own: not given back as a company name
        self.assertNotIn("COMPANY_NAME", [t for t, _ in found])
        # Searched as a company name, then as a manager
        self.assertEqual(fake.calls[1]["nom_personne"], ["EXEMPLE"])

    def test_manager_found_is_searched_again_by_birth_month(self):
        fake = FakeApi()
        module, out = self._module(fake)
        self._send(module, 'HUMAN_NAME', 'Chalet Exemple')
        out.clear()
        self._send(module, 'HUMAN_NAME', 'Jean Martin', source='sfp_rechercheentreprises')
        names = [e.data for e in out if e.eventType == "COMPANY_NAME"]
        self.assertEqual(names, ["SCI DU LAC"])
        # sure: the default confidence of the module applies (90)
        self.assertFalse(any(e.confidenceSet for e in out))
        self.assertNotIn("q", fake.calls[-1])

    def test_person_name_alone_gives_low_confidence_companies(self):
        module, out = self._module()
        self._send(module, 'HUMAN_NAME', 'Jean Martin', source='sfp_names')
        names = [e.data for e in out if e.eventType == "COMPANY_NAME"]
        self.assertEqual(names, ["SCI DU LAC", "MARTIN PLOMBERIE"])
        self.assertTrue(all(e.confidence == 40 for e in out))
        # No manager of a namesake's company
        self.assertNotIn("HUMAN_NAME", [e.eventType for e in out])

    def test_departements_filter_the_manager_search(self):
        fake = FakeApi()
        module, _ = self._module(fake, {'departements': "73, 74"})
        self._send(module, 'HUMAN_NAME', 'Jean Martin', source='sfp_names')
        self.assertEqual(fake.calls[-1]["departement"], ["73,74"])

    def test_without_manager_search(self):
        fake = FakeApi()
        module, out = self._module(fake, {'searchmanagers': False})
        self._send(module, 'HUMAN_NAME', 'Jean Martin', source='sfp_names')
        self.assertEqual(out, [])
        self.assertEqual(len(fake.calls), 1)

    def test_rate_limit_stops_the_module(self):
        fake = FakeApi(code="429")
        module, out = self._module(fake)
        self._send(module, 'COMPANY_NAME', 'Chalet Exemple')
        self._send(module, 'COMPANY_NAME', 'Autre Nom')
        self.assertEqual(out, [])
        # the first search and its three new tries, then the module stops
        self.assertEqual(len(fake.calls), 4)
        self.assertTrue(module.errorState)

    def test_rate_limit_is_waited_out(self):
        fake = FakeApi(refusals=2)
        module, out = self._module(fake, {'searchmanagers': False})
        self._send(module, 'COMPANY_NAME', 'Chalet Exemple')
        self.assertIn("DESCRIPTION_ABSTRACT", [e.eventType for e in out])
        self.assertFalse(module.errorState)
        self.assertIn(mock.call(1.0), self.sleep.call_args_list)

    def test_pause_after_a_refusal(self):
        pause = sfp_rechercheentreprises.pause
        self.assertEqual(pause({"headers": {"retry-after": "3"}}, 0), 3.0)
        self.assertEqual(pause({"headers": {"retry-after": "120"}}, 0), 10.0)
        self.assertEqual(pause({"headers": {}}, 0), 2.0)
        self.assertEqual(pause({}, 2), 8.0)
