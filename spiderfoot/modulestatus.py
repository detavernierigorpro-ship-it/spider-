# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         modulestatus
# Purpose:      Track, for each module of a scan, whether it found something,
#               found nothing, failed, or could not run (missing API key).
#
# Licence:      MIT
# -------------------------------------------------------------------------------
"""État des modules d'un scan.

Un module qui échoue (service fermé, refus, délai dépassé, exception) se
taisait comme un module qui n'a rien trouvé. Ce fichier tient, pour chaque
module, ce qui s'est passé pendant le scan, et en tire un état parmi :

- ``FOUND``   : a trouvé (N découvertes)
- ``NOTHING`` : rien trouvé
- ``FAILED``  : en panne (raison courte)
- ``NOKEY``   : non lancé (clé absente, ou outil externe absent)

Les états et les raisons sont écrits en anglais (dans la base et sur la
ligne de commande) ; l'interface web les traduit à l'affichage
(``spiderfoot/i18n``, blocs « etats » et « raisons »).

Le relevé se fait en commun, pas module par module :

- ``SpiderFootPlugin`` compte les découvertes produites et reçues, les appels
  à ``self.error(...)``, les exceptions et ``errorState`` ;
- ``SpiderFoot.fetchUrl`` signale chaque appel réseau réussi ou en échec au
  module en cours (connu par le fil d'exécution, voir ``set_current``) ;
- ``SpiderFootScanner`` calcule les états à la fin et les range dans la base.
"""

import re
import threading
import urllib.parse

FOUND = "FOUND"
NOTHING = "NOTHING"
FAILED = "FAILED"
NOKEY = "NOKEY"

STATUS_LABELS = {
    FOUND: "found",
    NOTHING: "nothing found",
    FAILED: "failed",
    NOKEY: "not run",
}

# Raisons de l'état NOKEY.
REASON_NOKEY = "missing API key"
REASON_NOTOOL = "tool not installed"

# Longueur maximale d'une raison, pour rester lisible dans un tableau.
REASON_MAX = 160

# Options qui portent une clé ou un identifiant de service.
_KEY_OPT = re.compile(r"api_key|apikey|^username$|^password$|^user_id$", re.IGNORECASE)

# Messages des modules qui disent qu'une clé manque.
_MISSING_KEY_MSG = re.compile(
    r"did not set (an? )?(api|google|client|account|credential|.*key|.*password|.*token)",
    re.IGNORECASE,
)

_local = threading.local()


def set_current(tracker: 'ModuleStatus') -> 'ModuleStatus':
    """Note le module en cours sur ce fil d'exécution.

    Args:
        tracker (ModuleStatus): relevé du module, ou None

    Returns:
        ModuleStatus: le relevé noté avant, à remettre ensuite
    """
    previous = getattr(_local, "tracker", None)
    _local.tracker = tracker
    return previous


def current() -> 'ModuleStatus':
    """Relevé du module en cours sur ce fil d'exécution, ou None."""
    return getattr(_local, "tracker", None)


def short_reason(text: str) -> str:
    """Raison courte : première ligne, longueur limitée."""
    if text is None:
        return ""
    text = str(text).strip().splitlines()[0] if str(text).strip() else ""
    if len(text) > REASON_MAX:
        text = text[:REASON_MAX - 1] + "…"
    return text


def describe_exception(e: BaseException) -> str:
    """Nom court d'une erreur réseau, quand on la reconnaît (en anglais,
    traduit à l'affichage par l'interface web)."""
    name = e.__class__.__name__
    text = str(e)
    if "Timeout" in name or "timed out" in text.lower():
        return "timed out"
    if "SSLError" in name:
        return "certificate or encryption error"
    if "ConnectionError" in name or "NameResolution" in text or "Failed to establish" in text:
        return "connection failed"
    if "TooManyRedirects" in name:
        return "too many redirects"
    return short_reason(f"{name}: {text}")


def describe_http_code(code: int) -> str:
    """Raison courte pour un code HTTP en échec, ou None si le code est normal.

    404 est attendu (« rien à cet endroit ») et ne compte pas comme une panne.
    """
    if code < 400 or code == 404:
        return None
    if code in (401, 403):
        return f"access denied (HTTP {code})"
    if code == 429:
        return "too many requests (HTTP 429)"
    if code >= 500:
        return f"service error (HTTP {code})"
    return f"request refused (HTTP {code})"


def key_options(opts: dict) -> list:
    """Noms des options qui portent une clé ou un identifiant."""
    return [k for k in opts if _KEY_OPT.search(k)]


def missing_key(meta: dict, opts: dict) -> bool:
    """Un module à clé dont toutes les options de clé sont vides.

    Args:
        meta (dict): meta du module
        opts (dict): options du module

    Returns:
        bool: la clé manque
    """
    if not meta or "apikey" not in meta.get("flags", []):
        return False
    keys = key_options(opts or {})
    if not keys:
        return False
    return all(not str(opts.get(k) or "").strip() for k in keys)


class ModuleStatus:
    """Relevé de ce qui arrive à un module pendant un scan."""

    def __init__(self, module: str) -> None:
        self.module = module
        self._lock = threading.Lock()
        self.produced = 0
        self.received = 0
        self.errors = 0
        self.firstError = None
        self.exceptions = 0
        self.firstException = None
        self.netFailures = 0
        self.firstNetFailure = None
        self.netSuccesses = 0
        self.noKey = False
        self.noTool = False
        self.loadFailure = None
        self.targetMatcher = None

    def eventProduced(self) -> None:
        with self._lock:
            self.produced += 1

    def eventReceived(self) -> None:
        with self._lock:
            self.received += 1

    def error(self, message: str) -> None:
        """Un ``self.error(...)`` du module."""
        with self._lock:
            if _MISSING_KEY_MSG.search(str(message)):
                self.noKey = True
                return
            self.errors += 1
            if self.firstError is None:
                self.firstError = short_reason(message)

    def exception(self, e: BaseException) -> None:
        """Une exception sortie du code du module."""
        with self._lock:
            self.exceptions += 1
            if self.firstException is None:
                self.firstException = short_reason(f"exception {e.__class__.__name__}: {e}")

    def setNoKey(self) -> None:
        with self._lock:
            self.noKey = True

    def setNoTool(self) -> None:
        """L'outil externe du module n'est pas installé."""
        with self._lock:
            self.noTool = True

    def setLoadFailure(self, reason: str) -> None:
        with self._lock:
            self.loadFailure = short_reason(reason)

    def isTargetUrl(self, url: str) -> bool:
        """L'adresse appartient à la cible : sa réponse ne dit rien de la santé du module."""
        if self.targetMatcher is None:
            return False
        try:
            host = urllib.parse.urlparse(url).hostname
        except Exception:
            return False
        if not host:
            return False
        try:
            return bool(self.targetMatcher(host))
        except Exception:
            return False

    def network(self, url: str, code: str = None, error: BaseException = None) -> None:
        """Un appel réseau du module : réussi, ou en échec avec sa raison.

        Args:
            url (str): adresse appelée
            code (str): code HTTP reçu
            error (BaseException): erreur levée, s'il n'y a pas eu de réponse
        """
        if self.isTargetUrl(url):
            return

        reason = None
        if error is not None:
            reason = describe_exception(error)
        elif code is not None:
            try:
                reason = describe_http_code(int(code))
            except (TypeError, ValueError):
                reason = None
        else:
            return

        with self._lock:
            if reason is None:
                self.netSuccesses += 1
                return
            self.netFailures += 1
            if self.firstNetFailure is None:
                try:
                    host = urllib.parse.urlparse(url).hostname or url
                except Exception:
                    host = url
                self.firstNetFailure = short_reason(f"{reason} ({host})")

    def result(self, errorState: bool = False) -> tuple:
        """État final du module.

        Args:
            errorState (bool): le module s'est arrêté sur une erreur

        Returns:
            tuple: (état, nombre de découvertes, nombre d'incidents, raison)
        """
        with self._lock:
            incidents = self.errors + self.exceptions + self.netFailures
            # The network reason first: "timed out (host)" says more than
            # the module's own "Unable to fetch ..." that usually follows it.
            # Reasons are written in English; the web interface translates
            # them when it shows them (spiderfoot/i18n, block "raisons").
            problem = self.firstException or self.firstNetFailure or self.firstError

            if self.loadFailure:
                return (FAILED, 0, incidents + 1, self.loadFailure)

            if self.noTool and self.produced == 0:
                return (NOKEY, 0, incidents, REASON_NOTOOL)

            # "No key" only if the module did nothing: some modules fall back
            # on a public key (Leak-Lookup) and do run, then succeed or fail.
            ranAnyway = self.netSuccesses or self.netFailures or self.errors or self.exceptions
            if self.noKey and self.produced == 0 and not ranAnyway:
                return (NOKEY, 0, incidents, REASON_NOKEY)

            if errorState:
                reason = problem or "stopped on an error"
                if self.produced:
                    reason = short_reason(f"{reason}; stopped after {self.produced} event(s)")
                return (FAILED, self.produced, max(incidents, 1), reason)

            if self.produced > 0:
                reason = ""
                if incidents:
                    reason = short_reason(f"{incidents} incident(s), including: {problem}")
                return (FOUND, self.produced, incidents, reason)

            if self.exceptions or self.errors:
                reason = problem
                if incidents > 1:
                    reason = short_reason(f"{incidents} incidents, including: {problem}")
                return (FAILED, 0, incidents, reason)

            if self.netFailures and not self.netSuccesses:
                reason = self.firstNetFailure
                if incidents > 1:
                    reason = short_reason(f"{incidents} network failures, including: {reason}")
                return (FAILED, 0, incidents, reason)

            if self.received == 0:
                return (NOTHING, 0, incidents, "no data received to examine")

            reason = ""
            if incidents:
                reason = short_reason(f"{incidents} incident(s), including: {problem}")
            return (NOTHING, 0, incidents, reason)


def label(status: str, events: int = 0, reason: str = "") -> str:
    """Texte lisible d'un état, en anglais : « found (3 events) », « failed (timed out) »."""
    text = STATUS_LABELS.get(status, status)
    if status == FOUND:
        text = f"{text} ({events} event{'s' if events > 1 else ''})"
    elif reason:
        text = f"{text} ({reason})"
    return text
