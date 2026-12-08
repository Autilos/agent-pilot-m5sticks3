import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from agentpilot import config as cfg  # noqa: E402


@pytest.fixture
def conf(tmp_path):
    c = cfg.deep_merge(cfg.DEFAULTS, {})
    c["token"] = "t" * 32
    c["agent"]["workdir"] = str(tmp_path)
    c["alarms"]["file"] = str(tmp_path / "alarms.json")
    c["alarms"]["timezone"] = "Europe/London"
    c["notes"]["dir"] = str(tmp_path / "notes")
    c["secrets_file"] = str(tmp_path / "secrets.env")
    return c
