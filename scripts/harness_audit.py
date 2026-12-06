#!/usr/bin/env python3
"""Harness 自身卫生检查：防止指令/文档/skill 再次只增不减。

检查项：
  - 行数预算：CLAUDE.md ≤150；SKILL.md ≤120；每个 references/*.md ≤80
  - 链接：docs/README.md 中的 Markdown 链接与反引号路径必须存在
  - 索引：decision-log 的 D 索引数量 == D 标题数量；
          harness README 的 HX 索引数量 == experience-cards 的 HX 卡片数量
  - skill：SKILL.md 引用的 references/*.md 必须存在
  - 新鲜度：repo-index.inventory.md 的 git HEAD 与当前 HEAD 不一致则 warning

用法：
  python scripts/harness_audit.py
  python scripts/harness_audit.py --json

退出码：有 error 返回 1，否则 0。
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLAUDE = ROOT / "CLAUDE.md"
SKILL_DIR = ROOT / ".claude" / "skills" / "backend-change-quality-gate"
SKILL = SKILL_DIR / "SKILL.md"
DOCS_README = ROOT / "docs" / "README.md"
DECISION_LOG = ROOT / "docs" / "harness" / "decision-log.md"
HARNESS_README = ROOT / "docs" / "harness" / "README.md"
EXPERIENCE_CARDS = ROOT / "docs" / "harness" / "experience-cards.md"
INVENTORY = ROOT / "docs" / "engineering" / "repo-index.inventory.md"

MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
CODE_PATH_RE = re.compile(r"`((?:docs|\.claude|openspec|apps|scripts|conf)/[^`]+)`")
SKILL_REF_RE = re.compile(r"`?(references/[A-Za-z0-9._-]+\.md)`?")
HEAD_RE = re.compile(r"git HEAD[：:]\s*`([0-9a-f]+)`")


@dataclass
class Finding:
    level: str  # error / warning
    code: str
    message: str
    path: str = ""


def rel(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def line_count(path: Path) -> int:
    try:
        return sum(1 for _ in path.open("rb"))
    except OSError:
        return -1


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def git_head() -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=10, check=False,
        )
        return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def check_budget(findings: list[Finding]) -> None:
    budgets = [(CLAUDE, 150, "CLAUDE.md")]
    if SKILL.exists():
        budgets.append((SKILL, 120, "SKILL.md"))
    for path, limit, label in budgets:
        n = line_count(path)
        if n < 0:
            findings.append(Finding("warning", "DOC-000", f"{label} 不存在", rel(path)))
        elif n > limit:
            findings.append(Finding(
                "error", "DOC-001",
                f"{label} {n} 行，超过预算 {limit} 行；先删减再新增",
                rel(path),
            ))
    refs_dir = SKILL_DIR / "references"
    if refs_dir.exists():
        for path in sorted(refs_dir.glob("*.md")):
            n = line_count(path)
            if n > 80:
                findings.append(Finding(
                    "error", "DOC-002",
                    f"reference {path.name} {n} 行，超过预算 80 行；拆分或删减",
                    rel(path),
                ))


def check_links(findings: list[Finding]) -> None:
    text = read(DOCS_README)
    if not text:
        findings.append(Finding("warning", "DOC-000", "docs/README.md 不存在", rel(DOCS_README)))
        return
    seen = set()
    for match in MD_LINK_RE.finditer(text):
        target = match.group(1).strip()
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        target = target.split("#", 1)[0]
        if not target:
            continue
        path = (DOCS_README.parent / target).resolve()
        if path.exists():
            continue
        key = ("md", target)
        if key not in seen:
            seen.add(key)
            findings.append(Finding(
                "error", "DOC-003", f"docs/README.md 链接目标不存在：{target}", rel(DOCS_README)
            ))
    for match in CODE_PATH_RE.finditer(text):
        target = match.group(1).strip().split("#", 1)[0]
        if any(ch in target for ch in "*<>{}") or target.endswith("/"):
            continue
        if (ROOT / target).exists():
            continue
        key = ("code", target)
        if key not in seen:
            seen.add(key)
            findings.append(Finding(
                "error", "DOC-004", f"docs/README.md 引用的路径不存在：{target}", rel(DOCS_README)
            ))


def check_indexes(findings: list[Finding]) -> None:
    decision_text = read(DECISION_LOG)
    if decision_text:
        index_count = len(re.findall(r"^\|\s*D-\d+", decision_text, re.MULTILINE))
        heading_count = len(re.findall(r"^###\s+D-\d+", decision_text, re.MULTILINE))
        if index_count != heading_count:
            findings.append(Finding(
                "error", "DOC-005",
                f"decision-log 索引 {index_count} 条，标题 {heading_count} 条，不一致",
                rel(DECISION_LOG),
            ))
    else:
        findings.append(Finding("warning", "DOC-000", "decision-log 不存在", rel(DECISION_LOG)))

    readme_text = read(HARNESS_README)
    cards_text = read(EXPERIENCE_CARDS)
    if readme_text and cards_text:
        index_count = len(re.findall(r"^\|\s*HX-\d+", readme_text, re.MULTILINE))
        card_count = len(re.findall(r"^##\s+HX-\d+", cards_text, re.MULTILINE))
        if index_count != card_count:
            findings.append(Finding(
                "error", "DOC-006",
                f"HX 索引 {index_count} 条，卡片 {card_count} 条，不一致",
                rel(HARNESS_README),
            ))
    else:
        findings.append(Finding("warning", "DOC-000", "harness README 或 experience-cards 不存在"))


def check_skill_refs(findings: list[Finding]) -> None:
    text = read(SKILL)
    if not text:
        return
    refs = sorted(set(SKILL_REF_RE.findall(text)))
    for ref in refs:
        if not (SKILL_DIR / ref).exists():
            findings.append(Finding(
                "error", "DOC-007", f"SKILL.md 引用的 {ref} 不存在", rel(SKILL)
            ))


def check_instruction_paths(findings: list[Finding]) -> None:
    """DOC-009/010：CLAUDE.md 与 SKILL.md 反引号里的代码路径必须存在。

    知识与代码一起更新的机械保障：代码移动/重命名后，指令文件里的死引用
    当场报 error（Stop hook 阻止带死引用结束），不靠人工记得改文档。
    """
    for path, code, label in ((CLAUDE, "DOC-009", "CLAUDE.md"), (SKILL, "DOC-010", "SKILL.md")):
        text = read(path)
        if not text:
            continue
        seen: set[str] = set()
        for match in CODE_PATH_RE.finditer(text):
            target = match.group(1).strip().split("#", 1)[0]
            # 反引号里可能是整条命令（如 `scripts/repo_index.py --write`）：只取首个路径 token
            target = target.split(" ")[0]
            # 跳过通配/占位（<change-name>、apps/* 等）与目录前缀引用
            if any(ch in target for ch in "*<>{}") or target.endswith("/"):
                continue
            if (ROOT / target).exists():
                continue
            if target not in seen:
                seen.add(target)
                findings.append(Finding(
                    "error", code, f"{label} 引用的路径不存在：{target}", rel(path)
                ))


def check_doc_magnitude(findings: list[Finding]) -> None:
    """DOC-011：docs/README.md §4 文档清单的量级标注与实际行数一致。

    手抄精确行数必然衰减（2026-12-06 实测当天触碰条目 100% 漂移，D-024），
    故清单只标量级（小 ≤100 / 中 ≤500 / 大 >500）；本检查机械核对量级与
    实际行数，防止量级本身再漂移。research/*.md 通配行跳过。
    """
    text = read(DOCS_README)
    if not text:
        return
    row_re = re.compile(r"^\|\s*`([^`]+)`\s*\|\s*(小|中|大)", re.MULTILINE)
    for match in row_re.finditer(text):
        target, mag = match.group(1), match.group(2)
        # 表内路径以仓库根为基准（CLAUDE.md、docs/...），不是相对 docs/README.md
        path = (ROOT / target).resolve()
        if "*" in target or not path.exists():
            continue
        lines = line_count(path)
        actual = "小" if lines <= 100 else ("中" if lines <= 500 else "大")
        if actual != mag:
            findings.append(Finding(
                "error", "DOC-011",
                f"量级漂移：{target} 标注「{mag}」，实际 {lines} 行（{actual}）",
                rel(DOCS_README),
            ))


def check_inventory(findings: list[Finding]) -> None:
    text = read(INVENTORY)
    if not text:
        findings.append(Finding("warning", "DOC-000", "repo-index.inventory.md 不存在；运行 repo_index.py --write"))
        return
    match = HEAD_RE.search(text)
    current = git_head()
    if match and current and match.group(1) != current:
        findings.append(Finding(
            "warning", "DOC-008",
            f"机械清单基于 {match.group(1)}，当前 HEAD {current}；建议 python scripts/repo_index.py --write",
            rel(INVENTORY),
        ))


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Harness 自身卫生检查")
    parser.add_argument("--json", action="store_true", help="JSON 输出")
    args = parser.parse_args()

    findings: list[Finding] = []
    check_budget(findings)
    check_links(findings)
    check_indexes(findings)
    check_skill_refs(findings)
    check_instruction_paths(findings)
    check_doc_magnitude(findings)
    check_inventory(findings)

    errors = [f for f in findings if f.level == "error"]
    warnings = [f for f in findings if f.level == "warning"]

    if args.json:
        print(json.dumps({
            "summary": {"errors": len(errors), "warnings": len(warnings)},
            "findings": [asdict(f) for f in findings],
        }, ensure_ascii=False, indent=2))
    else:
        print("Harness audit")
        print("=============")
        for item in errors:
            print(f"[ERROR] {item.code} {item.message} ({item.path})")
        for item in warnings:
            print(f"[WARN]  {item.code} {item.message} ({item.path})")
        print(f"\nSummary: {len(errors)} error(s), {len(warnings)} warning(s)")
        print("结果：" + ("FAIL" if errors else "PASS"))

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
