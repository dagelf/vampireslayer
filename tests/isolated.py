"""A disposable desktop environment for tests and their child processes."""
import os
import tempfile
import unittest
from unittest import mock


class IsolatedTest(unittest.TestCase):
    def setUp(self):
        super().setUp()
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.dict(os.environ, XDG_RUNTIME_DIR=root,
                                          XDG_CONFIG_HOME=root, XDG_STATE_HOME=root))
        for key in ('HYPRLAND_INSTANCE_SIGNATURE', 'DISPLAY', 'WAYLAND_DISPLAY'):
            os.environ.pop(key, None)
