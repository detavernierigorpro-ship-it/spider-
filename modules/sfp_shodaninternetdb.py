# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_shodaninternetdb
# Purpose:      Open ports, software and known vulnerabilities of an IP address,
#               from Shodan InternetDB (no key, the target is not touched).
#
# Licence:     MIT
# -------------------------------------------------------------------------------

import json

from spiderfoot import SpiderFootEvent, SpiderFootPlugin


class sfp_shodaninternetdb(SpiderFootPlugin):

    meta = {
        'name': "Shodan InternetDB",
        'summary': "Obtain the open ports, software and known vulnerabilities of IP addresses from Shodan InternetDB, without a key and without touching the target.",
        'flags': [],
        'useCases': ["Footprint", "Investigate", "Passive"],
        'categories': ["Search Engines"],
        'dataSource': {
            'website': "https://internetdb.shodan.io/",
            'model': "FREE_NOAUTH_UNLIMITED",
            'references': [
                "https://internetdb.shodan.io/docs"
            ],
            'favIcon': "https://www.shodan.io/static/img/favicon.png",
            'logo': "https://static.shodan.io/developer/img/logo.png",
            'description': "InternetDB is a free summary of what Shodan saw on an IP address during its last scans of the Internet: "
            "open ports, software (CPE), tags and known vulnerabilities (CVE). "
            "It needs no key and is meant for non-commercial use. The data can be up to a week old.",
        }
    }

    opts = {
        'api': "https://internetdb.shodan.io",
        'cvedetails': True,
    }

    optdescs = {
        'api': "Address of the InternetDB API.",
        'cvedetails': "Look up the score of each vulnerability (CVE) to sort it by severity? Slower when an address has many.",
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

    def watchedEvents(self):
        return ["IP_ADDRESS", "IPV6_ADDRESS"]

    def producedEvents(self):
        return [
            "TCP_PORT_OPEN",
            "SOFTWARE_USED",
            "OPERATING_SYSTEM",
            "INTERNET_NAME",
            "RAW_RIR_DATA",
            "VULNERABILITY_CVE_CRITICAL",
            "VULNERABILITY_CVE_HIGH",
            "VULNERABILITY_CVE_MEDIUM",
            "VULNERABILITY_CVE_LOW",
            "VULNERABILITY_GENERAL",
        ]

    def query(self, ip: str) -> dict:
        """InternetDB record of an IP address, {} when Shodan knows nothing, None on failure."""
        url = self.opts['api'].rstrip('/') + '/' + ip
        res = self.sf.fetchUrl(url, timeout=self.opts['_fetchtimeout'], useragent=self.opts['_useragent'],
                               expectedCodes=[404])

        # 404 = "No information available": Shodan has seen nothing on this address
        if res['code'] == "404":
            return {}

        if res['code'] != "200" or not res['content']:
            self.error(f"Unable to query InternetDB for {ip} (HTTP {res['code']})")
            if res['code'] == "429":
                self.errorState = True
            return None

        try:
            data = json.loads(res['content'])
        except (ValueError, TypeError):
            self.error(f"Invalid answer from InternetDB for {ip}")
            return None

        return data if isinstance(data, dict) else None

    @staticmethod
    def cpeText(cpe: str) -> str:
        """'cpe:/a:apache:http_server:2.4.7' -> 'apache http_server 2.4.7'."""
        parts = cpe.split(':')
        if len(parts) < 4 or parts[0] != 'cpe':
            return cpe
        return ' '.join(p for p in parts[2:] if p)

    def handleEvent(self, event):
        eventName = event.eventType
        eventData = event.data

        self.debug(f"Received event, {eventName}, from {event.module}")

        if self.errorState:
            return

        if eventData in self.results:
            return
        self.results[eventData] = True

        # InternetDB answers for private addresses too (data of other networks)
        if not self.sf.isPublicIpAddress(eventData):
            self.debug(f"Skipping non-public address {eventData}")
            return

        data = self.query(eventData)
        if not data:
            return

        raw = SpiderFootEvent("RAW_RIR_DATA", json.dumps(data, ensure_ascii=False), self.__name__, event)
        self.notifyListeners(raw)

        for port in data.get('ports') or []:
            evt = SpiderFootEvent("TCP_PORT_OPEN", f"{eventData}:{port}", self.__name__, event)
            self.notifyListeners(evt)

        for cpe in data.get('cpes') or []:
            etype = "OPERATING_SYSTEM" if cpe.startswith('cpe:/o:') else "SOFTWARE_USED"
            evt = SpiderFootEvent(etype, self.cpeText(cpe), self.__name__, event)
            self.notifyListeners(evt)

        # Only the names of the target: the others are often old or unrelated
        for host in data.get('hostnames') or []:
            host = host.lower().rstrip('.')
            if host == eventData or not self.getTarget().matches(host, includeChildren=True, includeParents=True):
                continue
            evt = SpiderFootEvent("INTERNET_NAME", host, self.__name__, event)
            self.notifyListeners(evt)

        for cve in data.get('vulns') or []:
            if self.checkForStop():
                return
            if self.opts['cvedetails']:
                etype, text = self.sf.cveInfo(cve)
            else:
                etype, text = "VULNERABILITY_GENERAL", f"{cve}\n<SFURL>https://nvd.nist.gov/vuln/detail/{cve}</SFURL>"
            evt = SpiderFootEvent(etype, text, self.__name__, event)
            self.notifyListeners(evt)

# End of sfp_shodaninternetdb class
