# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_wikidata
# Purpose:      Company card from Wikidata (headquarters, creation date, parent
#               company, LEI...), found by official website or by name.
#
# Licence:     MIT
# -------------------------------------------------------------------------------

import json
import urllib.parse

from spiderfoot import SpiderFootEvent, SpiderFootPlugin


class sfp_wikidata(SpiderFootPlugin):

    meta = {
        'name': "Wikidata",
        'summary': "Obtain the card of the company behind a domain from Wikidata: headquarters, creation date, parent company, subsidiaries, managers, LEI.",
        'flags': [],
        'useCases': ["Footprint", "Investigate", "Passive"],
        'categories': ["Public Registries"],
        'dataSource': {
            'website': "https://www.wikidata.org/",
            'model': "FREE_NOAUTH_UNLIMITED",
            'references': [
                "https://www.wikidata.org/wiki/Wikidata:Data_access",
                "https://query.wikidata.org/",
                "https://www.wikidata.org/wiki/Property:P856"
            ],
            'favIcon': "https://www.wikidata.org/static/favicon/wikidata.ico",
            'logo': "https://www.wikidata.org/static/images/project-logos/wikidatawiki.png",
            'description': "Wikidata is the free knowledge base of the Wikimedia projects, edited by its community. "
            "It describes many companies and organisations: official website, headquarters, creation date, "
            "parent company, subsidiaries, managers, country, sector, and identifiers such as the LEI or the French SIREN.",
        }
    }

    opts = {
        'language': "fr",
        'searchnames': True,
        'maxcandidates': 7,
        'maxaffiliates': 10,
    }

    optdescs = {
        'language': "Language of the names and descriptions read from Wikidata (English is used when missing).",
        'searchnames': "Also search the company names found? A company is kept only if its official website is a domain of the target.",
        'maxcandidates': "Number of Wikidata entries checked for each company name searched.",
        'maxaffiliates': "Maximum number of subsidiaries reported for each company.",
    }

    # Wikimedia asks for an identity that describes the client
    USER_AGENT = "SpiderFoot/4.0 (https://github.com/smicallef/spiderfoot)"
    API = "https://www.wikidata.org/w/api.php"
    SPARQL = "https://query.wikidata.org/sparql"

    # property: label of the field in the card
    ITEM_FIELDS = {
        'P31': "Type",
        'P159': "Headquarters",
        'P17': "Country",
        'P452': "Industry",
        'P749': "Parent organisation",
        'P127': "Owned by",
        'P169': "Chief executive",
        'P488': "Chairperson",
        'P112': "Founded by",
        'P355': "Subsidiaries",
    }
    STRING_FIELDS = {
        'P1278': "LEI",
        'P1616': "SIREN",
        'P946': "ISIN",
        'P6375': "Street address",
        'P856': "Official website",
    }

    results = None
    errorState = False
    domains = None
    people = None

    def setup(self, sfc, userOpts=dict()):
        self.sf = sfc
        self.results = self.tempStorage()
        self.errorState = False
        self.domains = set()
        self.people = set()
        # own copy: the class-level defaults stay untouched
        self.opts = dict(self.opts)

        for opt in list(userOpts.keys()):
            self.opts[opt] = userOpts[opt]

    def watchedEvents(self):
        return ["DOMAIN_NAME", "COMPANY_NAME"]

    def producedEvents(self):
        return [
            "COMPANY_NAME",
            "AFFILIATE_COMPANY_NAME",
            "DESCRIPTION_ABSTRACT",
            "LEI",
            "PHYSICAL_ADDRESS",
            "COUNTRY_NAME",
            "HUMAN_NAME",
            "RAW_RIR_DATA",
        ]

    def get(self, url: str):
        """JSON answer of a Wikidata address, or None on failure."""
        res = self.sf.fetchUrl(url, timeout=max(30, self.opts['_fetchtimeout']), useragent=self.USER_AGENT)

        if res['code'] != "200" or not res['content']:
            self.error(f"Unable to query Wikidata (HTTP {res['code']})")
            if res['code'] in ("403", "429"):
                self.errorState = True
            return None

        try:
            return json.loads(res['content'])
        except (ValueError, TypeError):
            self.error("Invalid answer from Wikidata")
            return None

    def languages(self) -> str:
        lang = (self.opts['language'] or "en").strip()
        return lang if lang == "en" else f"{lang}|en"

    # Paths often written after the domain (a site per language)
    SITE_PATHS = ("", "/", "/en/", "/fr/", "/de/", "/es/", "/it/", "/nl/", "/en-us/", "/en-gb/", "/fr-fr/", "/en/home", "/fr/home")

    @classmethod
    def siteVariants(cls, domain: str) -> list:
        """The ways an official website is usually written in Wikidata."""
        variants = list()
        for scheme in ("https", "http"):
            for host in (domain, "www." + domain):
                for path in cls.SITE_PATHS:
                    variants.append(f"{scheme}://{host}{path}")
        return variants

    def entitiesByWebsite(self, domain: str) -> list:
        """Wikidata entries whose official website is the domain."""
        values = " ".join(f"<{v}>" for v in self.siteVariants(domain))
        query = "SELECT DISTINCT ?o WHERE { VALUES ?site { %s } ?o wdt:P856 ?site . } LIMIT 20" % values
        data = self.get(self.SPARQL + "?" + urllib.parse.urlencode({'format': "json", 'query': query}))
        if not data:
            return []

        ids = list()
        for row in data.get('results', {}).get('bindings', []):
            qid = row.get('o', {}).get('value', '').rsplit('/', 1)[-1]
            if qid.startswith('Q') and qid not in ids:
                ids.append(qid)
        return ids

    def entitiesByName(self, name: str) -> list:
        """Wikidata entries named like the company."""
        params = {
            'action': "wbsearchentities", 'format': "json", 'type': "item",
            'search': name, 'language': self.opts['language'] or "en", 'uselang': self.opts['language'] or "en",
            'limit': int(self.opts['maxcandidates']),
        }
        data = self.get(self.API + "?" + urllib.parse.urlencode(params))
        if not data:
            return []
        return [r['id'] for r in data.get('search', []) if r.get('id', '').startswith('Q')]

    def entities(self, ids: list, props: str = "labels|descriptions|claims") -> dict:
        """Wikidata entries by id (50 at most per call)."""
        found = dict()
        for i in range(0, len(ids), 50):
            params = {
                'action': "wbgetentities", 'format': "json", 'ids': "|".join(ids[i:i + 50]),
                'props': props, 'languages': self.languages(),
            }
            data = self.get(self.API + "?" + urllib.parse.urlencode(params))
            if not data:
                break
            found.update(data.get('entities') or {})
        return found

    def label(self, entity: dict) -> str:
        for lang in self.languages().split('|'):
            value = (entity.get('labels') or {}).get(lang, {}).get('value')
            if value:
                return value
        return entity.get('id', '')

    def description(self, entity: dict) -> str:
        for lang in self.languages().split('|'):
            value = (entity.get('descriptions') or {}).get(lang, {}).get('value')
            if value:
                return value
        return ''

    @staticmethod
    def values(entity: dict, prop: str) -> list:
        """Current values of a property: preferred ones if any, deprecated ones
        left out, and the ones with an end date (P582) left out when others have none."""
        claims = [c for c in (entity.get('claims') or {}).get(prop, []) if c.get('rank') != 'deprecated']
        if any(c.get('rank') == 'preferred' for c in claims):
            claims = [c for c in claims if c.get('rank') == 'preferred']
        current = [c for c in claims if 'P582' not in (c.get('qualifiers') or {})]
        if current:
            claims = current

        out = list()
        for claim in claims:
            value = claim.get('mainsnak', {}).get('datavalue', {}).get('value')
            if value is None:
                continue
            if isinstance(value, dict) and 'id' in value:
                value = value['id']
            elif isinstance(value, dict) and 'time' in value:
                # +1989-01-26T00:00:00Z, precision 9 = year, 10 = month, 11 = day
                precision = value.get('precision', 11)
                date = value['time'].lstrip('+').split('T')[0]
                value = date[:4] if precision <= 9 else date[:7] if precision == 10 else date
            elif isinstance(value, dict) and 'amount' in value:
                value = value['amount'].lstrip('+')
            elif not isinstance(value, str):
                continue
            if value not in out:
                out.append(value)
        return out

    def websiteHosts(self, entity: dict) -> list:
        hosts = list()
        for site in self.values(entity, 'P856'):
            host = (urllib.parse.urlparse(site).hostname or '').lower()
            if host.startswith('www.'):
                host = host[4:]
            if host:
                hosts.append(host)
        return hosts

    def belongsToTarget(self, entity: dict) -> bool:
        """The official website of the entry is a domain of the target."""
        for host in self.websiteHosts(entity):
            if host in self.domains:
                return True
            if self.getTarget().matches(host, includeParents=True, includeChildren=True):
                return True
        return False

    def humans(self, ids: list) -> list:
        """The ids, among these, of people (instance of human, Q5); None on failure."""
        if not ids:
            return []
        values = " ".join(f"wd:{q}" for q in ids)
        query = "SELECT ?x WHERE { VALUES ?x { %s } ?x wdt:P31 wd:Q5 . }" % values
        data = self.get(self.SPARQL + "?" + urllib.parse.urlencode({'format': "json", 'query': query}))
        if not data:
            return None
        return [row['x']['value'].rsplit('/', 1)[-1] for row in data.get('results', {}).get('bindings', []) if 'x' in row]

    def card(self, entity: dict) -> dict:
        """The useful fields of a company entry, with readable names."""
        ref_ids = list()
        for prop in self.ITEM_FIELDS:
            ref_ids += self.values(entity, prop)
        ref_ids = sorted(set(ref_ids))
        names = {qid: self.label(e) for qid, e in self.entities(ref_ids, props="labels").items()} if ref_ids else {}
        humans = self.humans(ref_ids)
        # None: unknown, owners and managers are then not reported (a person or a company?)
        self.people = None if humans is None else {names.get(q, q) for q in humans}

        card = {'Wikidata': entity['id'], 'Name': self.label(entity)}
        if self.description(entity):
            card['Description'] = self.description(entity)
        for prop, field in self.ITEM_FIELDS.items():
            items = [names.get(q, q) for q in self.values(entity, prop)]
            if prop == 'P355':
                items = items[:int(self.opts['maxaffiliates'])]
            if items:
                card[field] = items
        inception = self.values(entity, 'P571')
        if inception:
            card['Inception'] = inception[0]
        employees = self.values(entity, 'P1128')
        if employees:
            card['Employees'] = employees[0]
        for prop, field in self.STRING_FIELDS.items():
            items = self.values(entity, prop)
            if items:
                card[field] = items
        return card

    @staticmethod
    def cardText(card: dict) -> str:
        lines = [f"Wikidata: {card['Name']} ({card['Wikidata']})"]
        for field, value in card.items():
            if field in ('Wikidata', 'Name'):
                continue
            lines.append(f"{field}: {', '.join(value) if isinstance(value, list) else value}")
        lines.append(f"<SFURL>https://www.wikidata.org/wiki/{card['Wikidata']}</SFURL>")
        return "\n".join(lines)

    def report(self, entity: dict, event):
        card = self.card(entity)
        self.info(f"Wikidata card found: {card['Name']} ({card['Wikidata']})")

        raw = SpiderFootEvent("RAW_RIR_DATA", json.dumps(card, ensure_ascii=False), self.__name__, event)
        self.notifyListeners(raw)

        evt = SpiderFootEvent("DESCRIPTION_ABSTRACT", self.cardText(card), self.__name__, event)
        self.notifyListeners(evt)

        if event.eventType != "COMPANY_NAME" or event.data != card['Name']:
            evt = SpiderFootEvent("COMPANY_NAME", card['Name'], self.__name__, event)
            self.notifyListeners(evt)

        for lei in card.get('LEI', []):
            evt = SpiderFootEvent("LEI", lei, self.__name__, event)
            self.notifyListeners(evt)

        for address in card.get('Street address', []):
            place = ", ".join(card.get('Headquarters', [])[:1] + card.get('Country', [])[:1])
            evt = SpiderFootEvent("PHYSICAL_ADDRESS", f"{address}, {place}" if place else address, self.__name__, event)
            self.notifyListeners(evt)

        for country in card.get('Country', [])[:1]:
            evt = SpiderFootEvent("COUNTRY_NAME", country, self.__name__, event)
            self.notifyListeners(evt)

        # People (managers, founders, owners) apart from the related companies
        for field in ('Chief executive', 'Chairperson', 'Founded by', 'Owned by', 'Parent organisation', 'Subsidiaries'):
            if self.people is None and field not in ('Parent organisation', 'Subsidiaries'):
                continue
            for name in card.get(field, []):
                if self.people and name in self.people:
                    etype = "HUMAN_NAME"
                elif field in ('Owned by', 'Parent organisation', 'Subsidiaries'):
                    etype = "AFFILIATE_COMPANY_NAME"
                else:
                    continue
                if f"{etype}:{name}" in self.results:
                    continue
                self.results[f"{etype}:{name}"] = True
                evt = SpiderFootEvent(etype, name, self.__name__, event)
                self.notifyListeners(evt)

    def handleEvent(self, event):
        eventName = event.eventType
        eventData = event.data

        self.debug(f"Received event, {eventName}, from {event.module}")

        if self.errorState:
            return

        key = f"{eventName}:{eventData.lower()}"
        if key in self.results:
            return
        self.results[key] = True

        if eventName == "DOMAIN_NAME":
            self.domains.add(eventData.lower())
            ids = self.entitiesByWebsite(eventData.lower())
            entities = self.entities(ids) if ids else {}
        else:
            if not self.opts['searchnames']:
                return
            ids = self.entitiesByName(eventData)
            entities = self.entities(ids) if ids else {}
            # A name alone is not enough: homonyms are common
            entities = {q: e for q, e in entities.items() if self.belongsToTarget(e)}

        for qid, entity in entities.items():
            if self.checkForStop():
                return
            if 'missing' in entity or qid in self.results:
                continue
            self.results[qid] = True
            self.report(entity, event)

# End of sfp_wikidata class
