# test_spiderfootwebui_langues.py
import json
import re
import unittest
import uuid

import pytest

from sfwebui import SpiderFootWebUi
from spiderfoot import SpiderFootDb


@pytest.mark.usefixtures
class TestSpiderFootWebUiLangues(unittest.TestCase):
    """
    Test the languages of the web interface: French by default, English with _lang = en.
    """

    def webui(self, langue):
        opts = dict(self.default_options)
        opts['__modules__'] = {
            'sfp_dnsresolve': {
                'name': "DNS Resolver",
                'descr': "Resolves hosts and IP addresses identified, also extracted from raw content.",
                'cats': ["DNS"],
                'group': ["Footprint", "Investigate", "Passive"],
                'labels': [],
                'meta': {'dataSource': {'description': "English description"}},
                'opts': {'validatereverse': True},
                'optdescs': {'validatereverse': "Validate that reverse-resolved hostnames still resolve back to that IP before considering them as aliases of your target."},
            }
        }
        opts['__globaloptdescs__'] = {'_debug': "Enable debugging?", '_lang': "Language of the web interface: fr (French) or en (English)."}
        if langue is None:
            opts.pop('_lang', None)
        else:
            opts['_lang'] = langue
        return SpiderFootWebUi(self.web_default_options, opts)

    def test_french_by_default(self):
        sfwebui = self.webui(None)
        self.assertEqual(sfwebui.langue(), "fr")
        page = sfwebui.index()
        self.assertIn("Nouveau scan", page)
        self.assertIn('<html lang="fr">', page)

    def test_index_french_and_english(self):
        page = self.webui("fr").index()
        self.assertIn("Nouveau scan", page)
        textes = json.loads(re.search(r"window\.SF_TEXTES = (\{.*?\});</script>", page, re.S).group(1))
        self.assertEqual(textes["Delete Scan"], "Supprimer le scan")

        page = self.webui("en").index()
        self.assertIn("New Scan", page)
        self.assertNotIn("Nouveau scan", page)
        self.assertIn("window.SF_TEXTES = {};", page)

    def test_no_editor_advertising(self):
        page = self.webui("en").index()
        for pub in ("SpiderFoot HX", "discord.gg", "twitter.com"):
            self.assertNotIn(pub, page)
        self.assertIn("https://github.com/smicallef/spiderfoot", page)
        self.assertIn("Steve Micallef", page)
        self.assertIn("MIT", page)

    def test_error_message_translated(self):
        self.assertIn("Identifiant de scan invalide.", self.webui("fr").clonescan("doesnotexist"))
        self.assertIn("Invalid scan ID.", self.webui("en").clonescan("doesnotexist"))
        self.assertEqual(self.webui("fr").stopscan("abc")['error']['message'], "Le scan abc n'existe pas")

    def test_newscan_modules_and_types_translated(self):
        sfwebui = self.webui("fr")
        page = sfwebui.newscan()
        self.assertIn("Résout les hôtes et adresses IP repérés", page)
        self.assertIn("Nom d'hôte", page)
        self.assertIn("Passif", page)
        # The configuration itself is not changed
        self.assertEqual(sfwebui.config['__modules__']['sfp_dnsresolve']['descr'],
                         "Resolves hosts and IP addresses identified, also extracted from raw content.")

        page = self.webui("en").newscan()
        self.assertIn("Resolves hosts and IP addresses identified", page)
        self.assertIn("Internet Name", page)

    def test_opts_translated_with_language_select(self):
        sfwebui = self.webui("fr")
        page = sfwebui.opts()
        self.assertIn("Réglages généraux", page)
        self.assertIn("Langue de l'interface web", page)
        self.assertIn("Activer le mode débogage ?", page)
        self.assertIn("<option value=\"fr\" selected>Français</option>", page)
        self.assertEqual(sfwebui.config['__globaloptdescs__']['_debug'], "Enable debugging?")

        page = self.webui("en").opts()
        self.assertIn("Global Settings", page)
        self.assertIn("<option value=\"en\" selected>English</option>", page)

    def test_api_translated(self):
        sfwebui = self.webui("fr")
        types = dict(sfwebui.eventtypes())
        self.assertEqual(types["INTERNET_NAME"], "Nom d'hôte")
        self.assertEqual(sfwebui.modules(), [{
            'name': 'sfp_dnsresolve',
            'descr': "Résout les hôtes et adresses IP repérés, y compris ceux extraits de contenu brut."
        }])

        types = dict(self.webui("en").eventtypes())
        self.assertEqual(types["INTERNET_NAME"], "Internet Name")

    def test_scanlist_not_yet_translated(self):
        sfwebui = self.webui("fr")
        dbh = SpiderFootDb(sfwebui.config)
        scan_id = str(uuid.uuid4())
        dbh.scanInstanceCreate(scan_id, "name", "spiderfoot.net")
        try:
            ligne = [r for r in sfwebui.scanlist() if r[0] == scan_id][0]
            self.assertEqual(ligne[4], "Pas encore")
            ligne = [r for r in self.webui("en").scanlist() if r[0] == scan_id][0]
            self.assertEqual(ligne[4], "Not yet")
        finally:
            dbh.scanInstanceDelete(scan_id)

    def test_correlation_title_translated(self):
        sfwebui = self.webui("fr")
        sfwebui.config['__correlationrules__'] = [{
            'id': 'egress_ip_from_wikipedia',
            'headline': {'text': "Wikipedia edit from IP within target-owned network: {data}", 'publish_collections': [1]},
            'meta': {'name': "x", 'description': "y", 'risk': "LOW"},
        }]
        titre = sfwebui._titre_correlation('egress_ip_from_wikipedia', "Wikipedia edit from IP within target-owned network: 1.2.3.4")
        self.assertEqual(titre, "Modification Wikipédia depuis une IP dans un réseau possédé par la cible : 1.2.3.4")
        rules = sfwebui.correlationrules()
        self.assertEqual(rules[0]['name'], "Modification d'une page Wikipédia depuis un réseau possédé par la cible")
