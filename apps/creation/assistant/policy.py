"""工具策略引擎（Harness P1-1）。

策略只做确定性判定：工具名 + manifest + 校验后的参数 + 运行上下文。
本项目没有 shell 工具，因此不解析命令行；外部工具的边界由 host/tool
白名单表达。未知工具一律 fail-closed。

决策顺序（与 openspec proposal §1 一致）：
1. 显式 deny 规则
2. 无 manifest 且不是可见注册表工具 → deny
3. confirmation_stage == proposal_apply → allow（确认在提案 apply）
4. 声明了 host/tool allowlist 且不匹配 → deny
5. confirmation_stage == execution 且 cost/external/destructive 或
   high/critical 或 requires_confirmation → ask
6. confirmation_stage == none → allow
7. 其他 → allow
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

from django.conf import settings

from .run_spec import DEFAULT_POLICY_PROFILE, stable_hash
from .tool_manifest import (
    CONFIRMATION_STAGES, manifest_for, manifest_hash,
)

ALLOW = "allow"
ASK = "ask"
DENY = "deny"


@dataclass(frozen=True)
class PolicyDecision:
    effect: str
    stage: str
    reason: str
    risk: str
    requires_confirmation: bool
    tool: str
    matched_rule: str
    policy_fingerprint: str

    def to_dict(self) -> dict:
        return {
            "effect": self.effect,
            "stage": self.stage,
            "reason": self.reason,
            "risk": self.risk,
            "requires_confirmation": self.requires_confirmation,
            "tool": self.tool,
            "matched_rule": self.matched_rule,
            "policy_fingerprint": self.policy_fingerprint,
        }


def _host_allowlist() -> set[str]:
    raw = getattr(settings, "WEB_FETCH_ALLOWED_HOSTS", "") or ""
    items = raw if isinstance(raw, (list, tuple)) else str(raw).split(",")
    return {str(h).strip().lower() for h in items if str(h).strip()}


def _denied_tools() -> set[str]:
    raw = getattr(settings, "ASSISTANT_POLICY_DENY_TOOLS", "") or ""
    items = raw if isinstance(raw, (list, tuple, set, frozenset)) else str(raw).split(",")
    return {str(name).strip() for name in items if str(name).strip()}


def policy_fingerprint(*, profile: str = DEFAULT_POLICY_PROFILE,
                       tool_names=None, run=None) -> str:
    """审批绑定的策略指纹：RunSpec 的 policy_profile + tool_manifest_hash。

    run 存在且已有 run_spec 时以冻结契约为准；否则按当前工具面计算。
    """
    manifest_digest = ""
    if run is not None and isinstance(getattr(run, "run_spec", None), dict):
        config = run.run_spec.get("config") or {}
        if isinstance(config, dict):
            profile = config.get("policy_profile") or profile
            manifest_digest = config.get("tool_manifest_hash") or ""
    if not manifest_digest:
        manifest_digest = manifest_hash(tool_names or [])
    return stable_hash({
        "policy_profile": profile or DEFAULT_POLICY_PROFILE,
        "tool_manifest_hash": manifest_digest,
    })


def _allowed_tool(tool: str, user) -> bool:
    """注册表工具是否对 user 可见（内置工具不走这里）。"""
    from . import registry
    if not registry._enabled():
        return False
    try:
        return registry.get_registry_tool(tool, user) is not None
    except Exception:  # noqa: BLE001 — 查询失败按不可见处理
        return False


def _skill_activates_code(name: str) -> bool:
    """load_skill 是否会执行 skills/<name>/tools.py。"""
    try:
        from .skills import get_skill
        skill = get_skill(name)
        if skill is None or skill.path is None:
            return False
        return (skill.path.parent / "tools.py").exists()
    except Exception:  # noqa: BLE001 — 探查失败按会激活代码处理（fail-closed）
        return True


def _web_fetch_host(args: dict) -> str:
    url = args.get("url")
    if not isinstance(url, str):
        return ""
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


class PolicyEngine:
    """按固定顺序做 allow/ask/deny；不执行工具、不写数据库。"""

    def __init__(self, profile: str = DEFAULT_POLICY_PROFILE, *,
                 fingerprint: str | None = None,
                 tool_names=None,
                 denied_tools=None):
        self.profile = profile or DEFAULT_POLICY_PROFILE
        self.tool_names = list(tool_names or [])
        self.fingerprint = fingerprint or policy_fingerprint(
            profile=self.profile, tool_names=self.tool_names)
        self.denied_tools = set(denied_tools) if denied_tools is not None \
            else _denied_tools()

    def _decision(self, *, effect: str, stage: str, reason: str, risk: str,
                  requires_confirmation: bool, tool: str,
                  matched_rule: str) -> PolicyDecision:
        return PolicyDecision(
            effect=effect, stage=stage, reason=reason, risk=risk,
            requires_confirmation=requires_confirmation, tool=tool,
            matched_rule=matched_rule, policy_fingerprint=self.fingerprint,
        )

    def decide(self, tool_name: str, args, *, manifest=None, user=None,
               context=None) -> PolicyDecision:
        args = args if isinstance(args, dict) else {}
        context = context or {}
        tool = str(tool_name or "")
        manifest = manifest if manifest is not None else manifest_for(tool)

        # 1. 显式 deny（内置 hardline / 部署策略）
        if tool in self.denied_tools:
            return self._decision(
                effect=DENY, stage="none", reason="hardline_denied",
                risk="critical", requires_confirmation=True, tool=tool,
                matched_rule="explicit_deny")

        # 2. 未登记工具 fail-closed；可见注册表工具按纯计算放行
        if manifest is None:
            if context.get("registry_allowed") or _allowed_tool(tool, user):
                return self._decision(
                    effect=ALLOW, stage="none", reason="registry_tool_visible",
                    risk="low", requires_confirmation=False, tool=tool,
                    matched_rule="registry_visible")
            return self._decision(
                effect=DENY, stage="none", reason="unregistered_tool",
                risk="critical", requires_confirmation=True, tool=tool,
                matched_rule="unregistered")

        stage = manifest.confirmation_stage
        if stage not in CONFIRMATION_STAGES:
            stage = "execution"

        # 3. 提案/生成请求：执行层放行，确认在 apply
        if stage == "proposal_apply":
            return self._decision(
                effect=ALLOW, stage=stage, reason="proposal_apply",
                risk=manifest.risk,
                requires_confirmation=manifest.requires_confirmation,
                tool=tool, matched_rule="proposal_apply")

        # 4. 声明 host/tool allowlist 的外部工具：不匹配直接拒绝
        if manifest.name == "web_fetch":
            host = _web_fetch_host(args)
            if not host or host not in _host_allowlist():
                return self._decision(
                    effect=DENY, stage="none",
                    reason="web_fetch_host_not_allowlisted",
                    risk=manifest.risk,
                    requires_confirmation=manifest.requires_confirmation,
                    tool=tool, matched_rule="external_allowlist")
            return self._decision(
                effect=ALLOW, stage="none", reason="web_fetch_allowed",
                risk=manifest.risk,
                requires_confirmation=manifest.requires_confirmation,
                tool=tool, matched_rule="external_allowlist")

        # chain_tools 的每一步必须是当前用户可见的注册表工具；未知步骤拒绝。
        if manifest.name == "chain_tools":
            chain = args.get("chain")
            if not isinstance(chain, list) or not chain:
                return self._decision(
                    effect=DENY, stage=stage, reason="chain_invalid",
                    risk="critical", requires_confirmation=True, tool=tool,
                    matched_rule="chain_steps")
            for step in chain:
                step_tool = (step or {}).get("tool") if isinstance(step, dict) else None
                if not isinstance(step_tool, str) or not step_tool:
                    return self._decision(
                        effect=DENY, stage=stage, reason="chain_invalid",
                        risk="critical", requires_confirmation=True, tool=tool,
                        matched_rule="chain_steps")
                if step_tool == "chain_tools" or not _allowed_tool(step_tool, user):
                    return self._decision(
                        effect=DENY, stage=stage,
                        reason=f"chain_step_not_allowed:{step_tool}",
                        risk="critical", requires_confirmation=True, tool=tool,
                        matched_rule="chain_steps")
            # 全部步骤可见：继续按 execution/external 走 ask（不自动放行）。

        # load_skill 会 exec_module 执行 tools.py——代码激活不是只读。
        if manifest.name == "load_skill":
            skill_name = args.get("name")
            if isinstance(skill_name, str) and _skill_activates_code(skill_name):
                return self._decision(
                    effect=ASK, stage="execution", reason="skill_code_activation",
                    risk="high", requires_confirmation=True, tool=tool,
                    matched_rule="skill_tools_code")
            return self._decision(
                effect=ALLOW, stage="none", reason="skill_instructions_only",
                risk=manifest.risk, requires_confirmation=False, tool=tool,
                matched_rule="skill_read")

        # 5. 执行审批：成本/外部/破坏性、high/critical 或显式要求确认
        if stage == "execution" and (
            manifest.effect in ("cost", "external", "destructive")
            or manifest.risk in ("high", "critical")
            or manifest.requires_confirmation
        ):
            return self._decision(
                effect=ASK, stage="execution",
                reason="execution_approval_required",
                risk=manifest.risk,
                requires_confirmation=manifest.requires_confirmation,
                tool=tool, matched_rule="execution_ask")

        # 6/7. 只读或低风险执行 → 放行
        if stage == "none":
            return self._decision(
                effect=ALLOW, stage="none", reason="no_confirmation",
                risk=manifest.risk,
                requires_confirmation=manifest.requires_confirmation,
                tool=tool, matched_rule="none")
        return self._decision(
            effect=ALLOW, stage=stage, reason="low_risk_allow",
            risk=manifest.risk,
            requires_confirmation=manifest.requires_confirmation,
            tool=tool, matched_rule="execution_low_risk")


__all__ = [
    "ALLOW", "ASK", "DENY", "PolicyDecision", "PolicyEngine",
    "policy_fingerprint",
]
