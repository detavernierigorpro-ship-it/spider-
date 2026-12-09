import json

import pytest
import unittest

from modules.sfp_elus import sfp_elus
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget

DATASET = json.dumps({'resources': [
    {'title': "elus-maires-mai.csv", 'format': "csv", 'url': "https://files.test/maires.csv"},
    {'title': "elus-conseillers-municipaux-cm.csv", 'format': "csv", 'url': "https://files.test/cm.csv"},
    {'title': "notice.pdf", 'format': "pdf", 'url': "https://files.test/notice.pdf"},
]})

HEADER = ("Code du département;Libellé du département;Code de la commune;Libellé de la commune;"
          "Nom de l'élu;Prénom de l'élu;Code sexe;Date de naissance;"
          "Code de la catégorie socio-professionnelle;Libellé de la catégorie socio-professionnelle;"
          "Date de début du mandat;Date de début de la fonction\n")
MAIRES = HEADER + "73;Savoie;73011;Albertville;DE VERNOIS;Jean;M;1990-01-02;22;Commerçant;2026-03-15;2026-03-20\n"
CM = HEADER + ("73;Savoie;73011;Albertville;DE VERNOIS;Jean;M;1990-01-02;22;Commerçant;2026-03-15;\n"
               "73;Savoie;73011;Albertville;MARTIN;Jean;M;1980-05-05;31;Profession libérale;2026-03-15;\n")


@pytest.mark.usefixtures
class TestModuleElus(unittest.TestCase):

    def module(self, target="Jean Devernois", opts=None):
        sf = SpiderFoot(self.default_options)
        module = sfp_elus()
        module.setup(sf, dict({'_useragent': 'test'}, **(opts or {})))
        module.__name__ = "sfp_elus"
        module.setTarget(SpiderFootTarget(target, "HUMAN_NAME"))
        files = {"repertoire-national-des-elus": DATASET, "maires.csv": MAIRES, "cm.csv": CM}
        module.calls = []

        def fetch(url, **kwargs):
            module.calls.append(url)
            for part, content in files.items():
                if part in url:
                    return {'code': "200", 'content': content}
            return {'code': "404", 'content': None}

        module.sf.fetchUrl = fetch
        module.sf.cacheGet = lambda *a, **k: None
        module.sf.cachePut = lambda *a, **k: None
        module.produced = []
        module.notifyListeners = lambda evt: module.produced.append(evt)
        return module

    def event(self, data):
        root = SpiderFootEvent("ROOT", data, "", "")
        return SpiderFootEvent("HUMAN_NAME", data, "test", root)

    def test_opts(self):
        module = sfp_elus()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_elus()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        self.assertIsInstance(sfp_elus().watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        self.assertIsInstance(sfp_elus().producedEvents(), list)

    def test_mandate_from_file_title(self):
        self.assertEqual(sfp_elus.mandate("elus-maires-mai.csv"), "Mayor")
        self.assertEqual(sfp_elus.mandate("elus-senateurs-sen.csv"), "Senator")
        self.assertEqual(sfp_elus.mandate("autre.csv"), "Elected official")

    def test_target_found_in_every_list_whatever_the_spelling(self):
        module = self.module()
        module.handleEvent(self.event("Jean Devernois"))
        cards = [e for e in module.produced if e.eventType == "DESCRIPTION_ABSTRACT"]
        self.assertEqual(len(cards), 2)
        self.assertIn("Jean DE VERNOIS - Mayor", cards[0].data)
        self.assertIn("Place: Albertville, Savoie", cards[0].data)
        self.assertIn("Municipal councillor", cards[1].data)
        self.assertEqual({e.confidence for e in module.produced}, {60})
        # Birth date and profession reported once.
        self.assertEqual([e.data for e in module.produced if e.eventType == "DATE_HUMAN_DOB"], ["1990-01-02"])
        self.assertEqual([e.data for e in module.produced if e.eventType == "JOB_TITLE"], ["Commerçant"])
        # The PDF of the dataset is not read.
        self.assertFalse([u for u in module.calls if u.endswith(".pdf")])

    def test_same_first_name_is_not_enough(self):
        module = self.module(target="Jean Martinez")
        module.handleEvent(self.event("Jean Martinez"))
        self.assertEqual(module.produced, [])

    def test_other_people_than_the_target_are_not_searched(self):
        module = self.module()
        module.handleEvent(self.event("Jean Martin"))
        self.assertEqual(module.calls, [])

    def test_everyone_searched_when_asked(self):
        module = self.module(opts={'targetonly': False})
        module.handleEvent(self.event("Jean Martin"))
        self.assertEqual(len([e for e in module.produced if e.eventType == "DESCRIPTION_ABSTRACT"]), 1)
