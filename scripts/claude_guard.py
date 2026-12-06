#!/usr/bin/env python3
"""Claude Code hook guard：只处理零例外规则。

模式：
  pre-read      阻止读取 .env / .env.*（放行 .env.example/.sample/.template）
  stop          运行 harness_audit.py；有 error 时 exit 2 阻止本轮结束
  session-start 运行 harness_bootstrap.py 摘要并 stdout 注入会话上下文
                （环境/active changes/待验证项——跨会话状态送达，防重新摸索）

用法（由 .claude/settings.json 调用，stdin 接收 hook JSON）：
  python scripts/claude_guard.py pre-read
  python scripts/claude_guard.py stop
  python scripts/claude_guard.py session-start

设计原则：
  - 只拦零例外规则；不在这里跑全量测试/代码检查（太慢）。
  - hook 输入异常时 fail-open（exit 0），避免破坏正常会话。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAFE_ENV_SUFFIXES = (".example", ".sample", ".template")


def project_python() -> str:
    for candidate in (
        ROOT / ".venv" / "Scripts" / "python.exe",
        ROOT / ".venv" / "bin" / "python",
    ):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def read_payload() -> dict:
    try:
        raw = sys.stdin.read()
        return json.loads(raw) if raw.strip() else {}
    except (OSError, json.JSONDecodeError):
        return {}


def pre_read(payload: dict) -> int:
    tool_input = payload.get("tool_input") or {}
    file_path = str(tool_input.get("file_path") or "")
    if not file_path:
        return 0
    name = Path(file_path).name.lower()
    if name == ".env" or (name.startswith(".env.") and not name.endswith(SAFE_ENV_SUFFIXES)):
        print(
            "Blocked by project policy: reading .env / .env.* is not allowed. "
            "Use conf/env.example.py for configuration reference.",
            file=sys.stderr,
        )
        return 2
    return 0


def stop(payload: dict) -> int:
    # 防止 Stop hook 自循环：上一次 stop 已由本 hook 触发时直接放行。
    if payload.get("stop_hook_active"):
        return 0
    proc = subprocess.run(
        [project_python(), "scripts/harness_audit.py"],
        cwd=str(ROOT), capture_output=True, text=True, timeout=120,
        encoding="utf-8", errors="replace", check=False,
    )
    if proc.returncode != 0:
        print((proc.stdout or "") + (proc.stderr or ""), file=sys.stderr)
        print("Harness audit failed; fix errors before finishing.", file=sys.stderr)
        return 2
    return 0


def session_start() -> int:
    """SessionStart hook：注入 bootstrap 摘要（stdout 进会话上下文）。fail-open。"""
    try:
        proc = subprocess.run(
            [project_python(), "scripts/harness_bootstrap.py"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=60,
            encoding="utf-8", errors="replace", check=False,
        )
        out = (proc.stdout or "").strip()
        if out:
            # 限长防失控：bootstrap 本身 ≤60 行，超限截断保底。
            print(out[:8000])
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"bootstrap 不可用（fail-open）：{exc}", file=sys.stderr)
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) != 2 or sys.argv[1] not in ("pre-read", "stop", "session-start"):
        print("usage: claude_guard.py <pre-read|stop|session-start>", file=sys.stderr)
        return 1
    payload = read_payload()
    if sys.argv[1] == "pre-read":
        return pre_read(payload)
    if sys.argv[1] == "session-start":
        return session_start()
    return stop(payload)


if __name__ == "__main__":
    sys.exit(main())
