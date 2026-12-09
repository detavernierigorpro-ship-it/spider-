# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         confidence
# Purpose:      Default confidence (0-100) of the events of each module.
#
# Licence:      MIT
# -------------------------------------------------------------------------------
"""Note de fiabilité par défaut des découvertes, selon la nature de la source.

Chaque découverte (``SpiderFootEvent``) a une note ``confidence`` de 0 à 100.
Aucun module ne la remplissait. Cette table donne une valeur par défaut à
chaque module, selon sa famille :

====================  =====  ==================================================
Famille               Note   Ce que c'est
====================  =====  ==================================================
``verifie``           100    fait technique vérifié directement : DNS résolu,
                             certificat lu, page de la cible lue, port ouvert
``officiel``          90     base officielle : RIR, registre, RDAP/WHOIS,
                             journaux de certificats, chaîne de blocs
``reputation``        75     liste ou service de réputation tiers, base
                             d'observation spécialisée (Shodan…)
``tiers``             60     moteur de recherche, page web d'un tiers, base
                             communautaire, DNS passif
``devine``            40     deviné ou déduit : noms essayés, domaines
                             ressemblants, format d'e-mail supposé,
                             géolocalisation à la ville
====================  =====  ==================================================

La famille vient d'abord de la catégorie du module (``meta['categories']``,
``CATEGORY_FAMILY``), puis des exceptions mises à la main (``MODULE_FAMILY``).

Les modules d'extraction (catégorie « Content Analysis » : e-mails, téléphones,
noms… tirés d'un texte) ne peuvent pas être plus sûrs que le texte d'où ils
tirent : leur note est plafonnée par celle de la découverte source.

Un module peut toujours fixer sa propre valeur (``evt.confidence = 80``) :
la table ne s'applique que s'il ne l'a pas fait.
"""

FAMILIES = {
    'verifie': 100,
    'officiel': 90,
    'reputation': 75,
    'tiers': 60,
    'devine': 40,
}

FAMILY_LABELS = {
    'verifie': "fait vérifié directement",
    'officiel': "base officielle",
    'reputation': "réputation ou observation tierce",
    'tiers': "moteur de recherche ou base tierce",
    'devine': "deviné ou déduit",
}

# Famille par défaut selon la catégorie du module.
CATEGORY_FAMILY = {
    'DNS': 'verifie',
    'Crawling and Scanning': 'verifie',
    'Content Analysis': 'verifie',
    'Public Registries': 'officiel',
    'Reputation Systems': 'reputation',
    'Search Engines': 'tiers',
    'Passive DNS': 'tiers',
    'Social Media': 'tiers',
    'Leaks, Dumps and Breaches': 'tiers',
    'Secondary Networks': 'tiers',
    'Real World': 'tiers',
}

# Famille d'un module sans catégorie connue.
DEFAULT_FAMILY = 'verifie'

# Exceptions mises à la main, quand la catégorie ne dit pas la nature de la source.
MODULE_FAMILY = {
    # Deviné ou déduit
    'sfp_similar': 'devine',              # domaines ressemblants
    'sfp_tldsearch': 'devine',            # même nom dans d'autres extensions
    'sfp_tool_dnstwist': 'devine',        # domaines ressemblants
    'sfp_s3bucket': 'devine',             # noms de buckets essayés
    'sfp_azureblobstorage': 'devine',
    'sfp_googleobjectstorage': 'devine',
    'sfp_digitaloceanspace': 'devine',
    'sfp_accounts': 'devine',             # même pseudo sur d'autres sites
    'sfp_tool_maigret': 'devine',         # même pseudo sur d'autres sites, profils lus
    'sfp_mastodon': 'devine',             # même pseudo sur des instances Mastodon
    'sfp_bluesky': 'devine',              # même pseudo sur Bluesky (un domaine prouvé : 90, fixé par le module)
    'sfp_socialprofiles': 'devine',       # profils cherchés par nom
    'sfp_names': 'devine',                # noms de personnes repérés dans un texte
    'sfp_countryname': 'devine',          # pays déduit d'une extension ou d'un indicatif
    'sfp_ipapico': 'devine',              # géolocalisation d'IP
    'sfp_ipapicom': 'devine',
    'sfp_ipinfo': 'devine',
    'sfp_ipstack': 'devine',
    'sfp_subdomain_takeover': 'tiers',    # déduit d'une signature de service

    # Base officielle
    'sfp_crt': 'officiel',                # journaux de transparence des certificats
    'sfp_certspotter': 'officiel',
    'sfp_gleif': 'officiel',              # registre mondial des entités juridiques
    'sfp_opencorporates': 'officiel',     # registres du commerce
    'sfp_jsonwhoiscom': 'officiel',       # WHOIS
    'sfp_whoxy': 'officiel',
    'sfp_archiveorg': 'officiel',         # copie fidèle d'une page, mais ancienne

    # Base communautaire (la catégorie disait registre public)
    'sfp_pgp': 'tiers',                   # n'importe qui dépose une clé
    'sfp_keybase': 'tiers',
    'sfp_wikidata': 'tiers',              # base libre tenue par sa communauté

    # Réputation ou observation tierce spécialisée
    'sfp_shodan': 'reputation',           # bases d'observation d'Internet
    'sfp_shodaninternetdb': 'reputation',
    'sfp_censys': 'reputation',
    'sfp_binaryedge': 'reputation',
    'sfp_fullhunt': 'reputation',
    'sfp_leakix': 'reputation',
    'sfp_haveibeenpwned': 'reputation',   # base de fuites vérifiées
    'sfp_zoneh': 'reputation',            # archive des défigurations
    'sfp_emailrep': 'reputation',
    'sfp_focsec': 'reputation',
    'sfp_torexits': 'reputation',         # liste des sorties Tor
    'sfp_multiproxy': 'reputation',
    'sfp_hosting': 'reputation',          # listes des plages des hébergeurs
    'sfp_seon': 'reputation',
    'sfp_textmagic': 'reputation',        # opérateur d'un numéro
    'sfp_twilio': 'reputation',

    # Moteur ou base tierce (la catégorie disait réputation ou analyse de contenu)
    'sfp_circllu': 'tiers',               # DNS passif
    'sfp_grayhatwarfare': 'tiers',        # moteur de recherche de buckets
    'sfp_nameapi': 'tiers',
    'sfp_stackoverflow': 'tiers',         # recherche dans un site tiers
    'sfp_whatcms': 'tiers',               # service tiers d'identification
    'sfp_company': 'tiers',               # nom d'entreprise repéré dans un texte
}

# Modules qui tirent leurs découvertes du texte d'une autre découverte :
# leur note est plafonnée par celle de la découverte source.
INHERIT_CATEGORIES = {'Content Analysis'}

# Modules internes : pas de note par défaut à calculer.
INTERNAL_MODULES = {'sfp__stor_db', 'sfp__stor_stdout', 'SpiderFoot UI', ''}


def moduleFamily(moduleName: str, meta: dict) -> str:
    """Famille d'un module.

    Args:
        moduleName (str): nom du module, par exemple ``sfp_crt``
        meta (dict): meta du module

    Returns:
        str: clé de ``FAMILIES``
    """
    if moduleName in MODULE_FAMILY:
        return MODULE_FAMILY[moduleName]

    for category in (meta or {}).get('categories', []) or []:
        if category in CATEGORY_FAMILY:
            return CATEGORY_FAMILY[category]

    return DEFAULT_FAMILY


def moduleConfidence(moduleName: str, meta: dict) -> int:
    """Note par défaut des découvertes d'un module.

    Args:
        moduleName (str): nom du module
        meta (dict): meta du module

    Returns:
        int: note de 0 à 100
    """
    if moduleName in INTERNAL_MODULES:
        return 100
    return FAMILIES[moduleFamily(moduleName, meta)]


def inheritsSourceConfidence(moduleName: str, meta: dict) -> bool:
    """Le module tire ses découvertes du texte d'une autre découverte.

    Args:
        moduleName (str): nom du module
        meta (dict): meta du module

    Returns:
        bool: la note est plafonnée par celle de la découverte source
    """
    categories = (meta or {}).get('categories', []) or []
    return any(c in INHERIT_CATEGORIES for c in categories)


def summary(modules: dict) -> dict:
    """Nombre de modules par famille.

    Args:
        modules (dict): nom du module -> meta

    Returns:
        dict: famille -> liste des modules
    """
    ret = {f: [] for f in FAMILIES}
    for name, meta in modules.items():
        if name in INTERNAL_MODULES or name.startswith('sfp__'):
            continue
        ret[moduleFamily(name, meta)].append(name)
    return ret
