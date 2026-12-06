"""工程不变量守卫（2026-11 返工复盘落地）。

把最容易复发的三类返工模式变成随全量测试自动运行的红灯：

1. Feature flag 双向接线：
   - 代码读取的开关必须在 settings 定义；
   - settings 定义的开关必须有消费方（或有 ``# quality-gate: allow-unused`` 豁免）；
   - 命名漂移（如 ``SMART_CACHE_ENABLED`` vs ``ENABLE_SMART_CACHE``）必须失败。
2. OpenSpec delta 路径归档安全：
   - 拒绝 ``specs/specs`` 野目录与异常深度；
   - ``## MODIFIED Requirements`` 必须有对应主 spec。
3. 包发现完整性：
   - 每个含 ``.py`` 的包目录必须有 ``__init__.py``；
   - 缺失会让 ``unittest discover`` 把目录当 namespace 包而静默漏测
     （2026-11-02 缺 ``dvadmin/system/__init__.py`` 导致 9 个 system 测试漏收集）。

背景与根因见 ``docs/engineering/rework-retrospective-2026-11.md``。
"""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
SETTINGS_PATH = REPO / "application" / "settings.py"
TEST_CONFIG_PATH = REPO / "apps" / "core" / "system" / "tests" / "test_config.py"
CHANGES_DIR = REPO / "openspec" / "changes"
SPECS_DIR = REPO / "openspec" / "specs"

FLAG_NAME_RE = re.compile(r"^(?:ENABLE_[A-Z0-9_]+|[A-Z][A-Z0-9_]*_ENABLED)$")
GETATTR_RE = re.compile(
    r"getattr\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*,\s*[\"']([A-Z][A-Z0-9_]+)[\"']"
)
ATTR_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*settings)\.([A-Z][A-Z0-9_]+)\b")


def _iter_production_py():
    for base in (REPO / "apps", REPO / "application", REPO / "conf"):
        if not base.exists():
            continue
        for path in sorted(base.rglob("*.py")):
            parts = path.parts
            if "__pycache__" in parts or "migrations" in parts or "tests" in parts:
                continue
            yield path


def _code_without_comments(text: str) -> str:
    return "\n".join(
        "" if line.lstrip().startswith("#") else line for line in text.splitlines()
    )


def _defined_flags() -> dict[str, int]:
    text = SETTINGS_PATH.read_text(encoding="utf-8", errors="ignore")
    defined: dict[str, int] = {}
    for lineno, line in enumerate(text.splitlines(), 1):
        match = re.match(r"^([A-Z][A-Z0-9_]+)\s*=", line)
        if match and FLAG_NAME_RE.match(match.group(1)):
            defined[match.group(1)] = lineno
    return defined


def _consumed_flags() -> dict[str, str]:
    consumed: dict[str, str] = {}
    for path in _iter_production_py():
        if path == SETTINGS_PATH:
            continue
        code = _code_without_comments(path.read_text(encoding="utf-8", errors="ignore"))
        for match in GETATTR_RE.finditer(code):
            alias, name = match.groups()
            if "setting" in alias.lower() and FLAG_NAME_RE.match(name):
                consumed.setdefault(name, path.as_posix())
        for match in ATTR_RE.finditer(code):
            name = match.group(2)
            if FLAG_NAME_RE.match(name):
                consumed.setdefault(name, path.as_posix())
    return consumed


def _removed_flags() -> set[str]:
    if not TEST_CONFIG_PATH.exists():
        return set()
    text = TEST_CONFIG_PATH.read_text(encoding="utf-8", errors="ignore")
    match = re.search(r"removed\s*=\s*\[(.*?)\]", text, re.DOTALL)
    if not match:
        return set()
    return set(re.findall(r'"(ENABLE_[A-Z0-9_]+)"', match.group(1)))


def _normalize(name: str) -> str:
    return name.removeprefix("ENABLE_").removesuffix("_ENABLED")


def _allow_unused(lineno: int) -> bool:
    text = SETTINGS_PATH.read_text(encoding="utf-8", errors="ignore")
    lines = text.splitlines()
    window = lines[max(0, lineno - 2):lineno + 1]
    return any("quality-gate: allow-unused" in line for line in window)


class FeatureFlagWiringTests(unittest.TestCase):
    """开关必须双向接线；命名漂移会让 getattr 默认值永久生效。"""

    def test_consumed_flags_are_defined(self):
        defined = _defined_flags()
        consumed = _consumed_flags()
        missing = sorted(set(consumed) - set(defined))
        drift = {}
        for name in missing:
            matches = sorted(d for d in defined if _normalize(d) == _normalize(name))
            if matches:
                drift[name] = matches[0]
        self.assertEqual(
            missing, [],
            "以下开关被代码读取但未在 settings 定义（或命名漂移）：\n"
            + "\n".join(
                f"- {name} -> 疑似应为 {drift[name]}" if name in drift else f"- {name}"
                for name in missing
            ),
        )

    def test_defined_flags_have_consumers(self):
        defined = _defined_flags()
        consumed = _consumed_flags()
        unused = sorted(
            name for name, lineno in defined.items()
            if name not in consumed and not _allow_unused(lineno)
        )
        self.assertEqual(
            unused, [],
            "以下开关已定义但未发现消费方；若为外部灰度保留，"
            "请在定义处加 `# quality-gate: allow-unused` 并说明：\n"
            + "\n".join(f"- {name}" for name in unused),
        )

    def test_removed_flags_are_not_read_or_defined(self):
        removed = _removed_flags()
        defined = _defined_flags()
        consumed = _consumed_flags()
        offenders = sorted((removed & set(defined)) | (removed & set(consumed)))
        self.assertEqual(
            offenders, [],
            "已删除开关仍被定义或读取（删除即静默失效）：\n"
            + "\n".join(f"- {name}" for name in offenders),
        )


class OpenSpecDeltaPathTests(unittest.TestCase):
    """归档路径必须安全；MODIFIED 必须有主 spec。"""

    def setUp(self):
        if not CHANGES_DIR.exists():
            self.skipTest("openspec/changes 不存在（本地未带规划目录）")

    def test_delta_paths_are_archive_safe(self):
        problems = []
        for change in sorted(CHANGES_DIR.iterdir()):
            if not change.is_dir() or change.name == "archive":
                continue
            specs = change / "specs"
            if not specs.exists():
                continue
            for spec in specs.rglob("spec.md"):
                parts = spec.relative_to(specs).parts
                if any(part == "specs" for part in parts[:-1]):
                    problems.append(f"{change.name}: {spec} 多了一层 specs/")
                elif len(parts) not in (2, 3):
                    problems.append(
                        f"{change.name}: {spec} 深度异常；"
                        "应为 specs/<capability>/spec.md 或 specs/<domain>/<capability>/spec.md"
                    )
        self.assertEqual(problems, [], "delta 路径归档不安全：\n" + "\n".join(problems))

    def test_modified_requirements_have_main_spec(self):
        problems = []
        for change in sorted(CHANGES_DIR.iterdir()):
            if not change.is_dir() or change.name == "archive":
                continue
            specs = change / "specs"
            if not specs.exists():
                continue
            for spec in specs.rglob("spec.md"):
                text = spec.read_text(encoding="utf-8", errors="ignore")
                if "## MODIFIED Requirements" not in text:
                    continue
                cap = "/".join(spec.relative_to(specs).parts[:-1])
                if not (SPECS_DIR / cap / "spec.md").exists():
                    problems.append(f"{change.name}: {cap}（缺少 openspec/specs/{cap}/spec.md）")
        self.assertEqual(
            problems, [],
            "MODIFIED 要求主 spec 不存在，归档会被 sync-blocked：\n" + "\n".join(problems),
        )


PACKAGE_ROOTS = (
    REPO / "apps",
    REPO / "application",
    REPO / "conf",
    REPO / "dvadmin",  # 历史骨架根；当前已并入 apps/core，保留检查以防回流
)


class PackageDiscoveryTests(unittest.TestCase):
    """包目录必须可被 unittest 发现；namespace 包会静默漏测。"""

    def test_python_packages_have_init(self):
        problems = []
        for root in PACKAGE_ROOTS:
            if not root.exists():
                continue
            candidates = [root, *[p for p in root.rglob("*") if p.is_dir()]]
            for directory in sorted(candidates):
                if "__pycache__" in directory.parts:
                    continue
                if any(part.startswith(".") for part in directory.parts):
                    continue
                if not any(directory.glob("*.py")):
                    continue
                if not (directory / "__init__.py").exists():
                    problems.append(directory.relative_to(REPO).as_posix())
        self.assertEqual(
            problems, [],
            "以下目录含 .py 但缺少 __init__.py；unittest discover 会把它当 "
            "namespace 包而静默漏测（2026-11-02 缺 dvadmin/system/__init__.py "
            "导致 9 个 system 测试漏收集）：\n" + "\n".join(f"- {p}" for p in problems),
        )


WRITE_METHODS = ("post", "put", "patch", "delete")

# 方法内出现任意一个即认为有显式权限/归属守卫（与 scripts/quality_gate.py 对齐）。
GUARD_TOKENS = (
    "can_write_play", "can_manage_play", "can_view_play", "_check_write",
    "_own(", "PermissionDenied", "IsAdminOnly", "is_platform_admin",
    "_is_admin(", "get_object(", "perform_create", "_require_",
    "_require_run_reader", "_play_or_", "require_play_write",
    "_load_record(", "_writable_episode(", "_handle(", "_decide(",
    "_toggle(", "_get_record(", "_ensure_reviewer(",
)
CLASS_GUARD_TOKENS = (
    "permission_classes", "get_permissions", "get_queryset", "PlayScopedViewSet",
)


def _write_actions(path: Path):
    """产出 (class, method, lineno, source, class_guarded)。"""
    text = path.read_text(encoding="utf-8", errors="ignore")
    tree = ast.parse(text)
    for cls in [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]:
        class_src = ast.get_source_segment(text, cls) or ""
        class_guarded = any(token in class_src for token in CLASS_GUARD_TOKENS)
        for fn in [node for node in cls.body if isinstance(node, ast.FunctionDef)]:
            methods = ""
            is_action = False
            for deco in fn.decorator_list:
                if not (
                    isinstance(deco, ast.Call)
                    and isinstance(deco.func, ast.Name)
                    and deco.func.id == "action"
                ):
                    continue
                is_action = True
                for kw in deco.keywords:
                    if kw.arg != "methods":
                        continue
                    try:
                        value = ast.literal_eval(kw.value)
                        methods = ",".join(str(item) for item in value)
                    except (ValueError, TypeError):
                        methods = ast.unparse(kw.value)
            if not is_action or not any(m in methods for m in WRITE_METHODS):
                continue
            yield (
                cls.name, fn.name, fn.lineno,
                ast.get_source_segment(text, fn) or "", class_guarded,
            )


class WriteActionGuardTests(unittest.TestCase):
    """写 action 至少要有一个显式或类级权限/归属守卫。

    PERM-001（类级守卫但无方法级 token）留给 quality_gate 警告人工确认；
    本测试只拦截“完全裸奔”的写 action。
    """

    def test_write_actions_have_at_least_one_guard(self):
        problems = []
        for path in _iter_production_py():
            if not ("views" in path.parts or path.name == "views.py"):
                continue
            try:
                actions = list(_write_actions(path))
            except SyntaxError as exc:
                problems.append(f"{path}: AST 解析失败 {exc}")
                continue
            for cls_name, fn_name, lineno, source, class_guarded in actions:
                if class_guarded or any(token in source for token in GUARD_TOKENS):
                    continue
                problems.append(f"{path}:{lineno} {cls_name}.{fn_name}")
        self.assertEqual(
            problems, [],
            "以下写 action 未发现任何权限/归属守卫：\n" + "\n".join(problems),
        )


# 跨 app 依赖边界（ratchet）：现有例外必须显式列文件；新增依赖越界即红灯。
# 目的不是一次性消除历史环形依赖，而是阻止新的耦合继续增长。
CROSS_APP_RULES = {
    "apps.core": {
        "forbidden": (
            "apps.ai_gateway", "apps.billing", "apps.creation",
            "apps.distribution", "apps.public_api",
        ),
        "allowed_files": (
            "apps/core/system/signals.py",
            "apps/core/system/management/commands/init.py",
            "apps/core/utils/exception.py",
        ),
    },
    "apps.ai_gateway": {
        "forbidden": ("apps.creation", "apps.billing", "apps.distribution", "apps.public_api"),
        "allowed_files": ("apps/ai_gateway/views.py",),
    },
    "apps.billing": {
        "forbidden": ("apps.creation", "apps.distribution", "apps.public_api"),
        "allowed_files": ("apps/billing/views/wallet.py",),
    },
    "apps.distribution": {
        "forbidden": ("apps.billing", "apps.public_api"),
        "allowed_files": (),
    },
    "apps.public_api": {
        "forbidden": ("apps.ai_gateway", "apps.billing", "apps.distribution"),
        "allowed_files": (),
    },
}


def _imported_app_modules(path: Path):
    """产出 (模块名, 行号)：只关心 apps.<app>.* 的绝对导入。"""
    text = path.read_text(encoding="utf-8", errors="ignore")
    tree = ast.parse(text)
    for node in ast.walk(tree):
        modules: list[str] = []
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            if node.module == "apps":
                modules = [f"apps.{alias.name}" for alias in node.names]
            elif node.module:
                modules = [node.module]
        for module in modules:
            parts = module.split(".")
            if len(parts) >= 2 and parts[0] == "apps":
                yield module, node.lineno


class CrossAppDependencyTests(unittest.TestCase):
    """阻止新增跨 app 私有依赖；历史例外按文件显式 allowlist。"""

    def test_no_new_cross_app_dependencies(self):
        problems = []
        for path in _iter_production_py():
            rel = path.relative_to(REPO).as_posix()
            rule = next(
                (value for prefix, value in CROSS_APP_RULES.items()
                 if rel == prefix or rel.startswith(prefix + "/")),
                None,
            )
            if rule is None or rel in rule["allowed_files"]:
                continue
            for module, lineno in _imported_app_modules(path):
                app_root = ".".join(module.split(".")[:2])
                if app_root in rule["forbidden"]:
                    problems.append(f"{rel}:{lineno} -> {module}")
        self.assertEqual(
            problems, [],
            "以下跨 app 依赖越界；新增依赖先评审并显式更新 "
            "CROSS_APP_RULES allowlist，不要静默扩大耦合：\n" + "\n".join(problems),
        )

    def test_cross_app_allowlist_files_exist(self):
        stale = [
            file for rule in CROSS_APP_RULES.values()
            for file in rule["allowed_files"] if not (REPO / file).exists()
        ]
        self.assertEqual(stale, [], "CROSS_APP_RULES 中登记的文件已不存在：\n"
                         + "\n".join(f"- {file}" for file in stale))


if __name__ == "__main__":
    unittest.main()
