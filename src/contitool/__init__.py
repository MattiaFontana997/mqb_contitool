"""ContiTool — Continental VAG MQB Gateway J533 (Renesas RH850/F1L) Toolkit.

Made by PerkTheFox
  • Website  : https://vwhacking.antonperk.com
  • Drive2   : https://www.drive2.ru/users/perkthefox/
  • Telegram : https://t.me/perkthefox

FREE COMMUNITY RESEARCH TOOL — STRICTLY NOT FOR SALE! (БЕСПЛАТНО • НЕ ДЛЯ ПРОДАЖИ!)
"""

from __future__ import annotations

__version__ = "2.3.0-rc63"

# This is a custom version. The line above stays exactly as in the official release it is based on, so that
# later releases merge without a conflict; raise FORK_BUILD for every build of our own on the same base.
UPSTREAM_VERSION = __version__
FORK_BUILD = 4
__version__ = f"{UPSTREAM_VERSION}-fork.{FORK_BUILD}"
__author__ = "PerkTheFox"
