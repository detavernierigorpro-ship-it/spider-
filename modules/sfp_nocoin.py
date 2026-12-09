# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_nocoin
# Purpose:      Checks if a host name is on the NoCoin list of in-browser
#               cryptocurrency mining domains (replaces CoinBlocker Lists).
#
# Licence:      MIT
# -------------------------------------------------------------------------------

from spiderfoot import SpiderFootEvent, SpiderFootPlugin


class sfp_nocoin(SpiderFootPlugin):

    meta = {
        'name': "NoCoin",
        'summary': "Check if a host name is on the NoCoin list of hidden cryptocurrency mining domains.",
        'flags': [],
        'useCases': ["Investigate", "Passive"],
        'categories': ["Reputation Systems"],
        'dataSource': {
            'website': "https://github.com/hoshsadiq/adblock-nocoin-list",
            'model': "FREE_NOAUTH_UNLIMITED",
            'references': [
                "https://github.com/hoshsadiq/adblock-nocoin-list/blob/master/README.md"
            ],
            'favIcon': "https://github.githubassets.com/favicons/favicon.png",
            'logo': "https://github.githubassets.com/favicons/favicon.png",
            'description': "NoCoin is a free list (MIT licence) of the domains that run "
            "cryptocurrency mining in the browser of their visitors without asking them "
            "(cryptojacking). It replaces the CoinBlocker lists, no longer public.",
        }
    }

    opts = {
        'checkaffiliates': True,
        'checkcohosts': True,
        'cacheperiod': 24,
        'list': "https://raw.githubusercontent.com/hoshsadiq/adblock-nocoin-list/master/hosts.txt",
    }

    optdescs = {
        'checkaffiliates': "Apply checks to affiliates?",
        'checkcohosts': "Apply checks to sites found to be co-hosted on the target's IP?",
        'cacheperiod': "Hours to cache list data before re-fetching.",
        'list': "Address of the NoCoin list to read (hosts format: \"0.0.0.0 domain\" per line).",
    }

    results = None
    errorState = False

    def setup(self, sfc, userOpts=dict()):
        self.sf = sfc
        self.errorState = False
        self.results = self.tempStorage()
        # own copy: the class-level defaults stay untouched
        self.opts = dict(self.opts)

        for opt in list(userOpts.keys()):
            self.opts[opt] = userOpts[opt]

    def watchedEvents(self):
        return [
            "INTERNET_NAME",
            "AFFILIATE_INTERNET_NAME",
            "CO_HOSTED_SITE",
        ]

    def producedEvents(self):
        return [
            "BLACKLISTED_INTERNET_NAME",
            "BLACKLISTED_AFFILIATE_INTERNET_NAME",
            "BLACKLISTED_COHOST",
            "MALICIOUS_INTERNET_NAME",
            "MALICIOUS_AFFILIATE_INTERNET_NAME",
            "MALICIOUS_COHOST",
        ]

    @staticmethod
    def parseBlocklist(blocklist: str) -> set:
        """Host names of a list in hosts format ("0.0.0.0 domain"), or one
        domain per line; comments and localhost entries left out."""
        hosts = set()
        if not blocklist:
            return hosts

        for line in str(blocklist).splitlines():
            line = line.split('#')[0].strip()
            if not line:
                continue
            parts = line.split()
            host = parts[-1].lower().rstrip('.')
            if host in ("localhost", "0.0.0.0", "127.0.0.1") or "." not in host:
                continue
            hosts.add(host)
        return hosts

    @staticmethod
    def listedAs(host: str, blocklist: set):
        """The listed domain that covers a host name (itself or a parent
        domain: a.miner.example is covered by miner.example), or None."""
        labels = host.lower().rstrip('.').split('.')
        for i in range(len(labels) - 1):
            candidate = ".".join(labels[i:])
            if candidate in blocklist:
                return candidate
        return None

    def retrieveBlocklist(self):
        blocklist = self.sf.cacheGet('nocoin', self.opts.get('cacheperiod', 24))
        if blocklist is not None:
            return self.parseBlocklist(blocklist)

        url = self.opts['list']
        res = self.sf.fetchUrl(
            url,
            timeout=self.opts['_fetchtimeout'],
            useragent=self.opts['_useragent'],
        )

        if res['code'] != "200":
            self.error(f"Unexpected HTTP response code {res['code']} from {url}")
            self.errorState = True
            return None

        if not res['content']:
            self.error(f"Received no content from {url}")
            self.errorState = True
            return None

        self.sf.cachePut("nocoin", res['content'])
        return self.parseBlocklist(res['content'])

    def handleEvent(self, event):
        eventName = event.eventType
        eventData = event.data

        self.debug(f"Received event, {eventName}, from {event.module}")

        if self.errorState:
            return

        if eventData in self.results:
            self.debug(f"Skipping {eventData}, already checked.")
            return
        self.results[eventData] = True

        if eventName == "INTERNET_NAME":
            malicious_type = "MALICIOUS_INTERNET_NAME"
            blacklist_type = "BLACKLISTED_INTERNET_NAME"
        elif eventName == "AFFILIATE_INTERNET_NAME":
            if not self.opts.get('checkaffiliates', False):
                return
            malicious_type = "MALICIOUS_AFFILIATE_INTERNET_NAME"
            blacklist_type = "BLACKLISTED_AFFILIATE_INTERNET_NAME"
        elif eventName == "CO_HOSTED_SITE":
            if not self.opts.get('checkcohosts', False):
                return
            malicious_type = "MALICIOUS_COHOST"
            blacklist_type = "BLACKLISTED_COHOST"
        else:
            self.debug(f"Unexpected event type {eventName}, skipping")
            return

        blocklist = self.retrieveBlocklist()
        if not blocklist:
            return

        listed = self.listedAs(eventData, blocklist)
        if not listed:
            return

        text = f"NoCoin [{listed}]\n<SFURL>{self.opts['list']}</SFURL>"

        evt = SpiderFootEvent(malicious_type, text, self.__name__, event)
        self.notifyListeners(evt)

        evt = SpiderFootEvent(blacklist_type, text, self.__name__, event)
        self.notifyListeners(evt)

# End of sfp_nocoin class
