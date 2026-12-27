"""A disposable desktop environment for tests and their child processes."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class IsolatedTest(unittest.TestCase):
    def setUp(self):
        super().setUp()
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.dict(os.environ, XDG_RUNTIME_DIR=root,
                                          XDG_CONFIG_HOME=root, XDG_STATE_HOME=root))
        for key in ('HYPRLAND_INSTANCE_SIGNATURE', 'DISPLAY', 'WAYLAND_DISPLAY'):
            os.environ.pop(key, None)
