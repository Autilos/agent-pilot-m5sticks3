"""Optional fun: "play Jingle Bells" / "zagraj kolędę" plays a public-domain melody on the device.

Recognised locally on the server; nothing goes to the agent. The melody itself lives in the firmware
(firmware/src/logic.h, jingleBells()), the server only answers {"song": "jingle"}.
"""
import re

_PATTERNS = [
    re.compile(r"\b(?:play|sing)\b.{0,20}\b(?:jingle\s*bells?|a\s+(?:christmas\s+)?carol|christmas\s+(?:song|carol))\b"),
    re.compile(r"\b(?:zagraj|zaśpiewaj|zaspiewaj|puść|pusc)\b.{0,20}\b(?:kolęd\w*|koled\w*|kolend\w*|jingle\s*bells?|"
               r"d[żz]ingel\s*bel\w*|świąteczn\w*|swiateczn\w*)"),
]


def match(text):
    """Returns "jingle" for a carol request, otherwise None. Long sentences are left to the agent."""
    t = " ".join(str(text or "").lower().split()).strip(" .!?,")
    if not t or len(t) > 60:
        return None
    return "jingle" if any(p.search(t) for p in _PATTERNS) else None
