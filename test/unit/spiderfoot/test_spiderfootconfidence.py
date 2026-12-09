# test_spiderfootconfidence.py
import importlib
import os
import unittest

import pytest

from spiderfoot import SpiderFootCorrelator, SpiderFootDb, SpiderFootEvent, SpiderFootPlugin, SpiderFootTarget
from spiderfoot import confidence


def all_modules() -> dict:
    """name -> meta of every module in modules/."""
    path = os.path.join(os.path.dirname(__file__), '..', '..', '..', 'modules')
    ret = dict()
    for f in sorted(os.listdir(path)):
        if not f.startswith('sfp_') or not f.endswith('.py'):
            continue
        name = f[:-3]
        mod = importlib.import_module(f"modules.{name}")
        ret[name] = getattr(mod, name).meta
    return ret


@pytest.mark.usefixtures
class TestConfidenceTable(unittest.TestCase):
    """
    Test spiderfoot/confidence.py: the default confidence of each module.
    """

    def test_families_values(self):
        self.assertEqual(confidence.FAMILIES, {
            'verifie': 100, 'officiel': 90, 'reputation': 75, 'tiers': 60, 'devine': 40
        })

    def test_every_module_gets_a_valid_confidence(self):
        for name, meta in all_modules().items():
            with self.subTest(module=name):
                value = confidence.moduleConfidence(name, meta)
                self.assertIn(value, confidence.FAMILIES.values())

    def test_exceptions_name_real_modules(self):
        modules = all_modules()
        for name, family in confidence.MODULE_FAMILY.items():
            with self.subTest(module=name):
                self.assertIn(name, modules)
                self.assertIn(family, confidence.FAMILIES)

    def test_categories_are_known(self):
        for name, meta in all_modules().items():
            if name.startswith('sfp__'):
                continue
            with self.subTest(module=name):
                self.assertTrue(any(c in confidence.CATEGORY_FAMILY for c in meta.get('categories', [])))

    def test_examples_from_each_family(self):
        modules = all_modules()
        expected = {
            'sfp_dnsresolve': 100,   # DNS résolu
            'sfp_sslcert': 100,      # certificat lu
            'sfp_spider': 100,       # page lue
            'sfp_ripe': 90,          # RIR
            'sfp_whois': 90,         # registre
            'sfp_crt': 90,           # journaux de certificats
            'sfp_spamhaus': 75,      # réputation
            'sfp_shodan': 75,
            'sfp_duckduckgo': 60,    # moteur de recherche
            'sfp_robtex': 60,        # DNS passif
            'sfp_pgp': 60,           # base communautaire
            'sfp_s3bucket': 40,      # noms de buckets essayés
            'sfp_similar': 40,       # domaines ressemblants
            'sfp_tldsearch': 40,     # même nom ailleurs
            'sfp_ipinfo': 40,        # géolocalisation
        }
        for name, value in expected.items():
            with self.subTest(module=name):
                self.assertEqual(confidence.moduleConfidence(name, modules[name]), value)

    def test_unknown_or_internal_module(self):
        self.assertEqual(confidence.moduleConfidence("SpiderFoot UI", None), 100)
        self.assertEqual(confidence.moduleConfidence("sfp_unknown", {'categories': []}), 100)

    def test_content_analysis_inherits(self):
        self.assertTrue(confidence.inheritsSourceConfidence('sfp_email', {'categories': ["Content Analysis"]}))
        self.assertFalse(confidence.inheritsSourceConfidence('sfp_crt', {'categories': ["Search Engines"]}))

    def test_summary_counts_every_module_once(self):
        modules = all_modules()
        summary = confidence.summary(modules)
        counted = sum(len(v) for v in summary.values())
        self.assertEqual(counted, len([m for m in modules if not m.startswith('sfp__')]))


@pytest.mark.usefixtures
class TestEventConfidence(unittest.TestCase):
    """
    Test the confidence of SpiderFootEvent: default, set by the module, filled by the table.
    """

    def setUp(self):
        self.root = SpiderFootEvent("ROOT", "spiderfoot.net", "", None)

    def test_new_event_confidence_not_set(self):
        evt = SpiderFootEvent("EMAILADDR", "a@spiderfoot.net", "sfp_x", self.root)
        self.assertEqual(evt.confidence, 100)
        self.assertFalse(evt.confidenceSet)

    def test_module_set_confidence_is_kept(self):
        evt = SpiderFootEvent("EMAILADDR", "a@spiderfoot.net", "sfp_x", self.root)
        evt.confidence = 80
        self.assertTrue(evt.confidenceSet)
        evt.setDefaultConfidence(40)
        self.assertEqual(evt.confidence, 80)

    def test_default_confidence_applied(self):
        evt = SpiderFootEvent("EMAILADDR", "a@spiderfoot.net", "sfp_x", self.root)
        evt.setDefaultConfidence(60)
        self.assertEqual(evt.confidence, 60)
        self.assertFalse(evt.confidenceSet)

    def test_default_confidence_invalid(self):
        evt = SpiderFootEvent("EMAILADDR", "a@spiderfoot.net", "sfp_x", self.root)
        with self.assertRaises(TypeError):
            evt.setDefaultConfidence("60")
        with self.assertRaises(ValueError):
            evt.setDefaultConfidence(101)

    def test_asdict_has_confidence(self):
        evt = SpiderFootEvent("EMAILADDR", "a@spiderfoot.net", "sfp_x", self.root)
        evt.setDefaultConfidence(75)
        self.assertEqual(evt.asDict()['confidence'], 75)

    def _plugin(self, name, categories):
        sfp = SpiderFootPlugin()
        sfp.__name__ = name
        sfp.meta = {'name': name, 'categories': categories}
        sfp.setTarget(SpiderFootTarget("spiderfoot.net", "INTERNET_NAME"))
        return sfp

    def test_plugin_fills_confidence_from_table(self):
        sfp = self._plugin("sfp_duckduckgo", ["Search Engines"])
        evt = SpiderFootEvent("INTERNET_NAME", "www.spiderfoot.net", "sfp_duckduckgo", self.root)
        sfp.notifyListeners(evt)
        self.assertEqual(evt.confidence, 60)

    def test_plugin_keeps_module_confidence(self):
        sfp = self._plugin("sfp_duckduckgo", ["Search Engines"])
        evt = SpiderFootEvent("INTERNET_NAME", "www.spiderfoot.net", "sfp_duckduckgo", self.root)
        evt.confidence = 95
        sfp.notifyListeners(evt)
        self.assertEqual(evt.confidence, 95)

    def test_extractor_is_capped_by_its_source(self):
        source = SpiderFootEvent("SEARCH_ENGINE_WEB_CONTENT", "contact a@spiderfoot.net", "sfp_duckduckgo", self.root)
        source.setDefaultConfidence(60)
        sfp = self._plugin("sfp_email", ["Content Analysis"])
        evt = SpiderFootEvent("EMAILADDR", "a@spiderfoot.net", "sfp_email", source)
        sfp.notifyListeners(evt)
        self.assertEqual(evt.confidence, 60)

    def test_extractor_on_verified_content_keeps_100(self):
        source = SpiderFootEvent("TARGET_WEB_CONTENT", "contact a@spiderfoot.net", "sfp_spider", self.root)
        source.setDefaultConfidence(100)
        sfp = self._plugin("sfp_email", ["Content Analysis"])
        evt = SpiderFootEvent("EMAILADDR", "a@spiderfoot.net", "sfp_email", source)
        sfp.notifyListeners(evt)
        self.assertEqual(evt.confidence, 100)

    def test_events_of_other_modules_untouched(self):
        sfp = self._plugin("sfp_similar", ["DNS"])
        evt = SpiderFootEvent("INTERNET_NAME", "www.spiderfoot.net", "sfp_dnsresolve", self.root)
        sfp.notifyListeners(evt)
        self.assertFalse(evt.confidenceSet)
        self.assertEqual(evt.confidence, 100)

    def test_confidence_is_stored(self):
        opts = dict(self.default_options)
        opts['__database'] = opts['__database'].replace("spiderfoot.test.db", "spiderfoot.test.confidence.db")
        dbh = SpiderFootDb(opts, init=True)
        scan_id = "confidence-test-scan"
        dbh.scanInstanceDelete(scan_id)
        dbh.scanInstanceCreate(scan_id, "test", "spiderfoot.net")
        root = SpiderFootEvent("ROOT", "spiderfoot.net", "", None)
        dbh.scanEventStore(scan_id, root)
        evt = SpiderFootEvent("SIMILARDOMAIN", "spiderf00t.net", "sfp_similar", root)
        evt.setDefaultConfidence(40)
        dbh.scanEventStore(scan_id, evt)
        rows = [r for r in dbh.scanResultEvent(scan_id) if r[4] == "SIMILARDOMAIN"]
        self.assertEqual(rows[0][5], 40)
        dbh.scanInstanceDelete(scan_id)


@pytest.mark.usefixtures
class TestCorrelationConfidence(unittest.TestCase):
    """
    Test the confidence field in correlation rules.
    """

    def _correlator(self):
        opts = dict(self.default_options)
        opts['__database'] = opts['__database'].replace("spiderfoot.test.db", "spiderfoot.test.confidence.db")
        dbh = SpiderFootDb(opts, init=True)
        return SpiderFootCorrelator(dbh, {})

    def test_event_keep_minimum_maximum(self):
        corr = self._correlator()
        event = {'type': 'EMAILADDR', 'data': 'a@spiderfoot.net', 'module': 'sfp_email', 'confidence': 60,
                 'child': [{'type': 'X', 'data': 'y', 'module': 'sfp_y', 'confidence': 40}]}
        self.assertTrue(corr.event_keep(event, 'confidence', ['60'], 'minimum'))
        self.assertFalse(corr.event_keep(event, 'confidence', ['75'], 'minimum'))
        self.assertTrue(corr.event_keep(event, 'confidence', ['60'], 'maximum'))
        self.assertFalse(corr.event_keep(event, 'confidence', ['59'], 'maximum'))
        self.assertTrue(corr.event_keep(event, 'child.confidence', ['40'], 'maximum'))
        self.assertTrue(corr.event_keep(event, 'confidence', ['60'], 'exact'))

    def _rule(self, collect):
        return {
            'id': 'test_confidence',
            'meta': {'name': 'n', 'description': 'd', 'risk': 'INFO'},
            'collections': [{'collect': collect}],
            'headline': '{data}',
        }

    def test_rule_with_confidence_minimum_is_valid(self):
        corr = self._correlator()
        rule = self._rule([
            {'method': 'exact', 'field': 'type', 'value': 'EMAILADDR'},
            {'method': 'minimum', 'field': 'confidence', 'value': 75},
        ])
        self.assertTrue(corr.check_rule_validity(rule))

    def test_rule_with_minimum_on_data_is_invalid(self):
        corr = self._correlator()
        rule = self._rule([
            {'method': 'exact', 'field': 'type', 'value': 'EMAILADDR'},
            {'method': 'minimum', 'field': 'data', 'value': 75},
        ])
        self.assertFalse(corr.check_rule_validity(rule))

    def test_rule_with_confidence_first_is_invalid(self):
        corr = self._correlator()
        rule = self._rule([
            {'method': 'minimum', 'field': 'confidence', 'value': 75},
        ])
        self.assertFalse(corr.check_rule_validity(rule))
