# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_tool_subfinder
# Purpose:      Find the subdomains of a domain with a local subfinder
#               installation (passive sources only, no key needed).
#
# Licence:     MIT
# -------------------------------------------------------------------------------

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from subprocess import PIPE, Popen, TimeoutExpired

from spiderfoot import SpiderFootEvent, SpiderFootHelpers, SpiderFootPlugin


class sfp_tool_subfinder(SpiderFootPlugin):

    meta = {
        'name': "Tool - subfinder",
        'summary': "Find the subdomains of the target's domains from passive sources (certificates, archives, DNS datasets), using a local subfinder installation.",
        'flags': ["tool"],
        'useCases': ["Footprint", "Investigate", "Passive"],
        'categories': ["Passive DNS"],
        'toolDetails': {
            'name': "subfinder",
            'description': "subfinder is a subdomain discovery tool by ProjectDiscovery. "
            "It only queries passive online sources (certificate transparency logs, web archives, "
            "public DNS datasets) and never touches the target. Most sources need no key; "
            "free keys, set in its own configuration, add more.",
            'website': 'https://github.com/projectdiscovery/subfinder',
            'repository': 'https://github.com/projectdiscovery/subfinder'
        },
    }

    # Programs looked up on the PATH when the path option is empty
    # (see toolPath in spiderfoot/plugin.py).
    toolPrograms = {
        'subfinderpath': ['subfinder']
    }

    opts = {
        'subfinderpath': "",
        'allsources': True,
        'maxtime': 5,
        'verify': True,
    }

    optdescs = {
        'subfinderpath': "Path to the subfinder program. Leave empty to use the subfinder program found on the PATH.",
        'allsources': "Query all the sources, not only the fast ones (slower, finds more).",
        'maxtime': "Minutes subfinder may spend on one domain.",
        'verify': "Check that each subdomain found still resolves? The others are reported as unresolved (many old names no longer exist).",
    }

    # A host name as subfinder writes it (wildcards and odd entries left out)
    HOST = re.compile(r"^[a-z0-9_]([a-z0-9_-]*[a-z0-9_])?(\.[a-z0-9_]([a-z0-9_-]*[a-z0-9_])?)+$")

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
        return ["DOMAIN_NAME"]

    def producedEvents(self):
        return ["INTERNET_NAME", "INTERNET_NAME_UNRESOLVED", "RAW_RIR_DATA"]

    def command(self, exe: str, domain: str) -> list:
        cmd = [exe, "-d", domain, "-silent", "-oJ", "-cs", "-duc",
               "-max-time", str(int(self.opts['maxtime']))]
        if self.opts['allsources']:
            cmd.append("-all")
        return cmd

    @staticmethod
    def readOutput(output: str) -> dict:
        """subfinder's JSON lines -> host: sorted sources."""
        found = dict()
        for line in output.splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict):
                continue
            host = str(row.get('host') or '').strip().lower().rstrip('.')
            if not host:
                continue
            sources = row.get('sources') or ([row['source']] if row.get('source') else [])
            found.setdefault(host, set()).update(sources)
        return {host: sorted(sources) for host, sources in found.items()}

    def runSubfinder(self, exe: str, domain: str) -> dict:
        """Run subfinder on a domain; None if it could not run."""
        env = dict(os.environ)
        # subfinder writes its configuration in ~/.config/subfinder
        env.setdefault('XDG_CONFIG_HOME', str(SpiderFootHelpers.cachePath()))
        p = Popen(self.command(exe, domain), stdout=PIPE, stderr=PIPE, env=env)
        try:
            stdout, stderr = p.communicate(input=None, timeout=int(self.opts['maxtime']) * 60 + 60)
        except TimeoutExpired:
            p.kill()
            p.communicate()
            self.error(f"subfinder took too long on {domain}, stopped.")
            return None

        if p.returncode != 0:
            self.error(f"subfinder failed on {domain} (exit code {p.returncode}).")
            self.debug(f"subfinder output: {stderr}")
            return None

        return self.readOutput(stdout.decode('utf-8', errors='replace'))

    def resolves(self, host: str) -> bool:
        return bool(self.sf.resolveHost(host) or self.sf.resolveHost6(host))

    def handleEvent(self, event):
        eventData = event.data.lower()

        self.debug(f"Received event, {event.eventType}, from {event.module}")

        if self.errorState:
            return

        if eventData in self.results:
            return
        self.results[eventData] = True

        # Passed on the command line: never read as an option
        if eventData.startswith("-") or "." not in eventData or not self.HOST.match(eventData):
            self.debug(f"Invalid domain {eventData}, skipped.")
            return

        exe = self.toolPath('subfinderpath')
        if not exe:
            self.toolMissing('subfinderpath')
            return

        found = self.runSubfinder(exe, eventData)
        if found is None:
            return

        hosts = [h for h in sorted(found)
                 if h != eventData and h not in self.results
                 and self.HOST.match(h)
                 and self.getTarget().matches(h, includeChildren=True, includeParents=True)]
        self.info(f"subfinder found {len(hosts)} subdomains of {eventData}")

        if hosts:
            raw = SpiderFootEvent("RAW_RIR_DATA", json.dumps({h: found[h] for h in hosts}, ensure_ascii=False),
                                  self.__name__, event)
            self.notifyListeners(raw)

        resolved = dict()
        if self.opts['verify'] and hosts:
            with ThreadPoolExecutor(max_workers=20) as pool:
                resolved = dict(zip(hosts, pool.map(self.resolves, hosts)))

        for host in hosts:
            if self.checkForStop():
                return
            self.results[host] = True
            etype = "INTERNET_NAME"
            if self.opts['verify'] and not resolved.get(host):
                etype = "INTERNET_NAME_UNRESOLVED"
            evt = SpiderFootEvent(etype, host, self.__name__, event)
            self.notifyListeners(evt)

# End of sfp_tool_subfinder class
