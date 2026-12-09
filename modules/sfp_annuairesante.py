# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_annuairesante
# Purpose:      Search the French public directory of health professionals
#               (Annuaire Santé, RPPS): doctors, nurses, pharmacists...
#
# Licence:      MIT
# -------------------------------------------------------------------------------

import io
import json
import os
import time
import urllib.request
import zipfile

from spiderfoot import SpiderFootEvent, SpiderFootHelpers, SpiderFootPlugin


class sfp_annuairesante(SpiderFootPlugin):

    meta = {
        'name': "Annuaire Santé",
        'summary': "Find whether a person is a French health professional (doctor, nurse, pharmacist, physiotherapist...): profession, speciality, place of work, its address and phone.",
        'flags': ["slow"],
        'useCases': ["Footprint", "Investigate", "Passive"],
        'categories': ["Public Registries"],
        'dataSource': {
            'website': "https://annuaire.sante.fr/",
            'model': "FREE_NOAUTH_UNLIMITED",
            'references': [
                "https://www.data.gouv.fr/fr/datasets/annuaire-sante-extractions-des-donnees-en-libre-acces-des-professionnels-intervenant-dans-le-systeme-de-sante-rpps/"
            ],
            'favIcon': "https://annuaire.sante.fr/favicon.ico",
            'logo': "https://annuaire.sante.fr/favicon.ico",
            'description': "The Agence du Numérique en Santé publishes every day the public part of the "
            "national directory of health professionals (RPPS): about 1.5 million people with their "
            "profession, speciality, way of working and places of work. Open licence, downloaded "
            "without a key (about 230 MB zipped), then read on the spot.",
        }
    }

    opts = {
        'dataset': "https://www.data.gouv.fr/api/1/datasets/annuaire-sante-extractions-des-donnees-en-libre-acces-des-professionnels-intervenant-dans-le-systeme-de-sante-rpps-format-zip/",
        'cacheperiod': 168,
        'targetonly': True,
    }

    optdescs = {
        'dataset': "Address of the directory's description on data.gouv.fr (its zipped extraction).",
        'cacheperiod': "Hours to keep the downloaded directory before downloading it again (about 230 MB).",
        'targetonly': "Search only the person who is the target of the scan (and the target's name written another way), not every name found on the way.",
    }

    # Column numbers of the file of people and activities.
    LAST, FIRST, PROFESSION, SKILL_TYPE, SKILL, MODE = 7, 8, 10, 14, 16, 18
    PLACE, SIGN = 24, 25
    STREET = (28, 29, 31, 32)
    POSTCODE, TOWN, PHONE, PHONE2, EMAIL, ID = 35, 37, 40, 41, 43, 1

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
        return ["HUMAN_NAME"]

    def producedEvents(self):
        return ["DESCRIPTION_ABSTRACT", "JOB_TITLE", "PHYSICAL_ADDRESS", "PHONE_NUMBER"]

    def archivePath(self) -> str:
        return os.path.join(SpiderFootHelpers.cachePath(), "annuaire-sante.zip")

    def zipUrl(self):
        """Address of the zipped extraction, read in the dataset's description."""
        res = self.sf.fetchUrl(self.opts['dataset'], timeout=60, useragent=self.opts['_useragent'])
        if res['code'] != "200" or not res['content']:
            self.error(f"Unable to read the description of the Annuaire Santé (HTTP {res['code']})")
            return None
        try:
            resources = json.loads(res['content']).get('resources') or []
        except (ValueError, TypeError):
            self.error("Invalid description of the Annuaire Santé")
            return None
        for r in resources:
            if str(r.get('format', '')).lower() == "zip" and r.get('url'):
                return r['url']
        self.error("No zipped extraction in the description of the Annuaire Santé")
        return None

    def download(self, url: str, path: str) -> bool:
        """Copy the file to disk piece by piece (it is too big to be kept in memory)."""
        request = urllib.request.Request(url, headers={'User-Agent': self.opts['_useragent']})
        partial = path + ".part"
        try:
            with urllib.request.urlopen(request, timeout=120) as answer, open(partial, "wb") as out:
                while True:
                    block = answer.read(1 << 20)
                    if not block:
                        break
                    out.write(block)
            os.replace(partial, path)
            return True
        except Exception as e:
            self.error(f"Unable to download the Annuaire Santé: {e}")
            if os.path.exists(partial):
                os.remove(partial)
            return False

    def archive(self):
        """Path of the zipped directory on disk, downloaded again when too old."""
        path = self.archivePath()
        fresh = os.path.exists(path) and time.time() - os.path.getmtime(path) < int(self.opts['cacheperiod']) * 3600
        if fresh:
            return path
        url = self.zipUrl()
        if url and self.download(url, path):
            return path
        # An older copy is better than nothing.
        return path if os.path.exists(path) else None

    @staticmethod
    def lines(archive):
        """Lines of the file of people and activities in the zip, one by one."""
        with zipfile.ZipFile(archive) as z:
            names = [n for n in z.namelist() if "personne_activite" in n.lower() or "personne-activite" in n.lower()]
            if not names:
                return
            with z.open(names[0]) as raw:
                for line in io.TextIOWrapper(raw, encoding="utf-8", errors="replace"):
                    yield line.rstrip("\r\n")

    def isNamed(self, fields: list, wanted: str) -> bool:
        if len(fields) <= self.FIRST:
            return False
        last, first = fields[self.LAST], fields[self.FIRST]
        if not last or not first:
            return False
        return wanted in (SpiderFootHelpers.normalizeHumanName(f"{first} {last}"),
                          SpiderFootHelpers.normalizeHumanName(f"{last} {first}"))

    @staticmethod
    def field(fields: list, i: int) -> str:
        return fields[i].strip() if i < len(fields) else ""

    def address(self, fields: list) -> str:
        street = " ".join(self.field(fields, i) for i in self.STREET if self.field(fields, i))
        town = " ".join(p for p in (self.field(fields, self.POSTCODE), self.field(fields, self.TOWN)) if p)
        return ", ".join(p for p in (street, town) if p)

    def card(self, fields: list) -> str:
        f = lambda i: self.field(fields, i)  # noqa: E731
        lines = [f"Health professional: {f(self.FIRST).title()} {f(self.LAST)} - {f(self.PROFESSION) or 'profession not given'}"]
        if f(self.SKILL):
            lines.append(f"{f(self.SKILL_TYPE) or 'Speciality'}: {f(self.SKILL)}")
        if f(self.MODE):
            lines.append(f"Practice: {f(self.MODE)}")
        place = f(self.SIGN) or f(self.PLACE)
        if place:
            lines.append(f"Place of work: {place}")
        if self.address(fields):
            lines.append(f"Address: {self.address(fields)}")
        if f(self.PHONE):
            lines.append(f"Phone: {f(self.PHONE)}")
        if f(self.EMAIL):
            lines.append(f"E-mail of the place: {f(self.EMAIL)}")
        lines.append(f"RPPS: {f(self.ID)}")
        lines.append(f"<SFURL>https://annuaire.sante.fr/web/site-pro/recherche/resultats?nom={f(self.LAST)}&prenom={f(self.FIRST)}</SFURL>")
        return "\n".join(lines)

    def send(self, etype, data, parent):
        evt = SpiderFootEvent(etype, data, self.__name__, parent)
        # Same name as a health professional: a namesake is possible.
        evt.confidence = 60
        self.notifyListeners(evt)
        return evt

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

        wanted = SpiderFootHelpers.normalizeHumanName(eventData)
        if not wanted or wanted in self.results:
            return
        self.results[wanted] = True

        archive = self.archive()
        if not archive:
            self.errorState = True
            return

        try:
            for n, line in enumerate(self.lines(archive)):
                if n % 200000 == 0 and self.checkForStop():
                    return
                fields = line.split("|")
                if not self.isNamed(fields, wanted):
                    continue

                card = self.send("DESCRIPTION_ABSTRACT", self.card(fields), event)
                for etype, value in (("JOB_TITLE", self.field(fields, self.PROFESSION)),
                                     ("PHYSICAL_ADDRESS", self.address(fields)),
                                     ("PHONE_NUMBER", self.field(fields, self.PHONE))):
                    if value and f"{etype}:{value}" not in self.results:
                        self.results[f"{etype}:{value}"] = True
                        self.send(etype, value, card)
        except zipfile.BadZipFile:
            self.error("The downloaded Annuaire Santé is damaged: it will be downloaded again.")
            os.remove(archive)

# End of sfp_annuairesante class
