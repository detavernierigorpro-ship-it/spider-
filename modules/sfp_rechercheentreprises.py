# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_rechercheentreprises
# Purpose:      French companies from the State's "Recherche d'entreprises" API
#               (SIRENE and national register of companies): by company name,
#               and the companies a person manages. No key needed.
#
# Licence:     MIT
# -------------------------------------------------------------------------------

import json
import re
import threading
import time
import unicodedata
import urllib.parse

from spiderfoot import SpiderFootEvent, SpiderFootPlugin


class sfp_rechercheentreprises(SpiderFootPlugin):

    meta = {
        'name': "Recherche d'entreprises (France)",
        'summary': "Find French companies in the national register by name, and the companies a person manages: SIREN, address, activity, creation date, managers, turnover.",
        'flags': [],
        'useCases': ["Footprint", "Investigate", "Passive"],
        'categories': ["Public Registries"],
        'dataSource': {
            'website': "https://annuaire-entreprises.data.gouv.fr/",
            'model': "FREE_NOAUTH_UNLIMITED",
            'references': [
                "https://recherche-entreprises.api.gouv.fr/docs/",
                "https://www.data.gouv.fr/dataservices/api-recherche-dentreprises/"
            ],
            'favIcon': "https://annuaire-entreprises.data.gouv.fr/favicons/favicon-32x32.png",
            'logo': "https://annuaire-entreprises.data.gouv.fr/images/logos/logo-annuaire.svg",
            'description': "The French State's company search API gathers the SIRENE directory (INSEE) and the national "
            "register of companies (INPI): every registered company, its head office, activity, creation date, "
            "managers and published accounts. Free, without key, about 7 requests per second.",
        }
    }

    opts = {
        'api': "https://recherche-entreprises.api.gouv.fr",
        'searchmanagers': True,
        'maxmanaged': 10,
        'departements': "",
    }

    optdescs = {
        'api': "Address of the Recherche d'entreprises API.",
        'searchmanagers': "Also look for the companies managed by the people's names found? Common names give many namesakes.",
        'maxmanaged': "Maximum number of companies reported for one person's name.",
        'departements': "Only keep the companies managed by a person in these French départements (for example: 73,74). Empty: all of France.",
    }

    # Tranche d'effectif salarié (INSEE)
    HEADCOUNT = {
        '00': "0", '01': "1-2", '02': "3-5", '03': "6-9", '11': "10-19", '12': "20-49",
        '21': "50-99", '22': "100-199", '31': "200-249", '32': "250-499", '41': "500-999",
        '42': "1000-1999", '51': "2000-4999", '52': "5000-9999", '53': "10000+",
    }
    # Most common legal forms (catégories juridiques, INSEE)
    LEGAL_FORMS = {
        '1000': "Sole proprietorship (EI)", '5498': "EURL", '5499': "SARL", '5599': "SA",
        '5710': "SAS", '5720': "SASU", '6540': "SCI", '9220': "Association", '6599': "Civil company",
    }
    # Sections of the French activity nomenclature (NAF)
    SECTIONS = {
        'A': "Agriculture, forestry and fishing", 'B': "Mining", 'C': "Manufacturing", 'D': "Energy",
        'E': "Water and waste", 'F': "Construction", 'G': "Trade", 'H': "Transport and storage",
        'I': "Accommodation and food services", 'J': "Information and communication",
        'K': "Finance and insurance", 'L': "Real estate", 'M': "Professional, scientific and technical activities",
        'N': "Administrative and support services", 'O': "Public administration", 'P': "Education",
        'Q': "Health and social work", 'R': "Arts and recreation", 'S': "Other services",
        'T': "Households as employers", 'U': "Extraterritorial organisations",
    }

    # The API allows 7 requests a second from one address: the requests of
    # every scan of this process are spaced, and a refusal (429) is tried
    # again after a pause before the module gives up.
    MIN_INTERVAL = 0.25
    RETRIES = 3
    _lock = threading.Lock()
    _last = 0.0

    results = None
    errorState = False
    births = None

    def setup(self, sfc, userOpts=dict()):
        self.sf = sfc
        self.results = self.tempStorage()
        self.errorState = False
        # name of a manager found by this module -> birth month (YYYY-MM)
        self.births = dict()
        # own copy: the class-level defaults stay untouched
        self.opts = dict(self.opts)

        for opt in list(userOpts.keys()):
            self.opts[opt] = userOpts[opt]

    def watchedEvents(self):
        return ["COMPANY_NAME", "HUMAN_NAME"]

    def producedEvents(self):
        return [
            "COMPANY_NAME",
            "AFFILIATE_COMPANY_NAME",
            "DESCRIPTION_ABSTRACT",
            "PHYSICAL_ADDRESS",
            "HUMAN_NAME",
            "RAW_RIR_DATA",
        ]

    @staticmethod
    def normalise(text: str) -> str:
        """'Chalet Exemple', 'CHALET-EXEMPLE', 'Chalet Exémple' -> 'CHALET EXEMPLE'."""
        text = unicodedata.normalize('NFKD', str(text or ''))
        text = ''.join(c for c in text if not unicodedata.combining(c)).upper()
        return ' '.join(re.sub(r"[^A-Z0-9]+", ' ', text).split())

    def search(self, params: dict) -> list:
        """Companies matching the search, or [] on failure."""
        params = dict(params, per_page=25)
        url = self.opts['api'].rstrip('/') + "/search?" + urllib.parse.urlencode(params)
        for attempt in range(self.RETRIES + 1):
            self.wait(self.MIN_INTERVAL)
            res = self.sf.fetchUrl(url, timeout=self.opts['_fetchtimeout'], useragent=self.opts['_useragent'])
            if res['code'] != "429" or attempt == self.RETRIES or self.checkForStop():
                break
            self.debug(f"Recherche d'entreprises asks to slow down, new try in {self.pause(res, attempt)} s")
            time.sleep(self.pause(res, attempt))

        if res['code'] != "200" or not res['content']:
            self.error(f"Unable to query Recherche d'entreprises (HTTP {res['code']})")
            if res['code'] == "429":
                self.errorState = True
            return []

        try:
            data = json.loads(res['content'])
        except (ValueError, TypeError):
            self.error("Invalid answer from Recherche d'entreprises")
            return []

        return [r for r in (data.get('results') or []) if isinstance(r, dict) and r.get('siren')]

    @classmethod
    def wait(cls, delay: float) -> None:
        """Space the requests to the API by at least delay seconds."""
        with cls._lock:
            left = cls._last + delay - time.monotonic()
            if left > 0:
                time.sleep(left)
            cls._last = time.monotonic()

    @staticmethod
    def pause(res: dict, attempt: int) -> float:
        """Seconds to wait after a 429: Retry-After if given (10 s at most), else 2, 4, 8."""
        try:
            return min(10.0, max(1.0, float((res.get('headers') or {}).get('retry-after'))))
        except (TypeError, ValueError):
            return float(2 ** (attempt + 1))

    def names(self, company: dict) -> set:
        """Every name a company is known by (legal name, acronym, trade names, signs)."""
        siege = company.get('siege') or {}
        found = [company.get('nom_complet'), company.get('nom_raison_sociale'), company.get('sigle'),
                 siege.get('nom_commercial')] + list(siege.get('liste_enseignes') or [])
        return {self.normalise(n) for n in found if n}

    def byName(self, name: str) -> list:
        """Companies whose name is exactly this name (namesakes among people left out)."""
        wanted = self.normalise(name)
        if len(wanted) < 3:
            return []
        return [c for c in self.search({'q': name}) if wanted in self.names(c)]

    @staticmethod
    def splitName(name: str) -> tuple:
        """'Mathieu Perrin' -> ('MATHIEU', 'PERRIN'): first names, then last name."""
        words = sfp_rechercheentreprises.normalise(name).split()
        if len(words) < 2:
            return None
        return ' '.join(words[:-1]), words[-1]

    def managing(self, first: str, last: str, company: dict, born: str = None) -> bool:
        for d in company.get('dirigeants') or []:
            if d.get('type_dirigeant') != 'personne physique':
                continue
            if self.normalise(d.get('nom')) != last:
                continue
            given = self.normalise(d.get('prenoms')).split()
            if not all(w in given for w in first.split()):
                continue
            if born and (d.get('date_de_naissance') or '') != born:
                continue
            return True
        return False

    def byManager(self, name: str, born: str = None) -> list:
        """Companies managed by a person of this name (and birth month, when known)."""
        split = self.splitName(name)
        if not split:
            return []
        first, last = split
        params = {'nom_personne': last, 'prenoms_personne': first, 'type_personne': "dirigeant"}
        departements = [d.strip() for d in str(self.opts['departements'] or '').split(',') if d.strip()]
        if departements and not born:
            params['departement'] = ','.join(departements)
        found = [c for c in self.search(params) if self.managing(first, last, c, born)]
        return found[:int(self.opts['maxmanaged'])]

    def managers(self, company: dict) -> list:
        """(name, role, kind, birth month) of each manager; kind is 'person' or 'company'."""
        out = list()
        for d in company.get('dirigeants') or []:
            role = d.get('qualite') or ''
            if d.get('type_dirigeant') == 'personne morale':
                if d.get('denomination'):
                    out.append((d['denomination'], role, 'company', None))
                continue
            given = (d.get('prenoms') or '').split()
            last = d.get('nom') or ''
            if not last:
                continue
            name = ' '.join(([given[0].title()] if given else []) + [last.title()])
            born = f", born {d['annee_de_naissance']}" if d.get('annee_de_naissance') else ''
            out.append((name, role + born, 'person', d.get('date_de_naissance')))
        return out

    def card(self, company: dict) -> str:
        siege = company.get('siege') or {}
        siren = company['siren']
        lines = [f"Register: {company.get('nom_complet') or company.get('nom_raison_sociale')} (SIREN {siren})"]
        if company.get('etat_administratif') == 'C':
            lines.append(f"Status: closed{' on ' + company['date_fermeture'] if company.get('date_fermeture') else ''}")
        else:
            lines.append("Status: active")
        form = company.get('nature_juridique')
        if form:
            lines.append(f"Legal form: {self.LEGAL_FORMS.get(form, form)}")
        if siege.get('adresse'):
            lines.append(f"Head office: {siege['adresse']}")
        activity = company.get('activite_principale')
        if activity:
            section = self.SECTIONS.get(company.get('section_activite_principale') or '', '')
            lines.append(f"Activity: {activity}{' (' + section + ')' if section else ''}")
        if company.get('date_creation'):
            lines.append(f"Created: {company['date_creation']}")
        headcount = self.HEADCOUNT.get(company.get('tranche_effectif_salarie') or '')
        if headcount:
            year = company.get('annee_tranche_effectif_salarie')
            lines.append(f"Employees: {headcount}{' (' + str(year) + ')' if year else ''}")
        finances = company.get('finances') or {}
        if finances:
            year = max(finances)
            f = finances[year] or {}
            parts = [f"{label} {f[key]:,} EUR".replace(',', ' ') for key, label in (('ca', "turnover"), ('resultat_net', "net income"))
                     if isinstance(f.get(key), (int, float))]
            if parts:
                lines.append(f"Accounts {year}: {', '.join(parts)}")
        if company.get('nombre_etablissements'):
            lines.append(f"Establishments: {company['nombre_etablissements']} ({company.get('nombre_etablissements_ouverts', 0)} open)")
        for name, role, kind, _ in self.managers(company):
            lines.append(f"Manager: {name}{' (' + role + ')' if role else ''}")
        lines.append(f"<SFURL>https://annuaire-entreprises.data.gouv.fr/entreprise/{siren}</SFURL>")
        return "\n".join(lines)

    def report(self, company: dict, event, viaManager: bool, sure: bool = False):
        siren = company['siren']
        if siren in self.results:
            return
        self.results[siren] = True

        name = company.get('nom_complet') or company.get('nom_raison_sociale') or siren
        self.info(f"Company found in the French register: {name} ({siren})")

        def send(etype, data, parent):
            evt = SpiderFootEvent(etype, data, self.__name__, parent)
            # A person's name alone: the company may be a namesake's.
            # Same name and birth month as a manager read in the register: sure.
            if viaManager and not sure:
                evt.confidence = 40
            self.notifyListeners(evt)
            return evt

        top = event
        if viaManager or self.normalise(event.data) != self.normalise(name):
            top = send("COMPANY_NAME", name, event)

        send("RAW_RIR_DATA", json.dumps(company, ensure_ascii=False), top)
        send("DESCRIPTION_ABSTRACT", self.card(company), top)

        siege = company.get('siege') or {}
        if siege.get('adresse'):
            send("PHYSICAL_ADDRESS", siege['adresse'], top)

        # The other managers of a namesake's company would only add noise
        if viaManager:
            return
        for manager, _, kind, born in self.managers(company):
            etype = "AFFILIATE_COMPANY_NAME" if kind == 'company' else "HUMAN_NAME"
            if f"{etype}:{manager}" in self.results:
                continue
            self.results[f"{etype}:{manager}"] = True
            if kind == 'person' and born:
                self.births[self.normalise(manager)] = born
            send(etype, manager, top)

    def handleEvent(self, event):
        eventName = event.eventType
        eventData = event.data

        self.debug(f"Received event, {eventName}, from {event.module}")

        if self.errorState:
            return

        key = f"{eventName}:{self.normalise(eventData)}"
        if key in self.results:
            return
        self.results[key] = True

        # A manager this module read in the register: searched again only as
        # a manager, with the birth month, so that namesakes are left out.
        own = event.module == self.__name__
        born = self.births.get(self.normalise(eventData)) if own else None
        if own and eventName == "HUMAN_NAME" and not born:
            return

        # A name typed as the target is taken for a person's name: it is
        # searched both as a company name and as a manager.
        if not own:
            for company in self.byName(eventData):
                if self.checkForStop():
                    return
                self.report(company, event, viaManager=False)

        if eventName == "HUMAN_NAME" and self.opts['searchmanagers']:
            for company in self.byManager(eventData, born):
                if self.checkForStop():
                    return
                self.report(company, event, viaManager=True, sure=bool(born))

# End of sfp_rechercheentreprises class
