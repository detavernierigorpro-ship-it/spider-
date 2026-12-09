# test_spiderfooti18n.py
import ast
import glob
import json
import os
import re
import unittest
import warnings

from spiderfoot import i18n

RACINE = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))

# _("...") in the pages, sf.t("...") in the scripts: the first argument is a literal string.
_PAGE = re.compile(r"""(?<![\w.])_\(\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')""")
_SCRIPT = re.compile(r"""\bsf\.t\(\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')""")
# Server messages: self._msg("..."), and the export headers: self._entetes([...])
_MESSAGE = re.compile(r"""self\._msg\(\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')""")
_ENTETES = re.compile(r"""self\._entetes\(\s*(\[[^\]]*\])""", re.S)


def _lire(chemin):
    with open(chemin, encoding="utf-8") as f:
        return f.read()


def textes_interface():
    """Texts of the interface wired on _() (pages) and sf.t() (scripts), with their files."""
    textes = dict()
    for chemin in glob.glob(os.path.join(RACINE, "spiderfoot", "templates", "*.tmpl")):
        for m in _PAGE.finditer(_lire(chemin)):
            textes.setdefault(ast.literal_eval(m.group(1)), set()).add(os.path.basename(chemin))
        for m in _SCRIPT.finditer(_lire(chemin)):
            textes.setdefault(json.loads(m.group(1)) if m.group(1).startswith('"') else ast.literal_eval(m.group(1)), set()).add(os.path.basename(chemin))
    for chemin in glob.glob(os.path.join(RACINE, "spiderfoot", "static", "js", "*.js")):
        for m in _SCRIPT.finditer(_lire(chemin)):
            litteral = m.group(1)
            texte = json.loads(litteral) if litteral.startswith('"') else ast.literal_eval(litteral)
            textes.setdefault(texte, set()).add(os.path.basename(chemin))
    return textes


def textes_messages():
    """Server messages of sfwebui.py wired on self._msg() and self._entetes()."""
    source = _lire(os.path.join(RACINE, "sfwebui.py"))
    textes = set(ast.literal_eval(m.group(1)) for m in _MESSAGE.finditer(source))
    for m in _ENTETES.finditer(source):
        textes.update(ast.literal_eval(m.group(1)))
    return textes


class TestSpiderFootI18n(unittest.TestCase):
    """
    Test the languages of the web interface.
    """

    def test_traduire_fr(self):
        self.assertEqual(i18n.traduire("interface", "New Scan", None, "fr"), "Nouveau scan")
        self.assertEqual(i18n.traduire("types", "INTERNET_NAME", "Internet Name", "fr"), "Nom d'hôte")
        self.assertEqual(i18n.traduire("modules", "sfp_dnsresolve.summary", None, "fr")[:6], "Résout")

    def test_traduire_en(self):
        self.assertEqual(i18n.traduire("interface", "New Scan", None, "en"), "New Scan")
        self.assertEqual(i18n.traduire("types", "INTERNET_NAME", "Internet Name", "en"), "Internet Name")

    def test_traduire_cle_absente(self):
        self.assertEqual(i18n.traduire("interface", "No such text anywhere", None, "fr"), "No such text anywhere")
        self.assertEqual(i18n.traduire("types", "NO_SUCH_TYPE", "No such type", "fr"), "No such type")
        self.assertEqual(i18n.traduire("no such block", "New Scan", None, "fr"), "New Scan")

    def test_traduire_langue_inconnue(self):
        self.assertEqual(i18n.traduire("interface", "New Scan", None, "xx"), "New Scan")

    def test_langue_du_reglage(self):
        self.assertEqual(i18n.langue_du_reglage("fr"), "fr")
        self.assertEqual(i18n.langue_du_reglage("en"), "en")
        self.assertEqual(i18n.langue_du_reglage("English"), "en")
        self.assertEqual(i18n.langue_du_reglage(""), "fr")
        self.assertEqual(i18n.langue_du_reglage(None), "fr")
        self.assertEqual(i18n.langue_du_reglage("de"), "fr")

    def test_regler_langue(self):
        avant = i18n.langue_courante()
        try:
            self.assertEqual(i18n.regler_langue({'_lang': 'en'}), "en")
            self.assertEqual(i18n.traduire("interface", "New Scan"), "New Scan")
            self.assertEqual(i18n.regler_langue({}), "fr")
            self.assertEqual(i18n.traduire("interface", "New Scan"), "Nouveau scan")
        finally:
            i18n.regler_langue(avant)

    def test_message_placeholders(self):
        self.assertEqual(i18n.message("Scan {scan_id} does not exist", "fr", scan_id="abc"), "Le scan abc n'existe pas")
        self.assertEqual(i18n.message("Scan {scan_id} does not exist", "en", scan_id="abc"), "Scan abc does not exist")
        self.assertEqual(i18n.interface("Hide {n} False Positives:", "fr", n=3), "Masquer les 3 faux positifs :")

    def test_traduire_phrase_raisons(self):
        self.assertEqual(i18n.traduire_phrase("raisons", "timed out (api.example.org)", "fr"), "délai dépassé (api.example.org)")
        self.assertEqual(
            i18n.traduire_phrase("raisons", "3 incidents, including: access denied (HTTP 403) (api.example.org)", "fr"),
            "3 incidents, dont : accès refusé (HTTP 403) (api.example.org)")
        self.assertEqual(i18n.traduire_phrase("raisons", "missing API key", "fr"), "clé absente")
        # A module's own message stays as it is
        self.assertEqual(i18n.traduire_phrase("raisons", "Unable to fetch data", "fr"), "Unable to fetch data")
        self.assertEqual(i18n.traduire_phrase("raisons", "timed out (api.example.org)", "en"), "timed out (api.example.org)")

    def test_traduire_titre(self):
        self.assertEqual(
            i18n.traduire_titre("Host found: {data}", "Hôte trouvé : {data}", "Host found: www.example.com"),
            "Hôte trouvé : www.example.com")
        self.assertEqual(
            i18n.traduire_titre("Host found: {data}", "Hôte trouvé : {data}", "Something else"),
            "Something else")

    def test_titre_regle_dictionnaire(self):
        """The headline of egress_ip_from_wikipedia is a dictionary {text, publish_collections} in the YAML."""
        import yaml
        regle = yaml.safe_load(_lire(os.path.join(RACINE, "correlations", "egress_ip_from_wikipedia.yaml")))
        self.assertIsInstance(regle['headline'], dict)
        traduit = i18n.traduire("regles", "egress_ip_from_wikipedia.headline", None, "fr")
        titre = regle['headline']['text'].replace("{data}", "1.2.3.4")
        self.assertEqual(i18n.traduire_titre(regle['headline']['text'], traduit, titre), traduit.replace("{data}", "1.2.3.4"))

    def test_toutes_les_cles_ont_une_traduction(self):
        """Every text wired on _(), sf.t() or self._msg() has a French translation."""
        fr = i18n.dictionnaire("fr")
        manquants = sorted(f"{t!r} ({', '.join(sorted(f))})" for t, f in textes_interface().items()
                           if not fr.get("interface", {}).get(t))
        manquants += sorted(f"{t!r} (sfwebui.py)" for t in textes_messages() if not fr.get("messages", {}).get(t))
        self.assertEqual(manquants, [], "Texts without a French translation in spiderfoot/i18n/fr.json")

    def test_cles_inutilisees(self):
        """Keys of the interface and messages blocks no longer in the code: a warning, not a failure."""
        fr = i18n.dictionnaire("fr")
        inutiles = sorted(set(fr.get("interface", {})) - set(textes_interface()))
        inutiles += sorted(set(fr.get("messages", {})) - textes_messages())
        if inutiles:
            warnings.warn(f"{len(inutiles)} keys of fr.json are no longer used: {inutiles}")

    def test_reglages_generaux_traduits(self):
        """Every global setting of sf.py has a translated description."""
        fr = i18n.dictionnaire("fr")
        reglages = dict()
        for noeud in ast.walk(ast.parse(_lire(os.path.join(RACINE, "sf.py")))):
            if isinstance(noeud, ast.Assign) and any(getattr(c, "id", None) == "sfOptdescs" for c in noeud.targets):
                reglages = ast.literal_eval(noeud.value)
        self.assertIn('_lang', reglages)
        self.assertEqual(sorted(k for k in reglages if not fr["reglages"].get(k)), [])

    def test_types_traduits(self):
        """Every event type of the database has a translated name."""
        fr = i18n.dictionnaire("fr")
        codes = []
        for noeud in ast.walk(ast.parse(_lire(os.path.join(RACINE, "spiderfoot", "db.py")))):
            if isinstance(noeud, ast.Assign) and any(getattr(c, "id", None) == "eventDetails" for c in noeud.targets):
                codes = [r[0] for r in ast.literal_eval(noeud.value)]
        self.assertTrue(codes)
        self.assertEqual(sorted(c for c in codes if not fr["types"].get(c)), [])

    def test_etats_traduits(self):
        from spiderfoot import modulestatus
        fr = i18n.dictionnaire("fr")
        self.assertEqual(sorted(v for v in modulestatus.STATUS_LABELS.values() if not fr["etats"].get(v)), [])

    def test_fichier_sans_tiret_long(self):
        self.assertNotIn("—", _lire(os.path.join(RACINE, "spiderfoot", "i18n", "fr.json")))
