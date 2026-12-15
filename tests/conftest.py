"""Pytest bootstrap: stub out astrbot so plugin modules import without the framework."""
import os
import sys

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLUGIN_DIR = os.path.dirname(TESTS_DIR)

sys.path.insert(0, TESTS_DIR)
sys.path.insert(0, PLUGIN_DIR)

import astrbot_stub  # noqa: E402

astrbot_stub.install()
