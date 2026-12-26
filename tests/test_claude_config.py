"""実行例: /usr/bin/python3 -m unittest discover -s tests -v (jq が必要)。"""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ClaudeConfigTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.home = Path(self.temporary.name)
        self.claude = self.home / ".claude"

    def install(self):
        # claude の無い PATH で走らせ、プラグインや MCP の登録には触れない。
        env = dict(os.environ, HOME=str(self.home), PATH="/usr/bin:/bin")
        result = subprocess.run([str(ROOT / "setup.sh"), "claude-config"], env=env,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return (self.claude / "CLAUDE.md").read_text()

    def assert_embedded(self, text):
        for name in ("RTK.md", "INPUT.md", "WORKFLOW.md", "ORCA.md"):
            self.assertEqual(text.count((ROOT / "config" / name).read_text()), 1)
            self.assertNotIn(f"@{name}", text)
            self.assertFalse((self.claude / name).exists())

    def test_new_home_gets_single_file(self):
        self.assert_embedded(self.install())
        for filename in ("SKILL.md", "review.py"):
            self.assertEqual((self.claude / "skills" / "cross-review" / filename).read_bytes(),
                             (ROOT / "agent-skills/cross-review" / filename).read_bytes())

    def test_old_references_are_replaced_and_own_rules_survive(self):
        old = self.claude / "skills/codex-review"
        old.mkdir(parents=True)
        (old / "SKILL.md").write_text("old\n")
        (self.claude / "CLAUDE.md").write_text("@RTK.md\n@INPUT.md\n\nMy own rule.\n")
        (self.claude / "RTK.md").write_text("old\n")
        (self.claude / "INPUT.md").write_text("old\n")
        first = self.install()
        self.assert_embedded(first)
        self.assertFalse(old.exists())
        self.assertTrue((self.claude / "skills/cross-review/review.py").is_file())
        self.assertIn("My own rule.\n", first)
        self.assertEqual(self.install(), first)


if __name__ == "__main__":
    unittest.main()
