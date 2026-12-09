# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_tool_wappalyzer
# Purpose:      SpiderFoot plug-in for using the 'Wappalyzer' tool.
#               Tool: https://github.com/s0md3v/wappalyzer-next (successor
#               of the open source Wappalyzer, stopped in 2023)
#
# Author:      Steve Micallef <steve@binarypool.com>
#
# Created:     2022-04-02
# Copyright:   (c) Steve Micallef 2022
# Licence:     MIT
# -------------------------------------------------------------------------------

import os
import json
from subprocess import Popen, PIPE, TimeoutExpired

from spiderfoot import SpiderFootPlugin, SpiderFootEvent, SpiderFootHelpers


class sfp_tool_wappalyzer(SpiderFootPlugin):

    meta = {
        "name": "Tool - Wappalyzer",
        "summary": "Wappalyzer indentifies technologies on websites.",
        "flags": ["tool"],
        "useCases": ["Footprint", "Investigate"],
        "categories": ["Content Analysis"],
        "toolDetails": {
            "name": "Wappalyzer",
            "description": "Wappalyzer identifies technologies on websites, including content management systems, ecommerce platforms, JavaScript frameworks, analytics tools and much more.",
            "website": "https://www.wappalyzer.com/",
            "repository": "https://github.com/s0md3v/wappalyzer-next"
        }
    }

    # Programs looked up on the PATH when the path option is empty
    # (see toolPath in spiderfoot/plugin.py).
    toolPrograms = {
        'wappalyzer_path': ['wappalyzer']
    }

    # Default options
    opts = {
        "node_path": "node",
        "wappalyzer_path": "",
        "scan_type": "balanced"
    }

    # Option descriptions
    optdescs = {
        "node_path": "Path to your NodeJS binary, only used to run the old Wappalyzer cli.js. If just 'node' then it must be in your PATH.",
        "wappalyzer_path": "Path to the wappalyzer program (wappalyzer-next), or to the cli.js file of the old Wappalyzer. Leave empty to use the one found on the PATH.",
        "scan_type": "wappalyzer-next scan type: fast or balanced (HTTP only), or full (needs a Chromium browser installed for Playwright).",
    }

    # Target
    results = None
    errorState = False

    def setup(self, sfc, userOpts=dict()):
        self.sf = sfc
        self.results = self.tempStorage()

        for opt in userOpts.keys():
            self.opts[opt] = userOpts[opt]

    def watchedEvents(self):
        return ["INTERNET_NAME"]

    def producedEvents(self):
        return ["OPERATING_SYSTEM", "SOFTWARE_USED", "WEBSERVER_TECHNOLOGY"]

    # Handle events sent to this module
    def handleEvent(self, event):
        eventName = event.eventType
        srcModuleName = event.module
        eventData = event.data

        self.debug(f"Received event, {eventName}, from {srcModuleName}")

        if self.errorState:
            return

        exe = self.toolPath('wappalyzer_path')
        if not exe:
            self.toolMissing('wappalyzer_path')
            return

        if exe.endswith('/'):
            exe = f"{exe}cli.js"

        if not os.path.isfile(exe):
            self.error(f"File does not exist: {exe}")
            self.errorState = True
            return

        if not SpiderFootHelpers.sanitiseInput(eventData):
            self.debug("Invalid input, skipping.")
            return

        # Don't look up stuff twice
        if eventData in self.results:
            self.debug(f"Skipping {eventData} as already scanned.")
            return
        self.results[eventData] = True

        url = f"https://{eventData}"
        if exe.endswith(".js"):
            # The old open source Wappalyzer (cli.js, stopped in 2023).
            args = [self.opts["node_path"], exe, url]
        else:
            # wappalyzer-next: JSON report on stdout.
            args = [exe, "-i", url, "--scan-type", self.opts["scan_type"], "-oJ", "-"]

        try:
            p = Popen(args, stdout=PIPE, stderr=PIPE)
            try:
                stdout, stderr = p.communicate(input=None, timeout=120)
                if p.returncode == 0:
                    content = stdout.decode("utf-8", errors="replace")
                else:
                    self.error("Unable to read Wappalyzer content.")
                    self.error(f"Error running Wappalyzer: {stderr}, {stdout}")
                    return
            except TimeoutExpired:
                p.kill()
                stdout, stderr = p.communicate()
                self.debug("Timed out waiting for Wappalyzer to finish")
                return
        except BaseException as e:
            self.error(f"Unable to run Wappalyzer: {e}")
            return

        try:
            technologies = self.parseOutput(content)
        except (KeyError, ValueError, TypeError, AttributeError) as e:
            self.error(f"Couldn't parse the JSON output of Wappalyzer: {e}")
            self.error(f"Wappalyzer content: {content}")
            return

        for name, version, categories in technologies:
            if "Operating systems" in categories:
                etype = "OPERATING_SYSTEM"
            elif "Web servers" in categories:
                etype = "WEBSERVER_TECHNOLOGY"
            else:
                etype = "SOFTWARE_USED"
            text = f"{name} {version}" if version else name
            evt = SpiderFootEvent(etype, text, self.__name__, event)
            self.notifyListeners(evt)

    @staticmethod
    def parseOutput(content: str) -> list:
        """Technologies found, from the JSON output of either Wappalyzer.

        - old Wappalyzer (cli.js): {"technologies": [{"name": ..., "version": ...,
          "categories": [{"name": ...}]}]}
        - wappalyzer-next: {"<url>": {"<name>": {"version": ..., "categories": [...]}}}

        Args:
            content (str): JSON output

        Returns:
            list: (name, version, [category names]) for each technology
        """
        if not content or not content.strip():
            return []

        data = json.loads(content)
        ret = []

        if isinstance(data, dict) and "technologies" in data:
            for item in data["technologies"]:
                cats = [c["name"] for c in item.get("categories", [])]
                ret.append((item["name"], item.get("version") or "", cats))
            return ret

        for technologies in data.values():
            for name, info in (technologies or {}).items():
                info = info or {}
                ret.append((name, info.get("version") or "", list(info.get("categories") or [])))
        return ret


# End of sfp_tool_wappalyzer class
