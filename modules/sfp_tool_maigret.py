# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_tool_maigret
# Purpose:      SpiderFoot plug-in for using the 'maigret' tool.
#               Tool: https://github.com/soxoj/maigret
#
# Created:     07/12/2026
# Licence:     MIT
# -------------------------------------------------------------------------------

import json
import os
import re
import secrets
import string
import tempfile
from pathlib import Path
from subprocess import PIPE, Popen, TimeoutExpired

from spiderfoot import SpiderFootEvent, SpiderFootHelpers, SpiderFootPlugin


class sfp_tool_maigret(SpiderFootPlugin):

    meta = {
        'name': "Tool - Maigret",
        'summary': "Find the accounts of a username on hundreds of sites and read what their public profiles show (name, other usernames, bio), using a local Maigret installation.",
        'flags': ["tool"],
        'useCases': ["Footprint", "Investigate", "Passive"],
        'categories': ["Social Media"],
        'toolDetails': {
            'name': "Maigret",
            'description': "Maigret collects a dossier on a person by username only, "
            "checking for accounts on a huge number of sites and gathering "
            "all the available information from web pages. No API keys required.",
            'website': 'https://github.com/soxoj/maigret',
            'repository': 'https://github.com/soxoj/maigret'
        },
    }

    # Programs looked up on the PATH when the path option is empty
    # (see toolPath in spiderfoot/plugin.py).
    toolPrograms = {
        'maigretpath': ['maigret']
    }

    # Default options
    opts = {
        'maigretpath': "",
        'topsites': 500,
        'maxconnections': 20,
        'timeout': 30,
        'decoycheck': True,
        'followusernames': True,
        'maxhops': 3,
        'maxfollowed': 5,
        'usernamesize': 6,
        'followaliases': True,
        'publishnames': True,
        'autoupdate': True
    }

    # Option descriptions
    optdescs = {
        'maigretpath': "Path to the maigret program. Leave empty to use the maigret program found on the PATH.",
        'topsites': "Number of sites checked, the most visited first (Maigret's own default: 500). Checking all sites brings many false positives.",
        'maxconnections': "Requests sent at the same time. Fewer requests at once means fewer sites refusing them (429 errors).",
        'timeout': "Seconds to wait for each site.",
        'decoycheck': "Search a random made-up username at the same time, and drop the sites that claim to have found it (sites that answer \"found\" for any username). For a username with a dot, the made-up one keeps what comes before the dot, to catch the sites that cut there.",
        'followusernames': "Search again the other usernames read in the profiles found (for example a Facebook profile giving another username).",
        'maxhops': "Maximum number of times a username read in a profile leads to a new search (1 = only the usernames read in the profiles of the first search).",
        'maxfollowed': "Maximum number of usernames read in profiles that are searched again, per scan.",
        'usernamesize': "Minimum length of a username read in a profile to search it again. Shorter ones are too common.",
        'followaliases': "Search the name shown on a profile when it is a single word (an alias such as \"pixoune\"), and keep only the accounts of that alias that carry evidence of being the target's (its name shown, a link from a confirmed account). The alias is not passed on to other modules: a common alias would bring the accounts of strangers.",
        'publishnames': "When the target is a human name, report the name shown on a profile as a human name when it is the target's name written another way (\"Jean De Vernois\" for \"Jean Devernois\"), so that it is searched too.",
        'autoupdate': "Let Maigret download the latest version of its list of sites before searching."
    }

    results = None
    followed = None
    errorState = False

    def setup(self, sfc, userOpts=dict()):
        self.sf = sfc
        self.results = self.tempStorage()
        self.followed = 0
        self.publishedNames = set()
        self.accountIds = set()
        self.errorState = False
        self.__dataSource__ = "Maigret"
        self.commonNames = set(SpiderFootHelpers.humanNamesFromWordlists())
        self.words = set(SpiderFootHelpers.dictionaryWordsFromWordlists())

        for opt in list(userOpts.keys()):
            self.opts[opt] = userOpts[opt]

    def watchedEvents(self):
        return ["USERNAME"]

    def producedEvents(self):
        return ["ACCOUNT_EXTERNAL_OWNED", "USERNAME", "HUMAN_NAME", "RAW_RIR_DATA"]

    # Confidence of an account, from the evidence that it belongs to the
    # target: one strong piece or two medium ones confirm it, one medium
    # piece leaves it to be checked by hand, nothing leaves it guessed.
    CONFIRMED = 90
    TO_CHECK = 60
    GUESSED = 40

    @classmethod
    def accountConfidence(cls, evidence: list) -> int:
        strong = sum(1 for strength, _ in evidence if strength == "strong")
        medium = sum(1 for strength, _ in evidence if strength == "medium")
        if strong or medium >= 2:
            return cls.CONFIRMED
        if medium:
            return cls.TO_CHECK
        return cls.GUESSED

    def targetName(self) -> str:
        """Letters of the target's name, when the target is a person."""
        target = self.getTarget()
        if target is None or target.targetType != "HUMAN_NAME":
            return ""
        return SpiderFootHelpers.normalizeHumanName(target.targetValue)

    @staticmethod
    def shortUrl(url: str) -> str:
        """An address without scheme, www, case or final slash, to compare."""
        url = re.sub(r"^https?://(www\.)?", "", str(url).strip().lower())
        return url.rstrip("/")

    @staticmethod
    def profileLinks(ids: dict) -> set:
        """Addresses shown on a profile (Maigret's \"links\" and similar)."""
        links = set()
        for key, value in ids.items():
            if "link" not in key.lower() and key.lower() not in ("website", "url_external", "homepage"):
                continue
            for url in re.findall(r"https?://[^\s'\",\]\[<>]+", str(value)):
                links.add(sfp_tool_maigret.shortUrl(url))
        return links

    def readAccounts(self, accounts: list, liars: set) -> list:
        """The accounts of a report, one per real account (two addresses
        with the same internal identifier are the same account), with the
        evidence that each belongs to the target."""
        targetName = self.targetName()
        kept = []
        byUid = dict()
        for account in accounts:
            site = account.get('sitename')
            url = account.get('url_user')
            if not site or not url or site in liars:
                continue

            ids = {k: v for k, v in ((account.get('status') or {}).get('ids') or {}).items()
                   if not k.startswith('_')}
            uid = ids.get('uid') or ids.get('id') or ids.get(f"{site.lower()}_id")
            if uid and (site, str(uid)) in byUid:
                byUid[(site, str(uid))]['sameAccount'].append(url)
                continue
            # Already reported by an earlier search of this scan.
            if uid and (site, str(uid)) in self.accountIds:
                self.debug(f"{url} is the {site} account {uid}, already reported.")
                continue

            tags = (account.get('site') or {}).get('tags') or (account.get('status') or {}).get('tags') or []
            info = {
                'site': site,
                'url': url,
                'category': tags[0] if tags else "unknown",
                'ids': ids,
                'usernames': list(account.get('ids_usernames') or {}),
                'links': self.profileLinks(ids),
                'sameAccount': [],
                'evidence': [],
            }
            fullname = str(ids.get('fullname') or "").strip()
            if targetName and len(fullname.split()) >= 2:
                if SpiderFootHelpers.normalizeHumanName(fullname) in (
                        targetName, SpiderFootHelpers.normalizeHumanName(" ".join(reversed(fullname.split())))):
                    info['evidence'].append(("medium", f"name shown \"{fullname}\" is the target's name"))
            if uid:
                byUid[(site, str(uid))] = info
                info['uid'] = (site, str(uid))
            kept.append(info)

        # Links between the profiles: both ways is strong, one way from a
        # confirmed account is medium.
        addresses = {id(a): {self.shortUrl(u) for u in [a['url']] + a['sameAccount']} for a in kept}
        for a in kept:
            for b in kept:
                if a is b:
                    continue
                if a['links'] & addresses[id(b)] and b['links'] & addresses[id(a)]:
                    a['evidence'].append(("strong", f"linked both ways with {b['site']}"))
        for a in kept:
            if self.accountConfidence(a['evidence']) != self.CONFIRMED:
                continue
            for b in kept:
                if b is a or not a['links'] & addresses[id(b)]:
                    continue
                if any(f"with {a['site']}" in why for _, why in b['evidence']):
                    continue
                b['evidence'].append(("medium", f"linked from the confirmed {a['site']} account"))
        return kept

    @staticmethod
    def decoyUsername(username: str = "") -> str:
        """A random username that nobody uses, of the same shape.

        Some sites keep only what comes before a dot ("jean.devernois"
        shows the profile of "jean"): the made-up username keeps that part,
        so that these sites "find" it too and are dropped.
        """
        alphabet = string.ascii_lowercase + string.digits
        random = "x" + "".join(secrets.choice(alphabet) for _ in range(13))
        if "." in username:
            return username.split(".")[0] + "." + random
        return random

    def hops(self, event) -> int:
        """Number of usernames read in profiles by this module that led to
        this event (0 for a username found by another module)."""
        count = 0
        evt = event
        while evt is not None:
            if evt.eventType == "USERNAME" and evt.module == self.__name__:
                count += 1
            evt = evt.sourceEvent
        return count

    def worthFollowing(self, username: str) -> bool:
        """A username read in a profile is specific enough to search again."""
        user = username.lower()
        if len(user) < int(self.opts['usernamesize']):
            return False
        if user.isdigit():
            return False
        if user in self.opts.get('_genericusers', "").split(","):
            return False
        if user in self.commonNames or user in self.words:
            return False
        return True

    def command(self, exe: str, usernames: list, folder: str) -> list:
        cmd = [exe] + usernames + [
            "--no-recursion",
            "--no-color",
            "--no-progressbar",
            "--top-sites", str(int(self.opts['topsites'])),
            "-n", str(int(self.opts['maxconnections'])),
            "--timeout", str(int(self.opts['timeout'])),
            "-J", "ndjson",
            "-fo", folder
        ]
        if not self.opts['autoupdate']:
            cmd.append("--no-autoupdate")
        return cmd

    @staticmethod
    def readReport(folder: str, username: str) -> list:
        """Accounts found for a username, from Maigret's ndjson report."""
        report = Path(folder) / f"report_{username}_ndjson.json"
        if not report.is_file():
            return []
        found = []
        for line in report.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                found.append(json.loads(line))
            except ValueError:
                continue
        return [r for r in found if (r.get('status') or {}).get('status', "Claimed") == "Claimed"]

    def runMaigret(self, exe: str, usernames: list) -> dict:
        """Run Maigret on usernames, return username -> accounts found,
        or None if it could not run."""
        with tempfile.TemporaryDirectory(prefix="sf-maigret-") as folder:
            env = dict(os.environ)
            # Maigret keeps its list of sites in ~/.maigret: give it a home
            # it can write to (in the image, /home/spiderfoot is read-only).
            home = Path(SpiderFootHelpers.cachePath()) / "maigret"
            home.mkdir(parents=True, exist_ok=True)
            env['HOME'] = str(home)

            p = Popen(self.command(exe, usernames, folder), stdout=PIPE, stderr=PIPE, env=env)
            try:
                stdout, stderr = p.communicate(input=None, timeout=900)
            except TimeoutExpired:
                p.kill()
                p.communicate()
                self.error(f"Maigret took more than 15 minutes on {usernames[0]}, stopped.")
                return None

            if p.returncode != 0:
                self.error(f"Maigret failed on {usernames[0]} (exit code {p.returncode}).")
                self.debug(f"Maigret output: {stderr}, {stdout}")
                return None

            return {u: self.readReport(folder, u) for u in usernames}

    def handleEvent(self, event):
        eventData = event.data

        self.debug(f"Received event, {event.eventType}, from {event.module}")

        if self.errorState:
            return

        if eventData.lower() in self.results:
            self.debug(f"Skipping {eventData}, already searched.")
            return
        self.results[eventData.lower()] = True

        # Passed on the command line: letters, digits, "-", "." and "_" only,
        # and never read as an option.
        if eventData.startswith("-") or not SpiderFootHelpers.sanitiseInput(eventData, ['_']):
            self.debug(f"Invalid username {eventData}, skipped.")
            return

        exe = self.toolPath('maigretpath')
        if not exe:
            self.toolMissing('maigretpath')
            return

        found = self.search(exe, eventData)
        if found is None:
            return
        accounts, liars = found

        canFollow = (self.opts['followusernames']
                     and self.hops(event) < int(self.opts['maxhops']))
        readUsernames = dict()
        aliases = dict()
        targetName = self.targetName()

        for info in self.readAccounts(accounts, liars):
            if self.checkForStop():
                return
            evt, confidence = self.publishAccount(info, event)

            # Other usernames read in the profile, linked to the account
            # they were read in.
            for user in info['usernames']:
                if user.lower() == eventData.lower() or user.lower() in readUsernames:
                    continue
                readUsernames[user.lower()] = (user, evt)

            fullname = str(info['ids'].get('fullname') or "").strip()
            words = fullname.split()
            # A single word shown as the name is an alias ("pixoune").
            if (len(words) == 1 and fullname.lower() != eventData.lower()
                    and SpiderFootHelpers.sanitiseInput(fullname, ['_'])):
                aliases.setdefault(fullname.lower(), (fullname, evt))
            # The target's name written another way ("Jean De Vernois").
            if (self.opts['publishnames'] and targetName and len(words) >= 2
                    and SpiderFootHelpers.normalizeHumanName(fullname) == targetName
                    and fullname.lower() != self.getTarget().targetValue.lower()
                    and fullname.lower() not in self.publishedNames):
                self.publishedNames.add(fullname.lower())
                name = SpiderFootEvent("HUMAN_NAME", fullname, self.__name__, evt)
                name.confidence = confidence
                self.notifyListeners(name)

        if not canFollow:
            return

        for user, accountEvent in readUsernames.values():
            if self.followed >= int(self.opts['maxfollowed']):
                self.debug(f"Already {self.followed} usernames searched again, {user} not followed.")
                break
            if user.lower() in self.results or not self.worthFollowing(user):
                continue
            self.followed += 1
            evt = SpiderFootEvent("USERNAME", user, self.__name__, accountEvent)
            self.notifyListeners(evt)

        if not self.opts['followaliases']:
            return

        # Aliases are searched here, not passed on: only their accounts with
        # evidence are kept, and nothing is followed from them.
        for alias, accountEvent in aliases.values():
            if self.followed >= int(self.opts['maxfollowed']):
                self.debug(f"Already {self.followed} usernames searched again, alias {alias} not searched.")
                break
            if alias.lower() in self.results or not self.worthFollowing(alias):
                continue
            self.results[alias.lower()] = True
            self.followed += 1
            found = self.search(exe, alias)
            if found is None:
                continue
            for info in self.readAccounts(*found):
                if self.checkForStop():
                    return
                if info['evidence']:
                    self.publishAccount(info, accountEvent)

    def search(self, exe: str, username: str):
        """Run Maigret on a username (with the made-up one when the decoy
        check is on): its accounts, and the sites to ignore, or None."""
        usernames = [username]
        decoy = None
        if self.opts['decoycheck']:
            decoy = self.decoyUsername(username)
            usernames.append(decoy)

        found = self.runMaigret(exe, usernames)
        if found is None:
            return None

        # Sites that "find" a made-up username answer yes to anything.
        liars = set()
        if decoy:
            liars = {r.get('sitename') for r in found.get(decoy, [])}
            for site in sorted(liars):
                self.debug(f"{site} claims to know the made-up username {decoy}: ignored.")
        return found.get(username, []), liars

    def publishAccount(self, info: dict, source):
        """Report an account and what its profile shows; return the account
        event and its confidence."""
        confidence = self.accountConfidence(info['evidence'])
        if info.get('uid'):
            self.accountIds.add(info['uid'])
        evt = SpiderFootEvent(
            "ACCOUNT_EXTERNAL_OWNED",
            f"{info['site']} (Category: {info['category']})\n<SFURL>{info['url']}</SFURL>",
            self.__name__,
            source
        )
        evt.confidence = confidence
        self.notifyListeners(evt)

        ids = info['ids']
        if ids or info['evidence'] or info['sameAccount']:
            profile = {'site': info['site'], 'url': info['url'], **ids}
            if info['sameAccount']:
                profile['same_account_urls'] = info['sameAccount']
            if info['evidence']:
                profile['evidence'] = [f"{strength}: {why}" for strength, why in info['evidence']]
            raw = SpiderFootEvent("RAW_RIR_DATA", json.dumps(profile, ensure_ascii=False),
                                  self.__name__, evt)
            self.notifyListeners(raw)
        return evt, confidence

# End of sfp_tool_maigret class
