import pytest
import unittest

from modules.sfp_wikileaks import sfp_wikileaks
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent


@pytest.mark.usefixtures
class TestModulewikileaks(unittest.TestCase):

    def test_opts(self):
        module = sfp_wikileaks()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_wikileaks()
        module.setup(sf, dict())

    def test_watchedEvents_should_return_list(self):
        module = sfp_wikileaks()
        self.assertIsInstance(module.watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        module = sfp_wikileaks()
        self.assertIsInstance(module.producedEvents(), list)

    @staticmethod
    def _page(links, next_page=None):
        results = "".join(
            f'<div class="result">\n  <div class="info">\n\n    <h4><a href="{link}"> Title </a></h4>\n  </div></div>'
            for link in links
        )
        nav = f'<a href="/advanced?query=x&page={next_page}">{next_page}</a>' if next_page else ''
        return f'<html><a href="https://wikileaks.org/-Leaks-.html">Leaks</a>{results}{nav}</html>'

    def _run(self, pages, opts=None):
        sf = SpiderFoot(self.default_options)
        calls = []

        def fake_fetch(url, **kwargs):
            calls.append(url)
            return {"code": "200", "content": pages[len(calls) - 1] if len(calls) <= len(pages) else ""}

        sf.fetchUrl = fake_fetch
        module = sfp_wikileaks()
        options = dict(self.default_options)
        options.update(opts or {})
        module.setup(sf, options)
        out = []
        module.notifyListeners = lambda evt: out.append(evt)
        root = SpiderFootEvent('ROOT', 'cryptome.org', '', '')
        module.handleEvent(SpiderFootEvent('DOMAIN_NAME', 'cryptome.org', 'test', root))
        return out, calls

    def test_no_date_limit_by_default(self):
        self.assertEqual(sfp_wikileaks.opts['daysback'], 0)
        _, calls = self._run([self._page([])])
        self.assertIn("&released_date_start=&", calls[0])

    def test_daysback_sends_a_start_date(self):
        _, calls = self._run([self._page([])], {'daysback': 30})
        self.assertRegex(calls[0], r"&released_date_start=\d{4}-\d{2}-\d{2}&")

    def test_external_results_outside_wikileaks_are_kept(self):
        """The Cryptome result for cryptome.org is a freejeremy.net document."""
        out, _ = self._run([self._page([
            "https://freejeremy.net/2014/09/13/plea-agreement/",
            "https://wikileaks.org/gifiles/docs/12/1224012_re-stratfor.html",
        ])])
        self.assertEqual([e.data for e in out], [
            "https://freejeremy.net/2014/09/13/plea-agreement/",
            "https://wikileaks.org/gifiles/docs/12/1224012_re-stratfor.html",
        ])
        self.assertTrue(all(e.eventType == "LEAKSITE_URL" for e in out))

    def test_pages_followed_without_repeating_the_first(self):
        out, calls = self._run([
            self._page(["https://cryptome.org/a.htm"], next_page=2),
            self._page(["https://cryptome.org/b.htm"]),
        ])
        self.assertEqual(len(calls), 2)
        self.assertNotIn("page=", calls[0])
        self.assertTrue(calls[1].endswith("&page=2"))
        self.assertEqual([e.data for e in out], ["https://cryptome.org/a.htm", "https://cryptome.org/b.htm"])
