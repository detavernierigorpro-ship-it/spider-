# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_bodacc
# Purpose:      Search the BODACC, the French official bulletin of civil and
#               commercial notices: creations, sales, changes of managers,
#               accounts filed, insolvency proceedings, closures.
#
# Licence:      MIT
# -------------------------------------------------------------------------------

import json
import re
import unicodedata
import urllib.parse

from spiderfoot import SpiderFootEvent, SpiderFootHelpers, SpiderFootPlugin


class sfp_bodacc(SpiderFootPlugin):

    meta = {
        'name': "BODACC",
        'summary': "Find the legal notices of French companies and traders in the BODACC: creation, sale, change of managers, accounts, insolvency, closure.",
        'flags': [],
        'useCases': ["Footprint", "Investigate", "Passive"],
        'categories': ["Public Registries"],
        'dataSource': {
            'website': "https://www.bodacc.fr/",
            'model': "FREE_NOAUTH_UNLIMITED",
            'references': [
                "https://bodacc-datadila.opendatasoft.com/explore/dataset/annonces-commerciales/api/",
                "https://www.data.gouv.fr/fr/datasets/bodacc/"
            ],
            'favIcon': "https://www.bodacc.fr/favicon.ico",
            'logo': "https://www.bodacc.fr/favicon.ico",
            'description': "The BODACC (Bulletin officiel des annonces civiles et commerciales) publishes "
            "the legal notices of every French company and trader: registrations, sales of businesses, "
            "changes of managers and addresses, accounts filed, insolvency proceedings and closures. "
            "Open data of the DILA, searched without a key.",
        }
    }

    opts = {
        'api': "https://bodacc-datadila.opendatasoft.com/api/explore/v2.1/catalog/datasets/annonces-commerciales/records",
        'maxnotices': 20,
        'searchpeople': True,
        'targetonly': True,
    }

    optdescs = {
        'api': "Address of the BODACC notices API (Opendatasoft, records endpoint).",
        'maxnotices': "Maximum number of notices reported per name, the most recent first.",
        'searchpeople': "Also search human names: the notices where the person is a trader or a manager. A name alone may be a namesake's.",
        'targetonly': "Search only the person who is the target of the scan (and the target's name written another way), not every name found on the way: a common name brings dozens of namesakes.",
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
        return ["COMPANY_NAME", "HUMAN_NAME"]

    def producedEvents(self):
        return ["DESCRIPTION_ABSTRACT", "PHYSICAL_ADDRESS", "RAW_RIR_DATA"]

    @staticmethod
    def normalise(text: str) -> str:
        """'Chalet Exemple', 'CHALET-EXEMPLE', 'Chalet Exémple' -> 'CHALET EXEMPLE'."""
        text = unicodedata.normalize('NFKD', str(text or ''))
        text = ''.join(c for c in text if not unicodedata.combining(c)).upper()
        return ' '.join(re.sub(r"[^A-Z0-9]+", ' ', text).split())

    @staticmethod
    def parse(value):
        """BODACC keeps its structured fields as JSON text."""
        if isinstance(value, (dict, list)):
            return value
        try:
            return json.loads(value) if value else None
        except (ValueError, TypeError):
            return None

    def search(self, name: str) -> list:
        """Notices whose text contains the name, the most recent first."""
        params = {
            'where': f'search("{name}")',
            'order_by': "dateparution desc",
            'limit': 100,
        }
        url = self.opts['api'] + "?" + urllib.parse.urlencode(params)
        res = self.sf.fetchUrl(url, timeout=self.opts['_fetchtimeout'], useragent=self.opts['_useragent'])

        if res['code'] != "200" or not res['content']:
            self.error(f"Unable to query the BODACC (HTTP {res['code']})")
            if res['code'] == "429":
                self.errorState = True
            return []

        try:
            data = json.loads(res['content'])
        except (ValueError, TypeError):
            self.error("Invalid answer from the BODACC")
            return []
        return [r for r in (data.get('results') or []) if isinstance(r, dict)]

    def isCompany(self, notice: dict, name: str) -> bool:
        """The notice is about the company itself, not a similar name
        ("EXEMPLE" is not "CHALET EXEMPLE")."""
        return self.normalise(notice.get('commercant')) == self.normalise(name)

    def isPerson(self, notice: dict, name: str) -> bool:
        """The person's name is written whole in the notice's list of people
        (trader, managers), first name then family name or the other way
        round ("PERRIN Mathieu" for Mathieu Perrin), never with words taken
        from two different people."""
        words = self.normalise(name).split()
        if len(words) < 2:
            return False

        texts = []

        def walk(value):
            if isinstance(value, dict):
                # A trader: family name and first names in separate fields.
                if value.get('nom') and value.get('prenom'):
                    texts.append(f"{value['nom']} {value['prenom']}")
                    texts.append(f"{value['prenom']} {value['nom']}")
                for v in value.values():
                    walk(v)
            elif isinstance(value, list):
                for v in value:
                    walk(v)
            elif isinstance(value, str):
                texts.append(value)

        walk(self.parse(notice.get('listepersonnes')) or {})
        forms = {" ".join(words), " ".join(words[1:] + words[:1])}
        for text in texts:
            # One person at a time: managers are separated by ";" or ","
            # followed by a role, so the text is read piece by piece.
            for piece in re.split(r"[;\n]", text):
                piece = self.normalise(piece)
                if any(re.search(rf"\b{re.escape(f)}\b", piece) for f in forms):
                    return True
        return False

    def address(self, notice: dict) -> str:
        person = (self.parse(notice.get('listepersonnes')) or {}).get('personne')
        if isinstance(person, list):
            person = person[0] if person else {}
        person = person or {}
        a = person.get('adresseSiegeSocial') or person.get('adressePP') or person.get('adresse') or {}
        if not isinstance(a, dict):
            return ""
        street = " ".join(str(a.get(k)) for k in ('numeroVoie', 'typeVoie', 'nomVoie') if a.get(k))
        town = " ".join(str(a.get(k)) for k in ('codePostal', 'ville') if a.get(k))
        return ", ".join(p for p in (street, town) if p)

    def card(self, notice: dict) -> str:
        lines = [f"BODACC {notice.get('dateparution', '')}: {notice.get('familleavis_lib') or notice.get('familleavis') or 'notice'}"
                 f" - {notice.get('commercant') or ''}"]
        if notice.get('tribunal'):
            lines.append(f"Court registry: {notice['tribunal']}")
        registre = notice.get('registre') or []
        if registre:
            lines.append(f"SIREN: {registre[-1]}")

        person = (self.parse(notice.get('listepersonnes')) or {}).get('personne')
        if isinstance(person, list):
            person = person[0] if person else {}
        person = person or {}
        for key, label in (('activite', "Activity"), ('formeJuridique', "Legal form"), ('administration', "Managers")):
            if person.get(key):
                lines.append(f"{label}: {person[key]}")

        address = self.address(notice)
        if address:
            lines.append(f"Address: {address}")

        jugement = self.parse(notice.get('jugement')) or {}
        if jugement.get('nature'):
            lines.append(f"Court decision: {jugement['nature']}{' - ' + jugement['complementJugement'] if jugement.get('complementJugement') else ''}")
        for field in ('modificationsgenerales', 'acte', 'depot', 'radiationaurcs'):
            value = self.parse(notice.get(field)) or {}
            if isinstance(value, dict) and value.get('descriptif'):
                lines.append(f"Details: {value['descriptif']}")
            elif isinstance(value, dict) and value.get('typeDepot'):
                lines.append(f"Filed: {value['typeDepot']}{' (' + value['dateCloture'] + ')' if value.get('dateCloture') else ''}")

        if notice.get('url_complete'):
            lines.append(f"<SFURL>{notice['url_complete']}</SFURL>")
        return "\n".join(lines)

    def handleEvent(self, event):
        eventName = event.eventType
        eventData = event.data

        self.debug(f"Received event, {eventName}, from {event.module}")

        if self.errorState:
            return

        if eventName == "HUMAN_NAME" and not self.opts['searchpeople']:
            return

        if eventName == "HUMAN_NAME" and self.opts['targetonly']:
            target = self.getTarget()
            if (target is None or target.targetType != "HUMAN_NAME"
                    or SpiderFootHelpers.normalizeHumanName(eventData)
                    != SpiderFootHelpers.normalizeHumanName(target.targetValue)):
                self.debug(f"{eventData} is not the target, not searched.")
                return

        key = f"{eventName}:{self.normalise(eventData)}"
        if key in self.results:
            return
        self.results[key] = True

        notices = self.search(eventData)
        if eventName == "COMPANY_NAME":
            notices = [n for n in notices if self.isCompany(n, eventData)]
        else:
            notices = [n for n in notices if self.isPerson(n, eventData)]

        for notice in notices[:int(self.opts['maxnotices'])]:
            if self.checkForStop():
                return
            if notice.get('id') in self.results:
                continue
            self.results[notice.get('id')] = True

            evt = SpiderFootEvent("DESCRIPTION_ABSTRACT", self.card(notice), self.__name__, event)
            # A person's name alone: the notice may be a namesake's.
            if eventName == "HUMAN_NAME":
                evt.confidence = 40
            self.notifyListeners(evt)

            raw = SpiderFootEvent("RAW_RIR_DATA", json.dumps(notice, ensure_ascii=False), self.__name__, evt)
            if eventName == "HUMAN_NAME":
                raw.confidence = 40
            self.notifyListeners(raw)

            address = self.address(notice)
            if address and f"ADDR:{address}" not in self.results:
                self.results[f"ADDR:{address}"] = True
                addr = SpiderFootEvent("PHYSICAL_ADDRESS", address, self.__name__, evt)
                if eventName == "HUMAN_NAME":
                    addr.confidence = 40
                self.notifyListeners(addr)

# End of sfp_bodacc class
