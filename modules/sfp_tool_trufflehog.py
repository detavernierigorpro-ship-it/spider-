# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:        sfp_tool_trufflehog
# Purpose:     SpiderFoot plug-in for using the trufflehog tool.
#              Tool: https://github.com/trufflesecurity/truffleHog
#
# Author:      <steve@binarypool.com>
#
# Created:     2022-04-02
# Copyright:   (c) Steve Micallef 2022
# Licence:     MIT
# -------------------------------------------------------------------------------

import json
import os
from subprocess import PIPE, Popen, TimeoutExpired

from spiderfoot import SpiderFootPlugin, SpiderFootEvent


class sfp_tool_trufflehog(SpiderFootPlugin):

    meta = {
        'name': "Tool - TruffleHog",
        'summary': "Searches through git repositories for high entropy strings and secrets, digging deep into commit history.",
        'flags': ["tool", "slow"],
        'useCases': ["Footprint", "Investigate"],
        'categories': ["Crawling and Scanning"],
        'toolDetails': {
            'name': "TruffleHog",
            'description': "TruffleHog searches through git repositories for secrets, "
                "digging deep into commit history and branches. This is effective at "
                "finding secrets accidentally committed.",
            'website': "https://github.com/trufflesecurity/truffleHog",
            'repository': "https://github.com/trufflesecurity/truffleHog",
        },
    }

    # Programs looked up on the PATH when the path option is empty
    # (see toolPath in spiderfoot/plugin.py).
    toolPrograms = {
        'trufflehog_path': ['trufflehog']
    }

    opts = {
        'allrepos': False,
        'trufflehog_path': ''
    }

    optdescs = {
        'trufflehog_path': "Path to your trufflehog binary. Leave empty to use the one found on the PATH.",
        'allrepos': "Search all code repositories found. By default TruffleHog only searches those linked from the target website."
    }

    results = None
    errorState = False

    def setup(self, sfc, userOpts=dict()):
        self.sf = sfc
        self.results = dict()
        self.errorState = False
        self.__dataSource__ = "Target Website"

        for opt in userOpts.keys():
            self.opts[opt] = userOpts[opt]

    def watchedEvents(self):
        return ['SOCIAL_MEDIA', 'PUBLIC_CODE_REPO']

    def producedEvents(self):
        return ['PASSWORD_COMPROMISED']

    def handleEvent(self, event):
        eventName = event.eventType
        srcModuleName = event.module
        eventData = event.data
        url = None

        self.debug(f"Received event, {eventName}, from {srcModuleName}")

        if self.errorState:
            return

        exe = self.toolPath('trufflehog_path')
        if not exe:
            self.toolMissing('trufflehog_path')
            return

        if exe.endswith('/'):
            exe = f"{exe}trufflehog"

        if not os.path.isfile(exe):
            self.error(f"File does not exist: {exe}")
            self.errorState = True
            return

        if eventName == "SOCIAL_MEDIA":
            if "github.com/" in eventData.lower() or "gitlab.com/" in eventData.lower() or "bitbucket.org/" in eventData.lower():
                try:
                    url = eventData.split(": ")[1].replace("<SFURL>", "").replace("</SFURL>", "")
                except BaseException:
                    self.debug("Unable to extract repository URL, skipping.")
                    return
            else:
                return

        if eventName == "PUBLIC_CODE_REPO" and self.opts['allrepos']:
            if "github.com/" in eventData.lower() or "gitlab.com/" in eventData.lower() or "bitbucket.org/" in eventData.lower():
                try:
                    url = eventData.split("\n")[1].replace("URL: ", "")
                except BaseException:
                    self.debug("Unable to extract repository URL, skipping.")
                    return
            else:
                return

        if not url:
            return

        if url in self.results:
            self.debug(f"Skipping {url} as already scanned.")
            return

        self.results[url] = True

        # TruffleHog 3: "git" source, one JSON object per line. Found secrets
        # are not verified: verifying would send them to the service they
        # belong to. No self-update during a scan.
        args = [
            exe,
            'git',
            url,
            '--json',
            '--no-verification',
            '--no-update',
        ]

        try:
            p = Popen(args, stdout=PIPE, stderr=PIPE)
            out, _ = p.communicate(input=None, timeout=600)
            stdout = out.decode('utf-8', errors='replace')
        except TimeoutExpired:
            p.kill()
            stdout, stderr = p.communicate()
            self.debug(f"Timed out waiting for trufflehog to finish on {url}")
            return
        except Exception as e:
            self.error(f"Unable to run trufflehog: {e}")
            return

        if not stdout:
            self.debug(f"trufflehog returned no output for {url}")
            return

        for row in stdout.split("\n"):
            row = row.strip()
            if len(row) == 0:
                continue
            try:
                rowjson = json.loads(row)
            except BaseException as e:
                self.error(f"Could not parse trufflehog output as JSON: {row}\nException: {e}")
                continue

            descr = self.describeFinding(rowjson)
            evt = SpiderFootEvent('PASSWORD_COMPROMISED', descr, self.__name__, event)
            self.notifyListeners(evt)

        return

    @staticmethod
    def describeFinding(finding: dict) -> str:
        """Readable text for one secret found by TruffleHog.

        TruffleHog 3 gives the detector, the secret and where it was found
        (SourceMetadata.Data.Git); TruffleHog 2 gave flat keys, kept as they are.

        Args:
            finding (dict): one JSON object of TruffleHog's output

        Returns:
            str: description
        """
        if "DetectorName" not in finding:
            return "\n".join(
                f"{k}: {finding[k]}"
                for k in finding
                if k not in ["diff", "printDiff"]
            )

        lines = [
            f"Detector: {finding.get('DetectorName')}",
            f"Verified: {finding.get('Verified')}",
            f"Secret: {finding.get('Redacted') or finding.get('Raw')}",
        ]
        git = ((finding.get("SourceMetadata") or {}).get("Data") or {}).get("Git") or {}
        for key, label in [("repository", "Repository"), ("file", "File"), ("line", "Line"),
                           ("commit", "Commit"), ("timestamp", "Date")]:
            if git.get(key):
                lines.append(f"{label}: {git[key]}")
        return "\n".join(lines)


# End of sfp_tool_trufflehog class
