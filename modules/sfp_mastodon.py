# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_mastodon
# Purpose:      Look up Mastodon accounts for usernames on a list of instances,
#               through the public lookup API (no key needed).
#
# Licence:     MIT
# -------------------------------------------------------------------------------

import json
import re
import urllib.parse

from spiderfoot import SpiderFootEvent, SpiderFootPlugin


class sfp_mastodon(SpiderFootPlugin):

    meta = {
        'name': "Mastodon",
        'summary': "Look up Mastodon accounts matching the usernames found, on a list of instances.",
        'flags': [],
        'useCases': ["Footprint", "Investigate", "Passive"],
        'categories': ["Social Media"],
        'dataSource': {
            'website': "https://joinmastodon.org/",
            'model': "FREE_NOAUTH_UNLIMITED",
            'references': [
                "https://docs.joinmastodon.org/methods/accounts/#lookup"
            ],
            'favIcon': "https://joinmastodon.org/favicon-32x32.png",
            'logo': "https://joinmastodon.org/logos/logo-purple.svg",
            'description': "Mastodon is a decentralised social network made of independent servers (instances). "
            "Each instance answers, without a key, whether an account exists on it. "
            "The same username on two instances can belong to two different people.",
        }
    }

    opts = {
        "instances": "mastodon.social,mastodon.online,mstdn.social,mas.to,mastodon.world,piaille.fr,mamot.fr,framapiaf.org,infosec.exchange,fosstodon.org,hachyderm.io",
    }

    optdescs = {
        "instances": "Mastodon instances to check, separated by commas.",
    }

    results = None

    def setup(self, sfc, userOpts=dict()):
        self.sf = sfc
        self.results = self.tempStorage()
        # own copy: the class-level defaults stay untouched
        self.opts = dict(self.opts)

        for opt in list(userOpts.keys()):
            self.opts[opt] = userOpts[opt]

    def watchedEvents(self):
        return ["USERNAME"]

    def producedEvents(self):
        return ["SOCIAL_MEDIA", "RAW_RIR_DATA"]

    def instances(self) -> list:
        return [i.strip().lower() for i in str(self.opts["instances"]).split(",") if i.strip()]

    def lookup(self, instance: str, username: str) -> dict:
        """Account of a username on an instance, or None."""
        url = f"https://{instance}/api/v1/accounts/lookup?" + urllib.parse.urlencode({"acct": username})
        res = self.sf.fetchUrl(url, timeout=self.opts["_fetchtimeout"], useragent=self.opts["_useragent"])

        if res["code"] == "404":
            return None

        if res["code"] != "200" or not res["content"]:
            self.debug(f"Unable to query {instance} for {username} (HTTP {res['code']})")
            return None

        try:
            data = json.loads(res["content"])
        except (ValueError, TypeError):
            return None

        if not isinstance(data, dict) or not data.get("url"):
            return None

        # A remote account known by this instance is not an account on it
        if "@" in str(data.get("acct", "")):
            return None

        return data

    def handleEvent(self, event):
        eventData = event.data.strip().lstrip("@")

        self.debug(f"Received event, {event.eventType}, from {event.module}")

        # Mastodon usernames: letters, digits and underscores
        if not re.fullmatch(r"[A-Za-z0-9_]{1,30}", eventData):
            return

        if eventData.lower() in self.results:
            return
        self.results[eventData.lower()] = True

        for instance in self.instances():
            if self.checkForStop():
                return

            account = self.lookup(instance, eventData)
            if account is None:
                continue

            url = account["url"]
            self.info(f"Mastodon account found: {url}")

            evt = SpiderFootEvent("SOCIAL_MEDIA", f"Mastodon: <SFURL>{url}</SFURL>", self.__name__, event)
            self.notifyListeners(evt)

            raw = SpiderFootEvent("RAW_RIR_DATA", json.dumps(account, ensure_ascii=False), self.__name__, evt)
            self.notifyListeners(raw)

# End of sfp_mastodon class
