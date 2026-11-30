"""助手运行契约（P1-2 第一阶段）。

RunSpec 把一轮运行拆成三层：
- 身份：定位用，不参与 hash；
- 配置：可比较的契约字段，`spec_hash` 只覆盖这一层；
- 上下文：本轮 prompt hash、选中技能、短剧状态，只记录不参与契约 hash。

本模块不写 TaskRecord.input_summary：该字段会被重派/恢复克隆复制，且用户
看不到。RunSpec 持久化在 AssistantRun，摘要由 `build_run_summary` 投影。
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any, Iterable, Mapping

from django.core.exceptions import ObjectDoesNotExist
from django.utils import timezone

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
MAX_SERIALIZED_BYTES = 8 * 1024
DEFAULT_POLICY_PROFILE = "default"

# 项目记忆/L3 注入使用随机围栏 token；同一状态两次构建必须得到同一 prompt hash。
_FENCE_RE = re.compile(r"\b(MEM(?:REC)?)-[0-9a-fA-F]{8,}\b")


def _jsonable(value):
    """转成稳定 JSON 结构：Mapping 排序、Decimal→str、set→排序列表。"""
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (list, tuple, set, frozenset)):
        items = list(value)
        if isinstance(value, (set, frozenset)):
            items = sorted(items, key=lambda item: str(item))
        return [_jsonable(item) for item in items]
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def stable_json(value) -> str:
    return json.dumps(_jsonable(value), ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), default=str)


def stable_hash(value) -> str:
    return hashlib.sha256(stable_json(value).encode("utf-8")).hexdigest()


def text_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def normalize_prompt(prompt: str) -> str:
    """归一化已知随机围栏，避免同一记忆状态产生不同 prompt hash。"""
    return _FENCE_RE.sub(lambda m: f"{m.group(1)}-<fence>", prompt or "")


def prompt_hash(prompt: str) -> str:
    return text_hash(normalize_prompt(prompt))


def serialized_size(value) -> int:
    return len(stable_json(value).encode("utf-8"))


@dataclass(frozen=True)
class RunSpec:
    """冻结的运行契约；config 是唯一参与兼容性的层。"""
    identity: Mapping[str, Any]
    config: Mapping[str, Any]
    context: Mapping[str, Any]
    truncated: bool = False

    @property
    def spec_hash(self) -> str:
        return stable_hash(self.config)

    def to_dict(self) -> dict:
        return {
            "schema_version": self.config.get("schema_version", SCHEMA_VERSION),
            "identity": _jsonable(self.identity),
            "config": _jsonable(self.config),
            "context": _jsonable(self.context),
            "truncated": bool(self.truncated),
        }


# ─── 构建辅助 ───────────────────────────────────────────────────────────────

def _latest_user_text(session) -> str:
    from .models import MessageRole
    msg = session.messages.filter(role=MessageRole.USER).order_by("-seq").first()
    if msg is None:
        return ""
    parts = []
    for block in msg.content or []:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text") or ""))
    return "\n".join(parts)


def _memory_revision(session) -> str:
    """项目记忆 + L3 结构化记忆的内容版本摘要（都关闭时为空）。"""
    from django.conf import settings
    project_revision = ""
    if getattr(settings, "ENABLE_MEMORY_SYSTEM", False):
        from .models import AssistantMemory
        project_revision = (AssistantMemory.objects.filter(play_id=session.play_id)
                            .values_list("revision", flat=True).first() or "")
    l3_hashes = []
    if getattr(settings, "ENABLE_LAYERED_MEMORY", False):
        from .models import MemoryRecord
        l3_hashes = list(MemoryRecord.objects.filter(
            play_id=session.play_id, is_active=True
        ).order_by("content_sha256").values_list("content_sha256", flat=True))
    if not project_revision and not l3_hashes:
        return ""
    return stable_hash({"project": project_revision, "l3": l3_hashes})


def _skill_rows(skills: Iterable[Any]) -> list[dict]:
    rows = []
    for skill in skills:
        rows.append({
            "name": getattr(skill, "name", "") or "",
            "source": getattr(skill, "source", "") or "",
            "content_hash": text_hash(getattr(skill, "instructions", "") or ""),
        })
    return sorted(rows, key=lambda row: row["name"])


def _selected_skills(session) -> list[dict]:
    from django.conf import settings
    if not getattr(settings, "ENABLE_SKILLS", False):
        return []
    try:
        from .skills import enabled, match
        if not enabled():
            return []
        return _skill_rows(match(_latest_user_text(session)))
    except Exception:  # noqa: BLE001 — 技能快照失败不影响轮次
        logger.exception("RunSpec 技能快照失败 session=%s", getattr(session, "pk", None))
        return []


def _skill_registry_hash() -> str:
    from django.conf import settings
    if not getattr(settings, "ENABLE_SKILLS", False):
        return stable_hash([])
    try:
        from .skills import enabled, skill_registry
        if not enabled():
            return stable_hash([])
        rows = []
        for skill in sorted(skill_registry().values(), key=lambda item: item.name):
            rows.append({
                "name": skill.name,
                "source": skill.source,
                "description": skill.description,
                "tools": sorted(skill.tools or []),
                "triggers": [str(trigger) for trigger in (skill.triggers or [])],
                "content_hash": text_hash(skill.instructions or ""),
            })
        return stable_hash(rows)
    except Exception:  # noqa: BLE001
        logger.exception("RunSpec 技能库 hash 失败")
        return stable_hash([])


def _tool_profile() -> str:
    from django.conf import settings
    if not getattr(settings, "ENABLE_HARNESS_TOOL_PROFILES", False):
        return "admin"
    return (getattr(settings, "HARNESS_TOOL_PROFILE", "admin") or "admin").strip().lower()


def _model_route(session, model=None) -> dict:
    config = session.agent_config
    if model is not None:
        selected = {
            "id": getattr(model, "pk", None),
            "model_name": getattr(model, "model_name", "") or "",
            "display_name": getattr(model, "display_name", "") or "",
            "provider_id": getattr(model, "provider_id", None),
        }
        source = "tier"
    else:
        primary = None
        if config is not None:
            primary = getattr(config, "assistant_model", None) or getattr(config, "llm_model", None)
        selected = None if primary is None else {
            "id": getattr(primary, "pk", None),
            "model_name": getattr(primary, "model_name", "") or "",
            "display_name": getattr(primary, "display_name", "") or "",
            "provider_id": getattr(primary, "provider_id", None),
        }
        source = "assistant_chain" if primary is not None else "none"
    failover = []
    if config is not None:
        failover = list(getattr(config, "assistant_failover", None)
                        or getattr(config, "llm_failover", None) or [])
    return {"source": source, "selected": selected, "failover_model_ids": failover}


def _play_state(session) -> dict:
    play = session.play
    # Play 没有内容 revision；不把 updated_at 冒充内容版本，留 None 供后续补。
    return {"status": getattr(play, "status", "") or "", "revision": None}


def _config(session, *, mode, prompt_template, tool_specs, budget, model) -> dict:
    from django.conf import settings
    tool_names = sorted(spec.get("name") for spec in (tool_specs or [])
                        if isinstance(spec, dict) and spec.get("name"))
    surface = sorted((spec for spec in (tool_specs or []) if isinstance(spec, dict)),
                     key=lambda spec: str(spec.get("name") or ""))
    from .tool_manifest import manifest_hash
    return {
        "schema_version": SCHEMA_VERSION,
        "mode": mode,
        "prompt_template_hash": text_hash(prompt_template or ""),
        "memory_revision": _memory_revision(session),
        "skill_registry_hash": _skill_registry_hash(),
        "tool_profile": _tool_profile(),
        "policy_profile": DEFAULT_POLICY_PROFILE,
        "tool_names": tool_names,
        "tool_manifest_hash": manifest_hash(tool_names),
        "tool_surface_hash": stable_hash(surface),
        "model_route": _model_route(session, model),
        "deployment_mode": getattr(settings, "DEPLOYMENT_MODE", "shared"),
        "budget": _jsonable(budget),
    }


def _identity(session, record) -> dict:
    return {
        "task_record_id": getattr(record, "pk", None),
        "session_id": getattr(session, "pk", None),
        "play_id": getattr(session, "play_id", None),
    }


def _truncate(spec: RunSpec) -> RunSpec:
    """8 KB 上限：先丢技能明细，再丢 play_state；配置字段永不截断。"""
    if serialized_size(spec.to_dict()) <= MAX_SERIALIZED_BYTES:
        return spec
    context = dict(spec.context)
    context["selected_skills"] = []
    spec = replace(spec, context=context, truncated=True)
    if serialized_size(spec.to_dict()) <= MAX_SERIALIZED_BYTES:
        return spec
    context["play_state"] = {}
    return replace(spec, context=context, truncated=True)


def build_run_spec(session, record, *, system_prompt: str, prompt_template: str,
                   tool_specs: list, budget: Mapping, model=None,
                   mode: str = "single") -> RunSpec:
    """构建单 Agent 运行契约；调用方负责捕获异常（本函数不吞）。"""
    config = _config(session, mode=mode, prompt_template=prompt_template,
                     tool_specs=tool_specs, budget=budget, model=model)
    context = {
        "prompt_hash": prompt_hash(system_prompt),
        "selected_skills": _selected_skills(session),
        "play_state": _play_state(session),
    }
    return _truncate(RunSpec(identity=_identity(session, record), config=config, context=context))


def build_collaboration_run_spec(session, record, *, budget: Mapping,
                                 roles: Iterable[str] | None = None) -> RunSpec:
    """协作轮最小契约：不冒充单 Agent 的 prompt/工具面，只记模式与参与角色。"""
    config = _config(session, mode="collaboration", prompt_template="", tool_specs=[],
                     budget=budget, model=None)
    config["tool_manifest_hash"] = stable_hash([])
    config["tool_surface_hash"] = stable_hash([])
    config["model_route"] = {"source": "collaboration", "selected": None,
                             "failover_model_ids": []}
    context = {
        "prompt_hash": "",
        "selected_skills": [],
        "roles": sorted({str(role) for role in (roles or []) if role}),
        "play_state": _play_state(session),
    }
    return _truncate(RunSpec(identity=_identity(session, record), config=config, context=context))


# ─── 持久化与兼容性 ─────────────────────────────────────────────────────────

def ensure_run(record, session):
    """按 TaskRecord 幂等创建运行身份。"""
    from .models import AssistantRun
    run, _ = AssistantRun.objects.get_or_create(
        task_record_id=record.pk,
        defaults={
            "session": session,
            "play": session.play,
            "idempotency_key": f"assistant-turn:{record.pk}",
        },
    )
    return run


def persist_run_spec(run, spec: RunSpec):
    if run is None:
        return
    from .models import AssistantRun
    payload = spec.to_dict()
    spec_hash = spec.spec_hash
    AssistantRun.objects.filter(pk=run.pk).update(run_spec=payload, run_spec_hash=spec_hash)
    run.run_spec = payload
    run.run_spec_hash = spec_hash


def _config_of(value) -> dict | None:
    if isinstance(value, RunSpec):
        return dict(value.config)
    if not isinstance(value, Mapping):
        return None
    nested = value.get("config")
    if isinstance(nested, Mapping):
        return dict(nested)
    return dict(value)


def compatible(stored, current) -> tuple[bool, list[str]]:
    """比较全部配置字段，返回 (是否兼容, 变化项列表)。

    None / 空 dict 视为首次运行；schema 未知或存储契约缺失视为不兼容。
    prompt_hash / selected_skills / play_state 属于上下文，不参与比较。
    """
    if not stored:
        return True, []
    stored_config = _config_of(stored)
    if stored_config is None:
        return False, ["run_spec"]
    current_config = _config_of(current) or {}
    if stored_config.get("schema_version") != SCHEMA_VERSION:
        return False, ["schema_version"]
    changes = []
    for key in sorted(set(stored_config) | set(current_config)):
        if key == "schema_version":
            continue
        if _jsonable(stored_config.get(key)) != _jsonable(current_config.get(key)):
            changes.append(key)
    return not changes, changes


# ─── 用户可读摘要 ───────────────────────────────────────────────────────────

def _trace_of(record) -> dict:
    return ((record.output_summary or {}).get("trace") or {})


def _trace_models(record) -> list[str]:
    names = []
    for span in _trace_of(record).get("spans") or []:
        if span.get("kind") != "model_call":
            continue
        name = (span.get("attributes") or {}).get("model") or span.get("name")
        if name and name != "chat" and name not in names:
            names.append(name)
    return names


def _display_models(names: list[str]) -> list[str]:
    if not names:
        return []
    from apps.ai_gateway.models import AIModel
    mapping = {}
    for model_name, display_name in AIModel.objects.filter(
            model_name__in=names).values_list("model_name", "display_name"):
        mapping.setdefault(model_name, display_name)
    return [mapping.get(name, name) for name in names]


def _trace_tools(record) -> list[str]:
    names = []
    for span in _trace_of(record).get("spans") or []:
        if span.get("kind") != "tool_call":
            continue
        name = (span.get("attributes") or {}).get("tool") or span.get("name")
        if name and name not in names:
            names.append(name)
    return names


def _duration_ms(record):
    from ..models import TaskStatus
    start = record.started_at or record.created_at
    end = record.completed_at
    if end is None and record.status in (TaskStatus.PENDING, TaskStatus.RUNNING, TaskStatus.RETRYING):
        end = timezone.now()
    if start is None or end is None:
        return None
    return max(0, int((end - start).total_seconds() * 1000))


def _headline(record) -> str:
    from ..models import TaskStatus
    outcome = (record.output_summary or {}).get("outcome")
    if outcome == "budget_exceeded":
        return "本轮已达到预算上限"
    mapping = {
        TaskStatus.PENDING: "本轮排队中",
        TaskStatus.RUNNING: "本轮正在运行",
        TaskStatus.SUCCESS: "本轮已完成",
        TaskStatus.FAILED: "本轮失败",
        TaskStatus.CANCELLED: "本轮已取消",
        TaskStatus.RECOVERY_REQUIRED: "本轮等待人工恢复",
    }
    return mapping.get(record.status, record.get_status_display())


def _recovery_state(record, run) -> str:
    from ..models import TaskStatus
    if run is None or not run.run_spec:
        return "missing_run_spec"
    if record.status in (TaskStatus.PENDING, TaskStatus.RUNNING, TaskStatus.RETRYING):
        return "not_applicable"
    if record.status == TaskStatus.RECOVERY_REQUIRED:
        return "required"
    if record.status == TaskStatus.FAILED:
        return "unavailable"
    return "not_required"


def build_run_summary(run, *, include_diagnostics: bool = False) -> dict:
    """把 run + TaskRecord + trace 投影为前端可直接展示的摘要。"""
    from ..models import TaskStatus
    record = run.task_record
    spec = run.run_spec or {}
    config = spec.get("config") or {}
    context = spec.get("context") or {}
    models = _display_models(_trace_models(record))
    if not models:
        selected = (config.get("model_route") or {}).get("selected") or {}
        if selected.get("display_name"):
            models = [selected["display_name"]]
    skills = [row.get("name") if isinstance(row, dict) else str(row)
              for row in context.get("selected_skills") or []]
    tools = config.get("tool_names") or []
    used_tools = _trace_tools(record)
    failure = None
    if record.error_message:
        failure = {
            "message": record.error_message[:500],
            "recoverable": record.status == TaskStatus.RECOVERY_REQUIRED,
        }
    snapshot = None
    try:
        snapshot = run.snapshot
    except ObjectDoesNotExist:
        snapshot = None
    journal = {
        "last_seq": run.last_seq,
        "events": run.events.count(),
    }
    if snapshot is not None:
        journal["snapshot_last_seq"] = snapshot.last_seq
        journal["snapshot_updated_at"] = (
            snapshot.updated_at.isoformat() if snapshot.updated_at else None)
    summary = {
        "run_id": run.pk,
        "task_record_id": record.pk,
        "session_id": run.session_id,
        "play_id": run.play_id,
        "status": record.status,
        "status_display": record.get_status_display(),
        "outcome": (record.output_summary or {}).get("outcome"),
        "headline": _headline(record),
        "mode": config.get("mode") or "single",
        "roles": context.get("roles") or [],
        "model": models[0] if models else None,
        "models": models,
        "skills": skills,
        "tools": {
            "names": tools,
            "count": len(tools),
            "used": used_tools,
            "used_count": len(used_tools),
        },
        "duration_ms": _duration_ms(record),
        "cost": str(record.cost or 0),
        "failure": failure,
        "recovery": {"state": _recovery_state(record, run)},
        "run_spec": {
            "available": bool(run.run_spec),
            "truncated": bool(spec.get("truncated")),
        },
        "journal": journal,
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "finished_at": record.completed_at.isoformat() if record.completed_at else None,
    }
    if include_diagnostics:
        diagnostics = {
            "run_spec_hash": run.run_spec_hash,
            "run_spec": run.run_spec,
            "trace_id": _trace_of(record).get("trace_id"),
            "lease": {
                "owner": run.lease_owner,
                "expires_at": (run.lease_expires_at.isoformat()
                               if run.lease_expires_at else None),
                "epoch": run.lease_epoch,
            },
        }
        if snapshot is not None:
            diagnostics["snapshot"] = {
                "last_seq": snapshot.last_seq,
                "state": snapshot.state,
                "context_digest": snapshot.context_digest,
                "plan_digest": snapshot.plan_digest,
            }
        summary["diagnostics"] = diagnostics
    return summary
