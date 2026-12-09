# test_modulestatus_scan.py
import contextlib
import io
import unittest
import uuid

import pytest

import sf
from modules.sfp__stor_stdout import sfp__stor_stdout
from sflib import SpiderFoot
from sfscan import SpiderFootScanner
from sfwebui import SpiderFootWebUi
from spiderfoot import SpiderFootDb, SpiderFootEvent


@pytest.mark.usefixtures
class TestModuleStatusScan(unittest.TestCase):
    """
    Test the module status at the end of a scan: scanner, command line, web interface;
    and the confidence column of the command-line output.
    """

    def test_scanner_stores_status_of_modules_that_could_not_load(self):
        opts = self.default_options
        opts['__modules__'] = dict()
        scan_id = str(uuid.uuid4())

        sfscan = SpiderFootScanner("example scan name", scan_id, "spiderfoot.net", "INTERNET_NAME",
                                   ['sfp_doesnotexist', 'sfp__stor_db'], opts, start=True)
        self.assertEqual(sfscan.status, "ERROR-FAILED")

        dbh = SpiderFootDb(opts)
        rows = dbh.scanModuleStatusGet(scan_id)
        # storage modules are left out
        self.assertEqual(rows, [("sfp_doesnotexist", "FAILED", 0, 1, "module not found")])
        dbh.scanInstanceDelete(scan_id)

    def test_format_module_status(self):
        rows = [
            ("sfp_dnsresolve", "FOUND", 4, 0, ""),
            ("sfp_email", "NOTHING", 0, 0, "no data received to examine"),
            ("sfp_quad9", "FAILED", 0, 2, "Quad9 refused to answer"),
            ("sfp_shodan", "NOKEY", 0, 0, "missing API key"),
        ]
        text = sf.format_module_status(rows)
        lines = text.strip().splitlines()
        self.assertEqual(lines[0], "Module status (4): failed 1, not run 1, found 1, nothing found 1")
        # failures first
        self.assertTrue(lines[1].strip().startswith("sfp_quad9"))
        self.assertIn("failed (Quad9 refused to answer)", lines[1])
        self.assertIn("not run (missing API key)", lines[2])
        self.assertIn("found (4 events)", lines[3])
        self.assertIn("nothing found (no data received to examine)", lines[4])

    def test_print_module_status_goes_to_stderr(self):
        class FakeDb:
            def scanModuleStatusGet(self, scanId):
                return [("sfp_x", "FOUND", 1, 0, "")]

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            sf.print_module_status(FakeDb(), "scan")
        self.assertEqual(out.getvalue(), "")
        self.assertIn("found (1 event)", err.getvalue())

    def test_webui_scanmodulestatus(self):
        opts = self.default_options
        opts['__modules__'] = dict()
        dbh = SpiderFootDb(opts)
        scan_id = str(uuid.uuid4())
        dbh.scanInstanceCreate(scan_id, "name", "spiderfoot.net")
        dbh.scanModuleStatusSet(scan_id, [("sfp_x", "FAILED", 0, 1, "access denied (HTTP 403) (<api>)")])

        sfwebui = SpiderFootWebUi(self.web_default_options, opts)
        sfwebui.config['__modules__'] = {'sfp_x': {'name': "Module X"}}
        rows = sfwebui.scanmodulestatus(scan_id)
        self.assertEqual(rows, [["sfp_x", "Module X", "FAILED", "failed", 0, 1, "access denied (HTTP 403) (&lt;api&gt;)"]])
        self.assertEqual(sfwebui.scanmodulestatus("unknown"), [])

        # Translated when shown, in the language of the _lang setting
        sfwebui.config['_lang'] = 'fr'
        rows = sfwebui.scanmodulestatus(scan_id)
        self.assertEqual(rows, [["sfp_x", "Module X", "FAILED", "en panne", 0, 1, "accès refusé (HTTP 403) (&lt;api&gt;)"]])
        dbh.scanInstanceDelete(scan_id)

    def _stdout_module(self, fmt, showconfidence):
        module = sfp__stor_stdout()
        module.setup(SpiderFoot(self.default_options), {
            '_format': fmt,
            '_requested': [],
            '_showonlyrequested': False,
            '_stripnewline': False,
            '_showsource': False,
            '_showconfidence': showconfidence,
            '_csvdelim': ",",
            '_maxlength': 0,
            '_eventtypes': {'SIMILARDOMAIN': "Similar Domain"},
        })
        return module

    def _event(self):
        root = SpiderFootEvent("ROOT", "spiderfoot.net", "", None)
        evt = SpiderFootEvent("SIMILARDOMAIN", "spiderf00t.net", "sfp_similar", root)
        evt.setDefaultConfidence(40)
        return evt

    def test_stdout_csv_with_confidence(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self._stdout_module("csv", True).output(self._event())
        self.assertEqual(out.getvalue().strip(), "sfp_similar,Similar Domain,spiderfoot.net,spiderf00t.net,40")

    def test_stdout_csv_without_confidence_unchanged(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self._stdout_module("csv", False).output(self._event())
        self.assertEqual(out.getvalue().strip(), "sfp_similar,Similar Domain,spiderfoot.net,spiderf00t.net")

    def test_stdout_json_has_confidence(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self._stdout_module("json", False).output(self._event())
        self.assertIn('"confidence": 40', out.getvalue())
