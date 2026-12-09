# -*- coding: utf-8 -*-
# -------------------------------------------------------------------------------
# Name:         sfp_social`
# Purpose:      Identify the usage of popular social networks
#
# Author:      Steve Micallef <steve@binarypool.com>
#
# Created:     26/05/2013
# Copyright:   (c) Steve Micallef 2013
# Licence:     MIT
# -------------------------------------------------------------------------------

import re

from spiderfoot import SpiderFootEvent, SpiderFootPlugin

# Mastodon instances recognised in links (any site can host /@user pages,
# Medium for one, so the host has to be a known instance).
MASTODON_INSTANCES = (
    "mastodon.social", "mastodon.online", "mstdn.social", "mas.to", "mastodon.world",
    "piaille.fr", "mamot.fr", "framapiaf.org", "mastodon.xyz", "social.vivaldi.net",
    "infosec.exchange", "fosstodon.org", "hachyderm.io", "techhub.social",
)

_MASTODON_HOSTS = "|".join(re.escape(h) for h in MASTODON_INSTANCES)

# Network name: list of (regex, the first group is a username).
# A profile link ends after the name (an optional "/" and nothing else),
# so links to a post, a share button or a search are not taken.
regexps = dict({
    "LinkedIn (Individual)": [(r'.*linkedin\.com/in/([a-zA-Z0-9_\-%]+)/?$', True)],
    "LinkedIn (Company)": [(r'.*linkedin\.com/company/([a-zA-Z0-9_\-%]+)/?$', True)],
    "Github": [(r'.*github\.com/(?!(?:sponsors|orgs|features|about|topics|login|marketplace)/?$)([a-zA-Z0-9][a-zA-Z0-9\-]*)/?$', True),
               (r'.*github\.com/(?!(?:sponsors|orgs|features|about|topics|login|marketplace|apps|settings)/)([a-zA-Z0-9][a-zA-Z0-9\-]*)/[^/?#]+/?$', True)],
    "Bitbucket": [(r'.*bitbucket\.org/([a-zA-Z0-9_\-]+)/', True)],
    "Gitlab": [(r'.*gitlab\.com/(?!(?:explore|users|help)/)([a-zA-Z0-9_\-\.]+)/', True)],
    "Facebook": [(r'.*facebook\.com/(?!(?:sharer|share|dialog|plugins|tr|login|groups|events|watch|hashtag)(?:\.php)?/?$)([a-zA-Z0-9_\.]+)/?$', True)],
    "YouTube": [(r'.*youtube\.com/@([a-zA-Z0-9_\-\.]+)/?$', True),
                (r'.*youtube\.com/(?:c|user)/([a-zA-Z0-9_\-]+)/?$', True),
                (r'.*youtube\.com/channel/([a-zA-Z0-9_\-]+)/?$', False)],
    "X (Twitter)": [(r'.*(?:twitter|x)\.com/(?:#!/)?(?!(?:intent|share|home|hashtag|i|search|login|explore|privacy|tos)/?$)([a-zA-Z0-9_]{1,15})/?$', True)],
    "Instagram": [(r'.*instagram\.com/(?!(?:p|reel|reels|explore|stories|accounts)/?$)([a-zA-Z0-9_\.]+)/?$', True)],
    "TikTok": [(r'.*tiktok\.com/@([a-zA-Z0-9_\.]+)/?$', True)],
    "Bluesky": [(r'.*bsky\.app/profile/([a-zA-Z0-9\-\.]+)/?$', True)],
    "Threads": [(r'.*threads\.(?:net|com)/@([a-zA-Z0-9_\.]+)/?$', True)],
    "Mastodon": [(r'https?://(?:www\.)?(?:' + _MASTODON_HOSTS + r')/@([a-zA-Z0-9_]+)/?$', True)],
    "Telegram": [(r'.*(?:t\.me|telegram\.me)/(?!(?:joinchat|share|s|addstickers)/)(?!\+)([a-zA-Z0-9_]{5,32})/?$', True)],
    "Discord": [(r'.*(?:discord\.gg|discord\.com/invite)/([a-zA-Z0-9\-]+)/?$', False)],
    "Reddit (User)": [(r'.*reddit\.com/(?:u|user)/([a-zA-Z0-9_\-]+)/?$', True)],
    "Reddit (Community)": [(r'.*reddit\.com/r/([a-zA-Z0-9_]+)/?$', False)],
    "Twitch": [(r'.*twitch\.tv/(?!(?:directory|videos|p)/?$)([a-zA-Z0-9_]{3,25})/?$', True)],
    "Pinterest": [(r'.*pinterest\.[a-z\.]+/(?!(?:pin|search|ideas)/)([a-zA-Z0-9_]+)/?$', True)],
    "Medium": [(r'.*medium\.com/@([a-zA-Z0-9_\.\-]+)/?$', True)],
    "SlideShare": [(r'.*slideshare\.net/([a-zA-Z0-9_]+)/?$', True)],
})


class sfp_social(SpiderFootPlugin):

    meta = {
        'name': "Social Network Identifier",
        'summary': "Identify presence on social media networks such as LinkedIn, X, Instagram, TikTok, Bluesky, Mastodon and others.",
        'flags': [],
        'useCases': ["Footprint", "Passive"],
        'categories': ["Social Media"]
    }

    opts = {}

    optdescs = {
    }

    results = None

    def setup(self, sfc, userOpts=dict()):
        self.sf = sfc
        self.results = self.tempStorage()
        self.__dataSource__ = "Target Website"

        for opt in list(userOpts.keys()):
            self.opts[opt] = userOpts[opt]

    def watchedEvents(self):
        return ["LINKED_URL_EXTERNAL"]

    def producedEvents(self):
        return ["SOCIAL_MEDIA", "USERNAME"]

    def handleEvent(self, event):
        eventName = event.eventType
        srcModuleName = event.module
        eventData = event.data

        self.debug(f"Received event, {eventName}, from {srcModuleName}")

        if eventData in list(self.results.keys()):
            return

        self.results[eventData] = True

        for regexpGrp, patterns in regexps.items():
            for regex, hasUsername in patterns:
                bits = re.match(regex, eventData, re.IGNORECASE)

                if not bits:
                    continue

                self.info(f"Matched {regexpGrp} in {eventData}")
                evt = SpiderFootEvent(
                    "SOCIAL_MEDIA", f"{regexpGrp}: <SFURL>{eventData}</SFURL>",
                    self.__name__,
                    event
                )
                self.notifyListeners(evt)

                # Channel IDs, invitations and communities are not usernames
                if hasUsername:
                    un = bits.group(1)
                    evt = SpiderFootEvent("USERNAME", str(un), self.__name__, event)
                    self.notifyListeners(evt)

                # One network per link
                break
            else:
                continue
            break

# End of sfp_social class
