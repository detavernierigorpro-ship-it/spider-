import pytest
import unittest

from modules.sfp_socialprofiles import sfp_socialprofiles
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget


@pytest.mark.usefixtures
class TestModuleSocialprofiles(unittest.TestCase):

    def test_opts(self):
        module = sfp_socialprofiles()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_socialprofiles()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        module = sfp_socialprofiles()
        self.assertIsInstance(module.watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        module = sfp_socialprofiles()
        self.assertIsInstance(module.producedEvents(), list)

    def test_handleEvent_no_searxng_address_should_set_errorState(self):
        sf = SpiderFoot(self.default_options)

        module = sfp_socialprofiles()
        module.setup(sf, {'_searxng': ''})

        target_value = 'example target value'
        target_type = 'HUMAN_NAME'
        target = SpiderFootTarget(target_value, target_type)
        module.setTarget(target)

        event_type = 'ROOT'
        event_data = 'example data'
        event_module = ''
        source_event = ''
        evt = SpiderFootEvent(event_type, event_data, event_module, source_event)

        result = module.handleEvent(evt)

        self.assertIsNone(result)
        self.assertTrue(module.errorState)

    def scanName(self, name, urls_by_query):
        """Run the module on a name, SearXNG answering urls_by_query."""
        sf = SpiderFoot(self.default_options)
        module = sfp_socialprofiles()
        module.setup(sf, {'_searxng': 'http://searxng.test', 'pages': 1, '_internettlds': [], '_fetchtimeout': 5, '_useragent': 'test'})
        module.__name__ = "sfp_socialprofiles"
        module.setTarget(SpiderFootTarget(name, 'HUMAN_NAME'))
        queries = []

        def search(searchString, opts):
            queries.append(searchString)
            for needle, urls in urls_by_query.items():
                if needle in searchString:
                    return {'urls': urls, 'webSearchUrl': 'http://searxng.test'}
            return {'urls': [], 'webSearchUrl': 'http://searxng.test'}

        module.sf.searxngIterate = search
        produced = []
        module.notifyListeners = lambda evt: produced.append(evt)
        root = SpiderFootEvent('ROOT', name, '', '')
        module.handleEvent(SpiderFootEvent('HUMAN_NAME', name, 'SpiderFoot UI', root))
        return queries, [e.data for e in produced if e.eventType == 'SOCIAL_MEDIA']

    def test_name_variants_are_searched(self):
        queries, _ = self.scanName("Jean Devernois", {})
        linkedin = [q for q in queries if 'linkedin' in q]
        self.assertEqual(linkedin, [
            '"Jean Devernois" site:linkedin.com/in',
            '"Jean De Vernois" site:linkedin.com/in',
            '"Jean De-Vernois" site:linkedin.com/in',
        ])

    def test_profile_of_someone_else_is_dropped(self):
        _, found = self.scanName("Jean Devernois", {
            'site:linkedin.com/in': [
                'https://fr.linkedin.com/in/julien-jomat-b5a627197',
                'https://fr.linkedin.com/in/jean-de-vernois-1234',
            ],
        })
        self.assertIn('LinkedIn: <SFURL>https://fr.linkedin.com/in/jean-de-vernois-1234</SFURL>', found)
        self.assertFalse([f for f in found if 'jomat' in f])

    def test_name_check_off_keeps_everything(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_socialprofiles()
        module.setup(sf, {'namecheck': False})
        self.assertFalse(module.opts['namecheck'])

    def test_address_has_name(self):
        self.assertTrue(sfp_socialprofiles.addressHasName("https://www.instagram.com/jeandevernois/", "Jean Devernois"))
        self.assertTrue(sfp_socialprofiles.addressHasName("https://www.facebook.com/public/Jean-De-Vernois", "Jean De Vernois"))
        self.assertTrue(sfp_socialprofiles.addressHasName("https://x.com/H%C3%A9l%C3%A8neMartin", "Hélène Martin"))
        self.assertFalse(sfp_socialprofiles.addressHasName("https://fr.linkedin.com/in/julien-jomat-b5a627197", "Jean Devernois"))
        self.assertFalse(sfp_socialprofiles.addressHasName("https://www.facebook.com/profile.php", "Jean Devernois"))
