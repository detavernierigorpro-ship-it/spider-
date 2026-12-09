# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_bluesky
# Purpose:      Look up Bluesky accounts for usernames and domain names,
#               through the public AppView API (no key needed).
#
# Licence:     MIT
# -------------------------------------------------------------------------------

import json
import urllib.parse

from spiderfoot import SpiderFootEvent, SpiderFootPlugin


class sfp_bluesky(SpiderFootPlugin):

    meta = {
        'name': "Bluesky",
        'summary': "Look up Bluesky accounts matching the usernames and domain names found.",
        'flags': [],
        'useCases': ["Footprint", "Investigate", "Passive"],
        'categories': ["Social Media"],
        'dataSource': {
            'website': "https://bsky.app/",
            'model': "FREE_NOAUTH_UNLIMITED",
            'references': [
                "https://docs.bsky.app/docs/api/app-bsky-actor-get-profile",
                "https://docs.bsky.app/docs/advanced-guides/resolving-identities"
            ],
            'favIcon': "https://bsky.app/static/favicon-32x32.png",
            'logo': "https://bsky.app/static/apple-touch-icon.png",
            'description': "Bluesky is an open social network built on the AT Protocol. "
            "Its public API gives the profile of any account without a key. "
            "A domain name can itself be a Bluesky handle: the owner of the domain proved it controls the account.",
        }
    }

    opts = {
        "api": "https://public.api.bsky.app",
        "domains": True,
    }

    optdescs = {
        "api": "Address of the public Bluesky API (AppView).",
        "domains": "Also check whether the domain names found are Bluesky handles?",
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
        return ["USERNAME", "DOMAIN_NAME"]

    def producedEvents(self):
        return ["SOCIAL_MEDIA", "RAW_RIR_DATA"]

    def handles(self, eventName: str, eventData: str) -> list:
        """Bluesky handles to try for a username or a domain name."""
        value = eventData.strip().lstrip("@").lower()
        if not value:
            return []

        if eventName == "DOMAIN_NAME":
            return [value] if self.opts["domains"] else []

        # A username with a dot may already be a full handle (jane.bsky.social, jane.com)
        if "." in value:
            return [value]

        # Bluesky handles: letters, digits and hyphens
        if not all(c.isalnum() or c == "-" for c in value):
            return []

        return [f"{value}.bsky.social"]

    def getProfile(self, handle: str) -> dict:
        """Profile of a Bluesky handle, or None if there is no such account."""
        url = self.opts["api"].rstrip("/") + "/xrpc/app.bsky.actor.getProfile?" + urllib.parse.urlencode({"actor": handle})
        res = self.sf.fetchUrl(url, timeout=self.opts["_fetchtimeout"], useragent=self.opts["_useragent"],
                               expectedCodes=[400])

        # 400 = unknown or invalid handle
        if res["code"] == "400":
            return None

        if res["code"] != "200" or not res["content"]:
            self.error(f"Unable to query the Bluesky API for {handle} (HTTP {res['code']})")
            return None

        try:
            data = json.loads(res["content"])
        except (ValueError, TypeError):
            self.error(f"Invalid answer from the Bluesky API for {handle}")
            return None

        if not isinstance(data, dict) or not data.get("did") or data.get("handle") == "handle.invalid":
            return None

        return data

    def handleEvent(self, event):
        eventName = event.eventType
        eventData = event.data

        self.debug(f"Received event, {eventName}, from {event.module}")

        for handle in self.handles(eventName, eventData):
            if handle in self.results:
                continue
            self.results[handle] = True

            if self.checkForStop():
                return

            profile = self.getProfile(handle)
            if profile is None:
                continue

            realHandle = profile.get("handle") or handle
            url = f"https://bsky.app/profile/{realHandle}"
            self.info(f"Bluesky account found: {url}")

            evt = SpiderFootEvent("SOCIAL_MEDIA", f"Bluesky: <SFURL>{url}</SFURL>", self.__name__, event)
            # A domain handle is proved by the domain owner (DNS or /.well-known)
            if eventName == "DOMAIN_NAME":
                evt.confidence = 90
            self.notifyListeners(evt)

            raw = SpiderFootEvent("RAW_RIR_DATA", json.dumps(profile, ensure_ascii=False), self.__name__, evt)
            self.notifyListeners(raw)

# End of sfp_bluesky class
