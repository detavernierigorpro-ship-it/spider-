import os
import tempfile
import zipfile

import pytest
import unittest

from modules.sfp_annuairesante import sfp_annuairesante
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget


def line(last, first, profession, place="", town="", phone=""):
    """One line of the file of people and activities (56 columns, "|")."""
    f = [""] * 56
    f[0], f[1] = "8", "10000001304"
    f[7], f[8], f[10] = last, first, profession
    f[14], f[16], f[18] = "Spécialité ordinale", "Médecine générale", "Libéral, indépendant, artisan, commerçant"
    f[24], f[28], f[31], f[32] = place, "12", "RUE", "DES ALPES"
    f[35], f[37], f[40] = "73600", town, phone
    return "|".join(f)


HEADER = "Type d'identifiant PP|Identifiant PP|" + "|".join(f"c{i}" for i in range(54))
ROWS = [
    line("DE VERNOIS", "JEAN", "Médecin", "CABINET DES ALPES", "ALBERTVILLE", "0479000000"),
    line("DE VERNOIS", "JEAN", "Médecin", "HOPITAL", "ALBERTVILLE", "0479000000"),
    line("MARTIN", "JEAN", "Infirmier"),
]


@pytest.mark.usefixtures
class TestModuleAnnuaireSante(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.zip = os.path.join(self.folder, "annuaire-sante.zip")
        with zipfile.ZipFile(self.zip, "w") as z:
            z.writestr("PS_LibreAcces_Personne_activite_202612081223.txt", "\n".join([HEADER] + ROWS) + "\n")
            z.writestr("PS_LibreAcces_Dipl_AutExerc_202612081223.txt", "x\n")

    def module(self, target="Jean Devernois", opts=None):
        sf = SpiderFoot(self.default_options)
        module = sfp_annuairesante()
        module.setup(sf, dict({'_useragent': 'test'}, **(opts or {})))
        module.__name__ = "sfp_annuairesante"
        module.setTarget(SpiderFootTarget(target, "HUMAN_NAME"))
        module.archive = lambda: self.zip
        module.produced = []
        module.notifyListeners = lambda evt: module.produced.append(evt)
        return module

    def event(self, data):
        root = SpiderFootEvent("ROOT", data, "", "")
        return SpiderFootEvent("HUMAN_NAME", data, "test", root)

    def test_opts(self):
        module = sfp_annuairesante()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_annuairesante()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        self.assertIsInstance(sfp_annuairesante().watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        self.assertIsInstance(sfp_annuairesante().producedEvents(), list)

    def test_only_the_people_file_is_read(self):
        lines = list(sfp_annuairesante.lines(self.zip))
        self.assertEqual(len(lines), 4)

    def test_target_found_whatever_the_spelling(self):
        module = self.module()
        module.handleEvent(self.event("Jean Devernois"))
        cards = [e.data for e in module.produced if e.eventType == "DESCRIPTION_ABSTRACT"]
        self.assertEqual(len(cards), 2)
        self.assertIn("Health professional: Jean DE VERNOIS - Médecin", cards[0])
        self.assertIn("Spécialité ordinale: Médecine générale", cards[0])
        self.assertIn("Place of work: CABINET DES ALPES", cards[0])
        self.assertIn("Address: 12 RUE DES ALPES, 73600 ALBERTVILLE", cards[0])
        # Profession, address and phone reported once each.
        self.assertEqual([e.data for e in module.produced if e.eventType == "JOB_TITLE"], ["Médecin"])
        self.assertEqual([e.data for e in module.produced if e.eventType == "PHONE_NUMBER"], ["0479000000"])
        self.assertEqual(len([e for e in module.produced if e.eventType == "PHYSICAL_ADDRESS"]), 1)
        self.assertEqual({e.confidence for e in module.produced}, {60})

    def test_same_first_name_is_not_enough(self):
        module = self.module(target="Jean Martinez")
        module.handleEvent(self.event("Jean Martinez"))
        self.assertEqual(module.produced, [])

    def test_other_people_than_the_target_are_not_searched(self):
        module = self.module()
        module.archive = lambda: self.fail("the directory should not be opened")
        module.handleEvent(self.event("Jean Martin"))
        self.assertEqual(module.produced, [])

    def test_damaged_archive_is_dropped(self):
        with open(self.zip, "w") as f:
            f.write("not a zip")
        module = self.module()
        module.handleEvent(self.event("Jean Devernois"))
        self.assertFalse(os.path.exists(self.zip))
