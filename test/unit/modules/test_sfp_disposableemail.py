import pytest
import unittest

from modules.sfp_disposableemail import sfp_disposableemail
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget


LIST = """mailinator.com
yopmail.com
# a comment
10minutemail.com
"""


@pytest.mark.usefixtures
class TestModuleDisposableEmail(unittest.TestCase):

    def test_opts(self):
        module = sfp_disposableemail()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_disposableemail()
        module.setup(sf, dict())

    def test_setup_does_not_change_class_defaults(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_disposableemail()
        module.setup(sf, {'cacheperiod': 1})
        self.assertEqual(sfp_disposableemail.opts['cacheperiod'], 24)

    def test_watchedEvents_should_return_list(self):
        self.assertIsInstance(sfp_disposableemail().watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        self.assertIsInstance(sfp_disposableemail().producedEvents(), list)

    def _run(self, events, code="200", content=LIST):
        sf = SpiderFoot(self.default_options)
        calls = []

        def fake_fetch(url, **kwargs):
            calls.append(url)
            return {"code": code, "content": content}

        sf.fetchUrl = fake_fetch
        sf.cacheGet = lambda key, period: None
        sf.cachePut = lambda key, data: None
        module = sfp_disposableemail()
        module.setup(sf, dict(self.default_options))
        module.setTarget(SpiderFootTarget('example.com', 'INTERNET_NAME'))
        out = []
        module.notifyListeners = lambda evt: out.append(evt)
        root = SpiderFootEvent('ROOT', 'example.com', '', '')
        for eventType, data in events:
            module.handleEvent(SpiderFootEvent(eventType, data, 'sfp_email', root))
        return out, calls

    def test_disposable_addresses_are_reported_once_the_list_is_read(self):
        out, calls = self._run([('EMAILADDR', 'jane@yopmail.com'), ('EMAILADDR', 'jane@gmail.com'),
                                ('AFFILIATE_EMAILADDR', 'bob@MAIL.Mailinator.com')])
        self.assertEqual(len(calls), 1)
        self.assertIn("disposable_email_blocklist.conf", calls[0])
        self.assertEqual([(e.eventType, e.data) for e in out],
                         [("EMAILADDR_DISPOSABLE", "jane@yopmail.com"), ("EMAILADDR_DISPOSABLE", "bob@MAIL.Mailinator.com")])

    def test_a_listed_word_inside_a_domain_is_not_enough(self):
        out, _ = self._run([('EMAILADDR', 'jane@notyopmail.com'), ('EMAILADDR', 'jane@yopmail.com.example.org')])
        self.assertEqual(out, [])

    def test_failed_download_stops_the_module(self):
        out, calls = self._run([('EMAILADDR', 'jane@yopmail.com'), ('EMAILADDR', 'bob@yopmail.com')],
                               code="404", content=None)
        self.assertEqual(out, [])
        self.assertEqual(len(calls), 1)
