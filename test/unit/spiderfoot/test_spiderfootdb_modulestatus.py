# test_spiderfootdb_modulestatus.py
import os
import sqlite3
import tempfile
import unittest

import pytest

from spiderfoot import SpiderFootDb


@pytest.mark.usefixtures
class TestSpiderFootDbModuleStatus(unittest.TestCase):
    """
    Test the module status table of SpiderFootDb, and its migration.
    """

    def setUp(self):
        # SpiderFootDb.close() closes the cursor, not the connection: on Windows
        # the file stays locked until the end of the process.
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.opts = dict(self.default_options)
        self.opts['__database'] = os.path.join(self.tmp.name, "spiderfoot.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_set_and_get(self):
        dbh = SpiderFootDb(self.opts, init=True)
        dbh.scanInstanceCreate("scan1", "name", "spiderfoot.net")
        dbh.scanModuleStatusSet("scan1", [
            ("sfp_quad9", "FAILED", 0, 3, "Quad9 refused to answer"),
            ("sfp_dnsresolve", "FOUND", 4, 0, ""),
            ("sfp_shodan", "NOKEY", 0, 0, "missing API key"),
        ])
        rows = dbh.scanModuleStatusGet("scan1")
        self.assertEqual(rows, [
            ("sfp_dnsresolve", "FOUND", 4, 0, ""),
            ("sfp_quad9", "FAILED", 0, 3, "Quad9 refused to answer"),
            ("sfp_shodan", "NOKEY", 0, 0, "missing API key"),
        ])
        dbh.close()

    def test_set_twice_replaces(self):
        dbh = SpiderFootDb(self.opts, init=True)
        dbh.scanModuleStatusSet("scan1", [("sfp_x", "NOTHING", 0, 0, "")])
        dbh.scanModuleStatusSet("scan1", [("sfp_x", "FOUND", 2, 0, "")])
        self.assertEqual(dbh.scanModuleStatusGet("scan1"), [("sfp_x", "FOUND", 2, 0, "")])
        dbh.close()

    def test_invalid_arguments(self):
        dbh = SpiderFootDb(self.opts, init=True)
        with self.assertRaises(TypeError):
            dbh.scanModuleStatusSet(None, [])
        with self.assertRaises(ValueError):
            dbh.scanModuleStatusSet("", [])
        with self.assertRaises(TypeError):
            dbh.scanModuleStatusSet("scan1", None)
        with self.assertRaises(TypeError):
            dbh.scanModuleStatusGet(None)
        dbh.close()

    def test_unknown_scan_has_no_status(self):
        dbh = SpiderFootDb(self.opts, init=True)
        self.assertEqual(dbh.scanModuleStatusGet("nope"), [])
        dbh.close()

    def test_delete_scan_deletes_status(self):
        dbh = SpiderFootDb(self.opts, init=True)
        dbh.scanInstanceCreate("scan1", "name", "spiderfoot.net")
        dbh.scanModuleStatusSet("scan1", [("sfp_x", "FOUND", 1, 0, "")])
        dbh.scanInstanceDelete("scan1")
        self.assertEqual(dbh.scanModuleStatusGet("scan1"), [])
        dbh.close()

    def test_existing_database_without_the_table_is_migrated(self):
        # A database created before this version: same schema, without the table.
        dbh = SpiderFootDb(self.opts, init=True)
        dbh.scanInstanceCreate("old", "old scan", "spiderfoot.net")
        dbh.close()

        conn = sqlite3.connect(self.opts['__database'])
        conn.execute("DROP TABLE tbl_scan_module_status")
        conn.commit()
        conn.close()

        dbh = SpiderFootDb(self.opts)
        self.assertEqual(dbh.scanModuleStatusGet("old"), [])
        self.assertEqual(dbh.scanInstanceGet("old")[0], "old scan")
        dbh.scanModuleStatusSet("old", [("sfp_x", "NOTHING", 0, 0, "")])
        self.assertEqual(len(dbh.scanModuleStatusGet("old")), 1)
        dbh.close()
