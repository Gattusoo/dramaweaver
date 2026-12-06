#!/usr/bin/env python3
"""质量门禁：把 2026-11 返工复盘中可自动检查的模式变成命令。

默认只做静态检查，不需要 Django / 数据库：
  - OpenSpec delta 路径是否归档安全（拒绝 specs/specs、异常深度）
  - 多个 active change 是否改同一 capability（归档顺序风险）
  - ENABLE_* / *_ENABLED 开关是否定义、消费、命名漂移、已删除开关残留
  - 写 @action 是否有显式权限守卫（警告，需人工确认）
  - tasks.md 完成度（--change）
  - git 卫生（openspec/.agents 是否被忽略、HEAD commit 是否过大、change 是否有 commit）

--runtime 追加：
  - manage.py check
  - manage.py makemigrations --check --dry-run
  - openspec validate --all --strict

用法：
  python scripts/quality_gate.py
  python scripts/quality_gate.py --change 2026-11-29-backend-harness-plan-ir
  python scripts/quality_gate.py --change <name> --runtime
  python scripts/quality_gate.py --json
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHANGES_DIR = ROOT / "openspec" / "changes"
SPECS_DIR = ROOT / "openspec" / "specs"
SETTINGS_PATH = ROOT / "application" / "settings.py"
TEST_CONFIG_PATH = ROOT / "apps" / "core" / "system" / "tests" / "test_config.py"

SKIP_PARTS = {"__pycache__", "migrations", "tests", ".venv", "node_modules", ".git"}

FLAG_NAME_RE = re.compile(r"^(?:ENABLE_[A-Z0-9_]+|[A-Z][A-Z0-9_]*_ENABLED)$")

WRITE_METHODS = ("post", "put", "patch", "delete")

# 方法内出现任意一个即认为有显式权限/归属守卫。
GUARD_TOKENS = (
    "can_write_play",
    "can_manage_play",
    "can_view_play",
    "_check_write",
    "_own(",
    "PermissionDenied",
    "IsAdminOnly",
    "is_platform_admin",
    "_is_admin(",
    "get_object(",
    "perform_create",
    "_require_",
    "_require_run_reader",
    "_play_or_",
    "require_play_write",
    # 常见委托型守卫：方法体只调 helper，权限在 helper 内完成。
    "_load_record(",
    "_writable_episode(",
    "_handle(",
    "_decide(",
    "_toggle(",
    "_get_record(",
    "_ensure_reviewer(",
)

# 类级守卫：仍需人工确认对象范围，但不直接视为缺失。
CLASS_GUARD_TOKENS = (
    "permission_classes",
    "get_permissions",
    "get_queryset",
    "PlayScopedViewSet",
)


@dataclass
class Finding:
    level: str  # error / warning / info
    code: str
    message: str
    path: str = ""
    line: int = 0

    def render(self) -> str:
        loc = ""
        if self.path:
            loc = f" ({self.path}" + (f":{self.line}" if self.line else "") + ")"
        return f"[{self.code}] {self.message}{loc}"


def _rel(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def _iter_py(*, include_tests: bool = False):
    """遍历生产 Python 文件；默认排除 tests/migrations。"""
    roots = [ROOT / "apps", ROOT / "application", ROOT / "conf"]
    for base in roots:
        if not base.exists():
            continue
        for path in sorted(base.rglob("*.py")):
            if any(part in SKIP_PARTS for part in path.parts):
                continue
            if not include_tests and "tests" in path.parts:
                continue
            yield path


def _code_without_comments(text: str) -> str:
    """把整行注释替换为空行，保留行号。"""
    lines = text.splitlines()
    return "\n".join("" if ln.lstrip().startswith("#") else ln for ln in lines)


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


# ---------------------------------------------------------------------------
# OpenSpec delta 路径与 capability 重叠
# ---------------------------------------------------------------------------

def check_spec_deltas(findings: list[Finding]) -> dict[str, list[str]]:
    caps: dict[str, list[str]] = {}
    if not CHANGES_DIR.exists():
        findings.append(Finding("info", "SPEC-000", "未找到 openspec/changes，跳过 spec 检查"))
        return caps

    for change in sorted(CHANGES_DIR.iterdir()):
        if not change.is_dir() or change.name == "archive":
            continue
        specs = change / "specs"
        if not specs.exists():
            continue
        for spec in sorted(specs.rglob("spec.md")):
            parts = spec.relative_to(specs).parts
            if any(part == "specs" for part in parts[:-1]):
                findings.append(Finding(
                    "error", "SPEC-001",
                    "delta 路径多了一层 specs/（归档会生成野目录）",
                    _rel(spec),
                ))
                continue
            if len(parts) not in (2, 3):
                findings.append(Finding(
                    "error", "SPEC-002",
                    "delta 路径深度异常；应为 specs/<capability>/spec.md 或 specs/<domain>/<capability>/spec.md",
                    _rel(spec),
                ))
                continue

            cap = "/".join(parts[:-1])
            caps.setdefault(cap, []).append(change.name)

            text = spec.read_text(encoding="utf-8", errors="ignore")
            if "## MODIFIED Requirements" in text:
                main = SPECS_DIR / cap / "spec.md"
                if not main.exists():
                    findings.append(Finding(
                        "error", "SPEC-003",
                        f"MODIFIED 要求主 spec 不存在：openspec/specs/{cap}/spec.md（归档会被 sync-blocked）",
                        _rel(spec),
                    ))

    for cap, names in sorted(caps.items()):
        if len(names) > 1:
            findings.append(Finding(
                "warning", "SPEC-004",
                f"capability `{cap}` 被 {len(names)} 个 active change 同时修改："
                f"{', '.join(names)}；归档顺序可能互相覆盖，需在 proposal 写明合并/归档顺序",
                f"openspec/specs/{cap}/spec.md",
            ))
    return caps


# ---------------------------------------------------------------------------
# Feature flag 双向接线
# ---------------------------------------------------------------------------

def _defined_flags(text: str) -> dict[str, int]:
    defined: dict[str, int] = {}
    for lineno, line in enumerate(text.splitlines(), 1):
        m = re.match(r"^([A-Z][A-Z0-9_]+)\s*=", line)
        if m and FLAG_NAME_RE.match(m.group(1)):
            defined[m.group(1)] = lineno
    return defined


def _allow_unused(text: str, lineno: int) -> bool:
    lines = text.splitlines()
    window = lines[max(0, lineno - 2):lineno + 1]
    return any("quality-gate: allow-unused" in ln for ln in window)


def _removed_flags() -> set[str]:
    if not TEST_CONFIG_PATH.exists():
        return set()
    text = TEST_CONFIG_PATH.read_text(encoding="utf-8", errors="ignore")
    m = re.search(r"removed\s*=\s*\[(.*?)\]", text, re.DOTALL)
    if not m:
        return set()
    return set(re.findall(r'"(ENABLE_[A-Z0-9_]+)"', m.group(1)))


def _normalize_flag(name: str) -> str:
    return name.removeprefix("ENABLE_").removesuffix("_ENABLED")


def check_flags(findings: list[Finding]) -> None:
    if not SETTINGS_PATH.exists():
        findings.append(Finding("error", "FLAG-000", "未找到 application/settings.py"))
        return

    settings_text = SETTINGS_PATH.read_text(encoding="utf-8", errors="ignore")
    defined = _defined_flags(settings_text)
    consumed: dict[str, list[tuple[Path, int]]] = {}
    dynamic: list[tuple[Path, int, str]] = []

    # getattr(<settings alias>, "NAME", ...)
    getattr_re = re.compile(
        r"getattr\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*,\s*[\"']([A-Z][A-Z0-9_]+)[\"']"
    )
    # <settings alias>.NAME
    attr_re = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*settings)\.([A-Z][A-Z0-9_]+)\b")
    # getattr(<settings alias>, name, ...) —— 动态名，静态检查盲区
    dynamic_re = re.compile(
        r"getattr\(\s*([A-Za-z_][A-Za-z0-9_]*settings)\s*,\s*([A-Za-z_][A-Za-z0-9_]*)\s*,"
    )

    for path in _iter_py():
        if path == SETTINGS_PATH:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        code = _code_without_comments(text)
        for m in getattr_re.finditer(code):
            alias, name = m.groups()
            if "setting" not in alias.lower():
                continue
            if FLAG_NAME_RE.match(name):
                consumed.setdefault(name, []).append((path, _line_of(code, m.start())))
        for m in attr_re.finditer(code):
            name = m.group(2)
            if FLAG_NAME_RE.match(name):
                consumed.setdefault(name, []).append((path, _line_of(code, m.start())))
        for m in dynamic_re.finditer(code):
            dynamic.append((path, _line_of(code, m.start()), m.group(2)))

    removed = _removed_flags()

    for name, locs in sorted(consumed.items()):
        path, lineno = locs[0]
        if name in removed:
            findings.append(Finding(
                "error", "FLAG-001",
                f"已删除开关 `{name}` 仍被代码读取（删除即静默失效）",
                _rel(path), lineno,
            ))
            continue
        if name not in defined:
            drift = sorted(d for d in defined if _normalize_flag(d) == _normalize_flag(name))
            if drift:
                findings.append(Finding(
                    "error", "FLAG-002",
                    f"开关命名漂移：代码读 `{name}`，settings 定义 `{drift[0]}`；"
                    "getattr 默认值会让开关永远不生效",
                    _rel(path), lineno,
                ))
            else:
                findings.append(Finding(
                    "error", "FLAG-003",
                    f"代码读取未定义开关 `{name}`；运维无法通过环境变量控制",
                    _rel(path), lineno,
                ))

    for name, lineno in sorted(defined.items()):
        if name in removed:
            findings.append(Finding(
                "error", "FLAG-004",
                f"已删除开关 `{name}` 仍在 settings 定义",
                _rel(SETTINGS_PATH), lineno,
            ))
            continue
        if name not in consumed and not _allow_unused(settings_text, lineno):
            findings.append(Finding(
                "warning", "FLAG-005",
                f"开关 `{name}` 已定义但未发现消费方；若为外部灰度保留，"
                "请在定义处加 `# quality-gate: allow-unused` 并说明",
                _rel(SETTINGS_PATH), lineno,
            ))

    if dynamic:
        files = sorted({_rel(p) for p, _, _ in dynamic})
        findings.append(Finding(
            "info", "FLAG-006",
            f"发现 {len(dynamic)} 处动态 settings 读取（变量名不是字面量），"
            f"静态检查无法确认其 flag 名：{', '.join(files[:5])}",
        ))


# ---------------------------------------------------------------------------
# 写端点权限守卫审计
# ---------------------------------------------------------------------------

def _action_methods(decorator: ast.AST) -> tuple[bool, str]:
    if not isinstance(decorator, ast.Call):
        return False, ""
    func = decorator.func
    if not (isinstance(func, ast.Name) and func.id == "action"):
        return False, ""
    methods = ""
    for kw in decorator.keywords:
        if kw.arg == "methods":
            try:
                methods = ast.literal_eval(kw.value)
            except (ValueError, TypeError):
                methods = ast.unparse(kw.value)
            if isinstance(methods, (list, tuple, set)):
                methods = ",".join(str(m) for m in methods)
            break
    return True, str(methods)


def check_write_actions(findings: list[Finding], *, strict: bool = False) -> None:
    level = "error" if strict else "warning"
    for path in _iter_py():
        if not ("views" in path.parts or path.name == "views.py"):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        try:
            tree = ast.parse(text)
        except SyntaxError as exc:
            findings.append(Finding(
                "error", "PERM-000", f"AST 解析失败：{exc}", _rel(path), exc.lineno or 0
            ))
            continue

        for cls in [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]:
            class_src = ast.get_source_segment(text, cls) or ""
            class_guarded = any(token in class_src for token in CLASS_GUARD_TOKENS)
            for fn in [n for n in cls.body if isinstance(n, ast.FunctionDef)]:
                is_action = False
                methods = ""
                for deco in fn.decorator_list:
                    ok, value = _action_methods(deco)
                    if ok:
                        is_action = True
                        methods = value
                        break
                if not is_action:
                    continue
                if not any(m in methods for m in WRITE_METHODS):
                    continue
                src = ast.get_source_segment(text, fn) or ""
                if any(token in src for token in GUARD_TOKENS):
                    continue
                if class_guarded:
                    findings.append(Finding(
                        level, "PERM-001",
                        f"写 action `{cls.name}.{fn.name}` 无方法级权限 token；"
                        "类级守卫存在，但需人工确认对象范围与校验顺序",
                        _rel(path), fn.lineno,
                    ))
                else:
                    findings.append(Finding(
                        level, "PERM-002",
                        f"写 action `{cls.name}.{fn.name}` 未发现权限/归属守卫",
                        _rel(path), fn.lineno,
                    ))


# ---------------------------------------------------------------------------
# tasks.md 与 git 卫生
# ---------------------------------------------------------------------------

def check_tasks(change: str, findings: list[Finding], *, require_complete: bool) -> int:
    change_dir = CHANGES_DIR / change
    if not change_dir.exists():
        findings.append(Finding(
            "error", "TASK-000", f"未找到 change 目录：openspec/changes/{change}"
        ))
        return 0
    tasks = change_dir / "tasks.md"
    if not tasks.exists():
        findings.append(Finding(
            "error", "TASK-001", "未找到 tasks.md", _rel(tasks)
        ))
        return 0
    text = tasks.read_text(encoding="utf-8", errors="ignore")
    total = len(re.findall(r"^\s*- \[[ xX]\]", text, re.MULTILINE))
    done = len(re.findall(r"^\s*- \[[xX]\]", text, re.MULTILINE))
    remaining = total - done
    level = "error" if require_complete and remaining else "info"
    findings.append(Finding(
        level, "TASK-002",
        f"tasks 完成度 {done}/{total}" + (f"，剩余 {remaining}" if remaining else ""),
        _rel(tasks),
    ))
    return remaining


# 设计冻结标记：design.md 中记录已完成 fresh-eyes 独立审查。
_FRESH_EYES_TOKENS = ("fresh-eyes", "fresh eyes", "独立审查")


def check_fresh_eyes(change: str, findings: list[Finding], *, tasks_remaining: int) -> None:
    """spec 定稿前须经独立（fresh-eyes）审查；作者自审不计。

    只在仍有未完成任务时检查（设计已冻结、进入实施阶段的 change）。
    若 change 无 design.md（无设计文档的纯任务型变更）则跳过。
    """
    design = CHANGES_DIR / change / "design.md"
    if not design.exists():
        return
    if tasks_remaining <= 0:
        return
    text = design.read_text(encoding="utf-8", errors="ignore").lower()
    if any(tok in text for tok in _FRESH_EYES_TOKENS):
        return
    findings.append(Finding(
        "warning", "SPEC-005",
        "design 仍有未完成任务但未发现 fresh-eyes 独立审查记录；"
        "spec 定稿前应经独立审查（见 docs/engineering/spec-review-process.md），并在 design.md 留证",
        _rel(design),
    ))


def _run(cmd: list[str], *, timeout: int = 180) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace", check=False,
        )
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except FileNotFoundError:
        return 127, f"命令不存在：{cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"命令超时：{' '.join(cmd)}"


def check_git(change: str | None, findings: list[Finding]) -> None:
    code, out = _run(["git", "rev-parse", "--is-inside-work-tree"], timeout=30)
    if code != 0 or "true" not in out:
        findings.append(Finding("info", "GIT-000", "当前目录不是 git 仓库，跳过 git 检查"))
        return

    for ignored in ("openspec", ".agents"):
        code, _ = _run(["git", "check-ignore", "-q", ignored], timeout=30)
        if code == 0:
            findings.append(Finding(
                "warning", "GIT-001",
                f"`{ignored}/` 被 .gitignore 排除：规划/技能历史不在版本库，无法 bisect/revert",
            ))

    code, out = _run(["git", "status", "--porcelain"], timeout=30)
    if code == 0:
        dirty = len([ln for ln in out.splitlines() if ln.strip()])
        if dirty > 30:
            findings.append(Finding(
                "warning", "GIT-002",
                f"工作区有 {dirty} 个未提交文件；建议按 change 拆分提交",
            ))

    code, out = _run(["git", "show", "--pretty=format:", "--name-only", "HEAD"], timeout=30)
    if code == 0:
        files = len([ln for ln in out.splitlines() if ln.strip()])
        if files > 50:
            findings.append(Finding(
                "warning", "GIT-003",
                f"HEAD commit 含 {files} 个文件；单 commit 过大，回滚/定位成本高",
            ))

    if change:
        code, out = _run(
            ["git", "log", "--all", "--oneline", f"--grep={change}"], timeout=30
        )
        if code == 0 and not out.strip():
            findings.append(Finding(
                "warning", "GIT-004",
                f"未发现包含 change 名 `{change}` 的 commit；"
                "建议 commit message 带 change 名，便于归档与回滚",
            ))


# ---------------------------------------------------------------------------
# 运行时检查
# ---------------------------------------------------------------------------

def _ruff_json(
    ruff: str,
    *,
    paths: list[str] | None = None,
    stdin_text: str | None = None,
    stdin_filename: str | None = None,
) -> tuple[list[dict] | None, str]:
    """运行 ruff 并解析 JSON 输出；返回 (错误列表, 错误文本)。"""
    cmd = [ruff, "check", "--no-cache", "--output-format=json"]
    if stdin_text is not None:
        cmd.extend(["--stdin-filename", stdin_filename or "", "-"])
    else:
        cmd.extend(paths or [])
    try:
        proc = subprocess.run(
            cmd, cwd=str(ROOT), input=stdin_text, capture_output=True, text=True,
            timeout=120, encoding="utf-8", errors="replace", check=False,
        )
    except FileNotFoundError:
        return None, f"命令不存在：{cmd[0]}"
    except subprocess.TimeoutExpired:
        return None, f"命令超时：{' '.join(cmd)}"
    if proc.returncode not in (0, 1):
        return None, (proc.stdout or "") + (proc.stderr or "")
    try:
        return json.loads(proc.stdout or "[]"), ""
    except json.JSONDecodeError:
        return None, (proc.stdout or "") + (proc.stderr or "")


def _lint_records(errors: list[dict], sources: dict[str, str]) -> list[dict]:
    """把 ruff JSON 错误转成稳定指纹：文件 + 规则 + 源码行文本（忽略行号漂移）。"""
    records = []
    for err in errors:
        filename = err.get("filename", "")
        path = Path(filename).resolve()
        try:
            rel = path.relative_to(ROOT).as_posix()
        except ValueError:
            rel = Path(filename).as_posix()
        row = (err.get("location") or {}).get("row") or 0
        lines = sources.get(rel, "").splitlines()
        text = lines[row - 1].strip() if 0 < row <= len(lines) else ""
        records.append({
            "file": rel,
            "line": row,
            "code": err.get("code", ""),
            "text": text,
        })
    return records


def check_lint(findings: list[Finding]) -> None:
    """RUNTIME-004：ruff ratchet 检查（D-023）。

    只要求改动文件**零新增**告警：以 `git show HEAD:<path>` 的版本为基线，
    逐个文件跑 ruff（新文件基线为空），按「文件 + 规则 + 源码行文本」比对。
    存量历史告警不阻塞归档（warning），只有新增告警才是 error。
    ruff 不可用时降级为 warning（不静默跳过）。
    """
    _rc, out = _run(["git", "diff", "--name-only", "HEAD"], timeout=30)
    changed = [
        ln.strip() for ln in out.splitlines()
        if ln.strip().endswith(".py") and Path(ln.strip()).exists()
    ]
    _rc, out = _run(["git", "ls-files", "--others", "--exclude-standard"], timeout=30)
    changed += [
        ln.strip() for ln in out.splitlines()
        if ln.strip().endswith(".py") and Path(ln.strip()).exists()
    ]
    if not changed:
        findings.append(Finding("info", "RUNTIME-004", "无改动 .py 文件，跳过 lint"))
        return
    ruff = shutil.which("ruff") or str(Path(sys.executable).parent / "ruff.exe")
    if not Path(ruff).exists():
        findings.append(Finding(
            "warning", "RUNTIME-004",
            "ruff 不可用（uv add --dev ruff），lint 跳过——验证层缺口，勿静默视为通过"
        ))
        return

    current_sources = {
        rel: Path(rel).read_text(encoding="utf-8", errors="replace") for rel in changed
    }
    current_errors, err_text = _ruff_json(ruff, paths=changed)
    if current_errors is None:
        findings.append(Finding(
            "error", "RUNTIME-004", f"ruff 执行失败，无法解析输出：\n{err_text[-2000:]}"
        ))
        return
    current_records = _lint_records(current_errors, current_sources)

    baseline_records: list[dict] = []
    for rel in changed:
        code, baseline = _run(["git", "show", f"HEAD:{rel}"], timeout=30)
        if code != 0:
            baseline = ""  # 新文件：基线为空
        errors, err_text = _ruff_json(
            ruff, stdin_text=baseline, stdin_filename=rel
        )
        if errors is None:
            findings.append(Finding(
                "warning", "RUNTIME-004",
                f"无法计算 ruff 基线（{rel}），该文件按严格检查：{err_text[-500:]}"
            ))
            errors = []
        baseline_records.extend(
            _lint_records(errors, {rel: baseline})
        )

    baseline_pool = Counter(
        (r["file"], r["code"], r["text"]) for r in baseline_records
    )
    new_records = []
    for rec in current_records:
        key = (rec["file"], rec["code"], rec["text"])
        if baseline_pool[key] > 0:
            baseline_pool[key] -= 1
        else:
            new_records.append(rec)

    total_existing = len(baseline_records)
    if new_records:
        shown = new_records[:15]
        lines = "\n".join(
            f"{r['file']}:{r['line']} [{r['code']}] {r['text'][:120]}"
            for r in shown
        )
        more = f"\n… 另有 {len(new_records) - len(shown)} 条" if len(new_records) > len(shown) else ""
        findings.append(Finding(
            "error", "RUNTIME-004",
            f"失败：新增 {len(new_records)} 条 ruff 告警"
            f"（{len(changed)} 个改动文件；存量 {total_existing} 条按 D-023 ratchet 不阻塞）\n"
            f"{lines}{more}"
        ))
    elif total_existing:
        findings.append(Finding(
            "warning", "RUNTIME-004",
            f"通过：ruff ratchet（{len(changed)} 个改动文件无新增告警；"
            f"存量 {total_existing} 条按 D-023 不阻塞）"
        ))
    else:
        findings.append(Finding(
            "info", "RUNTIME-004", f"通过：ruff check（{len(changed)} 个改动文件，零告警）"
        ))


def check_runtime(findings: list[Finding]) -> None:
    checks = [
        ("RUNTIME-001", [sys.executable, "manage.py", "check"]),
        ("RUNTIME-002", [sys.executable, "manage.py", "makemigrations", "--check", "--dry-run"]),
    ]
    openspec = shutil.which("openspec") or shutil.which("openspec.cmd")
    if openspec:
        checks.append(("RUNTIME-003", [openspec, "validate", "--all", "--strict"]))
    else:
        findings.append(Finding(
            "warning", "RUNTIME-000", "未找到 openspec CLI，跳过 validate"
        ))

    for code, cmd in checks:
        rc, out = _run(cmd, timeout=300)
        if rc == 0:
            findings.append(Finding("info", code, f"通过：{' '.join(cmd[1:])}"))
        else:
            tail = "\n".join(out.strip().splitlines()[-15:])
            findings.append(Finding(
                "error", code, f"失败（exit {rc}）：{' '.join(cmd[1:])}\n{tail}"
            ))


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main() -> int:
    # Windows 控制台默认 GBK，中文输出会乱码；统一 UTF-8。
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="项目质量门禁（返工预防）")
    parser.add_argument("--change", help="OpenSpec change 名；检查 tasks 与 commit")
    parser.add_argument("--runtime", action="store_true", help="追加 Django/openspec 运行时检查")
    parser.add_argument("--require-complete", action="store_true", help="tasks 未全勾选即失败")
    parser.add_argument("--strict-permissions", action="store_true", help="权限审计警告升级为错误")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    findings: list[Finding] = []
    check_spec_deltas(findings)
    check_flags(findings)
    check_write_actions(findings, strict=args.strict_permissions)
    if args.change:
        remaining = check_tasks(args.change, findings, require_complete=args.require_complete)
        check_fresh_eyes(args.change, findings, tasks_remaining=remaining)
    check_git(args.change, findings)
    if args.runtime:
        check_runtime(findings)
        check_lint(findings)

    errors = [f for f in findings if f.level == "error"]
    warnings = [f for f in findings if f.level == "warning"]
    infos = [f for f in findings if f.level == "info"]

    if args.json:
        print(json.dumps({
            "change": args.change,
            "summary": {
                "errors": len(errors),
                "warnings": len(warnings),
                "infos": len(infos),
            },
            "findings": [asdict(f) for f in findings],
        }, ensure_ascii=False, indent=2))
    else:
        title = "Quality gate" + (f": {args.change}" if args.change else "")
        print(title)
        print("=" * len(title))
        for label, items in (("ERRORS", errors), ("WARNINGS", warnings), ("INFO", infos)):
            if not items:
                continue
            print(f"\n{label} ({len(items)})")
            for item in items:
                print(f"  {item.render()}")
        print(
            f"\nSummary: {len(errors)} error(s), {len(warnings)} warning(s), "
            f"{len(infos)} info(s)"
        )
        if errors:
            print("结果：FAIL —— 先清 error，再逐条确认 warning。")
        elif warnings:
            print("结果：PASS（有 warning）—— 归档前逐条确认 warning。")
        else:
            print("结果：PASS。")

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
