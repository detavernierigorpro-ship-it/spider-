import json
import os
import unittest
from unittest import mock

import pytest

from modules.sfp_tool_maigret import sfp_tool_maigret
from sflib import SpiderFoot
from spiderfoot import SpiderFootEvent, SpiderFootTarget


def account(site, url, ids=None, usernames=None, tags=("social",)):
    """One line of Maigret's ndjson report."""
    return {
        'sitename': site,
        'url_user': url,
        'ids_usernames': usernames or {},
        'site': {'tags': list(tags)},
        'status': {'status': "Claimed", 'ids': ids or {}, 'tags': list(tags)},
    }


class FakeMaigret:
    """Stands for the maigret process: writes the reports it is given in
    the folder named after -fo, as Maigret does with -J ndjson."""

    reports = {}
    calls = []

    def __init__(self, cmd, stdout=None, stderr=None, env=None):
        FakeMaigret.calls.append(cmd)
        self.returncode = 0
        folder = cmd[cmd.index("-fo") + 1]
        usernames = cmd[1:cmd.index("--no-recursion")]
        for i, username in enumerate(usernames):
            # The second username is the made-up one: reports["decoy"].
            lines = FakeMaigret.reports.get(username if i == 0 else "decoy", [])
            path = os.path.join(folder, f"report_{username}_ndjson.json")
            with open(path, "w", encoding="utf-8") as f:
                f.write("".join(json.dumps(line) + "\n" for line in lines))

    def communicate(self, input=None, timeout=None):
        return b"", b""


@pytest.mark.usefixtures
class TestModuleToolMaigret(unittest.TestCase):

    def setUp(self):
        FakeMaigret.reports = {}
        FakeMaigret.calls = []

    def module(self, opts=None):
        sf = SpiderFoot(self.default_options)
        module = sfp_tool_maigret()
        module.opts = dict(sfp_tool_maigret.opts)
        module.__name__ = "sfp_tool_maigret"
        module.setup(sf, dict(opts or {}))
        module.setTarget(SpiderFootTarget("jeandevernois", "USERNAME"))
        module.produced = []
        module.notifyListeners = lambda evt: module.produced.append(evt)
        return module

    def username(self, data, source=None):
        root = SpiderFootEvent("ROOT", "jeandevernois", "", "")
        return SpiderFootEvent("USERNAME", data, "sfp_accounts", source or root)

    def scan(self, module, event):
        with mock.patch("modules.sfp_tool_maigret.Popen", FakeMaigret), \
                mock.patch.object(module, "toolPath", return_value="maigret"):
            module.handleEvent(event)
        return module.produced

    def test_opts(self):
        module = sfp_tool_maigret()
        self.assertEqual(len(module.opts), len(module.optdescs))

    def test_setup(self):
        self.module()

    def test_watchedEvents_should_return_list(self):
        self.assertEqual(sfp_tool_maigret().watchedEvents(), ["USERNAME"])

    def test_producedEvents_should_return_list(self):
        self.assertIsInstance(sfp_tool_maigret().producedEvents(), list)

    def test_tool_missing_is_not_run(self):
        module = self.module()
        with mock.patch("modules.sfp_tool_maigret.Popen", FakeMaigret), \
                mock.patch.object(module, "toolPath", return_value=None):
            module.handleEvent(self.username("jeandevernois"))
        self.assertEqual(FakeMaigret.calls, [])
        self.assertTrue(module.errorState)

    def test_username_read_as_an_option_is_refused(self):
        module = self.module()
        self.scan(module, self.username("-rf"))
        self.scan(module, self.username("jean devernois"))
        self.assertEqual(FakeMaigret.calls, [])

    def test_underscore_is_accepted(self):
        module = self.module()
        self.scan(module, self.username("jean_devernois"))
        self.assertEqual(len(FakeMaigret.calls), 1)

    def test_decoy_keeps_the_part_before_the_dot(self):
        decoy = sfp_tool_maigret.decoyUsername("jean.devernois")
        self.assertTrue(decoy.startswith("jean.x"))
        self.assertNotEqual(decoy, sfp_tool_maigret.decoyUsername("jean.devernois"))
        self.assertNotIn(".", sfp_tool_maigret.decoyUsername("jeandevernois"))

    def test_site_cutting_at_the_dot_is_dropped(self):
        # Calendly shows "jean" for jean.devernois, and for jean.<anything>.
        FakeMaigret.reports = {
            "jean.devernois": [
                account("Facebook", "https://www.facebook.com/jean.devernois"),
                account("Calendly", "https://calendly.com/jean.devernois"),
            ],
            "decoy": [account("Calendly", "https://calendly.com/jean.xdecoy")],
        }
        module = self.module()
        produced = self.scan(module, self.username("jean.devernois"))
        self.assertTrue(FakeMaigret.calls[0][2].startswith("jean."))
        self.assertEqual([e.data.split(" ")[0] for e in produced if e.eventType == "ACCOUNT_EXTERNAL_OWNED"],
                         ["Facebook"])

    def test_command_has_the_guards(self):
        module = self.module()
        self.scan(module, self.username("jeandevernois"))
        cmd = FakeMaigret.calls[0]
        self.assertEqual(cmd[1], "jeandevernois")
        self.assertTrue(cmd[2].startswith("x") and len(cmd[2]) == 14)
        self.assertIn("--no-recursion", cmd)
        self.assertEqual(cmd[cmd.index("--top-sites") + 1], "500")
        self.assertEqual(cmd[cmd.index("-n") + 1], "20")
        self.assertNotIn("-a", cmd)

    def test_without_decoy_only_the_username_is_searched(self):
        module = self.module({'decoycheck': False})
        self.scan(module, self.username("jeandevernois"))
        self.assertEqual(FakeMaigret.calls[0][1:3], ["jeandevernois", "--no-recursion"])

    def test_accounts_profiles_and_usernames_read(self):
        FakeMaigret.reports = {
            "jeandevernois": [
                account("Facebook", "https://www.facebook.com/jeandevernois",
                        ids={'fullname': "Jean De Vernois", 'username': "jean.devernois",
                             '_extractor': "Facebook user profile"},
                        usernames={'jean.devernois': "username"}),
                account("Docker Hub", "https://hub.docker.com/u/jeandevernois/", tags=("coding",)),
                account("Upwork", "https://upwork.com/fl/jeandevernois"),
            ],
            # Upwork "finds" the made-up username too: it answers yes to anything.
            "decoy": [account("Upwork", "https://upwork.com/fl/xdecoy")],
        }
        module = self.module()
        produced = self.scan(module, self.username("jeandevernois"))

        accounts = [e for e in produced if e.eventType == "ACCOUNT_EXTERNAL_OWNED"]
        self.assertEqual([e.data for e in accounts], [
            "Facebook (Category: social)\n<SFURL>https://www.facebook.com/jeandevernois</SFURL>",
            "Docker Hub (Category: coding)\n<SFURL>https://hub.docker.com/u/jeandevernois/</SFURL>",
        ])

        raw = [e for e in produced if e.eventType == "RAW_RIR_DATA"]
        self.assertEqual(len(raw), 1)
        profile = json.loads(raw[0].data)
        self.assertEqual(profile['fullname'], "Jean De Vernois")
        self.assertEqual(profile['site'], "Facebook")
        self.assertNotIn('_extractor', profile)
        self.assertIs(raw[0].sourceEvent, accounts[0])

        users = [e for e in produced if e.eventType == "USERNAME"]
        self.assertEqual([e.data for e in users], ["jean.devernois"])
        # Linked to the profile it was read in.
        self.assertIs(users[0].sourceEvent, accounts[0])

    def test_decoy_check_off_keeps_every_site(self):
        FakeMaigret.reports = {
            "jeandevernois": [account("Upwork", "https://upwork.com/fl/jeandevernois")],
            "decoy": [account("Upwork", "https://upwork.com/fl/xdecoy")],
        }
        module = self.module({'decoycheck': False})
        produced = self.scan(module, self.username("jeandevernois"))
        self.assertEqual(len([e for e in produced if e.eventType == "ACCOUNT_EXTERNAL_OWNED"]), 1)

    def test_short_common_or_generic_usernames_are_not_followed(self):
        FakeMaigret.reports = {"jeandevernois": [
            account("Site", "https://site.example/jeandevernois",
                    usernames={'jean': "username", 'pixoune': "username",
                               'admin123': "username", 'vernois.jean': "username"}),
        ]}
        module = self.module({'_genericusers': "admin123,root"})
        module.commonNames = {"pixoune"}
        produced = self.scan(module, self.username("jeandevernois"))
        self.assertEqual([e.data for e in produced if e.eventType == "USERNAME"], ["vernois.jean"])

    def test_three_hops_at_most(self):
        FakeMaigret.reports = {"hop3username": [
            account("Site", "https://site.example/hop3username", usernames={'hop4username': "username"}),
        ]}
        module = self.module()
        event = self.username("jeandevernois")
        for name in ("hop1username", "hop2username", "hop3username"):
            event = SpiderFootEvent("USERNAME", name, "sfp_tool_maigret", event)
        produced = self.scan(module, event)
        self.assertEqual([e.data for e in produced if e.eventType == "USERNAME"], [])
        self.assertEqual(len([e for e in produced if e.eventType == "ACCOUNT_EXTERNAL_OWNED"]), 1)

    def test_two_hops_can_still_follow(self):
        FakeMaigret.reports = {"hop2username": [
            account("Site", "https://site.example/hop2username", usernames={'hop3username': "username"}),
        ]}
        module = self.module()
        event = self.username("jeandevernois")
        for name in ("hop1username", "hop2username"):
            event = SpiderFootEvent("USERNAME", name, "sfp_tool_maigret", event)
        produced = self.scan(module, event)
        self.assertEqual([e.data for e in produced if e.eventType == "USERNAME"], ["hop3username"])

    def test_at_most_maxfollowed_usernames_per_scan(self):
        FakeMaigret.reports = {"jeandevernois": [
            account("Site", "https://site.example/jeandevernois",
                    usernames={f"username{i}": "username" for i in range(8)}),
        ]}
        module = self.module()
        produced = self.scan(module, self.username("jeandevernois"))
        self.assertEqual(len([e for e in produced if e.eventType == "USERNAME"]), 5)

    def test_follow_off(self):
        FakeMaigret.reports = {"jeandevernois": [
            account("Site", "https://site.example/jeandevernois", usernames={'jean.devernois': "username"}),
        ]}
        module = self.module({'followusernames': False})
        produced = self.scan(module, self.username("jeandevernois"))
        self.assertEqual([e.data for e in produced if e.eventType == "USERNAME"], [])

    def test_same_username_searched_once(self):
        module = self.module()
        self.scan(module, self.username("jeandevernois"))
        self.scan(module, self.username("JeanDevernois"))
        self.assertEqual(len(FakeMaigret.calls), 1)

    def test_empty_report_gives_nothing(self):
        module = self.module()
        self.assertEqual(self.scan(module, self.username("devernois.jean.pro")), [])


class TestMaigretEvidence(TestModuleToolMaigret):
    """The name shown, aliases and the evidence that an account is the target's."""

    def moduleOn(self, target, opts=None):
        module = self.module(opts)
        module.setTarget(SpiderFootTarget(target, "HUMAN_NAME"))
        return module

    def test_name_shown_is_evidence_and_is_published(self):
        FakeMaigret.reports = {"jeandevernois": [
            account("Facebook", "https://www.facebook.com/jeandevernois",
                    ids={'uid': "1000", 'fullname': "Jean De Vernois"}),
            account("Docker Hub", "https://hub.docker.com/u/jeandevernois/", tags=("coding",)),
        ]}
        produced = self.scan(self.moduleOn("Jean Devernois"), self.username("jeandevernois"))

        accounts = [e for e in produced if e.eventType == "ACCOUNT_EXTERNAL_OWNED"]
        self.assertEqual([e.confidence for e in accounts], [60, 40])
        names = [e for e in produced if e.eventType == "HUMAN_NAME"]
        self.assertEqual([e.data for e in names], ["Jean De Vernois"])
        self.assertIs(names[0].sourceEvent, accounts[0])
        raw = json.loads([e for e in produced if e.eventType == "RAW_RIR_DATA"][0].data)
        self.assertIn("medium", raw['evidence'][0])

    def test_name_of_someone_else_is_not_published(self):
        FakeMaigret.reports = {"jeandevernois": [
            account("Twitter", "https://twitter.com/jeandevernois", ids={'fullname': "Julien Jomat"}),
        ]}
        produced = self.scan(self.moduleOn("Jean Devernois"), self.username("jeandevernois"))
        self.assertFalse([e for e in produced if e.eventType == "HUMAN_NAME"])
        self.assertEqual([e.confidence for e in produced if e.eventType == "ACCOUNT_EXTERNAL_OWNED"], [40])

    def test_same_written_name_is_not_published_again(self):
        FakeMaigret.reports = {"jeandevernois": [
            account("Threads", "https://www.threads.com/@jeandevernois", ids={'fullname': "Jean Devernois"}),
        ]}
        produced = self.scan(self.moduleOn("Jean Devernois"), self.username("jeandevernois"))
        self.assertFalse([e for e in produced if e.eventType == "HUMAN_NAME"])

    def test_no_name_published_when_the_target_is_a_username(self):
        FakeMaigret.reports = {"jeandevernois": [
            account("Facebook", "https://www.facebook.com/jeandevernois", ids={'fullname': "Jean De Vernois"}),
        ]}
        produced = self.scan(self.module(), self.username("jeandevernois"))
        self.assertFalse([e for e in produced if e.eventType == "HUMAN_NAME"])
        self.assertEqual([e.confidence for e in produced if e.eventType == "ACCOUNT_EXTERNAL_OWNED"], [40])

    def test_same_internal_id_is_one_account(self):
        FakeMaigret.reports = {"jean.devernois": [
            account("Facebook", "https://www.facebook.com/jean.devernois", ids={'uid': "1000"}),
            account("Facebook", "https://www.facebook.com/jeandevernois", ids={'uid': "1000"}),
        ]}
        produced = self.scan(self.moduleOn("Jean Devernois"), self.username("jean.devernois"))
        accounts = [e for e in produced if e.eventType == "ACCOUNT_EXTERNAL_OWNED"]
        self.assertEqual(len(accounts), 1)
        raw = json.loads([e for e in produced if e.eventType == "RAW_RIR_DATA"][0].data)
        self.assertEqual(raw['same_account_urls'], ["https://www.facebook.com/jeandevernois"])

    def test_alias_searched_here_keeping_only_accounts_with_evidence(self):
        FakeMaigret.reports = {
            "jeandevernois": [
                account("TikTok", "https://www.tiktok.com/@jeandevernois", ids={'fullname': "pixoune"}),
            ],
            "pixoune": [
                account("Reddit", "https://www.reddit.com/user/pixoune", ids={'fullname': "Jean Devernois"}),
                account("VK", "https://vk.com/pixoune", ids={'fullname': "Grigory Ivanov"},
                        usernames={'grigoryivanov': "username"}),
            ],
        }
        produced = self.scan(self.moduleOn("Jean Devernois"), self.username("jeandevernois"))
        # The alias is not passed on to other modules, nor what its profiles show.
        self.assertFalse([e for e in produced if e.eventType == "USERNAME"])
        accounts = {e.data.split(" ")[0]: e for e in produced if e.eventType == "ACCOUNT_EXTERNAL_OWNED"}
        self.assertEqual(sorted(accounts), ["Reddit", "TikTok"])
        self.assertEqual(accounts["Reddit"].confidence, 60)
        self.assertIs(accounts["Reddit"].sourceEvent, accounts["TikTok"])

    def test_numbers_are_not_followed(self):
        FakeMaigret.reports = {"jeandevernois": [
            account("VK", "https://vk.com/jeandevernois", usernames={'2002856': "username"}),
        ]}
        produced = self.scan(self.moduleOn("Jean Devernois"), self.username("jeandevernois"))
        self.assertFalse([e for e in produced if e.eventType == "USERNAME"])

    def test_name_published_once_per_scan(self):
        FakeMaigret.reports = {
            "jeandevernois": [account("Facebook", "https://www.facebook.com/jeandevernois",
                                        ids={'fullname': "Jean De Vernois"})],
            "jean.devernois": [account("Twitter", "https://twitter.com/jean.devernois",
                                         ids={'fullname': "Jean De Vernois"})],
        }
        module = self.moduleOn("Jean Devernois")
        self.scan(module, self.username("jeandevernois"))
        produced = self.scan(module, self.username("jean.devernois"))
        self.assertEqual([e.data for e in produced if e.eventType == "HUMAN_NAME"], ["Jean De Vernois"])

    def test_alias_follow_off(self):
        FakeMaigret.reports = {"jeandevernois": [
            account("TikTok", "https://www.tiktok.com/@jeandevernois", ids={'fullname': "pixoune"}),
        ]}
        produced = self.scan(self.moduleOn("Jean Devernois", {'followaliases': False}),
                             self.username("jeandevernois"))
        self.assertFalse([e for e in produced if e.eventType == "USERNAME"])

    def test_links_both_ways_confirm_and_one_way_from_confirmed_counts(self):
        FakeMaigret.reports = {"jeandevernois": [
            account("GitHub", "https://github.com/jeandevernois",
                    ids={'fullname': "Jean Devernois",
                         'links': "['https://twitter.com/jeandevernois', 'https://keybase.io/jeandevernois']"}),
            account("Twitter", "https://twitter.com/jeandevernois",
                    ids={'links': "['https://github.com/jeandevernois']"}),
            account("Keybase", "https://keybase.io/jeandevernois", ids={'fullname': "Jean De Vernois"}),
            account("Reddit", "https://www.reddit.com/user/jeandevernois"),
        ]}
        produced = self.scan(self.moduleOn("Jean Devernois"), self.username("jeandevernois"))
        confidence = {e.data.split(" ")[0]: e.confidence
                      for e in produced if e.eventType == "ACCOUNT_EXTERNAL_OWNED"}
        # GitHub and Twitter link each other: confirmed. Keybase: its name,
        # plus a link from the confirmed GitHub: confirmed. Reddit: nothing.
        self.assertEqual(confidence, {"GitHub": 90, "Twitter": 90, "Keybase": 90, "Reddit": 40})

    def test_account_confidence_scale(self):
        c = sfp_tool_maigret.accountConfidence
        self.assertEqual(c([]), 40)
        self.assertEqual(c([("medium", "a")]), 60)
        self.assertEqual(c([("medium", "a"), ("medium", "b")]), 90)
        self.assertEqual(c([("strong", "a")]), 90)

    def test_same_internal_id_reported_once_across_searches(self):
        FakeMaigret.reports = {
            "jeandevernois": [account("Facebook", "https://www.facebook.com/jeandevernois", ids={'uid': "1000"})],
            "jean.devernois": [account("Facebook", "https://www.facebook.com/jean.devernois", ids={'uid': "1000"})],
        }
        module = self.moduleOn("Jean Devernois")
        self.scan(module, self.username("jeandevernois"))
        # module.produced keeps the events of both searches.
        produced = self.scan(module, self.username("jean.devernois"))
        accounts = [e for e in produced if e.eventType == "ACCOUNT_EXTERNAL_OWNED"]
        self.assertEqual([e.data for e in accounts],
                         ["Facebook (Category: social)\n<SFURL>https://www.facebook.com/jeandevernois</SFURL>"])
