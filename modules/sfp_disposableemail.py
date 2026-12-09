# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_disposableemail
# Purpose:      Check whether an e-mail address comes from a disposable e-mail
#               service, with the free disposable-email-domains list.
#
# Licence:     MIT
# -------------------------------------------------------------------------------

from spiderfoot import SpiderFootEvent, SpiderFootPlugin


class sfp_disposableemail(SpiderFootPlugin):

    meta = {
        'name': "Disposable E-mail Domains",
        'summary': "Check whether an e-mail address comes from a disposable e-mail service, with the free disposable-email-domains list read locally.",
        'flags': [],
        'useCases': ["Footprint", "Investigate", "Passive"],
        'categories': ["Reputation Systems"],
        'dataSource': {
            'website': "https://github.com/disposable-email-domains/disposable-email-domains",
            'model': "FREE_NOAUTH_UNLIMITED",
            'references': [
                "https://github.com/disposable-email-domains/disposable-email-domains/blob/main/README.md"
            ],
            'favIcon': "https://github.githubassets.com/favicons/favicon.png",
            'logo': "https://github.githubassets.com/images/modules/logos_page/GitHub-Mark.png",
            'description': "A free list (public domain, CC0) of the domains used by disposable and temporary e-mail services "
            "(Mailinator, YOPmail, 10 Minute Mail...), kept up to date by its community. "
            "The list is downloaded once and the addresses are checked locally: nothing is sent to a third party.",
        }
    }

    opts = {
        'list': "https://raw.githubusercontent.com/disposable-email-domains/disposable-email-domains/main/disposable_email_blocklist.conf",
        'cacheperiod': 24,
    }

    optdescs = {
        'list': "Address of the list of disposable e-mail domains (one domain per line).",
        'cacheperiod': "Hours to cache list data before re-fetching.",
    }

    results = None
    errorState = False
    domains = None

    def setup(self, sfc, userOpts=dict()):
        self.sf = sfc
        self.results = self.tempStorage()
        self.errorState = False
        self.domains = None
        # own copy: the class-level defaults stay untouched
        self.opts = dict(self.opts)

        for opt in list(userOpts.keys()):
            self.opts[opt] = userOpts[opt]

    def watchedEvents(self):
        return ["EMAILADDR", "AFFILIATE_EMAILADDR"]

    def producedEvents(self):
        return ["EMAILADDR_DISPOSABLE"]

    def loadList(self) -> set:
        """The disposable domains, from the cache or downloaded; None on failure."""
        if self.domains is not None:
            return self.domains

        url = self.opts['list']
        cacheKey = "sfdisposable_" + url.rsplit('/', 1)[-1]
        content = self.sf.cacheGet(cacheKey, self.opts.get('cacheperiod', 0))

        if content is None:
            res = self.sf.fetchUrl(url, timeout=self.opts['_fetchtimeout'], useragent=self.opts['_useragent'])
            if res['code'] != "200" or not res['content']:
                self.error(f"Unable to fetch {url} (HTTP {res['code']})")
                self.errorState = True
                return None
            content = res['content']
            self.sf.cachePut(cacheKey, content)

        domains = set()
        for line in content.splitlines():
            line = line.split('#', 1)[0].strip().lower()
            if line:
                domains.add(line)
        self.domains = domains
        self.debug(f"{len(domains)} disposable e-mail domains loaded")
        return domains

    def disposableDomain(self, email: str) -> str:
        """The listed domain of the address (its own or a parent one), or None."""
        domains = self.loadList()
        if not domains or '@' not in email:
            return None

        domain = email.rsplit('@', 1)[1].strip().lower().rstrip('.')
        parts = domain.split('.')
        # mail.mailinator.com is as disposable as mailinator.com
        for i in range(len(parts) - 1):
            candidate = '.'.join(parts[i:])
            if candidate in domains:
                return candidate
        return None

    def handleEvent(self, event):
        eventName = event.eventType
        eventData = event.data

        self.debug(f"Received event, {eventName}, from {event.module}")

        if self.errorState:
            return

        email = eventData.lower()
        if email in self.results:
            return
        self.results[email] = True

        domain = self.disposableDomain(email)
        if not domain:
            return

        self.info(f"{eventData} is a disposable address ({domain})")
        evt = SpiderFootEvent("EMAILADDR_DISPOSABLE", eventData, self.__name__, event)
        self.notifyListeners(evt)

# End of sfp_disposableemail class
