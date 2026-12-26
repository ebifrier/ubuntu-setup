import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class AntigravityConfigTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.home = Path(self.temporary.name)
        self.rules = self.home / ".gemini/GEMINI.md"

    def install(self):
        env = dict(os.environ, HOME=str(self.home), PATH="/usr/bin:/bin")
        subprocess.run([str(ROOT / "setup.sh"), "antigravity-config"], env=env,
                       check=True, capture_output=True, text=True)
        return self.rules.read_text()

    def test_only_common_instructions(self):
        text = self.install()
        for name in ("INPUT.md", "WORKFLOW.md", "ORCA.md"):
            self.assertEqual(text.count((ROOT / "config" / name).read_text()), 1)
        self.assertNotIn("RTK", text)
        self.assertEqual(list(self.rules.parent.iterdir()), [self.rules])

    def test_reinstall_preserves_user_rules_and_references(self):
        self.rules.parent.mkdir()
        own = "My own rule.\n@INPUT.md\n@RTK.md\n"
        self.rules.write_text(own + "<!-- >>> ubuntu-setup: instructions >>> -->\n"
                              "Old instructions.\n<!-- <<< ubuntu-setup: instructions <<< -->\n"
                              "My last rule.\n")
        first = self.install()
        self.assertIn(own, first)
        self.assertIn("My last rule.", first)
        self.assertNotIn("Old instructions.", first)
        self.assertEqual(self.install(), first)
