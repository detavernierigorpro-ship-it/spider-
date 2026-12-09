# test_spiderfootmodulestatus.py
import threading
import unittest
from unittest import mock

import pytest
import requests

from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootPlugin, SpiderFootTarget
from spiderfoot import modulestatus
from spiderfoot.modulestatus import FAILED, FOUND, NOKEY, NOTHING, ModuleStatus


@pytest.mark.usefixtures
class TestModuleStatus(unittest.TestCase):
    """
    Test spiderfoot/modulestatus.py: the state of each module at the end of a scan.
    """

    def test_module_that_received_nothing_found_nothing(self):
        status, events, incidents, reason = ModuleStatus("sfp_x").result()
        self.assertEqual(status, NOTHING)
        self.assertEqual(events, 0)
        self.assertIn("no data received", reason)

    def test_module_that_produced_events_found_something(self):
        tracker = ModuleStatus("sfp_x")
        tracker.eventReceived()
        tracker.eventProduced()
        tracker.eventProduced()
        status, events, incidents, reason = tracker.result()
        self.assertEqual(status, FOUND)
        self.assertEqual(events, 2)
        self.assertEqual(incidents, 0)
        self.assertEqual(modulestatus.label(status, events, reason), "found (2 events)")

    def test_module_that_received_events_and_found_nothing(self):
        tracker = ModuleStatus("sfp_x")
        tracker.eventReceived()
        tracker.network("https://api.example.org/q", code="200")
        status, events, incidents, reason = tracker.result()
        self.assertEqual(status, NOTHING)
        self.assertEqual(reason, "")

    def test_error_without_events_is_a_failure(self):
        tracker = ModuleStatus("sfp_x")
        tracker.eventReceived()
        tracker.error("Unexpected HTTP response code 500 from service")
        status, events, incidents, reason = tracker.result()
        self.assertEqual(status, FAILED)
        self.assertEqual(incidents, 1)
        self.assertIn("500", reason)

    def test_error_with_events_is_found_with_incidents(self):
        tracker = ModuleStatus("sfp_x")
        tracker.eventReceived()
        tracker.eventProduced()
        tracker.error("Unable to parse one record")
        status, events, incidents, reason = tracker.result()
        self.assertEqual(status, FOUND)
        self.assertEqual(incidents, 1)
        self.assertIn("1 incident", reason)

    def test_errorState_is_a_failure_even_with_events(self):
        tracker = ModuleStatus("sfp_x")
        tracker.eventProduced()
        tracker.error("You are being rate-limited")
        status, events, incidents, reason = tracker.result(errorState=True)
        self.assertEqual(status, FAILED)
        self.assertEqual(events, 1)
        self.assertIn("rate-limited", reason)
        self.assertIn("stopped after 1", reason)

    def test_exception_is_a_failure(self):
        tracker = ModuleStatus("sfp_x")
        tracker.eventReceived()
        tracker.exception(KeyError("results"))
        status, events, incidents, reason = tracker.result()
        self.assertEqual(status, FAILED)
        self.assertIn("KeyError", reason)

    def test_network_failures_without_success_are_a_failure(self):
        tracker = ModuleStatus("sfp_x")
        tracker.eventReceived()
        tracker.network("https://www.threatcrowd.org/api", error=requests.exceptions.ConnectionError("Failed to establish a new connection"))
        tracker.network("https://www.threatcrowd.org/api", error=requests.exceptions.ReadTimeout("read timed out"))
        status, events, incidents, reason = tracker.result()
        self.assertEqual(status, FAILED)
        self.assertEqual(incidents, 2)
        self.assertIn("connection failed (www.threatcrowd.org)", reason)

    def test_network_failures_with_some_success_are_not_a_failure(self):
        tracker = ModuleStatus("sfp_x")
        tracker.eventReceived()
        tracker.network("https://site-a.example/u", code="200")
        tracker.network("https://site-b.example/u", code="403")
        status, events, incidents, reason = tracker.result()
        self.assertEqual(status, NOTHING)
        self.assertEqual(incidents, 1)

    def test_http_404_is_expected_not_a_failure(self):
        tracker = ModuleStatus("sfp_x")
        tracker.eventReceived()
        tracker.network("https://api.example.org/nothing", code="404")
        self.assertEqual(tracker.result()[0], NOTHING)

    def test_http_codes(self):
        self.assertIsNone(modulestatus.describe_http_code(200))
        self.assertIsNone(modulestatus.describe_http_code(301))
        self.assertIsNone(modulestatus.describe_http_code(404))
        self.assertIn("403", modulestatus.describe_http_code(403))
        self.assertIn("429", modulestatus.describe_http_code(429))
        self.assertIn("503", modulestatus.describe_http_code(503))
        self.assertIn("400", modulestatus.describe_http_code(400))

    def test_exceptions_described_in_short(self):
        self.assertEqual(modulestatus.describe_exception(requests.exceptions.ConnectTimeout("x")), "timed out")
        self.assertEqual(modulestatus.describe_exception(requests.exceptions.ConnectionError("x")), "connection failed")
        self.assertEqual(modulestatus.describe_exception(requests.exceptions.SSLError("x")), "certificate or encryption error")

    def test_target_urls_are_not_counted(self):
        tracker = ModuleStatus("sfp_spider")
        tracker.targetMatcher = lambda host: host.endswith("example.com")
        tracker.eventReceived()
        tracker.network("https://www.example.com/private", code="403")
        self.assertEqual(tracker.netFailures, 0)
        self.assertEqual(tracker.result()[0], NOTHING)

    def test_missing_key_message_means_not_run(self):
        tracker = ModuleStatus("sfp_shodan")
        tracker.error("You enabled sfp_shodan but did not set an API key!")
        status, events, incidents, reason = tracker.result(errorState=True)
        self.assertEqual(status, NOKEY)
        self.assertEqual(reason, "missing API key")
        self.assertEqual(modulestatus.label(status, events, reason), "not run (missing API key)")

    def test_module_with_public_fallback_key_that_ran_is_not_no_key(self):
        # Leak-Lookup: no key set, but it uses its public key and runs
        refused = ModuleStatus("sfp_citadel")
        refused.setNoKey()
        refused.network("https://leak-lookup.com/api/search", code="200")
        refused.error("Error encountered processing a@b.c: REQUEST LIMIT REACHED")
        status, events, incidents, reason = refused.result()
        self.assertEqual(status, FAILED)
        self.assertIn("REQUEST LIMIT REACHED", reason)

        quiet = ModuleStatus("sfp_citadel")
        quiet.setNoKey()
        quiet.eventReceived()
        quiet.network("https://leak-lookup.com/api/search", code="200")
        self.assertEqual(quiet.result()[0], NOTHING)

    def test_missing_key_messages_recognised(self):
        messages = [
            "You enabled sfp_snov but did not set a Client ID and/or Client Secret",
            "You enabled sfp_fsecure_riddler but did not set an API username/password!",
            "You enabled sfp_twilio but did not set account sid/auth token",
            "You enabled sfp_riskiq but did not set an credentials!",
        ]
        for message in messages:
            with self.subTest(message=message):
                tracker = ModuleStatus("sfp_x")
                tracker.error(message)
                self.assertTrue(tracker.noKey)

    def test_tool_path_message_is_not_a_missing_key(self):
        tracker = ModuleStatus("sfp_tool_nmap")
        tracker.error("You enabled sfp_tool_nmap but did not set a path to the tool!")
        self.assertFalse(tracker.noKey)
        self.assertEqual(tracker.result()[0], FAILED)

    def test_missing_key_from_options(self):
        meta = {'flags': ['apikey']}
        self.assertTrue(modulestatus.missing_key(meta, {'api_key': '', 'verify': True}))
        self.assertFalse(modulestatus.missing_key(meta, {'api_key': 'abc', 'verify': True}))
        self.assertTrue(modulestatus.missing_key(meta, {'api_key_uid': '', 'api_key_secret': ''}))
        self.assertFalse(modulestatus.missing_key(meta, {'bing_api_key': '', 'google_api_key': 'x'}))
        self.assertTrue(modulestatus.missing_key(meta, {'username': '', 'password': ''}))
        # Not a module that needs a key
        self.assertFalse(modulestatus.missing_key({'flags': []}, {'api_key': ''}))
        self.assertFalse(modulestatus.missing_key(None, {'api_key': ''}))

    def test_load_failure(self):
        tracker = ModuleStatus("sfp_x")
        tracker.setLoadFailure("initialisation impossible : boom")
        status, events, incidents, reason = tracker.result()
        self.assertEqual(status, FAILED)
        self.assertIn("boom", reason)

    def test_reason_is_short(self):
        tracker = ModuleStatus("sfp_x")
        tracker.error("x" * 500 + "\nsecond line")
        reason = tracker.result()[3]
        self.assertLessEqual(len(reason), modulestatus.REASON_MAX)
        self.assertNotIn("second line", reason)

    def test_current_tracker_is_per_thread(self):
        tracker = ModuleStatus("sfp_x")
        previous = modulestatus.set_current(tracker)
        try:
            self.assertIs(modulestatus.current(), tracker)
            seen = []
            t = threading.Thread(target=lambda: seen.append(modulestatus.current()))
            t.start()
            t.join()
            self.assertEqual(seen, [None])
        finally:
            modulestatus.set_current(previous)
        self.assertIs(modulestatus.current(), previous)


@pytest.mark.usefixtures
class TestModuleStatusInPlugin(unittest.TestCase):
    """
    Test the common recording of module status in SpiderFootPlugin and SpiderFoot.fetchUrl.
    """

    def _plugin(self, name="sfp_test"):
        sfp = SpiderFootPlugin()
        sfp.__name__ = name
        sfp.meta = {'name': "Test", 'categories': ["Search Engines"]}
        sfp.setTarget(SpiderFootTarget("spiderfoot.net", "INTERNET_NAME"))
        sfp.sf = SpiderFoot(self.default_options)
        return sfp

    def test_error_is_recorded(self):
        sfp = self._plugin()
        sfp.error("Unexpected HTTP response code 503 from api")
        self.assertEqual(sfp.moduleStatus.errors, 1)

    def test_produced_events_are_counted(self):
        sfp = self._plugin()
        root = SpiderFootEvent("ROOT", "spiderfoot.net", "", None)
        evt = SpiderFootEvent("EMAILADDR", "a@spiderfoot.net", "sfp_test", root)
        sfp.notifyListeners(evt)
        sfp.notifyListeners(evt)
        self.assertEqual(sfp.moduleStatusResult()[0:2], (FOUND, 2))

    def test_events_of_other_modules_are_not_counted(self):
        sfp = self._plugin()
        root = SpiderFootEvent("ROOT", "spiderfoot.net", "", None)
        evt = SpiderFootEvent("EMAILADDR", "a@spiderfoot.net", "sfp_other", root)
        sfp.notifyListeners(evt)
        self.assertEqual(sfp.moduleStatus.produced, 0)

    def test_trackedCall_records_exception_and_reraises(self):
        sfp = self._plugin()

        def boom():
            raise ValueError("format changed")

        with self.assertRaises(ValueError):
            sfp._trackedCall(boom)
        self.assertEqual(sfp.moduleStatusResult()[0], FAILED)
        self.assertIsNone(modulestatus.current())

    def test_trackedCall_sets_current_module(self):
        sfp = self._plugin()
        seen = sfp._trackedCall(modulestatus.current)
        self.assertIs(seen, sfp.moduleStatus)
        self.assertIsNone(modulestatus.current())

    def test_errorState_makes_a_failure(self):
        sfp = self._plugin()
        sfp.errorState = True
        self.assertEqual(sfp.moduleStatusResult()[0], FAILED)

    def test_fetchUrl_timeout_is_recorded_for_current_module(self):
        sfp = self._plugin()
        session = mock.MagicMock()
        session.get.side_effect = requests.exceptions.ReadTimeout("read timed out")
        with mock.patch.object(SpiderFoot, 'getSession', return_value=session):
            res = sfp._trackedCall(sfp.sf.fetchUrl, "https://api.threatcrowd.example/v2/x")
        self.assertIsNone(res['code'])
        self.assertEqual(sfp.moduleStatus.netFailures, 1)
        status, events, incidents, reason = sfp.moduleStatusResult()
        self.assertEqual(status, FAILED)
        self.assertEqual(reason, "timed out (api.threatcrowd.example)")

    def test_fetchUrl_http_403_is_recorded(self):
        sfp = self._plugin()
        response = mock.MagicMock()
        response.status_code = 403
        response.url = "https://api.example.org/x"
        response.headers = {}
        response.content = b"denied"
        session = mock.MagicMock()
        session.get.return_value = response
        with mock.patch.object(SpiderFoot, 'getSession', return_value=session):
            res = sfp._trackedCall(sfp.sf.fetchUrl, "https://api.example.org/x")
        self.assertEqual(res['code'], "403")
        self.assertEqual(sfp.moduleStatusResult()[3], "access denied (HTTP 403) (api.example.org)")

    def test_fetchUrl_on_the_target_is_not_recorded(self):
        sfp = self._plugin()
        response = mock.MagicMock()
        response.status_code = 403
        response.url = "https://www.spiderfoot.net/admin"
        response.headers = {}
        response.content = b"denied"
        session = mock.MagicMock()
        session.get.return_value = response
        with mock.patch.object(SpiderFoot, 'getSession', return_value=session):
            sfp._trackedCall(sfp.sf.fetchUrl, "https://www.spiderfoot.net/admin")
        self.assertEqual(sfp.moduleStatus.netFailures, 0)

    def test_fetchUrl_without_current_module_records_nothing(self):
        sf = SpiderFoot(self.default_options)
        session = mock.MagicMock()
        session.get.side_effect = requests.exceptions.ConnectionError("no route")
        with mock.patch.object(SpiderFoot, 'getSession', return_value=session):
            res = sf.fetchUrl("https://api.example.org/x")
        self.assertIsNone(res['code'])

    def test_fetchUrl_head_failure_does_not_raise(self):
        """The HEAD path logged with exc_info, which SpiderFoot.error() did not accept."""
        sfp = self._plugin()
        session = mock.MagicMock()
        session.head.side_effect = requests.exceptions.ConnectionError("no route")
        with mock.patch.object(SpiderFoot, 'getSession', return_value=session):
            res = sfp._trackedCall(sfp.sf.fetchUrl, "https://api.example.org/x", headOnly=True)
        self.assertIsNone(res['code'])
        self.assertEqual(sfp.moduleStatus.netFailures, 1)
