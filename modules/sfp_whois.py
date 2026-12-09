# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_whois
# Purpose:      SpiderFoot plug-in for searching Whois servers for domain names
#               and netblocks identified.
#
# Author:      Steve Micallef <steve@binarypool.com>
#
# Created:     06/04/2015
# Copyright:   (c) Steve Micallef 2012
# Licence:     MIT
# -------------------------------------------------------------------------------

import json

import ipwhois
import netaddr
import whois

from spiderfoot import SpiderFootEvent, SpiderFootPlugin


class sfp_whois(SpiderFootPlugin):

    meta = {
        'name': "Whois",
        'summary': "Perform an RDAP look-up (WHOIS as a fallback) on domain names and owned netblocks.",
        'flags': [],
        'useCases': ["Footprint", "Investigate", "Passive"],
        'categories': ["Public Registries"]
    }

    # Default options
    opts = {
        "rdap_bootstrap": "https://data.iana.org/rdap/dns.json",
        "rdap_bootstrap_cache": 72,
        "whois_fallback": True,
    }

    # Option descriptions
    optdescs = {
        "rdap_bootstrap": "IANA list of the RDAP servers of each domain extension.",
        "rdap_bootstrap_cache": "Hours to keep the RDAP server list in cache.",
        "whois_fallback": "Fall back to WHOIS (port 43) when the domain extension has no RDAP server or RDAP fails?",
    }

    rdapServers = None

    results = None

    def setup(self, sfc, userOpts=dict()):
        self.sf = sfc
        self.results = self.tempStorage()
        self.rdapServers = None
        # own copy: the class-level defaults stay untouched
        self.opts = dict(self.opts)

        for opt in list(userOpts.keys()):
            self.opts[opt] = userOpts[opt]

    # What events is this module interested in for input
    def watchedEvents(self):
        return ["DOMAIN_NAME", "DOMAIN_NAME_PARENT", "NETBLOCK_OWNER", "NETBLOCKV6_OWNER",
                "CO_HOSTED_SITE_DOMAIN", "AFFILIATE_DOMAIN_NAME", "SIMILARDOMAIN"]

    # What events this module produces
    # This is to support the end user in selecting modules based on events
    # produced.
    def producedEvents(self):
        return ["DOMAIN_WHOIS", "NETBLOCK_WHOIS", "DOMAIN_REGISTRAR",
                "CO_HOSTED_SITE_DOMAIN_WHOIS", "AFFILIATE_DOMAIN_WHOIS",
                "SIMILARDOMAIN_WHOIS"]

    # Handle events sent to this module
    def handleEvent(self, event):
        eventName = event.eventType
        srcModuleName = event.module
        eventData = event.data

        if eventData in self.results:
            return

        self.results[eventData] = True

        self.debug(f"Received event, {eventName}, from {srcModuleName}")

        if eventName.startswith("DOMAIN_NAME"):
            typ = "DOMAIN_WHOIS"
        elif eventName.startswith("NETBLOCK"):
            typ = "NETBLOCK_WHOIS"
        elif eventName.startswith("AFFILIATE_DOMAIN_NAME"):
            typ = "AFFILIATE_DOMAIN_WHOIS"
        elif eventName.startswith("CO_HOSTED_SITE_DOMAIN"):
            typ = "CO_HOSTED_SITE_DOMAIN_WHOIS"
        elif eventName == "SIMILARDOMAIN":
            typ = "SIMILARDOMAIN_WHOIS"
        else:
            self.error(f"Invalid event type: {eventName}")
            return

        data = None
        registrar = None

        if eventName in ["NETBLOCK_OWNER", "NETBLOCKV6_OWNER"]:
            try:
                netblock = netaddr.IPNetwork(eventData)
            except Exception as e:
                self.error(f"Invalid netblock {eventData}: {e}")
                return

            ip = netblock[0]
            self.debug(f"Sending RDAP query for IP address: {ip}")

            try:
                # TODO: this should use the configured proxy
                r = ipwhois.IPWhois(ip)
                data = str(r.lookup_rdap(depth=1))
            except Exception as e:
                self.error(f"Unable to perform WHOIS query on {ip}: {e}")
        else:
            rdap = self.queryRdapDomain(eventData)
            if rdap is not None:
                data = self.rdapToText(rdap, eventData)
                registrar = self.rdapRegistrar(rdap)
                # Thin registries (.com, .net): the contacts are at the registrar's RDAP server
                related = self.queryRdapRelated(rdap)
                if related is not None:
                    data += "\n\n" + self.rdapToText(related, eventData).replace("Source: RDAP", "Source: RDAP (registrar)")
            elif self.opts["whois_fallback"]:
                self.debug(f"Sending WHOIS query for domain: {eventData}")
                try:
                    whoisdata = whois.whois(eventData)
                    data = str(whoisdata.text)
                    registrar = whoisdata.get('registrar')
                except Exception as e:
                    self.error(f"Unable to perform WHOIS query on {eventData}: {e}")
                    return

                # This is likely to be an error about being throttled rather than real data
                if data and len(str(data)) < 250:
                    self.error(f"WHOIS data ({len(data)} bytes) is smaller than 250 bytes. Throttling from WHOIS server is probably happening. Ignoring response.")
                    return

        if not data:
            self.error(f"No WHOIS record for {eventData}")
            return

        rawevt = SpiderFootEvent(typ, data, self.__name__, event)
        self.notifyListeners(rawevt)

        if eventName.startswith("DOMAIN_NAME") and registrar:
            if isinstance(registrar, list):
                registrar = registrar[0]
            evt = SpiderFootEvent("DOMAIN_REGISTRAR", str(registrar), self.__name__, event)
            self.notifyListeners(evt)

    def rdapServerFor(self, domain: str) -> str:
        """RDAP base URL for the extension of a domain, from the IANA bootstrap list.

        Args:
            domain (str): domain name

        Returns:
            str: base URL ending with "/", or None if the extension has no RDAP server
        """
        if self.rdapServers is None:
            self.rdapServers = dict()
            content = self.sf.cacheGet("rdap_bootstrap_dns", self.opts["rdap_bootstrap_cache"])
            if not content:
                res = self.sf.fetchUrl(self.opts["rdap_bootstrap"], timeout=self.opts["_fetchtimeout"],
                                       useragent=self.opts["_useragent"])
                if res["code"] != "200" or not res["content"]:
                    self.error("Unable to fetch the IANA list of RDAP servers.")
                    return None
                content = res["content"]
                self.sf.cachePut("rdap_bootstrap_dns", content)

            try:
                bootstrap = json.loads(content)
                for tlds, servers in bootstrap.get("services", []):
                    if not servers:
                        continue
                    base = servers[0] if servers[0].endswith("/") else servers[0] + "/"
                    for tld in tlds:
                        self.rdapServers[tld.lower()] = base
            except (ValueError, TypeError) as e:
                self.error(f"Invalid IANA list of RDAP servers: {e}")
                return None

        tld = domain.lower().rstrip(".").split(".")[-1]
        return self.rdapServers.get(tld)

    def queryRdapDomain(self, domain: str) -> dict:
        """RDAP answer for a domain.

        Args:
            domain (str): domain name

        Returns:
            dict: RDAP domain object, or None (no RDAP server, unknown domain, failure)
        """
        base = self.rdapServerFor(domain)
        if not base:
            self.debug(f"No RDAP server for {domain}")
            return None

        self.debug(f"Sending RDAP query for domain: {domain}")
        res = self.sf.fetchUrl(f"{base}domain/{domain.lower().rstrip('.')}",
                               timeout=self.opts["_fetchtimeout"],
                               useragent=self.opts["_useragent"],
                               headers={"Accept": "application/rdap+json, application/json"})

        if res["code"] == "404":
            self.debug(f"RDAP server knows no domain {domain}")
            return None

        if res["code"] != "200" or not res["content"]:
            self.debug(f"RDAP query failed for {domain} (HTTP {res['code']})")
            return None

        try:
            data = json.loads(res["content"])
        except (ValueError, TypeError):
            self.debug(f"Invalid RDAP answer for {domain}")
            return None

        if not isinstance(data, dict) or data.get("objectClassName") != "domain":
            return None

        return data

    def queryRdapRelated(self, rdap: dict) -> dict:
        """The registrar's RDAP answer a registry answer points to (link rel="related"), or None."""
        for link in rdap.get("links") or []:
            if not isinstance(link, dict) or link.get("rel") != "related":
                continue
            href = link.get("href")
            if not href or "/domain/" not in href.lower():
                continue
            if link.get("type") and "json" not in link["type"]:
                continue

            res = self.sf.fetchUrl(href, timeout=self.opts["_fetchtimeout"],
                                   useragent=self.opts["_useragent"],
                                   headers={"Accept": "application/rdap+json, application/json"})
            if res["code"] != "200" or not res["content"]:
                self.debug(f"Registrar RDAP query failed: {href} (HTTP {res['code']})")
                return None
            try:
                data = json.loads(res["content"])
            except (ValueError, TypeError):
                return None
            if isinstance(data, dict) and data.get("objectClassName") == "domain":
                return data
            return None
        return None

    @staticmethod
    def vcardFields(entity: dict) -> dict:
        """Name, organisation, e-mails, phones and address of an RDAP entity's vCard."""
        fields = {"fn": None, "org": None, "email": [], "tel": [], "adr": None}
        vcard = entity.get("vcardArray")
        if not isinstance(vcard, list) or len(vcard) < 2 or not isinstance(vcard[1], list):
            return fields

        for prop in vcard[1]:
            if not isinstance(prop, list) or len(prop) < 4:
                continue
            name, params, value = prop[0], prop[1], prop[3:]
            first = value[0] if value else None
            if name == "fn" and first:
                fields["fn"] = str(first)
            elif name == "org" and first:
                fields["org"] = str(first if not isinstance(first, list) else " ".join(map(str, first)))
            elif name == "email" and first:
                fields["email"].append(str(first))
            elif name == "tel" and first:
                fields["tel"].append(str(first).replace("tel:", ""))
            elif name == "adr":
                label = params.get("label") if isinstance(params, dict) else None
                if label:
                    fields["adr"] = " ".join(str(label).split())
                elif isinstance(first, list):
                    parts = [p for p in first if p and not isinstance(p, list)]
                    parts += [" ".join(p) for p in first if isinstance(p, list) and p]
                    if parts:
                        fields["adr"] = ", ".join(map(str, parts))
        return fields

    def rdapEntities(self, rdap: dict) -> list:
        """All entities of an RDAP answer, nested ones included, as (roles, entity)."""
        found = list()

        def walk(entities):
            for entity in entities or []:
                if not isinstance(entity, dict):
                    continue
                found.append((entity.get("roles") or [], entity))
                walk(entity.get("entities"))

        walk(rdap.get("entities"))
        return found

    def rdapRegistrar(self, rdap: dict) -> str:
        """Name of the registrar in an RDAP answer, or None."""
        for roles, entity in self.rdapEntities(rdap):
            if "registrar" in roles:
                fields = self.vcardFields(entity)
                return fields["fn"] or fields["org"] or entity.get("handle")
        return None

    def rdapToText(self, rdap: dict, domain: str) -> str:
        """RDAP answer as WHOIS-like text lines, readable and parsed by the other modules."""
        lines = [f"Domain Name: {rdap.get('ldhName') or domain}"]

        if rdap.get("handle"):
            lines.append(f"Registry Domain ID: {rdap['handle']}")

        for ev in rdap.get("events") or []:
            action, date = ev.get("eventAction"), ev.get("eventDate")
            if not action or not date or action == "last update of RDAP database":
                continue
            label = {
                "registration": "Creation Date",
                "expiration": "Registry Expiry Date",
                "last changed": "Updated Date",
            }.get(action, action.capitalize())
            lines.append(f"{label}: {date}")

        for status in rdap.get("status") or []:
            lines.append(f"Domain Status: {status}")

        for ns in rdap.get("nameservers") or []:
            if isinstance(ns, dict) and ns.get("ldhName"):
                lines.append(f"Name Server: {ns['ldhName']}")

        for roles, entity in self.rdapEntities(rdap):
            fields = self.vcardFields(entity)
            for role in roles:
                title = {
                    "registrar": "Registrar",
                    "registrant": "Registrant",
                    "administrative": "Admin",
                    "technical": "Tech",
                    "abuse": "Abuse",
                    "billing": "Billing",
                }.get(role, role.capitalize())
                if role == "registrar":
                    if fields["fn"] or fields["org"]:
                        lines.append(f"Registrar: {fields['fn'] or fields['org']}")
                    for pid in entity.get("publicIds") or []:
                        if pid.get("identifier"):
                            lines.append(f"Registrar {pid.get('type', 'ID')}: {pid['identifier']}")
                else:
                    if fields["fn"]:
                        lines.append(f"{title} Name: {fields['fn']}")
                    if fields["org"]:
                        lines.append(f"{title} Organization: {fields['org']}")
                    if fields["adr"]:
                        lines.append(f"{title} Address: {fields['adr']}")
                for email in fields["email"]:
                    lines.append(f"{title} Email: {email}")
                for tel in fields["tel"]:
                    lines.append(f"{title} Phone: {tel}")

        for link in rdap.get("links") or []:
            if isinstance(link, dict) and link.get("rel") == "self" and link.get("href"):
                lines.append(f"RDAP URL: {link['href']}")
                break

        lines.append("Source: RDAP")
        return "\n".join(lines)

# End of sfp_whois class
