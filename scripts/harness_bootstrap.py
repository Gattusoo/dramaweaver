#!/usr/bin/env python3
"""会话启动摘要：把当前仓库状态压成短输出，减少每次重新摸索。

用法：
  python scripts/harness_bootstrap.py            # 只读摘要
  python scripts/harness_bootstrap.py --check    # 额外跑 manage.py check + 静态 quality_gate

输出（≤60 行）：
  - 分支 / HEAD / 工作区变更数
  - active OpenSpec changes 与 tasks 完成度
  - verification-ledger 中未验证/模拟验证且临近截止的项
  - 最近 3 条 commit
  - --check 时的快速检查结果
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHANGES_DIR = ROOT / "openspec" / "changes"
LEDGER = ROOT / "docs" / "harness" / "verification-ledger.md"
TASK_RE = re.compile(r"^\s*- \[([ xX])\]", re.MULTILINE)
DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def project_python() -> str:
    """优先使用仓库 .venv 的 Python；工具 shell 未激活 venv 时也能跑 Django 检查。"""
    for candidate in (
        ROOT / ".venv" / "Scripts" / "python.exe",
        ROOT / ".venv" / "bin" / "python",
    ):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def run(cmd: list[str], timeout: int = 180) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd, cwd=str(ROOT), capture_output=True, text=True,
            timeout=timeout, encoding="utf-8", errors="replace", check=False,
        )
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, str(exc)


def git(*args: str, timeout: int = 30) -> str:
    code, out = run(["git", *args], timeout=timeout)
    return out.strip() if code == 0 else ""


def working_tree() -> tuple[int, int]:
    out = git("status", "--porcelain")
    lines = [ln for ln in out.splitlines() if ln.strip()]
    modified = len([ln for ln in lines if not ln.startswith("??")])
    untracked = len([ln for ln in lines if ln.startswith("??")])
    return modified, untracked


def active_changes() -> list[tuple[str, int, int]]:
    if not CHANGES_DIR.exists():
        return []
    result = []
    for path in sorted(CHANGES_DIR.iterdir()):
        if not path.is_dir() or path.name == "archive":
            continue
        tasks = path / "tasks.md"
        if not tasks.exists():
            continue
        text = tasks.read_text(encoding="utf-8", errors="ignore")
        marks = TASK_RE.findall(text)
        total = len(marks)
        done = len([m for m in marks if m.lower() == "x"])
        result.append((path.name, done, total))
    return result


def verification_items() -> list[tuple[str, str, str, int | None]]:
    """返回 (项目, 状态, 截止日期, 剩余天数)；只保留未验证/模拟验证。"""
    if not LEDGER.exists():
        return []
    items = []
    today = date.today()
    for line in LEDGER.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 6 or cells[0] in ("验证项", "---") or set(cells[0]) <= {"-", ":"}:
            continue
        status = cells[1]
        if status not in ("未验证", "模拟验证"):
            continue
        due = ""
        match = DATE_RE.search(cells[5]) if len(cells) > 5 else None
        if match:
            due = match.group(1)
        days = None
        if due:
            try:
                days = (datetime.strptime(due, "%Y-%m-%d").date() - today).days
            except ValueError:
                days = None
        items.append((cells[0], status, due, days))
    items.sort(key=lambda x: (x[3] is None, x[3] if x[3] is not None else 9999))
    return items


def print_header() -> None:
    print(f"# Harness Bootstrap — {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print()
    branch = git("branch", "--show-current") or "(detached)"
    head = git("log", "-1", "--oneline")
    print(f"分支：{branch}")
    print(f"HEAD：{head or '(none)'}")
    modified, untracked = working_tree()
    print(f"工作区：{modified} modified / {untracked} untracked")
    print()


def print_changes() -> None:
    changes = active_changes()
    print(f"## Active changes（{len(changes)}）")
    remaining = [c for c in changes if c[1] < c[2]]
    for name, done, total in remaining[:10]:
        print(f"- {name}: {done}/{total}（剩 {total - done}）")
    if len(remaining) > 10:
        print(f"- ... 另有 {len(remaining) - 10} 个未完成 change")
    if not remaining:
        print("- 无未完成任务")
    print()


def print_verification() -> None:
    items = verification_items()
    urgent = [i for i in items if i[3] is not None and i[3] <= 14]
    print(f"## 待验证项（未验证/模拟验证 {len(items)} 条，14 天内 {len(urgent)} 条）")
    for name, status, due, days in urgent[:8]:
        suffix = f"（{days} 天）" if days is not None else ""
        print(f"- {name[:70]} | {status} | 截止 {due}{suffix}")
    if not urgent:
        print("- 14 天内无到期项")
    print()


def print_recent() -> None:
    print("## 最近 commit")
    for line in git("log", "-3", "--oneline").splitlines():
        print(f"- {line}")
    print()


def print_env() -> None:
    """环境自检：venv / Django 可导入 / 部署模式与关键开关 / 命令前缀。

    隐性环境事实不落盘，agent 会把上下文花在修环境上（ImportError、测试莫名失败）。
    """
    print("## 环境")
    py = project_python()
    venv = ROOT / ".venv"
    print(f"- venv：{'存在' if venv.exists() else '缺失（uv sync）'} → {py}")
    code, out = run([py, "-c", "import django; print(django.__version__)"], timeout=60)
    print(f"- Django：{'可导入 ' + out.strip() if code == 0 else '不可导入（uv sync）'}")
    mode = "local" if (ROOT / "conf" / "env.py").exists() and re.search(
        r'DEPLOYMENT_MODE\s*=\s*["\']local', (ROOT / "conf" / "env.py").read_text(encoding="utf-8", errors="ignore")
    ) else "shared"
    if mode == "local":
        print("- 部署模式：**local**（conf/env.py）——跑测试/门禁须带 `DEPLOYMENT_MODE=shared`；"
              "shared 语义测试须显式 @override_settings（见 implementation-pitfalls.md）")
    else:
        print("- 部署模式：shared（或未配置 conf/env.py）")
    print(f"- 命令前缀：`{py}`（工具 shell 未激活 venv 时不要用裸 `python`）")
    print()


def print_check() -> None:
    print("## 快速检查（--check）")
    py = project_python()
    code, out = run([py, "manage.py", "check"], timeout=180)
    summary = [ln for ln in out.strip().splitlines() if ln.strip()]
    check_line = next(
        (ln for ln in reversed(summary) if "System check" in ln or "issues" in ln),
        summary[-1] if summary else "",
    )
    print(f"- manage.py check: {'PASS' if code == 0 else 'FAIL'}"
          + (f" — {check_line[:120]}" if check_line else ""))
    code, out = run([py, "scripts/quality_gate.py"], timeout=180)
    summary = [ln for ln in out.strip().splitlines() if ln.strip()]
    tail = summary[-1][:160] if summary else ""
    print(f"- quality_gate: {'PASS' if code == 0 else 'FAIL'} — {tail}")
    print()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="会话启动摘要")
    parser.add_argument("--check", action="store_true", help="追加 manage.py check 与静态 quality_gate")
    args = parser.parse_args()

    print_header()
    print_env()
    print_changes()
    print_verification()
    print_recent()
    if args.check:
        print_check()
    print("## 下一步")
    print("- 文档地图：docs/README.md（先定位，再按节读）")
    print("- 代码入口：docs/engineering/repo-index.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
