#!/usr/bin/env python3
"""仓库机械清单生成器：把"真实模块结构"固化成可读文档，避免每次会话 glob/grep 猜路径。

输出 docs/engineering/repo-index.inventory.md（--write）或 stdout（默认）。
语义层（职责、接缝、改动配方）在 docs/engineering/repo-index.md，人工维护，不由本脚本生成。

用法：
  python scripts/repo_index.py            # 打印到 stdout
  python scripts/repo_index.py --write    # 写入 docs/engineering/repo-index.inventory.md

清单内容：
  - 顶层目录
  - 每个 app / 包的规模（生产文件、测试模块、迁移）
  - 生产代码文件清单（按包分组，文件 → 行数）
  - 测试模块清单
  - 迁移计数与最新迁移
  - OpenSpec：spec 域/能力、active change
  - URL 路由注册（router.register 与显式 path）
  - 配置开关（settings.py 中 ENABLE_* / *_ENABLED）
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APPS_DIR = ROOT / "apps"
SETTINGS_PATH = ROOT / "application" / "settings.py"
URLS_PATH = ROOT / "application" / "urls.py"
SPECS_DIR = ROOT / "openspec" / "specs"
CHANGES_DIR = ROOT / "openspec" / "changes"
OUTPUT_PATH = ROOT / "docs" / "engineering" / "repo-index.inventory.md"

# 需要生成章节索引的文档：按需读取时先用行号定位，再 offset/limit。
DOC_INDEX_PATHS = [
    "docs/API.md",
    "docs/DEPLOY.md",
    "docs/engineering/rework-retrospective-2026-11.md",
    "docs/engineering/harness-engineering-review-2026-12.md",
    "docs/engineering/spec-review-process.md",
    "docs/engineering/harness-metrics.md",
    "docs/engineering/assistant-tool-eval.md",
    "docs/harness/README.md",
    "docs/harness/decision-log.md",
    "docs/harness/experience-cards.md",
    "docs/harness/verification-ledger.md",
    "docs/evaluation.md",
]
DOC_RESEARCH_DIR = ROOT / "docs" / "research"
HEADING_RE = re.compile(r"^(#{2,3})\s+(.+?)\s*$")

SKIP_PARTS = {"__pycache__", "migrations", "tests", ".venv", "node_modules", ".git"}
FLAG_RE = re.compile(r"^([A-Z][A-Z0-9_]+)\s*=")
FLAG_NAME_RE = re.compile(r"^(?:ENABLE_[A-Z0-9_]+|[A-Z][A-Z0-9_]*_ENABLED)$")


def rel(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def line_count(path: Path) -> int:
    try:
        return sum(1 for _ in path.open("rb"))
    except OSError:
        return 0


def py_files(base: Path, *, include_tests: bool, include_migrations: bool = False):
    if not base.exists():
        return []
    files = []
    for path in sorted(base.rglob("*.py")):
        parts = set(path.parts)
        if "__pycache__" in parts:
            continue
        if not include_tests and "tests" in parts:
            continue
        if not include_migrations and "migrations" in parts:
            continue
        files.append(path)
    return files


def test_files(base: Path):
    """测试模块：tests/ 目录下的 test_*.py，以及根级 tests.py（如 public_api）。"""
    if not base.exists():
        return []
    return sorted(
        p for p in base.rglob("*.py")
        if "__pycache__" not in p.parts
        and (p.name == "tests.py" or p.name.startswith("test_"))
    )


def migration_files(base: Path):
    mig_dir = base / "migrations"
    if not mig_dir.exists():
        return []
    return sorted(
        p for p in mig_dir.glob("*.py")
        if p.name != "__init__.py" and "__pycache__" not in p.parts
    )


def git_head() -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=10, check=False,
        )
        return proc.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def package_label(path: Path, base: Path) -> str:
    parent = path.parent
    if parent == base:
        return "(根)"
    return parent.relative_to(base).as_posix() + "/"


def render_app(app: Path) -> list[str]:
    name = app.name
    prod = py_files(app, include_tests=False)
    tests = test_files(app)
    migrations = migration_files(app)
    prod_lines = sum(line_count(p) for p in prod)
    out = [
        f"## apps/{name}",
        "",
        f"- 生产代码：{len(prod)} 文件 / {prod_lines:,} 行",
        f"- 测试模块：{len(tests)}",
        f"- 迁移：{len(migrations)}"
        + (f"（最新 `{migrations[-1].name}`）" if migrations else ""),
        "",
    ]

    if prod:
        grouped: dict[str, list[Path]] = {}
        for path in prod:
            grouped.setdefault(package_label(path, app), []).append(path)
        for label in sorted(grouped):
            files = sorted(grouped[label], key=lambda p: (-line_count(p), p.name))
            out.append(f"### {label}")
            out.append("")
            out.append("| 文件 | 行数 |")
            out.append("|---|---:|")
            for path in files:
                out.append(f"| `{path.name}` | {line_count(path):,} |")
            out.append("")

    if tests:
        out.append("### 测试模块")
        out.append("")
        out.append(", ".join(f"`{p.name}`" for p in tests))
        out.append("")

    return out


def render_specs() -> list[str]:
    out = ["## OpenSpec", ""]
    if SPECS_DIR.exists():
        out.append("### 主规格（openspec/specs）")
        out.append("")
        out.append("| 域 | 能力 |")
        out.append("|---|---|")
        for domain in sorted(p for p in SPECS_DIR.iterdir() if p.is_dir()):
            caps = sorted(
                p.parent.relative_to(domain).as_posix()
                for p in domain.rglob("spec.md")
            )
            out.append(f"| `{domain.name}` | {', '.join(f'`{c}`' for c in caps)} |")
        out.append("")

    if CHANGES_DIR.exists():
        active = sorted(
            p.name for p in CHANGES_DIR.iterdir()
            if p.is_dir() and p.name != "archive"
        )
        archived = CHANGES_DIR / "archive"
        archived_count = len([p for p in archived.iterdir() if p.is_dir()]) if archived.exists() else 0
        out.append(f"### 变更（active {len(active)} / archived {archived_count}）")
        out.append("")
        for name in active:
            out.append(f"- `{name}`")
        out.append("")
    return out


def render_routes() -> list[str]:
    if not URLS_PATH.exists():
        return []
    text = URLS_PATH.read_text(encoding="utf-8", errors="ignore")
    registrations = re.findall(r'router\.register\(\s*r"([^"]+)"', text)
    explicit = re.findall(r'path\(\s*"([^"]+)"', text)
    out = ["## URL 路由（application/urls.py）", ""]
    if registrations:
        out.append("### router.register")
        out.append("")
        out.append(", ".join(f"`{r}`" for r in registrations))
        out.append("")
    if explicit:
        out.append("### 显式 path")
        out.append("")
        out.append(", ".join(f"`{p}`" for p in explicit))
        out.append("")
    return out


def render_doc_index() -> list[str]:
    """大文档的 H2/H3 行号索引，供按需 offset/limit 读取。"""
    paths = [ROOT / p for p in DOC_INDEX_PATHS]
    if DOC_RESEARCH_DIR.exists():
        paths.extend(sorted(DOC_RESEARCH_DIR.glob("*.md")))

    out = ["## 文档章节索引（按需读取）", ""]
    out.append("> 用法：先在此定位行号，再用 Read 的 `offset`/`limit` 只读该节，不要整读大文件。")
    out.append("")
    for path in paths:
        if not path.exists():
            continue
        out.append(f"### {rel(path)}")
        out.append("")
        out.append("| 行 | 级别 | 标题 |")
        out.append("|---:|---|---|")
        for lineno, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            match = HEADING_RE.match(line)
            if not match:
                continue
            level = len(match.group(1))
            title = match.group(2).replace("|", "\\|")
            out.append(f"| {lineno} | H{level} | {title} |")
        out.append("")
    return out


def render_flags() -> list[str]:
    if not SETTINGS_PATH.exists():
        return []
    text = SETTINGS_PATH.read_text(encoding="utf-8", errors="ignore")
    flags = []
    for lineno, line in enumerate(text.splitlines(), 1):
        match = FLAG_RE.match(line)
        if match and FLAG_NAME_RE.match(match.group(1)):
            flags.append((match.group(1), lineno))
    if not flags:
        return []
    out = ["## 配置开关（application/settings.py）", "", "| 开关 | 行号 |", "|---|---:|"]
    for name, lineno in flags:
        out.append(f"| `{name}` | {lineno} |")
    out.append("")
    return out


def render() -> str:
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    out = [
        "# 仓库机械清单（自动生成，勿手改）",
        "",
        f"> 生成时间：{generated_at}　|　git HEAD：`{git_head()}`",
        "> 生成命令：`python scripts/repo_index.py --write`",
        "> 语义索引（职责/接缝/改动配方）见 `docs/engineering/repo-index.md`。",
        "",
        "## 顶层目录",
        "",
    ]
    top_dirs = sorted(p.name for p in ROOT.iterdir() if p.is_dir() and not p.name.startswith("."))
    out.append(", ".join(f"`{d}/`" for d in top_dirs))
    out.append("")

    if APPS_DIR.exists():
        for app in sorted(p for p in APPS_DIR.iterdir() if p.is_dir()):
            if app.name == "__pycache__":
                continue
            out.extend(render_app(app))

    out.extend(render_specs())
    out.extend(render_routes())
    out.extend(render_flags())
    out.extend(render_doc_index())
    return "\n".join(out).rstrip() + "\n"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="生成仓库机械清单")
    parser.add_argument("--write", action="store_true", help=f"写入 {rel(OUTPUT_PATH)}")
    args = parser.parse_args()

    content = render()
    if args.write:
        OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT_PATH.write_text(content, encoding="utf-8", newline="\n")
        print(f"已写入 {rel(OUTPUT_PATH)}")
    else:
        print(content, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
