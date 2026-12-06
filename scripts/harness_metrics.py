#!/usr/bin/env python3
"""开发期 harness 指标记录与复盘。

只记录，不做门禁判定；用于回答“最近是不是在变好”：
  - quality_gate 的 error / warning / info 数
  - 全量测试的通过状态、用例数、耗时（可选 --run-tests）
  - fresh-eyes blocking 数（人工填）
  - 返工标记（人工填）

用法：
  python scripts/harness_metrics.py record --change <change-name>
  python scripts/harness_metrics.py record --change <change-name> --run-tests
  python scripts/harness_metrics.py record --fresh-eyes-blocking 2 --flaky 1 --rework
  python scripts/harness_metrics.py report --last 10
  python scripts/harness_metrics.py report --json

数据文件：docs/engineering/harness-metrics.jsonl（append-only，一行一条）。
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
METRICS_PATH = ROOT / "docs" / "engineering" / "harness-metrics.jsonl"
TEST_RESULT_RE = re.compile(r"Ran (\d+) tests? in ([\d.]+)s")


def project_python() -> str:
    for candidate in (
        ROOT / ".venv" / "Scripts" / "python.exe",
        ROOT / ".venv" / "bin" / "python",
    ):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def run(cmd: list[str], timeout: int = 1800) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd, cwd=str(ROOT), capture_output=True, text=True,
            timeout=timeout, encoding="utf-8", errors="replace", check=False,
        )
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, str(exc)


def git(*args: str) -> str:
    code, out = run(["git", *args], timeout=30)
    return out.strip() if code == 0 else ""


def quality_gate_summary(runtime: bool, change: str | None = None) -> dict:
    cmd = [project_python(), "scripts/quality_gate.py", "--json"]
    if change:
        cmd.extend(["--change", change])
    if runtime:
        cmd.append("--runtime")
    code, out = run(cmd, timeout=180)
    try:
        payload = json.loads(out)
        summary = payload.get("summary", {})
        return {
            "exit_code": code,
            "errors": summary.get("errors", 0),
            "warnings": summary.get("warnings", 0),
            "infos": summary.get("infos", 0),
        }
    except (json.JSONDecodeError, AttributeError):
        return {"exit_code": code, "errors": None, "warnings": None, "infos": None,
                "error": out.strip().splitlines()[-1][:200] if out.strip() else ""}


def tests_summary() -> dict:
    code, out = run([project_python(), "manage.py", "test", "apps"], timeout=3600)
    match = TEST_RESULT_RE.search(out)
    lines = [ln.strip() for ln in out.strip().splitlines() if ln.strip()]
    return {
        "exit_code": code,
        "tests": int(match.group(1)) if match else None,
        "duration_seconds": float(match.group(2)) if match else None,
        "tail": lines[-1][:200] if lines else "",
    }


def append_record(record: dict) -> None:
    METRICS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with METRICS_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def record(args) -> int:
    rec = {
        "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_head": git("rev-parse", "--short", "HEAD"),
        "branch": git("branch", "--show-current"),
        "change": args.change or "",
        "note": args.note or "",
        "fresh_eyes_blocking": args.fresh_eyes_blocking,
        "flaky": args.flaky,
        "rework": bool(args.rework),
        "quality_gate": quality_gate_summary(args.runtime, args.change),
    }
    if args.run_tests:
        rec["tests"] = tests_summary()
    append_record(rec)
    gate = rec["quality_gate"]
    print(f"recorded: {rec['timestamp']} {rec['git_head']} {rec['branch']}")
    print(f"quality_gate: exit={gate['exit_code']} errors={gate['errors']} warnings={gate['warnings']}")
    if "tests" in rec:
        t = rec["tests"]
        print(f"tests: exit={t['exit_code']} ran={t['tests']} duration={t['duration_seconds']}s")
    print(f"metrics: {METRICS_PATH.relative_to(ROOT)}")
    return 1 if gate["exit_code"] != 0 or (args.run_tests and rec["tests"]["exit_code"] != 0) else 0


def load_records() -> list[dict]:
    if not METRICS_PATH.exists():
        return []
    records = []
    for line in METRICS_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records


def report(args) -> int:
    records = load_records()[-args.last:]
    if args.json:
        print(json.dumps(records, ensure_ascii=False, indent=2))
        return 0
    if not records:
        print(f"暂无指标：{METRICS_PATH.relative_to(ROOT)}")
        return 0
    print("Harness metrics")
    print("=" * 14)
    print(f"记录数：{len(records)}（显示最近 {len(records)} 条）")
    print()
    print("| 时间 | HEAD | change | gate e/w | tests | flaky | fresh-eyes | 返工 |")
    print("|---|---|---|---|---|---|---|---|")
    for r in records:
        gate = r.get("quality_gate") or {}
        tests = r.get("tests") or {}
        test_text = "-"
        if tests:
            test_text = f"{tests.get('tests') or '?'} / {tests.get('duration_seconds') or '?'}s / exit {tests.get('exit_code')}"
        print(
            f"| {r.get('timestamp', '')[:19]} | {r.get('git_head', '')} | "
            f"{r.get('change') or '-'} | {gate.get('errors')}/{gate.get('warnings')} | "
            f"{test_text} | {r.get('flaky', 0)} | {r.get('fresh_eyes_blocking', '-')} | "
            f"{'是' if r.get('rework') else '否'} |"
        )
    print()
    print("复盘问题：error 是否持续为 0？warning 是否逐条处理？测试时长是否上升？"
          "fresh-eyes blocking 是否下降？返工是否减少？")
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="开发期 harness 指标记录/复盘")
    sub = parser.add_subparsers(dest="command", required=True)

    p_record = sub.add_parser("record", help="记录一次 harness 指标")
    p_record.add_argument("--change", help="OpenSpec change 名")
    p_record.add_argument("--runtime", action="store_true", help="quality_gate 追加运行时检查")
    p_record.add_argument("--run-tests", action="store_true", help="运行全量 python manage.py test apps（慢）")
    p_record.add_argument("--fresh-eyes-blocking", type=int, default=0, help="本轮 fresh-eyes blocking 数")
    p_record.add_argument("--flaky", type=int, default=0, help="本轮遇到的 flaky 用例数")
    p_record.add_argument("--rework", action="store_true", help="标记本轮为返工")
    p_record.add_argument("--note", default="", help="备注")

    p_report = sub.add_parser("report", help="查看最近指标")
    p_report.add_argument("--last", type=int, default=10, help="显示最近 N 条")
    p_report.add_argument("--json", action="store_true", help="输出 JSON")

    args = parser.parse_args()
    if args.command == "record":
        return record(args)
    return report(args)


if __name__ == "__main__":
    sys.exit(main())
