"""実行例: /usr/bin/python3 -m unittest discover -s tests -v (tomlkit が必要)。"""

import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import tomlkit


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("codex_config", ROOT / "lib/codex-config.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class CodexConfigTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.home = self.base / "users/alice"
        self.codex = self.base / "custom-codex"
        self.codex.mkdir()
        self.config = self.codex / "config.toml"

    def test_new_config_uses_selected_home_and_is_idempotent(self):
        MODULE.configure(self.codex, self.home)
        first = self.config.read_bytes()
        data = tomlkit.parse(first.decode())
        self.assertEqual(data["sandbox_mode"], "workspace-write")
        self.assertEqual(data["approval_policy"], "on-request")
        self.assertEqual(data["approvals_reviewer"], "auto_review")
        self.assertTrue(data["sandbox_workspace_write"]["network_access"])
        self.assertEqual(data["sandbox_workspace_write"]["writable_roots"], [
            str(self.home / ".local"), str(self.home / ".cache"),
        ])
        self.assertEqual(data["mcp_servers"]["context7"]["command"], "pnpm")
        self.assertEqual(data["mcp_servers"]["context7"]["args"],
                         ["dlx", "@upstash/context7-mcp"])
        MODULE.configure(self.codex, self.home)
        self.assertEqual(self.config.read_bytes(), first)
        self.assertFalse((self.codex / "config.toml.bak").exists())

    def test_existing_settings_comments_roots_and_backup_survive(self):
        original = '''# personal settings
model = "custom-model"
approval_policy = "never"
approvals_reviewer = "user"
[mcp_servers.example]
command = "example"
[mcp_servers.context7]
command = "old-context7"
env = { "CONTEXT7_API_KEY" = "secret" }
[sandbox_workspace_write]
network_access = false
writable_roots = [
    "/srv/dev", # custom root
]
'''
        self.config.write_text(original)
        MODULE.configure(self.codex, self.home)
        updated = self.config.read_text()
        data = tomlkit.parse(updated)
        self.assertEqual(data["model"], "custom-model")
        self.assertEqual(data["approvals_reviewer"], "auto_review")
        self.assertEqual(data["mcp_servers"]["example"]["command"], "example")
        self.assertEqual(data["mcp_servers"]["context7"]["command"], "pnpm")
        self.assertEqual(data["mcp_servers"]["context7"]["env"]["CONTEXT7_API_KEY"], "secret")
        self.assertIn("# personal settings", updated)
        self.assertIn("# custom root", updated)
        self.assertIn("/srv/dev", data["sandbox_workspace_write"]["writable_roots"])
        MODULE.configure(self.codex, self.home)
        self.assertEqual(self.config.read_text(), updated)
        self.assertEqual((self.codex / "config.toml.bak").read_text(), original)

    def test_invalid_input_is_not_overwritten(self):
        for original in ('model = [', '[sandbox_workspace_write]\nwritable_roots = "bad"\n'):
            with self.subTest(original=original):
                self.config.write_text(original)
                with self.assertRaises((ValueError, TypeError)):
                    MODULE.configure(self.codex, self.home)
                self.assertEqual(self.config.read_text(), original)
                self.assertFalse((self.codex / "config.toml.bak").exists())

    def test_shell_step_resolves_user_and_passes_rtk_destination(self):
        binaries = self.base / "bin"
        binaries.mkdir()
        # スタブでアカウント DB と RTK を隔離し、sudo / 実ユーザーの設定には触れない。
        scripts = {
            "getent": '#!/bin/sh\n[ "$1" = passwd ] && [ "$2" = alice ] || exit 1\nprintf "alice:x:1234:1234::%s:/bin/sh\\n" "$TEST_USER_HOME"\n',
            "rtk": '#!/bin/sh\n[ "$*" = "init --codex --global" ] || exit 1\n[ "$HOME" = "$TEST_USER_HOME" ] || exit 1\n[ "$CODEX_HOME" = "$TEST_CODEX_DIR" ] || exit 1\nprintf "<!-- rtk-owned: stub -->\\n\\n# Command output\\n" > "$CODEX_HOME/RTK.md"\ngrep -qxF "@$CODEX_HOME/RTK.md" "$CODEX_HOME/AGENTS.md" || printf "@%s/RTK.md\\n" "$CODEX_HOME" >> "$CODEX_HOME/AGENTS.md"\n',
        }
        for name, content in scripts.items():
            path = binaries / name
            path.write_text(content)
            path.chmod(0o755)
        override = self.codex / "AGENTS.override.md"
        override.write_text("Keep my instructions.\n")
        # RTK.md / INPUT.md の参照は、本文の埋め込みに置き換わる。
        agents = self.codex / "AGENTS.md"
        agents.write_text(f"@{self.codex}/RTK.md\n@{self.codex}/INPUT.md\n\nMy own rule.\n")
        (self.codex / "INPUT.md").write_text("old\n")
        skills = self.home / ".agents/skills"
        (skills / "my-own-skill").mkdir(parents=True)
        (skills / "my-own-skill/SKILL.md").write_text("mine\n")
        (skills / "docker-compose-ops").mkdir()
        (skills / "docker-compose-ops/stale.md").write_text("old\n")
        (skills / "codex-review").mkdir()
        (skills / "codex-review/SKILL.md").write_text("old\n")
        (skills / "git-workflow").mkdir()
        (skills / "git-workflow/SKILL.md").write_text("retired\n")
        env = dict(os.environ, USER="alice", HOME=str(self.base / "wrong-home"),
                   CODEX_HOME=str(self.codex), TEST_USER_HOME=str(self.home),
                   TEST_CODEX_DIR=str(self.codex), PATH=f"{binaries}:/usr/bin:/bin")
        outputs = []
        for _ in range(2):
            result = subprocess.run([str(ROOT / "setup.sh"), "codex-config"], env=env,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            outputs.append((agents.read_text(), override.read_text()))
        self.assertEqual(outputs[0], outputs[1])
        for text in outputs[1]:
            for name in ("INPUT.md", "WORKFLOW.md", "ORCA.md"):
                self.assertEqual(text.count((ROOT / "config" / name).read_text()), 1)
            self.assertEqual(text.count("# Command output\n"), 1)
            self.assertNotIn("rtk-owned", text)
            self.assertNotIn(f"@{self.codex}/", text)
        self.assertIn("My own rule.\n", outputs[1][0])
        self.assertTrue(outputs[1][1].startswith("Keep my instructions.\n"))
        self.assertFalse((self.codex / "INPUT.md").exists())
        self.assertEqual(override.with_name("AGENTS.override.md.bak").read_text(),
                         "Keep my instructions.\n")
        roots = tomlkit.parse(self.config.read_text())["sandbox_workspace_write"]["writable_roots"]
        self.assertIn(str(self.home / ".local"), roots)
        self.assertFalse((self.base / "wrong-home").exists())
        for skill in (ROOT / "agent-skills").iterdir():
            self.assertEqual((skills / skill.name / "SKILL.md").read_text(),
                             (skill / "SKILL.md").read_text())
        self.assertEqual((skills / "my-own-skill/SKILL.md").read_text(), "mine\n")
        self.assertFalse((skills / "docker-compose-ops/stale.md").exists())
        self.assertFalse((skills / "git-workflow").exists())
        self.assertFalse((skills / "codex-review").exists())
        for filename in ("SKILL.md", "review.py"):
            self.assertEqual((skills / "cross-review" / filename).read_bytes(),
                             (ROOT / "agent-skills/cross-review" / filename).read_bytes())


if __name__ == "__main__":
    unittest.main()
