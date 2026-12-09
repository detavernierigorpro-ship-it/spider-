# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_elus
# Purpose:      Search the French national register of elected officials
#               (Répertoire national des élus): mayors, municipal, departmental
#               and regional councillors, MPs, senators, MEPs.
#
# Licence:      MIT
# -------------------------------------------------------------------------------

import csv
import io
import json

from spiderfoot import SpiderFootEvent, SpiderFootHelpers, SpiderFootPlugin


class sfp_elus(SpiderFootPlugin):

    meta = {
        'name': "Répertoire national des élus",
        'summary': "Find whether a person is a French elected official (mayor, councillor, MP, senator...): mandate, town, birth date and profession, as published by the State.",
        'flags': [],
        'useCases': ["Footprint", "Investigate", "Passive"],
        'categories': ["Public Registries"],
        'dataSource': {
            'website': "https://www.data.gouv.fr/fr/datasets/repertoire-national-des-elus-1/",
            'model': "FREE_NOAUTH_UNLIMITED",
            'references': [
                "https://www.data.gouv.fr/fr/datasets/repertoire-national-des-elus-1/"
            ],
            'favIcon': "https://www.data.gouv.fr/favicon.ico",
            'logo': "https://www.data.gouv.fr/favicon.ico",
            'description': "The French Ministry of the Interior publishes every quarter the list of all "
            "elected officials, about 500,000 people: municipal, community, departmental and regional "
            "councillors, mayors, MPs, senators, MEPs. Each line gives the name, sex, birth date, "
            "profession, town and dates of the mandate. Open licence, downloaded without a key.",
        }
    }

    opts = {
        'dataset': "https://www.data.gouv.fr/api/1/datasets/repertoire-national-des-elus-1/",
        'cacheperiod': 168,
        'targetonly': True,
    }

    optdescs = {
        'dataset': "Address of the register's description on data.gouv.fr (its list of CSV files).",
        'cacheperiod': "Hours to keep the downloaded lists before downloading them again (the register changes every quarter).",
        'targetonly': "Search only the person who is the target of the scan (and the target's name written another way), not every name found on the way.",
    }

    # File title (start) -> mandate, in English.
    MANDATES = {
        "elus-maires": "Mayor",
        "elus-conseillers-municipaux": "Municipal councillor",
        "elus-conseillers-communautaires": "Community councillor",
        "elus-conseillers-darrondissements": "District councillor",
        "elus-conseillers-departementaux": "Departmental councillor",
        "elus-conseillers-regionaux": "Regional councillor",
        "elus-membres-assemblee": "Member of a territorial assembly",
        "elus-deputes": "Member of the National Assembly",
        "elus-senateurs": "Senator",
        "elus-representants-parlement-europeen": "Member of the European Parliament",
        "elus-conseillers-des-francais-de-letranger": "Councillor of the French abroad",
        "elus-assemblee-des-francais-de-letranger": "Member of the Assembly of the French abroad",
    }

    results = None
    errorState = False

    def setup(self, sfc, userOpts=dict()):
        self.sf = sfc
        self.results = self.tempStorage()
        self.errorState = False
        self.lists = None
        # own copy: the class-level defaults stay untouched
        self.opts = dict(self.opts)

        for opt in list(userOpts.keys()):
            self.opts[opt] = userOpts[opt]

    def watchedEvents(self):
        return ["HUMAN_NAME"]

    def producedEvents(self):
        return ["DESCRIPTION_ABSTRACT", "DATE_HUMAN_DOB", "JOB_TITLE"]

    @classmethod
    def mandate(cls, title: str) -> str:
        title = title.lower()
        for start, label in cls.MANDATES.items():
            if title.startswith(start):
                return label
        return "Elected official"

    def fetch(self, url: str, label: str):
        """Text of a file, from the cache or downloaded."""
        content = self.sf.cacheGet(label, int(self.opts['cacheperiod']))
        if content:
            return content
        res = self.sf.fetchUrl(url, timeout=120, useragent=self.opts['_useragent'])
        if res['code'] != "200" or not res['content']:
            self.error(f"Unable to download {url} (HTTP {res['code']})")
            return None
        self.sf.cachePut(label, res['content'])
        return res['content']

    def files(self) -> list:
        """(mandate, CSV address) of each list of the register."""
        content = self.fetch(self.opts['dataset'], "elus-dataset")
        if not content:
            return []
        try:
            dataset = json.loads(content)
        except (ValueError, TypeError):
            self.error("Invalid description of the register of elected officials")
            return []
        out = []
        for r in dataset.get('resources') or []:
            if str(r.get('format', '')).lower() == "csv" and r.get('url'):
                out.append((self.mandate(r.get('title') or ""), r['url']))
        return out

    @staticmethod
    def rows(text: str):
        """Lines of a list of the register, as dicts (columns separated by ";")."""
        return csv.DictReader(io.StringIO(text), delimiter=";")

    @staticmethod
    def column(row: dict, *starts) -> str:
        """Value of the first column whose name starts with one of the words
        (the column names differ a little from one list to the other)."""
        for key, value in row.items():
            k = (key or "").lower()
            if any(k.startswith(s) for s in starts):
                return (value or "").strip()
        return ""

    def isNamed(self, row: dict, name: str) -> bool:
        wanted = SpiderFootHelpers.normalizeHumanName(name)
        last = self.column(row, "nom de l'élu", "nom de l'elu", "nom")
        first = self.column(row, "prénom", "prenom")
        if not last or not first:
            return False
        return wanted in (SpiderFootHelpers.normalizeHumanName(f"{first} {last}"),
                          SpiderFootHelpers.normalizeHumanName(f"{last} {first}"))

    def card(self, row: dict, mandate: str) -> str:
        first = self.column(row, "prénom", "prenom")
        last = self.column(row, "nom de l'élu", "nom de l'elu", "nom")
        lines = [f"Elected official: {first} {last} - {mandate}"]
        place = [self.column(row, "libellé de la commune", "libelle de la commune"),
                 self.column(row, "libellé de la section", "libellé du canton", "libellé de l'epci", "libellé de la région",
                             "libelle de la region"),
                 self.column(row, "libellé du département", "libelle du departement")]
        place = [p for p in place if p]
        if place:
            lines.append(f"Place: {', '.join(dict.fromkeys(place))}")
        function = self.column(row, "libellé de la fonction", "libelle de la fonction")
        if function:
            lines.append(f"Function: {function}")
        for label, starts in (("Mandate since", ("date de début du mandat", "date de debut du mandat")),
                              ("Function since", ("date de début de la fonction", "date de debut de la fonction")),
                              ("Born", ("date de naissance",)),
                              ("Profession", ("libellé de la catégorie", "libelle de la categorie"))):
            value = self.column(row, *starts)
            if value:
                lines.append(f"{label}: {value}")
        lines.append("<SFURL>https://www.data.gouv.fr/fr/datasets/repertoire-national-des-elus-1/</SFURL>")
        return "\n".join(lines)

    def handleEvent(self, event):
        eventData = event.data

        self.debug(f"Received event, {event.eventType}, from {event.module}")

        if self.errorState:
            return

        if self.opts['targetonly']:
            target = self.getTarget()
            if (target is None or target.targetType != "HUMAN_NAME"
                    or SpiderFootHelpers.normalizeHumanName(eventData)
                    != SpiderFootHelpers.normalizeHumanName(target.targetValue)):
                self.debug(f"{eventData} is not the target, not searched.")
                return

        key = SpiderFootHelpers.normalizeHumanName(eventData)
        if key in self.results:
            return
        self.results[key] = True

        if self.lists is None:
            self.lists = self.files()
            if not self.lists:
                self.errorState = True
                return

        for mandate, url in self.lists:
            if self.checkForStop():
                return
            text = self.fetch(url, f"elus-{url}")
            if not text:
                continue
            for row in self.rows(text):
                if not self.isNamed(row, eventData):
                    continue
                # Same name as an elected official: a namesake is possible.
                evt = SpiderFootEvent("DESCRIPTION_ABSTRACT", self.card(row, mandate), self.__name__, event)
                evt.confidence = 60
                self.notifyListeners(evt)

                born = self.column(row, "date de naissance")
                if born and f"DOB:{born}" not in self.results:
                    self.results[f"DOB:{born}"] = True
                    dob = SpiderFootEvent("DATE_HUMAN_DOB", born, self.__name__, evt)
                    dob.confidence = 60
                    self.notifyListeners(dob)

                job = self.column(row, "libellé de la catégorie", "libelle de la categorie")
                if job and f"JOB:{job}" not in self.results:
                    self.results[f"JOB:{job}"] = True
                    title = SpiderFootEvent("JOB_TITLE", job, self.__name__, evt)
                    title.confidence = 60
                    self.notifyListeners(title)

# End of sfp_elus class
