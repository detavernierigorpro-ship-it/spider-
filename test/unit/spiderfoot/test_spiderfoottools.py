# test_spiderfoottools.py
"""Modules d'outils externes (sfp_tool_*) : l'outil est cherché sur le PATH
quand son réglage de chemin est vide, et un outil absent donne l'état
« non lancé (outil absent) » au lieu de « en panne »."""
import glob
import importlib
import json
import os
import unittest
from unittest import mock

import pytest

from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootPlugin, SpiderFootTarget
from spiderfoot import i18n
from spiderfoot.modulestatus import NOKEY, ModuleStatus

TOOL_MODULES = sorted(
    os.path.basename(f)[:-3]
    for f in glob.glob(os.path.join(os.path.dirname(__file__), "..", "..", "..", "modules", "sfp_tool_*.py"))
)


def load(name):
    """New instance of a module, with its own copy of the options: setup()
    writes into self.opts, which would otherwise be the class's dictionary,
    shared with the other tests."""
    mod = importlib.import_module(f"modules.{name}")
    cls = getattr(mod, name)
    module = cls()
    module.opts = dict(cls.opts)
    module.__name__ = name
    return module


@pytest.mark.usefixtures
class TestToolPath(unittest.TestCase):

    def test_there_are_15_tool_modules(self):
        self.assertEqual(len(TOOL_MODULES), 15)

    def test_every_tool_module_declares_its_programs(self):
        for name in TOOL_MODULES:
            with self.subTest(module=name):
                module = load(name)
                self.assertTrue(module.toolPrograms, "toolPrograms is empty")
                for opt, programs in module.toolPrograms.items():
                    self.assertIn(opt, module.opts)
                    self.assertEqual(module.opts[opt], "", "the path option must be empty by default")
                    self.assertIn(opt, module.optdescs)
                    self.assertIn("PATH", module.optdescs[opt])
                    self.assertIsInstance(programs, list)
                    self.assertTrue(programs)

    def test_toolPath_prefers_the_option(self):
        module = load("sfp_tool_nmap")
        module.opts = dict(module.opts, nmappath="/chemin/a/la/main/nmap")
        with mock.patch("spiderfoot.plugin.shutil.which", return_value="/usr/bin/nmap") as which:
            self.assertEqual(module.toolPath("nmappath"), "/chemin/a/la/main/nmap")
            which.assert_not_called()

    def test_toolPath_looks_up_the_programs_in_order(self):
        module = load("sfp_tool_testsslsh")
        module.opts = dict(module.opts, testsslsh_path="")
        found = {"testssl": "/usr/bin/testssl"}
        with mock.patch("spiderfoot.plugin.shutil.which", side_effect=lambda n: found.get(n)) as which:
            self.assertEqual(module.toolPath("testsslsh_path"), "/usr/bin/testssl")
            self.assertEqual([c.args[0] for c in which.call_args_list], ["testssl.sh", "testssl"])

    def test_toolPath_returns_none_when_the_tool_is_missing(self):
        module = load("sfp_tool_whatweb")
        module.opts = dict(module.opts, whatweb_path="")
        with mock.patch("spiderfoot.plugin.shutil.which", return_value=None):
            self.assertIsNone(module.toolPath("whatweb_path"))
            self.assertEqual(module.missingTools(), ["whatweb_path"])

    def test_missingTools_is_empty_without_toolPrograms(self):
        self.assertEqual(SpiderFootPlugin().missingTools(), [])

    def test_toolMissing_gives_not_run_tool_not_installed(self):
        module = load("sfp_tool_nuclei")
        module.toolMissing("nuclei_path")
        self.assertTrue(module.errorState)
        status, events, incidents, reason = module.moduleStatusResult()
        self.assertEqual(status, NOKEY)
        self.assertEqual(reason, "tool not installed")
        self.assertEqual(incidents, 0)

    def test_tool_missing_status_wins_over_errorState(self):
        tracker = ModuleStatus("sfp_tool_x")
        tracker.setNoTool()
        self.assertEqual(tracker.result(errorState=True)[0], NOKEY)

    def test_tool_missing_does_not_hide_events_found(self):
        tracker = ModuleStatus("sfp_tool_x")
        tracker.setNoTool()
        tracker.eventProduced()
        self.assertNotEqual(tracker.result()[0], NOKEY)

    def test_reason_is_translated(self):
        self.assertEqual(i18n.traduire_phrase("raisons", "tool not installed", "fr"), "outil absent")

    def test_every_tool_module_without_its_tool_is_not_run(self):
        """Each module, given an event it handles and no tool anywhere, stops
        with "not run (tool not installed)" and no error message."""
        sf = SpiderFoot(self.default_options)
        samples = {
            "IP_ADDRESS": "127.0.0.1",
            "NETBLOCK_OWNER": "127.0.0.0/30",
            "INTERNET_NAME": "cible.test",
            "DOMAIN_NAME": "cible.test",
            "LINKED_URL_INTERNAL": "http://cible.test/lib.js",
            "LINKED_URL_EXTERNAL": "http://cible.test/lib.js",
            "SOCIAL_MEDIA": "Github: <SFURL>https://github.com/x/y</SFURL>",
            "USERNAME": "cibletest",
            "PUBLIC_CODE_REPO": "y\nURL: https://github.com/x/y",
        }
        for name in TOOL_MODULES:
            with self.subTest(module=name):
                module = load(name)
                module.setup(sf, {'_internettlds': ['test'], '_fetchtimeout': 5, '_useragent': 'SpiderFoot'})
                module.setTarget(SpiderFootTarget("cible.test", "INTERNET_NAME"))
                etype = module.watchedEvents()[0]
                root = SpiderFootEvent("ROOT", "cible.test", "", "")
                evt = SpiderFootEvent(etype, samples[etype], "sfp_other", root)
                with mock.patch("spiderfoot.plugin.shutil.which", return_value=None), \
                        mock.patch.object(module, "error") as error, \
                        mock.patch.object(module.sf, "checkDnsWildcard", return_value=False), \
                        mock.patch.object(module.sf, "fetchUrl") as fetch:
                    module.handleEvent(evt)
                error.assert_not_called()
                fetch.assert_not_called()
                self.assertTrue(module.errorState)
                self.assertEqual(module.moduleStatusResult()[0], NOKEY)
                self.assertEqual(module.moduleStatusResult()[3], "tool not installed")


@pytest.mark.usefixtures
class TestToolOutputs(unittest.TestCase):
    """Formats of the tools installed in Dockerfile.full (2026 versions)."""

    def test_wappalyzer_next_output(self):
        module = load("sfp_tool_wappalyzer")
        content = json.dumps({
            "https://cible.test": {
                "Nginx": {"version": "1.30.8", "confidence": 100, "categories": ["Web servers", "Reverse proxies"], "groups": []},
                "jQuery": {"version": "1.8.3", "confidence": 100, "categories": ["JavaScript libraries"], "groups": []},
                "PHP": {"version": "", "confidence": 100, "categories": ["Programming languages"], "groups": []},
            }
        })
        self.assertEqual(module.parseOutput(content), [
            ("Nginx", "1.30.8", ["Web servers", "Reverse proxies"]),
            ("jQuery", "1.8.3", ["JavaScript libraries"]),
            ("PHP", "", ["Programming languages"]),
        ])

    def test_old_wappalyzer_output(self):
        module = load("sfp_tool_wappalyzer")
        content = json.dumps({"technologies": [
            {"name": "Ubuntu", "version": None, "categories": [{"id": 28, "name": "Operating systems"}]},
        ]})
        self.assertEqual(module.parseOutput(content), [("Ubuntu", "", ["Operating systems"])])

    def test_wappalyzer_events(self):
        sf = SpiderFoot(self.default_options)
        module = load("sfp_tool_wappalyzer")
        module.setup(sf, dict())
        module.setTarget(SpiderFootTarget("cible.test", "INTERNET_NAME"))
        output = json.dumps({"https://cible.test": {
            "Nginx": {"version": "1.30.8", "categories": ["Web servers"]},
            "Ubuntu": {"version": "", "categories": ["Operating systems"]},
            "jQuery": {"version": "1.8.3", "categories": ["JavaScript libraries"]},
        }}).encode()
        process = mock.MagicMock(returncode=0)
        process.communicate.return_value = (output, b"")
        found = []
        evt = SpiderFootEvent("INTERNET_NAME", "cible.test", "sfp_other", SpiderFootEvent("ROOT", "cible.test", "", ""))
        with mock.patch("spiderfoot.plugin.shutil.which", return_value="/usr/local/bin/wappalyzer"), \
                mock.patch("modules.sfp_tool_wappalyzer.os.path.isfile", return_value=True), \
                mock.patch("modules.sfp_tool_wappalyzer.Popen", return_value=process) as popen, \
                mock.patch.object(module, "notifyListeners", side_effect=found.append):
            module.handleEvent(evt)
        self.assertEqual(popen.call_args.args[0], [
            "/usr/local/bin/wappalyzer", "-i", "https://cible.test", "--scan-type", "balanced", "-oJ", "-"])
        self.assertEqual([(e.eventType, e.data) for e in found], [
            ("WEBSERVER_TECHNOLOGY", "Nginx 1.30.8"),
            ("OPERATING_SYSTEM", "Ubuntu"),
            ("SOFTWARE_USED", "jQuery 1.8.3"),
        ])

    def test_trufflehog3_finding(self):
        module = load("sfp_tool_trufflehog")
        finding = {
            "SourceMetadata": {"Data": {"Git": {
                "commit": "f832872a", "file": "keys", "repository": "https://github.com/x/y",
                "timestamp": "2026-03-27 08:53:21 +0000", "line": 3}}},
            "DetectorName": "AWS", "Verified": False, "Raw": "AKIAXXXXSECRET", "Redacted": "AKIAXXXX",
        }
        self.assertEqual(module.describeFinding(finding), "\n".join([
            "Detector: AWS", "Verified: False", "Secret: AKIAXXXX",
            "Repository: https://github.com/x/y", "File: keys", "Line: 3",
            "Commit: f832872a", "Date: 2026-03-27 08:53:21 +0000",
        ]))

    def test_trufflehog2_finding_kept_as_before(self):
        module = load("sfp_tool_trufflehog")
        self.assertEqual(module.describeFinding({"reason": "AWS key", "diff": "x", "path": "a"}),
                         "reason: AWS key\npath: a")

    def test_trufflehog3_command(self):
        sf = SpiderFoot(self.default_options)
        module = load("sfp_tool_trufflehog")
        module.setup(sf, dict())
        process = mock.MagicMock(returncode=0)
        process.communicate.return_value = (b"", b"")
        evt = SpiderFootEvent("SOCIAL_MEDIA", "Github: <SFURL>https://github.com/x/y</SFURL>", "sfp_other",
                              SpiderFootEvent("ROOT", "x", "", ""))
        with mock.patch("spiderfoot.plugin.shutil.which", return_value="/usr/local/bin/trufflehog"), \
                mock.patch("modules.sfp_tool_trufflehog.os.path.isfile", return_value=True), \
                mock.patch("modules.sfp_tool_trufflehog.Popen", return_value=process) as popen:
            module.handleEvent(evt)
        self.assertEqual(popen.call_args.args[0], [
            "/usr/local/bin/trufflehog", "git", "https://github.com/x/y", "--json", "--no-verification", "--no-update"])

    def test_nuclei_matched_host(self):
        module = load("sfp_tool_nuclei")
        self.assertEqual(module.matchedHost("https://cible.test/.git/config"), "cible.test")
        self.assertEqual(module.matchedHost("https://cible.test:8443"), "cible.test")
        self.assertEqual(module.matchedHost("cible.test:443"), "cible.test")
        self.assertEqual(module.matchedHost("10.0.0.1:22"), "10.0.0.1")

    def test_nuclei_reports_templates_without_named_matcher(self):
        sf = SpiderFoot(self.default_options)
        module = load("sfp_tool_nuclei")
        module.setup(sf, dict())
        module.setTarget(SpiderFootTarget("cible.test", "INTERNET_NAME"))
        line = json.dumps({
            "template-id": "git-config", "info": {"name": "Git Configuration - Detect", "severity": "medium"},
            "matched-at": "https://cible.test/.git/config", "host": "https://cible.test",
        })
        process = mock.MagicMock(returncode=0)
        process.communicate.return_value = ((line + "\n").encode(), b"")
        found = []
        evt = SpiderFootEvent("INTERNET_NAME", "cible.test", "sfp_other", SpiderFootEvent("ROOT", "cible.test", "", ""))
        with mock.patch("spiderfoot.plugin.shutil.which", return_value="/usr/local/bin/nuclei"), \
                mock.patch("modules.sfp_tool_nuclei.os.path.isfile", return_value=True), \
                mock.patch("modules.sfp_tool_nuclei.Popen", return_value=process) as popen, \
                mock.patch.object(module, "notifyListeners", side_effect=found.append):
            module.handleEvent(evt)
        args = popen.call_args.args[0]
        self.assertIn("-jsonl", args)
        self.assertIn("-duc", args)
        self.assertNotIn("-t", args)
        self.assertEqual(args[args.index("-etags") + 1], "dos,fuzz,misc")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].eventType, "VULNERABILITY_GENERAL")
        self.assertIn("git-config", found[0].data)
        self.assertNotIn("Matcher:", found[0].data)

    def test_wafw00f_skips_what_it_did_not_detect(self):
        sf = SpiderFoot(self.default_options)
        module = load("sfp_tool_wafw00f")
        module.setup(sf, dict())
        output = json.dumps([
            {"detected": True, "firewall": "Cloudflare", "manufacturer": "Cloudflare Inc.", "url": "https://cible.test"},
            {"detected": False, "firewall": "None", "manufacturer": "None", "url": "https://cible.test"},
        ]).encode()
        process = mock.MagicMock(returncode=0)
        process.communicate.return_value = (output, b"")
        found = []
        evt = SpiderFootEvent("INTERNET_NAME", "cible.test", "sfp_other", SpiderFootEvent("ROOT", "cible.test", "", ""))
        with mock.patch("spiderfoot.plugin.shutil.which", return_value="/opt/venv/bin/wafw00f"), \
                mock.patch("modules.sfp_tool_wafw00f.os.path.isfile", return_value=True), \
                mock.patch("modules.sfp_tool_wafw00f.Popen", return_value=process), \
                mock.patch.object(module, "notifyListeners", side_effect=found.append):
            module.handleEvent(evt)
        self.assertEqual([e.data for e in found if e.eventType == "WEBSERVER_TECHNOLOGY"], ["Cloudflare Inc. Cloudflare"])

    def test_retirejs_command_scans_its_folder(self):
        sf = SpiderFoot(self.default_options)
        module = load("sfp_tool_retirejs")
        module.setup(sf, dict(_fetchtimeout=5, _useragent="SpiderFoot"))
        process = mock.MagicMock(returncode=0)
        process.communicate.return_value = (b'{"version":"6.1.2","data":[]}', b"")
        evt = SpiderFootEvent("LINKED_URL_INTERNAL", "http://cible.test/lib.js", "sfp_other",
                              SpiderFootEvent("ROOT", "cible.test", "", ""))
        with mock.patch("spiderfoot.plugin.shutil.which", return_value="/usr/local/bin/retire"), \
                mock.patch("modules.sfp_tool_retirejs.os.path.isfile", return_value=True), \
                mock.patch.object(module.sf, "fetchUrl", return_value={"content": b"/*! jQuery v1.8.3 */"}), \
                mock.patch("modules.sfp_tool_retirejs.Popen", return_value=process) as popen:
            module.handleEvent(evt)
        args = popen.call_args.args[0]
        self.assertEqual(args[:4], ["/usr/local/bin/retire", "--outputformat", "json", "--path"])
        self.assertEqual(args[4], popen.call_args.kwargs["cwd"])
        self.assertNotIn("-j", args)

    def test_whatweb_timeout_goes_to_communicate(self):
        sf = SpiderFoot(self.default_options)
        module = load("sfp_tool_whatweb")
        module.setup(sf, dict())
        process = mock.MagicMock(returncode=0)
        process.communicate.return_value = (b"[]", b"")
        evt = SpiderFootEvent("INTERNET_NAME", "cible.test", "sfp_other", SpiderFootEvent("ROOT", "cible.test", "", ""))
        with mock.patch("spiderfoot.plugin.shutil.which", return_value="/usr/bin/whatweb"), \
                mock.patch("modules.sfp_tool_whatweb.os.path.isfile", return_value=True), \
                mock.patch("modules.sfp_tool_whatweb.Popen", return_value=process) as popen, \
                mock.patch.object(module, "error") as error:
            module.handleEvent(evt)
        self.assertNotIn("timeout", popen.call_args.kwargs)
        self.assertEqual(process.communicate.call_args.kwargs.get("timeout"), 300)
        error.assert_not_called()

    def test_dnstwist_ignores_permutations_with_dns_errors_only(self):
        module = load("sfp_tool_dnstwist")
        self.assertTrue(module.isRegistered({"domain": "a.fr", "dns_a": ["1.2.3.4"], "dns_ns": ["ns.a.fr"]}))
        self.assertTrue(module.isRegistered({"domain": "a.fr", "dns_ns": ["ns.a.fr"]}))
        self.assertFalse(module.isRegistered({"domain": "a.fr", "dns_ns": ["!ServFail"]}))
        self.assertFalse(module.isRegistered({"domain": "a.fr", "dns_a": ["!Timeout"], "dns_mx": []}))
        self.assertTrue(module.isRegistered({"domain-name": "a.fr"}))

    def test_dnstwist_events(self):
        sf = SpiderFoot(self.default_options)
        module = load("sfp_tool_dnstwist")
        module.setup(sf, {'_internettlds': ['fr']})
        module.setTarget(SpiderFootTarget("exemple-site.fr", "INTERNET_NAME"))
        output = json.dumps([
            {"fuzzer": "*original", "domain": "exemple-site.fr", "dns_a": ["203.0.113.10"]},
            {"fuzzer": "insertion", "domain": "cartemuind.fr", "dns_ns": ["!ServFail"]},
            {"fuzzer": "addition", "domain": "exemple-sitex.fr", "dns_a": ["5.6.7.8"]},
        ]).encode()
        process = mock.MagicMock(returncode=0)
        process.communicate.return_value = (output, b"")
        found = []
        evt = SpiderFootEvent("DOMAIN_NAME", "exemple-site.fr", "sfp_other", SpiderFootEvent("ROOT", "exemple-site.fr", "", ""))
        with mock.patch("spiderfoot.plugin.shutil.which", return_value="/opt/venv/bin/dnstwist"), \
                mock.patch.object(module.sf, "checkDnsWildcard", return_value=False), \
                mock.patch("modules.sfp_tool_dnstwist.Popen", return_value=process) as popen, \
                mock.patch.object(module, "notifyListeners", side_effect=found.append):
            module.handleEvent(evt)
        self.assertEqual(popen.call_args.args[0], ["/opt/venv/bin/dnstwist", "-f", "json", "-r", "exemple-site.fr"])
        self.assertEqual([e.data for e in found], ["exemple-sitex.fr"])
