#!/usr/bin/env python3
"""codex-review スキルの周ごとの記録を扱う。

Codex には `codex exec --output-schema` で JSON を返させ、その指摘と
こちらの判定・結果を作業ディレクトリ D の state.json に記録する。
指示・表・報告はすべて state.json から作るので、周ごとに形がぶれない。

  review.py init   D (--base B | --uncommitted | --commit SHA) [--rounds N]
  review.py prompt D N          D/prompt-N.md を作る
  review.py parse  D N          D/codex-N.json を読んで記録し、一覧を出す
  review.py set    D ID 判定 [--reason R] [--result R] [--same ID]
  review.py verify D N 結果      検証コマンドの結果を記録する
  review.py table  D N          周 N の表を出し、D/round-N.md に書く
  review.py report D            全周の報告を出し、D/report.md に書く
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys

VERDICTS = {
    "採用": "採用", "adopt": "採用",
    "却下": "却下", "reject": "却下",
    "保留": "保留", "hold": "保留",
}

# 前の周の指摘と同じかもしれないとみなす行の距離。
NEAR_LINES = 10

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "findings"],
    "properties": {
        "summary": {"type": "string"},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["priority", "title", "file", "line_start", "line_end", "body"],
                "properties": {
                    "priority": {"type": "integer", "minimum": 0, "maximum": 3},
                    "title": {"type": "string"},
                    "file": {"type": "string"},
                    "line_start": {"type": "integer"},
                    "line_end": {"type": "integer"},
                    "body": {"type": "string"},
                },
            },
        },
    },
}

PROMPT = """\
このリポジトリの変更をコードレビューしてください。ファイルは書き換えず、読むだけにしてください。

## 対象

{target}

## 観点

- この変更で入ったバグ・セキュリティ上の問題・回帰・データを壊す操作を探す。
  変更前からある問題や、好みの問題（命名・書き方）は出さない。
- 作者が知れば直すと思われる指摘だけを出す。確信が持てないものは出さない。
- 実際の使い方で起こりうる問題だけを出す。普通は書かない入力、生成ファイルを手で壊した場合、
  別の箇所で既に報告されるエラーの二重報告、効果に比べてコードが複雑になる対策は出さない。
  ただし、信頼できない相手が送れる入力で起きるセキュリティの問題は出す。
- AGENTS.md / CLAUDE.md があれば読み、その規約に従って判断する。
- docs/review-scope.md があれば先に読み、そこに当たる指摘は出さない。

## 優先度（priority）

- 0: 出す前に必ず直す（データ消失・セキュリティ・全体が動かない）
- 1: 早く直すべき
- 2: 直すべき
- 3: 軽微
{handled}
## 出力

指定した JSON の形で返す。指摘が無ければ findings は空の配列にする。

- file はリポジトリのルートからの相対パス、line_start / line_end は変更後のファイルの行番号。
- title は直し方を 1 文で書く（例: 「先頭の要素も平均に含める」）。
- body は、どんな入力・状況で何が起きるかを具体的に書く。
- summary は全体の所見を 1〜2 文で書く。
"""

HANDLED = """
## 検討済みの指摘

次の指摘は前の周で検討済みです。同じ指摘や、言い換えただけの指摘は出さないでください。

{items}
"""


def die(message):
    print(f"review.py: {message}", file=sys.stderr)
    sys.exit(1)


def state_path(d):
    return Path(d) / "state.json"


def load(d):
    path = state_path(d)
    if not path.exists():
        die(f"{path} が無い。先に init を実行する。")
    return json.loads(path.read_text())


def save(d, state):
    path = state_path(d)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(path)


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def target_text(target):
    kind, ref = target["kind"], target.get("ref")
    untracked = "と、`git status` で出る未追跡ファイル"
    if kind == "base":
        return f"`git diff $(git merge-base {ref} HEAD)`（作業ツリーとの差分）{untracked}"
    if kind == "uncommitted":
        return f"`git diff HEAD`{untracked}"
    return f"`git show {ref}`"


def target_label(target):
    if target["kind"] == "uncommitted":
        return "--uncommitted"
    return f"--{target['kind']} {target['ref']}"


def find(state, fid):
    for rnd in state["rounds"]:
        for f in rnd["findings"]:
            if f["id"] == fid:
                return f
    die(f"指摘 {fid} が無い。")


def get_round(state, n):
    for rnd in state["rounds"]:
        if rnd["n"] == n:
            return rnd
    die(f"周 {n} が記録されていない。")


def place(f):
    return f"`{f['file']}:{f['line_start']}`"


def cell(text):
    return " ".join(str(text).split()).replace("|", "\\|")


def origin(state, f):
    """--same をたどって最初に判定した指摘を返す。"""
    seen = set()
    while f.get("same_as") and f["id"] not in seen:
        seen.add(f["id"])
        f = find(state, f["same_as"])
    return f


def latest(state, verdicts, before=None):
    """同じ指摘（--same でつながるもの）は最後の判定だけを残して返す。"""
    picked = {}
    for rnd in state["rounds"]:
        if before is not None and rnd["n"] >= before:
            continue
        for f in rnd["findings"]:
            if f.get("verdict"):
                picked[origin(state, f)["id"]] = f
    return [f for f in picked.values() if f["verdict"] in verdicts]


def cmd_init(a):
    d = Path(a.dir)
    d.mkdir(parents=True, exist_ok=True)
    if state_path(d).exists() and not a.force:
        die(f"{state_path(d)} が既にある。やり直すなら --force を付ける。")
    if a.base:
        target = {"kind": "base", "ref": a.base}
    elif a.commit:
        target = {"kind": "commit", "ref": a.commit}
    else:
        target = {"kind": "uncommitted"}
    root = git(Path.cwd(), "rev-parse", "--show-toplevel")
    save(d, {"version": 1, "root": root, "target": target,
             "max_rounds": a.rounds, "rounds": []})
    (d / "schema.json").write_text(json.dumps(SCHEMA, indent=2) + "\n")
    print(f"記録: {state_path(d)}")
    print(f"対象: {target_label(target)}  周回数: {a.rounds}  ルート: {root}")


def cmd_prompt(a):
    d = Path(a.dir)
    state = load(d)
    items = []
    for f in latest(state, ("却下", "保留"), before=a.n):
        label = "却下" if f["verdict"] == "却下" else "保留（ユーザーの判断待ち）"
        items.append(f"- [P{f['priority']}] {f['title']} — {f['file']}:{f['line_start']}"
                     f" — {label}: {cell(f.get('reason') or '')}")
    handled = HANDLED.format(items="\n".join(items)) if items else ""
    text = PROMPT.format(target=target_text(state["target"]), handled=handled)
    out = d / f"prompt-{a.n}.md"
    out.write_text(text)
    print(f"{out}（検討済み {len(items)} 件）")


def relative(root, file):
    path = Path(file)
    if path.is_absolute():
        try:
            return str(path.relative_to(root))
        except ValueError:
            return file
    return file.removeprefix("./")


def near(a, b):
    return (a["file"] == b["file"]
            and a["line_start"] <= b["line_end"] + NEAR_LINES
            and b["line_start"] <= a["line_end"] + NEAR_LINES)


def cmd_parse(a):
    d = Path(a.dir)
    state = load(d)
    if any(r["n"] == a.n for r in state["rounds"]):
        if not a.force:
            die(f"周 {a.n} は記録済み。読み直すなら --force を付ける（判定は消える）。")
        state["rounds"] = [r for r in state["rounds"] if r["n"] != a.n]
    elif a.n != len(state["rounds"]) + 1:
        die(f"次に記録する周は {len(state['rounds']) + 1}。")
    src = d / f"codex-{a.n}.json"
    try:
        data = json.loads(src.read_text())
        raw = data["findings"]
        summary = data.get("summary", "")
    except (OSError, ValueError, KeyError, TypeError) as e:
        die(f"{src} を読めない（{e}）。Codex の出力とログを確かめる。")
    findings = []
    for i, f in enumerate(raw, 1):
        try:
            findings.append({
                "id": f"{a.n}-{i}",
                "priority": int(f["priority"]),
                "title": f["title"].strip(),
                "file": relative(state["root"], f["file"]),
                "line_start": int(f["line_start"]),
                "line_end": int(f["line_end"]),
                "body": f["body"].strip(),
                "verdict": None, "reason": None, "result": None, "same_as": None,
            })
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            die(f"{src} の {i} 件目の形が違う（{e}）。")
    earlier = [f for r in state["rounds"] for f in r["findings"]]
    state["rounds"].append({"n": a.n, "summary": summary, "verify": [],
                            "findings": findings})
    state["rounds"].sort(key=lambda r: r["n"])
    save(d, state)

    print(f"周 {a.n}: 指摘 {len(findings)} 件")
    if summary:
        print(f"所見: {summary}")
    for f in findings:
        print(f"\n## {f['id']} [P{f['priority']}] {f['title']} — {f['file']}:{f['line_start']}-{f['line_end']}")
        print(f["body"])
        for e in earlier:
            if near(f, e):
                o = origin(state, e)
                print(f"→ 前の周の {e['id']}（{o.get('verdict') or '未判定'}: {o['title']}）と"
                      f"同じかもしれない。同じなら set {f['id']} <判定> --same {e['id']}")


def cmd_set(a):
    d = Path(a.dir)
    state = load(d)
    f = find(state, a.id)
    verdict = VERDICTS.get(a.verdict)
    if not verdict:
        die("判定は 採用 / 却下 / 保留 のどれか。")
    if a.same:
        o = origin(state, find(state, a.same))
        if o["id"] == f["id"]:
            die("自分自身とは同じにできない。")
        f["same_as"] = a.same
        if not a.reason and verdict == o.get("verdict"):
            a.reason = o.get("reason")
    else:
        f["same_as"] = None
    if verdict in ("却下", "保留") and not a.reason:
        die(f"{verdict} には --reason が要る。")
    f["verdict"] = verdict
    if a.reason is not None:
        f["reason"] = a.reason
    if a.result is not None:
        f["result"] = a.result
    save(d, state)
    print(f"{f['id']}: {verdict}" + (f"（{f['same_as']} と同じ）" if f["same_as"] else ""))


def cmd_verify(a):
    d = Path(a.dir)
    state = load(d)
    get_round(state, a.n)["verify"].append(a.text)
    save(d, state)
    print(f"周 {a.n} の検証: {a.text}")


def counts(rnd):
    c = {"指摘": len(rnd["findings"]), "採用": 0, "却下": 0, "保留": 0}
    for f in rnd["findings"]:
        if f.get("verdict"):
            c[f["verdict"]] += 1
    return c


def note(f):
    parts = []
    if f.get("same_as"):
        parts.append(f"{f['same_as']} と同じ")
    if f["verdict"] == "採用":
        parts.append(f.get("result") or "")
    else:
        parts.append(f.get("reason") or "")
    return cell("。".join(p for p in parts if p))


def check_round(rnd):
    problems = []
    for f in rnd["findings"]:
        if not f.get("verdict"):
            problems.append(f"{f['id']} が未判定")
        elif f["verdict"] == "採用" and not f.get("result"):
            problems.append(f"{f['id']} は採用したが --result（直した内容）が無い")
    if any(f.get("verdict") == "採用" for f in rnd["findings"]) and not rnd["verify"]:
        problems.append("採用した指摘があるのに検証結果（verify）が無い")
    return problems


def round_text(rnd):
    c = counts(rnd)
    lines = [f"## 周 {rnd['n']}（指摘 {c['指摘']} / 採用 {c['採用']} / 却下 {c['却下']} / 保留 {c['保留']}）", ""]
    if rnd.get("summary"):
        lines += [f"Codex の所見: {cell(rnd['summary'])}", ""]
    if rnd["findings"]:
        lines += ["| #   | 優先度 | 場所 | 指摘 | 判定 | 理由・結果 |",
                  "| --- | ------ | ---- | ---- | ---- | ---------- |"]
        for f in sorted(rnd["findings"], key=lambda f: f["priority"]):
            lines.append(f"| {f['id']} | P{f['priority']} | {place(f)} | {cell(f['title'])}"
                         f" | {f['verdict']} | {note(f)} |")
    else:
        lines.append("指摘なし。")
    if rnd["verify"]:
        lines += ["", "検証:"] + [f"- {v}" for v in rnd["verify"]]
    return "\n".join(lines) + "\n"


def next_step(state, rnd):
    new_adopted = [f for f in rnd["findings"]
                   if f["verdict"] == "採用" and not f.get("same_as")]
    if not rnd["findings"]:
        return True, "指摘が 0 件"
    if not new_adopted:
        return True, "新しく採用して直したものが無い"
    if rnd["n"] >= state["max_rounds"]:
        return True, (f"周回数 {state['max_rounds']} に達した。"
                      "この周で直したものは Codex が見ていない")
    return False, f"周 {rnd['n'] + 1} に進む（prompt {rnd['n'] + 1} から）"


def next_text(state, rnd):
    stop, text = next_step(state, rnd)
    return f"止める（{text}）" if stop else text


def cmd_table(a):
    d = Path(a.dir)
    state = load(d)
    rnd = get_round(state, a.n)
    problems = check_round(rnd)
    if problems:
        die("表を作れない: " + " / ".join(problems))
    text = round_text(rnd)
    (d / f"round-{a.n}.md").write_text(text)
    print(text)
    print(f"次: {next_text(state, rnd)}")


def cmd_report(a):
    d = Path(a.dir)
    state = load(d)
    rounds = state["rounds"]
    if not rounds:
        die("記録された周が無い。")
    for rnd in rounds:
        problems = check_round(rnd)
        if problems:
            die(f"周 {rnd['n']}: " + " / ".join(problems))
    last = rounds[-1]
    lines = ["# Codex レビューの結果", "",
             f"対象: {target_label(state['target'])}　周回: {len(rounds)} / {state['max_rounds']}"
             f"　終了の理由: {next_step(state, last)[1]}", "",
             "| 周 | 指摘 | 採用 | 却下 | 保留 |", "| -- | ---- | ---- | ---- | ---- |"]
    for rnd in rounds:
        c = counts(rnd)
        lines.append(f"| {rnd['n']} | {c['指摘']} | {c['採用']} | {c['却下']} | {c['保留']} |")
    lines.append("")
    for rnd in rounds:
        lines.append(round_text(rnd))
    held = latest(state, ("保留",))
    if held:
        lines += ["## 判断してほしいこと", ""]
        lines += [f"- {f['id']} [P{f['priority']}] {f['title']} — {place(f)}: {cell(f['reason'])}"
                  for f in held]
        lines.append("")
    unseen = [f for f in last["findings"] if f["verdict"] == "採用"]
    if unseen:
        lines += ["## Codex が見ていない修正（最後の周で直したもの）", ""]
        lines += [f"- {f['id']} {f['title']} — {place(f)}" for f in unseen]
        lines.append("")
    text = "\n".join(lines)
    (d / "report.md").write_text(text)
    print(text)
    print(f"（{d / 'report.md'} にも書いた）")


def main(argv=None):
    p = argparse.ArgumentParser(description="codex-review の周ごとの記録")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init")
    s.add_argument("dir")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--base")
    g.add_argument("--uncommitted", action="store_true")
    g.add_argument("--commit")
    s.add_argument("--rounds", type=int, default=3)
    s.add_argument("--force", action="store_true")
    s.set_defaults(func=cmd_init)

    for name, func in (("prompt", cmd_prompt), ("table", cmd_table)):
        s = sub.add_parser(name)
        s.add_argument("dir")
        s.add_argument("n", type=int)
        s.set_defaults(func=func)

    s = sub.add_parser("parse")
    s.add_argument("dir")
    s.add_argument("n", type=int)
    s.add_argument("--force", action="store_true")
    s.set_defaults(func=cmd_parse)

    s = sub.add_parser("set")
    s.add_argument("dir")
    s.add_argument("id")
    s.add_argument("verdict")
    s.add_argument("--reason")
    s.add_argument("--result")
    s.add_argument("--same")
    s.set_defaults(func=cmd_set)

    s = sub.add_parser("verify")
    s.add_argument("dir")
    s.add_argument("n", type=int)
    s.add_argument("text")
    s.set_defaults(func=cmd_verify)

    s = sub.add_parser("report")
    s.add_argument("dir")
    s.set_defaults(func=cmd_report)

    a = p.parse_args(argv)
    if getattr(a, "rounds", 1) < 1:
        die("--rounds は 1 以上。")
    a.func(a)


if __name__ == "__main__":
    main()
