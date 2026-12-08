"""Language switch for alarms: Polish (alarms_pl) or English (alarms_en) parsing and phrases.
The schedule file and the weather lookup are shared."""
import time
from datetime import datetime

from . import alarms_en, alarms_pl
from .alarms_pl import Harmonogram as Schedule  # noqa: F401
from .alarms_pl import Pogoda as Weather  # noqa: F401


def local_zone_name():
    try:
        return datetime.now().astimezone().tzinfo.key  # type: ignore[attr-defined]
    except AttributeError:
        pass
    try:
        import os
        link = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in link:
            return link.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    return "UTC"


def zone_name(conf):
    return conf["alarms"].get("timezone") or local_zone_name()


def lang_module(language):
    return alarms_pl if language == "pl" else alarms_en


def parse(text, now, zone, language):
    return lang_module(language).rozpoznaj(text, now or time.time(), zone)
