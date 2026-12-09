# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         i18n
# Purpose:      Languages of the web interface.
#
# Licence:      MIT
# -------------------------------------------------------------------------------
"""Langues de l'interface web.

Le code garde ses textes en anglais. Chaque langue autre que l'anglais a son
fichier ``<langue>.json`` dans ce dossier, rangé par bloc :

- ``interface`` : textes des pages et des scripts, clé = le texte anglais ;
- ``messages`` : messages du serveur, clé = le texte anglais avec ses
  emplacements (``{scan_id}``) ;
- ``reglages`` : description des réglages généraux, clé = nom du réglage ;
- ``types`` : nom des types de résultats, clé = code du type (``INTERNET_NAME``) ;
- ``categories``, ``usages`` : catégories et usages des modules ;
- ``modules`` : ``sfp_x.name``, ``sfp_x.summary``, ``sfp_x.description``,
  ``sfp_x.opt.<réglage>`` ;
- ``regles`` : ``<règle>.name``, ``<règle>.description``, ``<règle>.headline`` ;
- ``etats``, ``raisons`` : état des modules et raisons de panne.

Un texte absent reste en anglais. La langue vient du réglage général
``_lang`` : « fr » par défaut, « en » pour l'anglais.
"""

import json
import os
import re
import threading

LANGUES = ("fr", "en")
DEFAUT = "fr"

_DOSSIER = os.path.dirname(os.path.abspath(__file__))
_cache = dict()
_verrou = threading.Lock()
_langue = DEFAUT


def langue_du_reglage(valeur) -> str:
    """Langue à partir de la valeur du réglage ``_lang``.

    Args:
        valeur: valeur du réglage (« fr », « en », « English »...), ou None

    Returns:
        str: « fr » ou « en » ; « fr » si la valeur est vide ou inconnue
    """
    texte = str(valeur or "").strip().lower()
    for langue in LANGUES:
        if texte.startswith(langue):
            return langue
    return DEFAUT


def regler_langue(config) -> str:
    """Choisit la langue d'après une configuration (son réglage ``_lang``) ou une valeur.

    Args:
        config: dictionnaire de configuration de SpiderFoot, ou valeur du réglage

    Returns:
        str: la langue retenue
    """
    global _langue
    if isinstance(config, dict):
        config = config.get("_lang")
    _langue = langue_du_reglage(config)
    return _langue


def langue_courante() -> str:
    """Langue choisie par ``regler_langue``."""
    return _langue


def dictionnaire(langue: str = None) -> dict:
    """Le fichier de traduction d'une langue, lu une seule fois.

    Args:
        langue (str): langue ; la langue courante si None

    Returns:
        dict: les blocs de traduction ; vide pour l'anglais ou un fichier absent
    """
    langue = langue or _langue
    if langue == "en":
        return dict()

    with _verrou:
        if langue not in _cache:
            chemin = os.path.join(_DOSSIER, f"{langue}.json")
            try:
                with open(chemin, encoding="utf-8") as f:
                    _cache[langue] = json.load(f)
            except (OSError, ValueError):
                _cache[langue] = dict()
        return _cache[langue]


def traduire(bloc: str, cle: str, defaut: str = None, langue: str = None) -> str:
    """Traduction d'un texte.

    Args:
        bloc (str): bloc du fichier de traduction (« interface », « types »...)
        cle (str): clé du texte dans le bloc
        defaut (str): texte anglais à rendre sans traduction ; la clé si None
        langue (str): langue ; la langue courante si None

    Returns:
        str: le texte traduit, ou le texte anglais
    """
    if defaut is None:
        defaut = cle
    if cle is None:
        return defaut
    texte = dictionnaire(langue).get(bloc, dict()).get(cle)
    if texte:
        return texte
    return defaut


def remplir(texte: str, **valeurs) -> str:
    """Remplace les emplacements ``{nom}`` d'un texte par leurs valeurs.

    Les accolades sans valeur donnée restent telles quelles.
    """
    for nom, valeur in valeurs.items():
        texte = texte.replace("{" + nom + "}", str(valeur))
    return texte


def message(texte: str, langue: str = None, **valeurs) -> str:
    """Message du serveur traduit, emplacements remplis.

    Args:
        texte (str): message anglais, avec ses emplacements (``Scan {scan_id} does not exist``)
        langue (str): langue ; la langue courante si None
        valeurs: valeur de chaque emplacement

    Returns:
        str: le message
    """
    return remplir(traduire("messages", texte, texte, langue), **valeurs)


def interface(texte: str, langue: str = None, **valeurs) -> str:
    """Texte de l'interface traduit, emplacements remplis (la fonction ``_`` des pages)."""
    return remplir(traduire("interface", texte, texte, langue), **valeurs)


def textes_interface(langue: str = None) -> dict:
    """Le bloc « interface », pour les scripts de la page (``window.SF_TEXTES``)."""
    return dict(dictionnaire(langue).get("interface", dict()))


# Emplacement d'un modèle de phrase : ce qu'il peut contenir.
_EMPLACEMENTS = {
    "n": r"\d+",
    "code": r"\d+",
    "host": r"[^\s()]+",
    "name": r"[\w.]+",
}


def _motif(modele: str) -> 're.Pattern':
    """Expression régulière d'un modèle de phrase à emplacements."""
    morceaux = re.split(r"\{(\w+)\}", modele)
    motif = ""
    vus = set()
    for i, morceau in enumerate(morceaux):
        if i % 2 == 0:
            motif += re.escape(morceau)
        elif morceau in vus:
            motif += f"(?P={morceau})"
        else:
            vus.add(morceau)
            motif += f"(?P<{morceau}>{_EMPLACEMENTS.get(morceau, '.+')})"
    return re.compile(f"^{motif}$", re.S)


def traduire_phrase(bloc: str, texte: str, langue: str = None, recursif: tuple = ("reason",)) -> str:
    """Traduit une phrase fabriquée à partir d'un modèle du bloc (« raisons »).

    Le modèle anglais (``{n} incidents, including: {reason}``) est retrouvé
    dans la phrase, ses emplacements relevés, puis remis dans le modèle
    traduit. Les emplacements nommés dans ``recursif`` sont traduits à leur
    tour. Une phrase qui ne suit aucun modèle reste telle quelle.

    Args:
        bloc (str): bloc des modèles
        texte (str): phrase anglaise
        langue (str): langue ; la langue courante si None
        recursif (tuple): emplacements à traduire eux aussi

    Returns:
        str: la phrase traduite, ou telle quelle
    """
    if not texte:
        return texte
    modeles = dictionnaire(langue).get(bloc, dict())
    if not modeles:
        return texte
    if texte in modeles:
        return modeles[texte]

    # Les modèles les plus précis d'abord : le plus de texte fixe.
    ordre = sorted(modeles, key=lambda m: -len(re.sub(r"\{\w+\}", "", m)))
    for modele in ordre:
        if "{" not in modele:
            continue
        trouve = _motif(modele).match(texte)
        if not trouve:
            continue
        valeurs = trouve.groupdict()
        for nom in recursif:
            if nom in valeurs:
                valeurs[nom] = traduire_phrase(bloc, valeurs[nom], langue, recursif)
        return remplir(modeles[modele], **valeurs)

    return texte


def traduire_titre(modele_anglais: str, modele_traduit: str, titre: str) -> str:
    """Traduit le titre d'une corrélation, fabriqué à partir du « headline » de sa règle.

    Args:
        modele_anglais (str): headline anglais de la règle (``Host found: {data}``)
        modele_traduit (str): headline traduit
        titre (str): titre écrit dans la base

    Returns:
        str: le titre traduit, ou tel quel s'il ne suit pas le modèle
    """
    if not modele_anglais or not modele_traduit or not titre:
        return titre
    champs = re.findall(r"\{([a-z\.]+)\}", modele_anglais)
    motif = ""
    noms = dict()
    for i, morceau in enumerate(re.split(r"\{[a-z\.]+\}", modele_anglais)):
        motif += re.escape(morceau)
        if i < len(champs):
            if champs[i] in noms:
                motif += f"(?P={noms[champs[i]]})"
            else:
                noms[champs[i]] = f"c{i}"
                motif += f"(?P<c{i}>.*)"
    trouve = re.match(f"^{motif}$", titre, re.S)
    if not trouve:
        return titre
    resultat = modele_traduit
    for champ, groupe in noms.items():
        resultat = resultat.replace("{" + champ + "}", trouve.group(groupe))
    return resultat
