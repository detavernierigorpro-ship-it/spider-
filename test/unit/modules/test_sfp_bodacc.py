import json

import pytest
import unittest

from modules.sfp_bodacc import sfp_bodacc
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget


def notice(id_, commercant, people, family="Modifications diverses", address=None):
    personne = dict(people)
    if address:
        personne['adresseSiegeSocial'] = address
    return {
        'id': id_,
        'dateparution': "2026-05-04",
        'familleavis_lib': family,
        'commercant': commercant,
        'tribunal': "Greffe du Tribunal de Commerce de Chambéry",
        'registre': ["508 364 569", "508364569"],
        'listepersonnes': json.dumps({'personne': personne}),
        'url_complete': f"https://www.bodacc.fr/pages/annonces-commerciales-detail/?q.id=id:{id_}",
    }


EXEMPLE = notice("C1", "Chalet EXEMPLE", {'administration': "Président : PERRIN Mathieu Pierre"},
               address={'nomVoie': "les Combes", 'codePostal': "73550", 'ville': "Les Allues"})
OTHER_EXEMPLE = notice("C2", "EXEMPLE", {'administration': "Président : AGEDEV"})
TRADER = notice("C3", "DEVERNOIS, Jean", {'nom': "DEVERNOIS", 'prenom': "Jean"}, family="Créations")
MIXED = notice("C4", "CHEMINEES PERRIN", {'administration': "Président : ELY Mathieu ; Directeur général : PERRIN Caroline"})


@pytest.mark.usefixtures
class TestModuleBodacc(unittest.TestCase):

    def module(self, target="Jean Devernois", opts=None, answer=None):
        sf = SpiderFoot(self.default_options)
        module = sfp_bodacc()
        module.setup(sf, dict({'_fetchtimeout': 5, '_useragent': 'test'}, **(opts or {})))
        module.__name__ = "sfp_bodacc"
        module.setTarget(SpiderFootTarget(target, "HUMAN_NAME"))
        module.calls = []

        def fetch(url, **kwargs):
            module.calls.append(url)
            return {'code': "200", 'content': json.dumps({'results': answer or []})}

        module.sf.fetchUrl = fetch
        module.produced = []
        module.notifyListeners = lambda evt: module.produced.append(evt)
        return module

    def event(self, eventType, data):
        root = SpiderFootEvent("ROOT", data, "", "")
        return SpiderFootEvent(eventType, data, "test", root)

    def test_opts(self):
        module = sfp_bodacc()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_bodacc()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        self.assertIsInstance(sfp_bodacc().watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        self.assertIsInstance(sfp_bodacc().producedEvents(), list)

    def test_company_keeps_only_its_own_notices(self):
        module = self.module(answer=[EXEMPLE, OTHER_EXEMPLE])
        module.handleEvent(self.event("COMPANY_NAME", "Chalet Exemple"))
        cards = [e for e in module.produced if e.eventType == "DESCRIPTION_ABSTRACT"]
        self.assertEqual(len(cards), 1)
        self.assertIn("Chalet EXEMPLE", cards[0].data)
        self.assertIn("Managers: Président : PERRIN Mathieu Pierre", cards[0].data)
        self.assertIn("<SFURL>https://www.bodacc.fr/", cards[0].data)
        self.assertFalse(cards[0].confidenceSet)
        addresses = [e.data for e in module.produced if e.eventType == "PHYSICAL_ADDRESS"]
        self.assertEqual(addresses, ["les Combes, 73550 Les Allues"])

    def test_target_person_as_trader(self):
        module = self.module(answer=[TRADER, MIXED])
        module.handleEvent(self.event("HUMAN_NAME", "Jean Devernois"))
        cards = [e for e in module.produced if e.eventType == "DESCRIPTION_ABSTRACT"]
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0].confidence, 40)

    def test_name_is_never_made_of_two_people(self):
        module = self.module(target="Mathieu Perrin", answer=[MIXED, EXEMPLE])
        module.handleEvent(self.event("HUMAN_NAME", "Mathieu Perrin"))
        cards = [e.data for e in module.produced if e.eventType == "DESCRIPTION_ABSTRACT"]
        self.assertEqual(len(cards), 1)
        self.assertIn("Chalet EXEMPLE", cards[0])

    def test_other_people_than_the_target_are_not_searched(self):
        module = self.module(answer=[EXEMPLE])
        module.handleEvent(self.event("HUMAN_NAME", "Mathieu Perrin"))
        self.assertEqual(module.calls, [])
        # The target's name written another way is still the target.
        module.handleEvent(self.event("HUMAN_NAME", "Jean De Vernois"))
        self.assertEqual(len(module.calls), 1)

    def test_people_search_off(self):
        module = self.module(opts={'searchpeople': False})
        module.handleEvent(self.event("HUMAN_NAME", "Jean Devernois"))
        self.assertEqual(module.calls, [])

    def test_same_name_searched_once(self):
        module = self.module(answer=[EXEMPLE])
        module.handleEvent(self.event("COMPANY_NAME", "Chalet Exemple"))
        module.handleEvent(self.event("COMPANY_NAME", "CHALET-EXEMPLE"))
        self.assertEqual(len(module.calls), 1)
