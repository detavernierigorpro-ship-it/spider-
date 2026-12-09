# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_isc
# Purpose:      Check if an IP address is malicious according to SANS ISC.
#
# Author:       steve@binarypool.com
#
# Created:     14/12/2013
# Copyright:   (c) Steve Micallef, 2013
# Licence:     MIT
# -------------------------------------------------------------------------------

import re

from spiderfoot import SpiderFootEvent, SpiderFootPlugin


class sfp_isc(SpiderFootPlugin):

    meta = {
        'name': "Internet Storm Center",
        'summary': "Check if an IP address is malicious according to SANS ISC.",
        'flags': [],
        'useCases': ["Investigate", "Passive"],
        'categories': ["Reputation Systems"],
        'dataSource': {
            'website': "https://isc.sans.edu",
            'model': "FREE_NOAUTH_UNLIMITED",
            'references': [
                "https://isc.sans.edu/api/",
                "https://isc.sans.edu/howto.html",
                "https://isc.sans.edu/honeypot.html",
                "https://isc.sans.edu/glossary.html",
                "https://isc.sans.edu/fightback.html"
            ],
            'favIcon': "https://isc.sans.edu/iscfavicon.ico",
            'logo': "https://isc.sans.edu/images/logos/isc/large.png",
            'description': "The ISC provides a free analysis and warning service to thousands of Internet users "
            "and organizations, and is actively working with Internet Service Providers to "
            "fight back against the most malicious attackers.\n"
            "Thousands of sensors that work with most firewalls, intrusion detection systems, "
            "home broadband devices, and nearly all operating systems are constantly collecting information about "
            "unwanted traffic arriving from the Internet. "
            "These devices feed the DShield database where human volunteers as well as machines pour through "
            "the data looking for abnormal trends and behavior. "
            "The resulting analysis is posted to the ISC's main web page where it can be automatically retrieved "
            "by simple scripts or can be viewed in near real time by any Internet user.",
        }
    }

    opts = {
        'checkaffiliates': True
    }

    optdescs = {
        'checkaffiliates': "Apply checks to affiliates?"
    }

    results = None
    errorState = False

    # The API asks for a way to reach the client in the User-Agent; the
    # project address serves, no personal data.
    USER_AGENT = "SpiderFoot (+https://github.com/smicallef/spiderfoot)"

    # Feeds of https://isc.sans.edu/api/threatfeeds/ that list hostile hosts.
    # The others list neutral hosts (research scanners, Tor, VPN, public
    # resolvers, Mastodon servers, AI crawlers...) or mix sources without
    # telling them apart (rosti lists 1.1.1.1), and are not a sign of malice.
    MALICIOUS_FEEDS = (
        'bebloh', 'ciarmy', 'cryptowall', 'dshieldssh', 'dyreza',
        'emergincompromised', 'emergingthreats', 'forumspam', 'hesperbot',
        'malc0de', 'malwaredomainips', 'malwaretrafficanalysis', 'matsnu',
        'palevoips', 'qakbot', 'ramnit', 'ransomwareips', 'spyeye',
        'symmi', 'talos', 'threatview', 'tinba', 'upatre', 'webiron',
        'webscanner',
    )
    MALICIOUS_FEED_PREFIXES = ('blocklistde', 'openbl_')

    def setup(self, sfc, userOpts=dict()):
        self.sf = sfc
        self.results = self.tempStorage()
        self.errorState = False
        self.opts = dict(self.opts)

        for opt in list(userOpts.keys()):
            self.opts[opt] = userOpts[opt]

    def watchedEvents(self):
        return [
            "IP_ADDRESS",
            "IPV6_ADDRESS",
            "AFFILIATE_IPADDR",
            "AFFILIATE_IPV6_ADDRESS",
        ]

    def producedEvents(self):
        return [
            "BLACKLISTED_IPADDR",
            "BLACKLISTED_AFFILIATE_IPADDR",
            "MALICIOUS_IPADDR",
            "MALICIOUS_AFFILIATE_IPADDR",
        ]

    def query(self, ip):
        if not ip:
            return None

        res = self.sf.fetchUrl(
            f"https://isc.sans.edu/api/ip/{ip}",
            timeout=self.opts['_fetchtimeout'],
            useragent=self.USER_AGENT,
        )

        if res['code'] != "200":
            self.error(f"Unexpected HTTP response code {res['code']} from ISC.")
            self.errorState = True
            return None

        if res['content'] is None:
            self.error("Received no content from ISC")
            self.errorState = True
            return None

        return res['content']

    def maliciousFeeds(self, data):
        """Reasons to call an IP hostile in an ISC answer.

        Since 2026 <attacks> is empty; the threat feeds listing the IP are in
        <threatfeeds>, each one a tag named after the feed.

        Args:
            data (str): XML answer of /api/ip/<ip>

        Returns:
            list: names of the hostile feeds listing the IP, plus "attacks"
            when the honeypots still report attacks from it
        """
        found = list()

        attacks = re.findall(r"<attacks>([0-9]+)</attacks>", data)
        if attacks and int(attacks[0]) > 0:
            found.append("attacks")

        block = re.search(r"<threatfeeds>(.*?)</threatfeeds>", data, re.DOTALL)
        if not block:
            return found

        for feed in re.findall(r"<([a-z0-9_]+)>\s*<lastseen>", block.group(1)):
            if feed in self.MALICIOUS_FEEDS or feed.startswith(self.MALICIOUS_FEED_PREFIXES):
                if feed not in found:
                    found.append(feed)

        return found

    def handleEvent(self, event):
        eventName = event.eventType
        eventData = event.data

        self.debug(f"Received event, {eventName}, from {event.module}")

        if eventData in self.results:
            self.debug(f"Skipping {eventData}, already checked.")
            return

        if self.errorState:
            return

        self.results[eventData] = True

        if eventName in ['IP_ADDRESS', 'IPV6_ADDRESS']:
            malicious_type = 'MALICIOUS_IPADDR'
            blacklist_type = 'BLACKLISTED_IPADDR'
        elif eventName in ['AFFILIATE_IPADDR', 'AFFILIATE_IPV6_ADDRESS']:
            if not self.opts.get('checkaffiliates', False):
                return
            malicious_type = 'MALICIOUS_AFFILIATE_IPADDR'
            blacklist_type = 'BLACKLISTED_AFFILIATE_IPADDR'
        else:
            self.debug(f"Unexpected event type {eventName}, skipping")
            return

        data = self.query(eventData)

        if not data:
            return

        feeds = self.maliciousFeeds(data)

        if not feeds:
            return

        url = f"https://isc.sans.edu/api/ip/{eventData}"
        text = f"Internet Storm Center [{eventData}] ({', '.join(feeds)})\n<SFURL>{url}</SFURL>"

        evt = SpiderFootEvent(malicious_type, text, self.__name__, event)
        self.notifyListeners(evt)

        evt = SpiderFootEvent(blacklist_type, text, self.__name__, event)
        self.notifyListeners(evt)

# End of sfp_isc class
