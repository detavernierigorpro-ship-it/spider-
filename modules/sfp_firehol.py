# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_firehol
# Purpose:      Check if an IP address or netblock is in the FireHOL level 1
#               blocklist (botnet servers, attackers, hijacked networks).
#
# Licence:     MIT
# -------------------------------------------------------------------------------

from netaddr import IPNetwork, IPSet

from spiderfoot import SpiderFootEvent, SpiderFootPlugin


class sfp_firehol(SpiderFootPlugin):

    meta = {
        'name': "FireHOL",
        'summary': "Check if a netblock or IP address is in the FireHOL level 1 blocklist (botnet control servers, attackers, hijacked networks).",
        'flags': [],
        'useCases': ["Investigate", "Passive"],
        'categories': ["Reputation Systems"],
        'dataSource': {
            'website': "https://iplists.firehol.org/",
            'model': "FREE_NOAUTH_UNLIMITED",
            'references': [
                "https://iplists.firehol.org/?ipset=firehol_level1",
                "https://github.com/firehol/blocklist-ipsets"
            ],
            'favIcon': "https://iplists.firehol.org/favicon.ico",
            'logo': "https://iplists.firehol.org/firehol-logo.png",
            'description': "FireHOL gathers public IP blocklists and merges them. "
            "Its level 1 list is the one meant to be blocked everywhere with almost no false positive: "
            "it brings together DShield, Feodo Tracker (botnet control servers), Spamhaus DROP and EDROP (hijacked networks) "
            "and the full bogons (addresses that should never be seen on the Internet).",
        }
    }

    opts = {
        'list': "https://iplists.firehol.org/files/firehol_level1.netset",
        'checkaffiliates': True,
        'cacheperiod': 18,
        'checknetblocks': True,
        'checksubnets': True
    }

    optdescs = {
        'list': "Address of the FireHOL list to read (netset format: one address or range per line).",
        'checkaffiliates': "Apply checks to affiliate IP addresses?",
        'cacheperiod': "Hours to cache list data before re-fetching.",
        'checknetblocks': "Report if any malicious IPs are found within owned netblocks?",
        'checksubnets': "Check if any malicious IPs are found within the same subnet of the target?"
    }

    results = None
    errorState = False
    blocklist = None

    def setup(self, sfc, userOpts=dict()):
        self.sf = sfc
        self.results = self.tempStorage()
        self.errorState = False
        self.blocklist = None
        # own copy: the class-level defaults stay untouched
        self.opts = dict(self.opts)

        for opt in list(userOpts.keys()):
            self.opts[opt] = userOpts[opt]

    def watchedEvents(self):
        return [
            'IP_ADDRESS',
            'AFFILIATE_IPADDR',
            'NETBLOCK_OWNER',
            'NETBLOCK_MEMBER',
        ]

    def producedEvents(self):
        return [
            "BLACKLISTED_IPADDR",
            "BLACKLISTED_AFFILIATE_IPADDR",
            "BLACKLISTED_SUBNET",
            "BLACKLISTED_NETBLOCK",
            "MALICIOUS_IPADDR",
            "MALICIOUS_AFFILIATE_IPADDR",
            "MALICIOUS_NETBLOCK",
            "MALICIOUS_SUBNET",
        ]

    @staticmethod
    def parseList(content: str) -> IPSet:
        """Addresses and ranges of a netset file (comments start with #)."""
        networks = list()
        for line in content.splitlines():
            line = line.split('#', 1)[0].strip()
            if not line:
                continue
            try:
                networks.append(IPNetwork(line))
            except Exception:
                continue
        return IPSet(networks)

    def loadList(self) -> IPSet:
        """The blocklist, from the cache or downloaded; None on failure."""
        if self.blocklist is not None:
            return self.blocklist

        url = self.opts['list']
        cacheKey = "sfmal_firehol_" + url.rsplit('/', 1)[-1]
        content = self.sf.cacheGet(cacheKey, self.opts.get('cacheperiod', 0))

        if content is None:
            res = self.sf.fetchUrl(url, timeout=self.opts['_fetchtimeout'], useragent=self.opts['_useragent'])
            if res['code'] != "200" or not res['content']:
                self.error(f"Unable to fetch {url} (HTTP {res['code']})")
                self.errorState = True
                return None
            content = res['content']
            self.sf.cachePut(cacheKey, content)

        self.blocklist = self.parseList(content)
        self.debug(f"FireHOL list loaded: {self.blocklist.size} addresses")
        return self.blocklist

    def query(self, qry: str):
        """The listed ranges that contain or overlap qry (an IP or a netblock)."""
        blocklist = self.loadList()
        if blocklist is None:
            return None

        try:
            wanted = IPSet([IPNetwork(qry)])
        except Exception:
            self.debug(f"Not an address or a netblock: {qry}")
            return None

        common = blocklist & wanted
        if not common:
            return None

        # The listed range of an address, or what a netblock shares with the list
        found = [str(c) for c in common.iter_cidrs()]
        if '/' not in qry:
            found = [str(r) for r in blocklist.iter_cidrs() if IPNetwork(qry) in r][:1] or found
        return found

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

        if eventName == 'IP_ADDRESS':
            malicious_type = "MALICIOUS_IPADDR"
            blacklist_type = "BLACKLISTED_IPADDR"
        elif eventName == 'AFFILIATE_IPADDR':
            if not self.opts.get('checkaffiliates', False):
                return
            malicious_type = "MALICIOUS_AFFILIATE_IPADDR"
            blacklist_type = "BLACKLISTED_AFFILIATE_IPADDR"
        elif eventName == 'NETBLOCK_OWNER':
            if not self.opts.get('checknetblocks', False):
                return
            malicious_type = "MALICIOUS_NETBLOCK"
            blacklist_type = "BLACKLISTED_NETBLOCK"
        elif eventName == 'NETBLOCK_MEMBER':
            if not self.opts.get('checksubnets', False):
                return
            malicious_type = "MALICIOUS_SUBNET"
            blacklist_type = "BLACKLISTED_SUBNET"
        else:
            return

        # Private and reserved addresses are in the bogons of the list: not a finding
        if '/' not in eventData and not self.sf.isPublicIpAddress(eventData):
            return

        found = self.query(eventData)
        if not found:
            return

        ranges = ", ".join(found[:5]) + (f" (+{len(found) - 5})" if len(found) > 5 else "")
        text = f"FireHOL level 1 [{eventData}] in {ranges}\n<SFURL>https://iplists.firehol.org/?ipset=firehol_level1</SFURL>"

        evt = SpiderFootEvent(malicious_type, text, self.__name__, event)
        self.notifyListeners(evt)

        evt = SpiderFootEvent(blacklist_type, text, self.__name__, event)
        self.notifyListeners(evt)

# End of sfp_firehol class
