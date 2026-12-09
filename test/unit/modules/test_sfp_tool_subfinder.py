import json
import unittest
from unittest import mock

import pytest

from modules.sfp_tool_subfinder import sfp_tool_subfinder
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget


OUTPUT = "\n".join(json.dumps(r) for r in [
    {"host": "www.example.com", "input": "example.com", "sources": ["crtsh", "waybackarchive"]},
    {"host": "old.example.com", "input": "example.com", "sources": ["crtsh"]},
    {"host": "www.example.com", "input": "example.com", "sources": ["hackertarget"]},
    {"host": "example.com", "input": "example.com", "sources": ["crtsh"]},
    {"host": "elsewhere.org", "input": "example.com", "sources": ["rapiddns"]},
]) + "\nnot json\n"


class FakeSubfinder:
    """Stands for the subfinder process."""

    calls = []
    returncode = 0
    output = OUTPUT

    def __init__(self, cmd, stdout=None, stderr=None, env=None):
        FakeSubfinder.calls.append(cmd)
        self.returncode = FakeSubfinder.returncode

    def communicate(self, input=None, timeout=None):
        return FakeSubfinder.output.encode(), b""

    def kill(self):
        pass


@pytest.mark.usefixtures
class TestModuleToolSubfinder(unittest.TestCase):

    def setUp(self):
        FakeSubfinder.calls = []
        FakeSubfinder.returncode = 0
        FakeSubfinder.output = OUTPUT

    def test_opts(self):
        module = sfp_tool_subfinder()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_tool_subfinder()
        module.setup(sf, dict())

    def test_setup_does_not_change_class_defaults(self):
        sf = SpiderFoot(self.default_options)
        module = sfp_tool_subfinder()
        module.setup(sf, {'maxtime': 1})
        self.assertEqual(sfp_tool_subfinder.opts['maxtime'], 5)

    def test_watchedEvents_should_return_list(self):
        self.assertIsInstance(sfp_tool_subfinder().watchedEvents(), list)

    def test_producedEvents_should_return_list(self):
        self.assertIsInstance(sfp_tool_subfinder().producedEvents(), list)

    def test_read_output_merges_the_sources_of_a_host(self):
        found = sfp_tool_subfinder.readOutput(OUTPUT)
        self.assertEqual(found["www.example.com"], ["crtsh", "hackertarget", "waybackarchive"])
        self.assertEqual(len(found), 4)

    def _run(self, domain='example.com', opts=None):
        sf = SpiderFoot(self.default_options)
        sf.resolveHost = lambda host: ["1.2.3.4"] if host == "www.example.com" else []
        sf.resolveHost6 = lambda host: []
        module = sfp_tool_subfinder()
        options = dict(self.default_options)
        options.update(opts or {})
        module.setup(sf, options)
        module.setTarget(SpiderFootTarget('example.com', 'INTERNET_NAME'))
        out = []
        module.notifyListeners = lambda evt: out.append(evt)
        root = SpiderFootEvent('ROOT', 'example.com', '', '')
        with mock.patch("modules.sfp_tool_subfinder.Popen", FakeSubfinder), \
                mock.patch("spiderfoot.plugin.shutil.which", return_value="/usr/local/bin/subfinder"):
            module.handleEvent(SpiderFootEvent('DOMAIN_NAME', domain, 'sfp_dnsresolve', root))
        return out, module

    def test_subdomains_of_the_target_resolved_or_not(self):
        out, _ = self._run()
        cmd = FakeSubfinder.calls[0]
        self.assertEqual(cmd[:3], ["/usr/local/bin/subfinder", "-d", "example.com"])
        for flag in ("-silent", "-oJ", "-cs", "-duc", "-all"):
            self.assertIn(flag, cmd)
        found = [(e.eventType, e.data) for e in out]
        self.assertEqual(found[0][0], "RAW_RIR_DATA")
        self.assertEqual(json.loads(found[0][1])["old.example.com"], ["crtsh"])
        self.assertEqual(found[1:], [("INTERNET_NAME_UNRESOLVED", "old.example.com"),
                                     ("INTERNET_NAME", "www.example.com")])

    def test_without_verification_every_name_is_an_internet_name(self):
        out, _ = self._run(opts={'verify': False, 'allsources': False})
        self.assertNotIn("-all", FakeSubfinder.calls[0])
        self.assertEqual([e.eventType for e in out[1:]], ["INTERNET_NAME", "INTERNET_NAME"])

    def test_failing_tool_reports_nothing(self):
        FakeSubfinder.returncode = 1
        out, _ = self._run()
        self.assertEqual(out, [])

    def test_a_domain_looking_like_an_option_is_not_passed(self):
        out, _ = self._run(domain='-h')
        self.assertEqual((out, FakeSubfinder.calls), ([], []))
