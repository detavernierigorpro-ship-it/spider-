# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_quad9
# Purpose:      SpiderFoot plug-in for looking up whether hosts are blocked by
#               Quad 9 (9.9.9.9)
#
# Author:      Steve Micallef <steve@binarypool.com>
#
# Created:     04/02/2018
# Copyright:   (c) Steve Micallef 2018
# Licence:     MIT
# -------------------------------------------------------------------------------

import dns.exception
import dns.resolver

from spiderfoot import SpiderFootEvent, SpiderFootPlugin


class sfp_quad9(SpiderFootPlugin):

    meta = {
        'name': "Quad9",
        'summary': "Check if a host would be blocked by Quad9 DNS.",
        'flags': [],
        'useCases': ["Investigate", "Passive"],
        'categories': ["Reputation Systems"],
        'dataSource': {
            'website': "https://quad9.net/",
            'model': "FREE_NOAUTH_UNLIMITED",
            'references': [
                "https://www.quad9.net/faq/",
                "https://support.quad9.net/hc/en-us/categories/360002571772-Configuration",
            ],
            'favIcon': "https://quad9.net/wp-content/uploads/2018/01/favicon-32.png",
            'logo': "https://quad9.net/wp-content/uploads/2017/11/quad9-logo-white@2x.png",
            'description': "Quad9 brings together cyber threat intelligence about malicious domains "
            "from a variety of public and private sources and blocks access "
            "to those malicious domains when your system attempts to contact them.\n"
            "When you use Quad9, attackers and malware cannot leverage the known malicious domains to control your systems, "
            "and their ability to steal your data or cause harm will be hindered. "
            "Quad9 is an effective and easy way to add an additional layer of security to your infrastructure for free.",
        }
    }

    opts = {
    }

    optdescs = {
    }

    results = None

    def setup(self, sfc, userOpts=dict()):
        self.sf = sfc
        self.results = self.tempStorage()

        for opt in list(userOpts.keys()):
            self.opts[opt] = userOpts[opt]

    def watchedEvents(self):
        return [
            "INTERNET_NAME",
            "AFFILIATE_INTERNET_NAME",
            "CO_HOSTED_SITE"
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

    def query(self, qry):
        """Ask Quad9 for a host.

        Quad9 answers NXDOMAIN for a host it blocks. A refusal (REFUSED,
        SERVFAIL), a timeout or any other failure says nothing about the host:
        it is a failure of the module, not a block.

        Args:
            qry (str): host name

        Returns:
            bool: True if Quad9 resolves the host (not blocked),
                  False if Quad9 answers NXDOMAIN (blocked),
                  None if Quad9 could not be asked.
        """
        res = dns.resolver.Resolver(configure=False)
        res.nameservers = ["9.9.9.9"]
        res.lifetime = 10

        try:
            addrs = res.resolve(qry)
            self.debug(f"Addresses returned: {addrs}")
        except dns.resolver.NXDOMAIN:
            self.debug(f"Quad9 returned NXDOMAIN for {qry}")
            return False
        except (dns.resolver.NoAnswer, dns.resolver.YXDOMAIN):
            # The name exists but has no A record (e.g. IPv6 only): not blocked.
            self.debug(f"Quad9 returned no A record for {qry}")
            return True
        except dns.resolver.NoNameservers as e:
            self.error(f"Quad9 refused to answer (REFUSED or SERVFAIL) for {qry}")
            self.debug(f"Quad9 answer for {qry}: {e}")
            return None
        except dns.exception.Timeout:
            self.error(f"Quad9 did not answer in time for {qry}")
            return None
        except Exception as e:
            self.error(f"Unable to query Quad9 for {qry}: {e}")
            return None

        if addrs:
            return True
        return False

    def handleEvent(self, event):
        eventName = event.eventType
        srcModuleName = event.module
        eventData = event.data

        self.debug(f"Received event, {eventName}, from {srcModuleName}")

        if eventData in self.results:
            return

        self.results[eventData] = True

        if eventName == "INTERNET_NAME":
            malicious_type = "MALICIOUS_INTERNET_NAME"
            blacklist_type = "BLACKLISTED_INTERNET_NAME"
        elif eventName == "AFFILIATE_INTERNET_NAME":
            malicious_type = "MALICIOUS_AFFILIATE_INTERNET_NAME"
            blacklist_type = "BLACKLISTED_AFFILIATE_INTERNET_NAME"
        elif eventName == "CO_HOSTED_SITE":
            malicious_type = "MALICIOUS_COHOST"
            blacklist_type = "BLACKLISTED_COHOST"
        else:
            self.debug(f"Unexpected event type {eventName}, skipping")
            return

        # Check that it resolves first, as it becomes a valid
        # malicious host only if NOT resolved by Quad9.
        if not self.sf.resolveHost(eventData) and not self.sf.resolveHost6(eventData):
            return

        found = self.query(eventData)

        # Quad9 could not be asked: no verdict, the failure is in the module status
        if found is None:
            return

        # Host was found, not blocked
        if found:
            return

        evt = SpiderFootEvent(
            blacklist_type,
            f"Quad9 [{eventData}]\n<SFURL>https://quad9.net/result/?url={eventData}</SFURL>",
            self.__name__,
            event
        )
        self.notifyListeners(evt)

        evt = SpiderFootEvent(
            malicious_type,
            f"Quad9 [{eventData}]\n<SFURL>https://quad9.net/result/?url={eventData}</SFURL>",
            self.__name__,
            event
        )
        self.notifyListeners(evt)

# End of sfp_quad9 class
