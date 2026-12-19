"""Check the launch contract from outside the repository without a display."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class LauncherTests(unittest.TestCase):
    def test_explicit_2d_and_3d_fallback(self):
        with tempfile.TemporaryDirectory() as layout:
            root = Path(layout) / 'checkout'
            venv = root / '.venv' / 'bin'
            venv.mkdir(parents=True)
            source = Path(__file__).with_name('start-ocean-notes.sh')
            script = root / source.name
            shutil.copyfile(source, script)
            fake_python = venv / 'python'
            fake_python.write_text(
                '#!/bin/bash\n'
                'test -f start-ocean-notes.sh || exit 99\n'
                'printf "%s\\n" "$*"\n'
                'if [[ $* == *lagoon.py* ]]; then exit "${LAGOON_EXIT:-0}"; fi\n'
            )
            fake_python.chmod(0o755)
            for args, status, code, output in (
                (['--2d', '--test'], '0', 0, '-B main.py --test\n'),
                (['--test'], '0', 0, '-B lagoon.py --test\n'),
                (['--test'], '75', 0, '-B lagoon.py --test\n-B main.py --test\n'),
                ([], '1', 1, '-B lagoon.py\n'),
            ):
                with self.subTest(args=args, status=status):
                    run = subprocess.run(['bash', script, *args], cwd=layout, text=True,
                                         env={**os.environ, 'LAGOON_EXIT': status}, capture_output=True)
                    self.assertEqual(run.returncode, code)
                    self.assertEqual(run.stdout, output)
