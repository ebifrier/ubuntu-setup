"""実行例: /usr/bin/python3 -m unittest discover -s tests -v"""

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "cross_review", ROOT / "agent-skills/cross-review/review.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def finding(title, line, priority=2, file="m.py"):
    return {"priority": priority, "title": title, "file": file,
            "line_start": line, "line_end": line, "body": f"{title} の説明"}


class CrossReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.d = Path(tmp.name) / "work"
        self.cwd = Path.cwd()
        import os
        os.chdir(self.repo)
        self.addCleanup(os.chdir, self.cwd)
        self.run_cmd("init", str(self.d), "--base", "main", "--rounds", "2")

    def run_cmd(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            MODULE.main(list(args))
        return out.getvalue()

    def fails(self, *args):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            self.run_cmd(*args)
        return err.getvalue()

    def codex(self, n, *findings, summary="所見"):
        (self.d / f"codex-{n}.json").write_text(
            json.dumps({"summary": summary, "findings": list(findings)}))

    def prepare_review(self, by):
        self.run_cmd("init", str(self.d), "--uncommitted", "--by", by, "--force")
        (self.d / "context.md").write_text("依頼原文と確定した仕様")
        self.run_cmd("prompt", str(self.d), "1")

    def test_non_utf8_diff_preserves_readable_text(self):
        # 文字コードを変えた差分では、削除行と追加行の文字コードが異なる。
        for encoding in ("shift_jis", "euc_jp"):
            (self.repo / f"{encoding}.txt").write_text("old 日本語\n", encoding=encoding)
        MODULE.git(self.repo, "add", "shift_jis.txt", "euc_jp.txt")
        MODULE.git(self.repo, "-c", "user.name=Test", "-c", "user.email=test@example.com",
                   "commit", "--no-gpg-sign", "-m", "変換前")
        for encoding in ("shift_jis", "euc_jp"):
            (self.repo / f"{encoding}.txt").write_text("new 日本語\n", encoding="utf-8")

        for target in ({"kind": "uncommitted"}, {"kind": "base", "ref": "HEAD"},
                       {"kind": "commit", "ref": "HEAD"}):
            with self.subTest(target=target):
                diff, _ = MODULE.target_diff(self.repo, target)
                self.assertEqual(diff.count("old \ufffd"), 2)
                if target["kind"] != "commit":
                    self.assertEqual(diff.count("+new 日本語"), 2)

    def test_claude_readonly_review(self):
        self.prepare_review("claude")
        result = {"summary": "確認済み", "findings": [finding("判定を直す", 1)]}

        def run(cmd, **kwargs):
            self.assertEqual(cmd[:2], ["claude", "-p"])
            self.assertEqual(kwargs["cwd"], str(self.repo))
            self.assertIn("--no-session-persistence", cmd)
            self.assertIn("--strict-mcp-config", cmd)
            self.assertIn("--restricted", cmd)
            self.assertEqual(cmd[cmd.index("--permission-mode") + 1], "dontAsk")
            self.assertEqual(set(cmd[cmd.index("--tools") + 1].split(",")), {"Read", "Glob", "Grep"})
            self.assertEqual(json.loads(cmd[cmd.index("--json-schema") + 1]), MODULE.SCHEMA)
            self.assertEqual(cmd[cmd.index("--output-format") + 1], "json")
            self.assertIn("依頼原文と確定した仕様", kwargs["input"])
            self.assertIn("+変更後", kwargs["input"])
            self.assertIn("未追跡.py", kwargs["input"])
            json.dump({"is_error": False, "structured_output": result}, kwargs["stdout"])
            return subprocess.CompletedProcess(cmd, 0)

        with patch.object(MODULE, "target_diff", return_value=("+変更後", ["未追跡.py"])), \
                patch.object(subprocess, "run", run):
            self.run_cmd("run", str(self.d), "1")
        self.assertIn("判定を直す", self.run_cmd("parse", str(self.d), "1"))
        self.run_cmd("set", str(self.d), "1-1", "却下", "--reason", "確認済み")
        self.assertIn("Claude レビューの結果", self.run_cmd("report", str(self.d)))

    def test_claude_failure_does_not_leave_a_result(self):
        self.prepare_review("claude")
        out = self.d / "claude-1.json"
        ok = {"summary": "所見", "findings": []}
        for raw in ("invalid", "{}", '{"structured_output":{}}',
                    json.dumps({"is_error": True, "structured_output": ok}),
                    json.dumps({"permission_denials": [{"tool_name": "Read"}], "structured_output": ok})):
            def run(cmd, **kwargs):
                kwargs["stdout"].write(raw)
                return subprocess.CompletedProcess(cmd, 0)

            with self.subTest(raw=raw), patch.object(MODULE, "target_diff", return_value=("diff", [])), \
                    patch.object(subprocess, "run", run):
                out.write_text(json.dumps(ok))
                self.assertIn("ログ", self.fails("run", str(self.d), "1"))
                self.assertFalse(out.exists())

    def test_codex_and_antigravity_review(self):
        for by in ("codex", "agy"):
            self.prepare_review(by)

            def run(cmd, **kwargs):
                self.assertEqual(cmd[0], by)
                result = {"summary": "所見", "findings": []}
                if by == "codex":
                    self.assertEqual(cmd[cmd.index("-s") + 1], "read-only")
                    Path(cmd[cmd.index("-o") + 1]).write_text(json.dumps(result))
                else:
                    self.assertIn("--sandbox", cmd)
                    self.assertEqual(cmd[cmd.index("--mode") + 1], "plan")
                    self.assertIn(str(self.d / "target-1.diff"), cmd[-1])
                    json.dump({"structured_output": result}, kwargs["stdout"])
                return subprocess.CompletedProcess(cmd, 0)

            with self.subTest(by=by), patch.object(MODULE, "target_diff", return_value=("diff", [])), \
                    patch.object(subprocess, "run", run):
                self.run_cmd("run", str(self.d), "1")
            self.assertIn("指摘 0 件", self.run_cmd("parse", str(self.d), "1"))

    def test_init_writes_state_and_schema(self):
        state = json.loads((self.d / "state.json").read_text())
        self.assertEqual(state["target"], {"kind": "base", "ref": "main"})
        self.assertEqual(state["max_rounds"], 2)
        self.assertEqual(Path(state["root"]).resolve(), self.repo.resolve())
        schema = json.loads((self.d / "schema.json").read_text())
        self.assertEqual(schema["required"], ["summary", "findings"])
        self.assertIn("既にある", self.fails("init", str(self.d), "--uncommitted"))

    def test_round_table_requires_verdict_result_and_verify(self):
        self.codex(1, finding("先頭も含める", 3, 1), finding("set も扱う", 4))
        out = self.run_cmd("parse", str(self.d), "1")
        self.assertIn("1-1 [P1] 先頭も含める", out)
        self.assertIn("未判定", self.fails("table", str(self.d), "1"))
        self.run_cmd("set", str(self.d), "1-1", "採用")
        self.run_cmd("set", str(self.d), "1-2", "却下", "--reason", "list 限定")
        self.assertIn("--result", self.fails("table", str(self.d), "1"))
        self.run_cmd("set", str(self.d), "1-1", "採用", "--result", "直した")
        self.assertIn("verify", self.fails("table", str(self.d), "1"))
        self.run_cmd("verify", str(self.d), "1", "unittest: ok")
        out = self.run_cmd("table", str(self.d), "1")
        self.assertIn("## 周 1（指摘 2 / 採用 1 / 却下 1 / 保留 0）", out)
        self.assertIn("| 1-1 | P1 | `m.py:3` | 先頭も含める | 採用 | 直した |", out)
        self.assertIn("| 1-2 | P2 | `m.py:4` | set も扱う | 却下 | list 限定 |", out)
        self.assertIn("次: 周 2 に進む", out)
        self.assertEqual((self.d / "round-1.md").read_text().strip(),
                         out.split("\n次:")[0].strip())

    def test_reject_needs_reason_and_verdict_is_checked(self):
        self.codex(1, finding("a", 1))
        self.run_cmd("parse", str(self.d), "1")
        self.assertIn("--reason", self.fails("set", str(self.d), "1-1", "却下"))
        self.assertIn("判定は", self.fails("set", str(self.d), "1-1", "直す"))

    def test_absolute_paths_become_relative(self):
        self.codex(1, finding("a", 1, file=str(self.repo.resolve() / "src/x.py")))
        self.run_cmd("parse", str(self.d), "1")
        state = json.loads((self.d / "state.json").read_text())
        self.assertEqual(state["rounds"][0]["findings"][0]["file"], "src/x.py")

    def test_round_order_and_reparse(self):
        self.codex(2)
        self.assertIn("次に記録する周は 1", self.fails("parse", str(self.d), "2"))
        self.codex(1, finding("a", 1))
        self.run_cmd("parse", str(self.d), "1")
        self.assertIn("記録済み", self.fails("parse", str(self.d), "1"))
        self.codex(1)
        self.run_cmd("parse", str(self.d), "1", "--force")
        state = json.loads((self.d / "state.json").read_text())
        self.assertEqual(state["rounds"][0]["findings"], [])

    def test_broken_codex_output_is_reported(self):
        (self.d / "codex-1.json").write_text("not json")
        self.assertIn("読めない", self.fails("parse", str(self.d), "1"))

    def test_handled_findings_go_into_next_prompt_once(self):
        self.codex(1, finding("set も扱う", 4), finding("先頭も含める", 3))
        self.run_cmd("parse", str(self.d), "1")
        self.run_cmd("set", str(self.d), "1-1", "保留", "--reason", "仕様の判断が要る")
        self.run_cmd("set", str(self.d), "1-2", "採用", "--result", "直した")
        self.run_cmd("prompt", str(self.d), "1")
        first = (self.d / "prompt-1.md").read_text()
        self.assertNotIn("検討済み", first)
        self.assertIn("git merge-base main HEAD", first)
        self.run_cmd("prompt", str(self.d), "2")
        second = (self.d / "prompt-2.md").read_text()
        self.assertIn("- [P2] set も扱う — m.py:4 — 保留（ユーザーの判断待ち）: 仕様の判断が要る",
                      second)
        self.assertNotIn("先頭も含める", second)

        # 2 周目に言い換えて出たものは前の判定と理由を引き継ぐ。
        self.codex(2, finding("集合でも動かす", 6))
        out = self.run_cmd("parse", str(self.d), "2")
        self.assertIn("前の周の 1-1（保留: set も扱う）と同じかもしれない", out)
        self.run_cmd("set", str(self.d), "2-1", "保留", "--same", "1-1")
        out = self.run_cmd("table", str(self.d), "2")
        self.assertIn("| 2-1 | P2 | `m.py:6` | 集合でも動かす | 保留 | 1-1 と同じ。仕様の判断が要る |", out)
        self.assertIn("次: 止める（新しく採用して直したものが無い）", out)
        self.run_cmd("prompt", str(self.d), "3")
        third = (self.d / "prompt-3.md").read_text()
        self.assertEqual(third.count("保留（ユーザーの判断待ち）"), 1)

    def test_stop_conditions(self):
        self.codex(1)
        self.run_cmd("parse", str(self.d), "1")
        self.assertIn("止める（指摘が 0 件）", self.run_cmd("table", str(self.d), "1"))

    def test_report_lists_rounds_held_and_unseen_fixes(self):
        self.codex(1, finding("a を直す", 1), finding("b を決める", 20))
        self.run_cmd("parse", str(self.d), "1")
        self.run_cmd("set", str(self.d), "1-1", "採用", "--result", "直した")
        self.run_cmd("set", str(self.d), "1-2", "保留", "--reason", "運用の判断")
        self.run_cmd("verify", str(self.d), "1", "test ok")
        self.codex(2, finding("c を直す", 40, 1))
        self.run_cmd("parse", str(self.d), "2")
        self.run_cmd("set", str(self.d), "2-1", "採用", "--result", "直した 2")
        self.run_cmd("verify", str(self.d), "2", "test ok 2")
        out = self.run_cmd("report", str(self.d))
        self.assertIn("周回: 2 / 2", out)
        self.assertIn("終了の理由: 周回数 2 に達した。", out)
        self.assertIn("| 1 | 2 | 1 | 0 | 1 |", out)
        self.assertIn("| 2 | 1 | 1 | 0 | 0 |", out)
        self.assertIn("## 周 1（", out)
        self.assertIn("## 周 2（", out)
        self.assertIn("## 判断してほしいこと\n\n- 1-2 [P2] b を決める — `m.py:20`: 運用の判断", out)
        self.assertIn("## Codex が見ていない修正（最後の周で直したもの）\n\n- 2-1 c を直す", out)
        self.assertTrue((self.d / "report.md").exists())


if __name__ == "__main__":
    unittest.main()
