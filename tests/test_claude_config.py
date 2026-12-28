"""実行例: /usr/bin/python3 -m unittest discover -s tests -v (jq が必要)。"""

import json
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

    def test_skills_from_other_tools_survive(self):
        target = self.home / ".agents/skills/orchestration"
        target.mkdir(parents=True)
        (target / "SKILL.md").write_text("orca\n")
        skills = self.claude / "skills"
        (skills / "synced").mkdir(parents=True)
        (skills / "synced/keep.md").write_text("synced\n")
        (skills / "docker-compose-ops").mkdir()
        (skills / "docker-compose-ops/stale.md").write_text("old\n")
        (skills / "orchestration").symlink_to("../../.agents/skills/orchestration")
        for _ in range(2):
            self.install()
            self.assertTrue((skills / "orchestration").is_symlink())
            self.assertEqual((skills / "orchestration/SKILL.md").read_text(), "orca\n")
            self.assertEqual((skills / "synced/keep.md").read_text(), "synced\n")
            self.assertFalse((skills / "docker-compose-ops/stale.md").exists())

    def test_hooks_from_other_tools_survive_without_duplicates(self):
        shipped = json.loads((ROOT / ".claude/settings.json").read_text())["hooks"]

        def group(*commands, **extra):
            return dict(extra, hooks=[{"type": "command", "command": c} for c in commands])

        orca = group("orca-hook", matcher="*")
        settings = self.claude / "settings.json"
        self.claude.mkdir()
        settings.write_text(json.dumps({"model": "mine", "hooks": {
            "PreToolUse": [
                group("rtk hook claude", "my-hook", matcher="Bash"),
                group("bash $HOME/.claude/hooks/rtk-rewrite.sh", matcher="Bash"),
                orca,
            ],
            "Stop": [group("orca-hook")],
        }}))
        for _ in range(2):
            self.install()
            merged = json.loads(settings.read_text())
            self.assertEqual(merged["hooks"], {
                "PreToolUse": shipped["PreToolUse"] + [group("my-hook", matcher="Bash"), orca],
                "Stop": [group("orca-hook")],
            })


if __name__ == "__main__":
    unittest.main()
