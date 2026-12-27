"""A broken user manager must not prevent launching or cause duplicate launches."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from isolated import IsolatedTest

LAUNCHER = Path(__file__).resolve().parent.parent / 'vampireslayer-launch'


class LauncherTests(IsolatedTest):
    def launch(self, refuse_scope, app_status):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runner = root / 'systemd-run'
            runner.write_text(f'#!{sys.executable}\n'
                              'import os,sys\n'
                              'if os.environ["REFUSE_SCOPE"] == "1": sys.exit(1)\n'
                              'args=sys.argv[sys.argv.index("--")+1:]\n'
                              'os.execv(args[0],args)\n')
            runner.chmod(0o755)
            count = root / 'count'
            program = ('from pathlib import Path; import sys; '
                       'p=Path(sys.argv[1]); '
                       'p.write_text(p.read_text()+"x" if p.exists() else "x"); '
                       'assert sys.argv[2] == "literal $HOME and spaces"; '
                       'sys.exit(int(sys.argv[3]))')
            result = subprocess.run([str(LAUNCHER), sys.executable, '-c', program,
                                     str(count), 'literal $HOME and spaces', str(app_status)],
                                    env={**os.environ, 'PATH': str(root)+os.pathsep+os.environ['PATH'],
                                         'XDG_RUNTIME_DIR': str(root),
                                         'REFUSE_SCOPE': '1' if refuse_scope else '0'},
                                    capture_output=True, text=True, check=False, timeout=10)
            self.assertEqual(result.returncode, app_status, result.stderr)
            self.assertEqual(count.read_text(), 'x')
            self.assertEqual(bool('launching directly' in result.stderr), refuse_scope)
            self.assertEqual(list(root.glob('vampireslayer-launch.*')), [])

    def test_scope_failure_launches_once_directly(self):
        self.launch(True, 0)

    def test_scoped_app_failure_is_not_retried(self):
        self.launch(False, 7)

    def test_scoped_app_success(self):
        self.launch(False, 0)


if __name__ == '__main__':
    unittest.main()
