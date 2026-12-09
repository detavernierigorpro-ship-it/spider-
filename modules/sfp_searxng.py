# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_searxng
# Purpose:      Searches the web through a SearXNG instance for pages hosted
#               on the target's hosts. Replaces sfp_googlesearch and
#               sfp_bingsearch (Bing Search API retired on 2025-08-11,
#               Google Custom Search API closed to new customers).
#
# Licence:     MIT
# -------------------------------------------------------------------------------

from spiderfoot import SpiderFootEvent, SpiderFootPlugin


class sfp_searxng(SpiderFootPlugin):

    meta = {
        'name': "SearXNG",
        'summary': "Search the web through a SearXNG instance to identify sub-domains and links.",
        'flags': [],
        'useCases': ["Footprint", "Investigate", "Passive"],
        'categories': ["Search Engines"],
        'dataSource': {
            'website': "https://docs.searxng.org/",
            'model': "FREE_NOAUTH_UNLIMITED",
            'references': [
                "https://docs.searxng.org/dev/search_api.html",
                "https://docs.searxng.org/admin/settings/settings_search.html"
            ],
            'favIcon': "https://docs.searxng.org/_static/searxng-wordmark.svg",
            'logo': "https://docs.searxng.org/_static/searxng-wordmark.svg",
            'description': "SearXNG is a free metasearch engine that queries several search engines "
            "(Google, DuckDuckGo, Brave, Bing...) and merges their results, without tracking. "
            "SpiderFoot uses the instance set in the global option _searxng.",
        }
    }

    # Default options
    opts = {
        "pages": 2
    }

    # Option descriptions
    optdescs = {
        "pages": "Number of SearXNG result pages to read per search (about 10 to 20 results each)."
    }

    results = None
    errorState = False

    def setup(self, sfc, userOpts=dict()):
        self.sf = sfc
        self.results = self.tempStorage()
        self.errorState = False
        # own copy: the class-level defaults stay untouched
        self.opts = dict(self.opts)

        for opt in list(userOpts.keys()):
            self.opts[opt] = userOpts[opt]

    # What events is this module interested in for input
    def watchedEvents(self):
        return ["INTERNET_NAME"]

    # What events this module produces
    # This is to support the end user in selecting modules based on events
    # produced.
    def producedEvents(self):
        return ["LINKED_URL_INTERNAL", "RAW_RIR_DATA"]

    def handleEvent(self, event):
        eventName = event.eventType
        srcModuleName = event.module
        eventData = event.data

        if self.errorState:
            return

        self.debug(f"Received event, {eventName}, from {srcModuleName}")

        if not self.opts.get("_searxng"):
            self.error("You enabled sfp_searxng but did not set the SearXNG address (global option _searxng)!")
            self.errorState = True
            return

        if eventData in self.results:
            self.debug("Already did a search for " + eventData + ", skipping.")
            return

        self.results[eventData] = True

        # Pages hosted on the host
        res = self.sf.searxngIterate(
            searchString="site:" + eventData,
            opts={
                "url": self.opts["_searxng"],
                "pages": self.opts["pages"],
                "timeout": self.opts["_fetchtimeout"],
                "useragent": self.opts["_useragent"],
            },
        )
        if res is None:
            # SearXNG unreachable or no results
            return

        urls = res["urls"]
        new_links = list(set(urls) - set(self.results.keys()))

        for link in new_links:
            self.results[link] = True

        internal_links = [
            link for link in new_links if self.sf.urlFQDN(link).endswith(eventData)
        ]
        for link in internal_links:
            self.debug("Found a link: " + link)

            evt = SpiderFootEvent("LINKED_URL_INTERNAL", link, self.__name__, event)
            self.notifyListeners(evt)

        if internal_links:
            evt = SpiderFootEvent(
                "RAW_RIR_DATA", str(res), self.__name__, event
            )
            self.notifyListeners(evt)

# End of sfp_searxng class
