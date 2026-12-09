# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_wikileaks
# Purpose:      Searches Wikileaks for mentions of domain names and e-mails.
#
# Author:      Steve Micallef <steve@binarypool.com>
#
# Created:     16/11/2016
# Copyright:   (c) Steve Micallef 2016
# Licence:     MIT
# -------------------------------------------------------------------------------

import datetime
import html
import re

from spiderfoot import SpiderFootEvent, SpiderFootPlugin


class sfp_wikileaks(SpiderFootPlugin):

    meta = {
        'name': "Wikileaks",
        'summary': "Search Wikileaks for mentions of domain names and e-mail addresses.",
        'flags': [],
        'useCases': ["Footprint", "Investigate", "Passive"],
        'categories': ["Leaks, Dumps and Breaches"],
        'dataSource': {
            'website': "https://wikileaks.org/",
            'model': "FREE_NOAUTH_UNLIMITED",
            'references': [
                "https://wikileaks.org/-Leaks-.html#submit",
                "https://wikileaks.org/What-is-WikiLeaks.html"
            ],
            'favIcon': "https://wikileaks.org/IMG/favicon.ico",
            'logo': "https://wikileaks.org/IMG/favicon.ico",
            'description': "WikiLeaks specializes in the analysis and publication of large datasets of censored "
            "or otherwise restricted official materials involving war, spying and corruption. "
            "It has so far published more than 10 million documents and associated analyses.",
        }
    }

    # Default options
    opts = {
        'daysback': 0,
        'external': True
    }

    # Option descriptions
    optdescs = {
        'daysback': "How many days back to consider a leak valid for capturing. 0 = unlimited.",
        'external': "Include external leak sources such as Associated Twitter accounts, Snowden + Hammond Documents, Cryptome Documents, ICWatch, This Day in WikiLeaks Blog and WikiLeaks Press, WL Central."
    }

    results = None

    def setup(self, sfc, userOpts=dict()):
        self.sf = sfc
        self.results = self.tempStorage()
        self.opts = dict(self.opts)

        for opt in list(userOpts.keys()):
            self.opts[opt] = userOpts[opt]

    # What events is this module interested in for input
    def watchedEvents(self):
        return ["DOMAIN_NAME", "EMAILADDR", "HUMAN_NAME"]

    # What events this module produces
    # This is to support the end user in selecting modules based on events
    # produced.
    def producedEvents(self):
        return ["LEAKSITE_CONTENT", "LEAKSITE_URL"]

    # Handle events sent to this module
    def handleEvent(self, event):
        eventName = event.eventType
        eventData = event.data
        self.currentEventSrc = event

        self.debug(f"Received event, {eventName}, from {event.module}")

        if eventData in self.results:
            self.debug(f"Skipping {eventData}, already checked.")
            return

        self.results[eventData] = True

        if self.opts['external']:
            external = "True"
        else:
            external = ""

        if self.opts['daysback'] is not None and int(self.opts['daysback']) > 0:
            newDate = datetime.datetime.now() - datetime.timedelta(days=int(self.opts['daysback']))
            maxDate = newDate.strftime("%Y-%m-%d")
        else:
            # 0 = no limit: no start date sent
            maxDate = ""

        qdata = eventData.replace(" ", "+")
        baseurl = "https://search.wikileaks.org/?query=%22" + qdata + "%22" +                   "&released_date_start=" + maxDate + "&include_external_sources=" +                   external + "&new_search=True&order_by=most_relevant"

        seen = set()
        page = 1
        while True:
            url = baseurl if page == 1 else f"{baseurl}&page={page}"
            res = self.sf.fetchUrl(
                url,
                timeout=self.opts['_fetchtimeout'],
                useragent=self.opts['_useragent'],
            )
            if not res or not res['content']:
                if page == 1:
                    self.error("Unable to fetch Wikileaks content.")
                break

            links = [link for link in self.resultLinks(res['content']) if link not in seen]
            if not links:
                break

            for link in links:
                seen.add(link)

                if self.checkForStop():
                    return

                self.debug(f"Found a link: {link}")
                evt = SpiderFootEvent("LEAKSITE_URL", link, self.__name__, event)
                self.notifyListeners(evt)

            if f"page={page + 1}" not in res['content']:
                break

            page += 1

            # Fail-safe to prevent infinite looping
            if page > 50:
                break

    def resultLinks(self, content):
        """Links of the search results of a search.wikileaks.org page.

        Results from the external sources (Cryptome, Snowden and Hammond
        documents...) may point outside wikileaks.org and cryptome.org, for
        example freejeremy.net: every result link is kept.

        Args:
            content (str): HTML of a search page

        Returns:
            list: result links, in page order
        """
        links = list()
        for link in re.findall(r'<div class="result">\s*<div class="info">\s*<h4>\s*<a href="([^"]+)"', content):
            link = html.unescape(link).strip()
            if not link.startswith(("https://", "http://")):
                continue
            if "search.wikileaks.org/" in link:
                continue
            if link not in links:
                links.append(link)
        return links

# End of sfp_wikileaks class
