"""内置工具清单与能力 profile（Harness P0-1）。

- `ToolManifest` 是工具的只读契约元数据；未知工具返回 None，不猜默认值。
- 清单只描述内置工具；注册表动态工具暂无清单，profile 过滤时按未知工具排除。
- profile 过滤默认关闭；开关关闭时工具面与改造前完全一致。
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Iterable, Optional

CATEGORIES = (
    "read", "proposal", "generate", "review", "memory",
    "skill", "inspiration", "interaction", "meta",
)
RISKS = ("low", "medium", "high", "critical")
EFFECTS = ("read", "write", "external", "cost")
COST_HINTS = ("none", "token", "billing")
PROFILES = ("chat", "script", "storyboard", "generation", "review", "admin")
CONFIRMATION_STAGES = ("none", "proposal_apply", "execution")


@dataclass(frozen=True)
class ToolManifest:
    """单个内置工具的不可变契约元数据。"""

    name: str
    category: str
    risk: str
    effect: str
    requires_confirmation: bool
    idempotent: bool
    reversible: bool
    cost_hint: str
    timeout_s: int
    profile_tags: tuple[str, ...]
    # 确认发生在哪一层：none=执行层不确认；proposal_apply=执行层放行、确认在提案 apply；
    # execution=执行前由 AssistantApproval 审批。未声明时按类别/requires_confirmation 推导。
    confirmation_stage: str = ""
    version: int = 1

    def __post_init__(self):
        if not self.name:
            raise ValueError("工具清单缺少 name")
        if self.category not in CATEGORIES:
            raise ValueError(f"{self.name}: 未知 category {self.category}")
        if self.risk not in RISKS:
            raise ValueError(f"{self.name}: 未知 risk {self.risk}")
        if self.effect not in EFFECTS:
            raise ValueError(f"{self.name}: 未知 effect {self.effect}")
        if self.cost_hint not in COST_HINTS:
            raise ValueError(f"{self.name}: 未知 cost_hint {self.cost_hint}")
        if isinstance(self.timeout_s, bool) or not isinstance(self.timeout_s, int) or self.timeout_s <= 0:
            raise ValueError(f"{self.name}: timeout_s 必须为正整数")
        if isinstance(self.version, bool) or not isinstance(self.version, int) or self.version < 1:
            raise ValueError(f"{self.name}: version 必须为正整数")
        unknown = set(self.profile_tags) - set(PROFILES)
        if unknown:
            raise ValueError(f"{self.name}: 未知 profile {sorted(unknown)}")
        if not self.profile_tags:
            raise ValueError(f"{self.name}: profile_tags 不能为空")
        # 规范化顺序，保证 manifest_payload/hash 与声明顺序无关
        object.__setattr__(
            self, "profile_tags",
            tuple(p for p in PROFILES if p in set(self.profile_tags)),
        )
        if not self.confirmation_stage:
            if self.category == "proposal" or self.name == "request_generation":
                stage = "proposal_apply"
            elif self.requires_confirmation:
                stage = "execution"
            else:
                stage = "none"
            object.__setattr__(self, "confirmation_stage", stage)
        if self.confirmation_stage not in CONFIRMATION_STAGES:
            raise ValueError(f"{self.name}: 未知 confirmation_stage {self.confirmation_stage}")


# ── 登记 ────────────────────────────────────────────────────────────────────

_ALL = PROFILES


def _tags(*names: str) -> tuple[str, ...]:
    return tuple(p for p in PROFILES if p in names)


_CREATIVE = _tags("script", "storyboard", "admin")


def _m(name: str, category: str, *, risk: str = "low", effect: str = "read",
       requires_confirmation: bool = False, idempotent: bool = True,
       reversible: bool = True, cost_hint: str = "none", timeout_s: int = 30,
       profile_tags: tuple[str, ...] = _ALL,
       confirmation_stage: str = "") -> ToolManifest:
    return ToolManifest(
        name=name, category=category, risk=risk, effect=effect,
        requires_confirmation=requires_confirmation, idempotent=idempotent,
        reversible=reversible, cost_hint=cost_hint, timeout_s=timeout_s,
        profile_tags=profile_tags, confirmation_stage=confirmation_stage,
    )


def _proposal(name: str, *, risk: str = "medium", cost_hint: str = "none",
              timeout_s: int = 15, reversible: bool = True) -> ToolManifest:
    """提案工具只生成待审提案，不直接落库；确认发生在 apply。"""
    return _m(name, "proposal", risk=risk, effect="write", idempotent=False,
              reversible=reversible, cost_hint=cost_hint, timeout_s=timeout_s,
              profile_tags=_CREATIVE)


_MANIFESTS: tuple[ToolManifest, ...] = (
    # 只读查询（13）
    _m("get_play_overview", "read"),
    _m("get_outline", "read"),
    _m("get_episode_script", "read"),
    _m("get_scene", "read"),
    _m("get_shot", "read"),
    _m("get_characters", "read"),
    _m("get_task_status", "read"),
    _m("pipeline_status", "read"),
    _m("pipeline_next_steps", "read"),
    _m("get_cost_summary", "read"),
    _m("search_asset_library", "read"),
    _m("story_asset_read", "read"),
    _m("story_asset_search_chapters", "read"),

    # 提案（12）：只生成待审提案；删除类最高风险
    _proposal("propose_outline_edit"),
    _proposal("propose_episode_script_edit"),
    _proposal("propose_scene_edit"),
    _proposal("propose_shot_edit"),
    _proposal("propose_shot_insert"),
    _proposal("propose_shot_delete", risk="critical"),
    _proposal("propose_scene_create"),
    _proposal("propose_character_edit"),
    _proposal("propose_character_create"),
    _proposal("propose_change_set", risk="high", timeout_s=30),
    _proposal("propose_multiple", cost_hint="token", timeout_s=120),
    _proposal("story_asset_propose"),

    # 生成请求（1）：apply 后派发付费任务，不可撤销
    _m("request_generation", "generate", risk="high", effect="cost",
       requires_confirmation=True, idempotent=False, reversible=False,
       cost_hint="billing", timeout_s=15,
       confirmation_stage="proposal_apply",
       profile_tags=_tags("generation", "admin")),

    # 审查（2）：review_episode 在 LLM 主观审查开启时产生 token 费用
    _m("review_episode", "review", cost_hint="token", timeout_s=60,
       profile_tags=_tags("review", "admin")),
    _m("analyze_generated_image", "review", cost_hint="token", timeout_s=60,
       profile_tags=_tags("storyboard", "review", "admin")),

    # 交互（1）：调用后本轮结束
    _m("ask_user", "interaction", idempotent=False, timeout_s=5),

    # 记忆（4）：memory_save 直接覆盖长期记忆，需确认且不可撤销
    _m("memory_read", "memory", timeout_s=15),
    _m("memory_save", "memory", risk="high", effect="write",
       requires_confirmation=True, idempotent=False, reversible=False,
       timeout_s=15, profile_tags=_tags("chat", "script", "admin")),
    _m("memory_record_save", "memory", risk="medium", effect="write",
       requires_confirmation=True, idempotent=True, reversible=False,
       timeout_s=15, profile_tags=_tags("chat", "script", "admin")),
    _m("memory_record_search", "memory", timeout_s=15),

    # 技能（2）：渐进式披露的只读段
    _m("list_skills", "skill", timeout_s=15,
       profile_tags=_tags("chat", "script", "storyboard", "review", "admin")),
    _m("load_skill", "skill", timeout_s=15,
       profile_tags=_tags("chat", "script", "storyboard", "review", "admin")),

    # 灵感（3）：save 直写；recommend 的 mark_used 会累加使用计数
    _m("inspiration_save", "inspiration", risk="medium", effect="write",
       requires_confirmation=True, idempotent=False, reversible=False,
       timeout_s=15, profile_tags=_tags("script", "storyboard", "admin")),
    _m("inspiration_search", "inspiration", timeout_s=15,
       profile_tags=_tags("script", "storyboard", "admin")),
    _m("inspiration_recommend", "inspiration", effect="write", idempotent=False,
       reversible=False, timeout_s=15,
       profile_tags=_tags("script", "storyboard", "admin")),

    # 元工具（2）：外部能力，仅 admin profile
    _m("chain_tools", "meta", risk="high", effect="external",
       requires_confirmation=True, idempotent=False, reversible=False,
       cost_hint="token", timeout_s=120, profile_tags=("admin",)),
    _m("web_fetch", "meta", risk="medium", effect="external", timeout_s=15,
       profile_tags=("admin",)),
)

_BY_NAME = {manifest.name: manifest for manifest in _MANIFESTS}
if len(_BY_NAME) != len(_MANIFESTS):
    raise RuntimeError("工具清单存在重复 name")


# ── 查询 ────────────────────────────────────────────────────────────────────

def manifest_for(name: str) -> Optional[ToolManifest]:
    """按名取清单；未知工具返回 None（调用方 fail-closed）。"""
    return _BY_NAME.get(name)


def manifest_payload(name: str) -> Optional[dict]:
    """JSON 友好视图；未知工具返回 None。"""
    manifest = manifest_for(name)
    if manifest is None:
        return None
    return {
        "name": manifest.name,
        "category": manifest.category,
        "risk": manifest.risk,
        "effect": manifest.effect,
        "requires_confirmation": manifest.requires_confirmation,
        "confirmation_stage": manifest.confirmation_stage,
        "idempotent": manifest.idempotent,
        "reversible": manifest.reversible,
        "cost_hint": manifest.cost_hint,
        "timeout_s": manifest.timeout_s,
        "profile_tags": list(manifest.profile_tags),
        "version": manifest.version,
    }


def manifest_names() -> tuple[str, ...]:
    return tuple(manifest.name for manifest in _MANIFESTS)


def profile_names() -> tuple[str, ...]:
    return PROFILES


def registered_tool_names() -> set[str]:
    """当前进程已注册的内置工具名（含开关关闭、未进默认工具面的工具）。"""
    from .tools import _TOOLS

    return set(_TOOLS)


def missing_manifests() -> set[str]:
    """已注册但未登记清单的内置工具；应为空集。"""
    return registered_tool_names() - set(_BY_NAME)


def manifest_hash(names: Iterable[str]) -> str:
    """顺序无关的 SHA-256；未知工具只记名字，不猜清单字段。"""
    entries = []
    for name in sorted(set(names)):
        payload = manifest_payload(name)
        entries.append(payload if payload is not None else {"name": name, "unregistered": True})
    raw = json.dumps(entries, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# ── 能力 profile ────────────────────────────────────────────────────────────

def tool_specs_for(profile: str, specs: Optional[list[dict]] = None) -> list[dict]:
    """返回该 profile 的工具 schema 子集；未知 profile 返回空集（fail-closed）。

    specs 缺省取 `tools.tool_specs()`；传入时按清单白名单过滤，未知工具名被排除。
    """
    if profile not in PROFILES:
        return []
    if specs is None:
        from .tools import tool_specs

        specs = tool_specs()
    allowed = {m.name for m in _MANIFESTS if profile in m.profile_tags}
    return [spec for spec in specs if spec.get("name") in allowed]


__all__ = [
    "CATEGORIES", "RISKS", "EFFECTS", "COST_HINTS", "PROFILES", "CONFIRMATION_STAGES",
    "ToolManifest", "manifest_for", "manifest_payload", "manifest_names",
    "profile_names", "registered_tool_names", "missing_manifests",
    "manifest_hash", "tool_specs_for",
]
