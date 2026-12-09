# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_socialprofiles
# Purpose:      Tries to discover social media profiles of any identified human names.
#
# Author:      Steve Micallef <steve@binarypool.com>
#
# Created:     12/04/2014
# Copyright:   (c) Steve Micallef 2014
# Licence:     MIT
# -------------------------------------------------------------------------------

import re
import urllib.error
import urllib.parse
import urllib.request

from spiderfoot import SpiderFootEvent, SpiderFootHelpers, SpiderFootPlugin

sites = {
    # Search string to use, regexes of the profile URLs within the results.
    "Facebook": [
        "\"{name}\" site:facebook.com",
        [
            r'[ \'"](https?://[a-z\.]*facebook\.[a-z\.]+/[^/"\'<>?# ]+/?)[\'"]',
        ],
    ],
    "LinkedIn": [
        "\"{name}\" site:linkedin.com/in",
        [
            r'[ \'"](https?://[a-z\.]*linkedin\.[a-z\.]+/in/[^/"\'<>?# ]+/?)[\'"]',
        ],
    ],
    "Instagram": [
        "\"{name}\" site:instagram.com",
        [
            r'[ \'"](https?://(?:www\.)?instagram\.com/(?!p/|reel/|explore/)[^/"\'<>?# ]+/?)[\'"]',
        ],
    ],
    "X (Twitter)": [
        "\"{name}\" site:x.com",
        [
            r'[ \'"](https?://(?:www\.)?(?:x|twitter)\.com/(?!i/|intent/|search)[a-zA-Z0-9_]{1,15}/?)[\'"]',
        ],
    ],
    "TikTok": [
        "\"{name}\" site:tiktok.com",
        [
            r'[ \'"](https?://(?:www\.)?tiktok\.com/@[^/"\'<>?# ]+/?)[\'"]',
        ],
    ],
}


class sfp_socialprofiles(SpiderFootPlugin):

    meta = {
        'name': "Social Media Profile Finder",
        'summary': "Tries to discover the social media profiles for human names identified.",
        'flags': ["slow"],
        'useCases': ["Footprint", "Passive"],
        'categories': ["Social Media"],
        'dataSource': {
            'website': "https://docs.searxng.org/",
            'model': "FREE_NOAUTH_UNLIMITED",
            'references': [
                "https://docs.searxng.org/dev/search_api.html"
            ],
            'favIcon': "https://docs.searxng.org/_static/searxng-wordmark.svg",
            'logo': "https://docs.searxng.org/_static/searxng-wordmark.svg",
            'description': "Searches the web through the SearXNG instance set in the global option _searxng "
            "for the social media profiles of the human names found.",
        }
    }

    # Default options
    opts = {
        "pages": 1,
        "tighten": True,
        "namecheck": True,
    }

    # Option descriptions
    optdescs = {
        "pages": "Number of SearXNG result pages to read per search (about 10 to 20 results each).",
        "tighten": "Tighten results by expecting to find the keyword of the target domain mentioned in the social media profile page results?",
        "namecheck": "Keep a profile only if its address contains the family name searched (a search on a name also returns the profiles of other people shown on the same pages).",
    }

    keywords = None
    results = None
    errorState = False

    def setup(self, sfc, userOpts=dict()):
        self.sf = sfc
        self.results = self.tempStorage()
        self.keywords = None
        self.errorState = False
        # own copy: the class-level defaults stay untouched
        self.opts = dict(self.opts)

        for opt in list(userOpts.keys()):
            self.opts[opt] = userOpts[opt]

    # What events is this module interested in for input
    def watchedEvents(self):
        return ["HUMAN_NAME"]

    # What events this module produces
    # This is to support the end user in selecting modules based on events
    # produced.
    def producedEvents(self):
        return ["SOCIAL_MEDIA", "RAW_RIR_DATA"]

    # Handle events sent to this module
    def handleEvent(self, event):
        eventName = event.eventType
        srcModuleName = event.module
        eventData = event.data
        self.currentEventSrc = event

        if self.errorState:
            return

        self.debug(f"Received event, {eventName}, from {srcModuleName}")

        if not self.opts.get("_searxng"):
            self.error("You enabled sfp_socialprofiles but did not set the SearXNG address (global option _searxng)!")
            self.errorState = True
            return

        if eventData in self.results:
            self.debug(f"Skipping {eventData}, already checked.")
            return

        # The name and its other spellings ("Devernois", "De Vernois"),
        # each searched once per scan.
        names = [n for n in SpiderFootHelpers.humanNameVariants(eventData) or [eventData]
                 if n not in self.results]
        for name in names:
            self.results[name] = True
        self.results[eventData] = True

        if self.keywords is None:
            self.keywords = self.sf.domainKeywords(
                self.getTarget().getNames(), self.opts["_internettlds"]
            )
            if len(self.keywords) == 0:
                self.keywords = None

        for name in names:
            self.searchName(name, event)

    @staticmethod
    def addressHasName(url: str, name: str) -> bool:
        """The address of a profile contains the family name (the words
        after the first one), whatever the spaces, hyphens and accents."""
        words = name.split()
        family = SpiderFootHelpers.normalizeHumanName(" ".join(words[1:]) if len(words) > 1 else name)
        if not family:
            return True
        path = urllib.parse.urlparse(urllib.parse.unquote(url)).path
        return family in SpiderFootHelpers.normalizeHumanName(path)

    def searchName(self, eventData, event):
        """Search the profiles of one way of writing a name."""
        for site in sites:
            s = str(sites[site][0]).format(name=eventData)
            res = self.sf.searxngIterate(
                searchString=s,
                opts={
                    "url": self.opts["_searxng"],
                    "pages": self.opts["pages"],
                    "timeout": self.opts["_fetchtimeout"],
                    "useragent": self.opts["_useragent"],
                },
            )

            if res is None:
                self.info("No data returned from SearXNG.")
                continue

            if self.checkForStop():
                return

            # Submit the results for analysis
            evt = SpiderFootEvent(
                "RAW_RIR_DATA", str(res), self.__name__, event
            )
            self.notifyListeners(evt)

            instances = list()
            for searchDom in sites[site][1]:
                # Search both the urls & the search engine web content
                search_string = " ".join(res["urls"] + [str(res)])

                matches = re.findall(
                    searchDom, search_string, re.IGNORECASE | re.MULTILINE
                )

                if not matches:
                    continue

                for match in matches:
                    self.debug("Match found: " + match)
                    if match in instances:
                        continue

                    instances.append(match)

                    if self.checkForStop():
                        return

                    if self.opts["namecheck"] and not self.addressHasName(match, eventData):
                        self.debug(f"{match} does not carry the name {eventData}, ignored.")
                        continue

                    # Fetch the profile page if we are checking
                    # for a firm relationship.
                    # Keywords might be empty if the target was an IP, subnet or name.
                    if self.opts["tighten"] and self.keywords:
                        match = urllib.parse.unquote(match)
                        self.debug(
                            "Tightening results to look for " + str(self.keywords)
                        )
                        pres = self.sf.fetchUrl(
                            match,
                            timeout=self.opts["_fetchtimeout"],
                            useragent=self.opts["_useragent"],
                            verify=False
                        )

                        if pres["content"] is None:
                            continue

                        found = False
                        for kw in self.keywords:
                            if re.search(
                                r"[^a-zA-Z\-\_]" + kw + r"[^a-zA-Z\-\_]",
                                pres["content"],
                                re.IGNORECASE,
                            ):
                                found = True

                        if not found:
                            continue

                    self.info("Social Media Profile found at " + site + ": " + match)
                    match = urllib.parse.unquote(match)
                    evt = SpiderFootEvent(
                        "SOCIAL_MEDIA", site + ": <SFURL>" + match + "</SFURL>", self.__name__, event
                    )
                    self.notifyListeners(evt)


# End of sfp_socialprofiles class
