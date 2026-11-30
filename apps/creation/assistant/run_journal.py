"""助手运行事件日志、快照、租约与恢复（P1-2 第二阶段）。

Journal 是事实源，实时流只是加速器：

- `append_event` 在同一事务内分配 seq 并更新 `last_seq`，事务提交后推送轻量
  实时信封；推送失败只记日志，客户端可按 `after_seq` 从日志补齐。
- payload 按事件类型白名单脱敏；单事件超过上限时截断并标记 `truncated=true`。
- `lease_epoch` 是 fencing token：旧 worker 的追加在 epoch 不匹配时被拒绝。
- `resume_run` 先用 `run_spec.compatible` 全量比较配置字段，再检查未完成工具
  调用：副作用工具结果未知（有 tool_call 无 tool_result）→ `RECOVERY_REQUIRED`，
  不自动重试；只读工具可安全重试。
- 快照每 N 个事件或 N 秒写一次，清理只删过期事件、保留快照与 run 摘要。
"""
from __future__ import annotations

import json
import logging
import os
import socket
import threading
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from .run_spec import compatible, stable_hash, stable_json, text_hash

logger = logging.getLogger(__name__)

EVENT_SCHEMA_VERSION = 1
MAX_READ_LIMIT = 1000

# 事件类型白名单（proposal §2）。新增类型必须同时登记 payload 白名单。
EVENT_TYPES = frozenset({
    "run_started", "model_delta", "tool_call", "tool_result",
    "approval_required", "approval_decided", "approval_consumed",
    "plan_updated", "compaction",
    "run_finished", "run_failed", "run_cancelled", "recovery_required",
})

# 每类事件允许落库的字段（payload 白名单）；未登记类型只会保留通用最小字段。
_PAYLOAD_KEYS = {
    "run_started": frozenset({"mode", "tool_count", "lease_epoch", "resumed"}),
    "model_delta": frozenset({"iteration", "text_hash", "text_length"}),
    "tool_call": frozenset({"tool_use_id", "name", "args_hash", "args_summary", "iteration"}),
    "tool_result": frozenset({
        "tool_use_id", "name", "is_error", "result_hash", "result_size", "result_text",
    }),
    "approval_required": frozenset({
        "approval_id", "tool", "tool_use_id", "args_hash", "risk", "effect",
        "reason", "expires_at", "policy_fingerprint",
    }),
    "approval_decided": frozenset({
        "approval_id", "tool_use_id", "decision", "actor_id", "reason",
    }),
    "approval_consumed": frozenset({"approval_id", "tool_use_id"}),
    "plan_updated": frozenset({"plan_id", "cursor", "step_count", "status"}),
    "compaction": frozenset({"compacted", "tokens_before", "first_kept_entry_id"}),
    "run_finished": frozenset({"outcome", "cost", "tool_calls", "model_calls", "mode", "duration_ms"}),
    "run_failed": frozenset({"error", "recoverable"}),
    "run_cancelled": frozenset({"reason"}),
    "recovery_required": frozenset({"reason", "changes", "tools"}),
}
_COMMON_KEYS = frozenset({"reason", "detail", "changes", "tools"})
_SENSITIVE_HINTS = (
    "api_key", "apikey", "secret", "password", "authorization",
    "credential", "access_token", "refresh_token",
)

_RESUME_ERRORS = {
    "missing_run_spec": "运行契约缺失，无法校验恢复条件",
    "spec_build_failed": "无法重新构建运行契约，恢复中止",
    "incompatible": "运行契约已变化，等待人工确认",
    "unknown_tool_result": "副作用工具结果未知，等待人工确认",
    "approval_missing": "等待审批状态缺少审批记录，等待人工确认",
}


class RunFencedError(Exception):
    """租约已被新 worker 接管，旧执行者必须停止写入与执行。"""


# ─── 基础工具 ───────────────────────────────────────────────────────────────

def _setting(name, default):
    value = getattr(settings, name, default)
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def payload_max_bytes():
    return max(1024, _setting("ASSISTANT_RUN_EVENT_PAYLOAD_MAX_BYTES", 65536))


def tool_args_hash(tool_name, args) -> str:
    """工具调用参数指纹（含工具名，顺序无关）。"""
    return stable_hash({"tool": tool_name or "", "args": args or {}})


def _json_value(value):
    """稳定 JSON 结构（Decimal/set 等归一，保证可落 JSONField）。"""
    return json.loads(stable_json(value))


def _sanitize(event_type, payload):
    allowed = _PAYLOAD_KEYS.get(event_type, _COMMON_KEYS)
    data = {}
    for key, value in (payload or {}).items():
        if key not in allowed:
            continue
        if any(hint in str(key).lower() for hint in _SENSITIVE_HINTS):
            continue
        data[key] = _json_value(value)
    return data


def _fit_payload(event_type, payload):
    """超过上限时先丢 result_text，再退化为摘要信封；均标记 truncated。"""
    limit = payload_max_bytes()
    if len(stable_json(payload).encode("utf-8")) <= limit:
        return payload, False
    if "result_text" in payload:
        trimmed = {k: v for k, v in payload.items() if k != "result_text"}
        if len(stable_json(trimmed).encode("utf-8")) <= limit:
            trimmed["truncated"] = True
            return trimmed, True
    digest = text_hash(stable_json(payload))
    fallback = {
        "truncated": True,
        "original_bytes": len(stable_json(payload).encode("utf-8")),
        "digest": digest,
        "keys": sorted(payload.keys())[:20],
    }
    return fallback, True


def _run_id(run):
    return run.pk if hasattr(run, "pk") else int(run)


def _run_session_id(run):
    return getattr(run, "session_id", None)


# ─── 写入 ───────────────────────────────────────────────────────────────────

def append_event(run, event_type, payload=None, *, epoch=None):
    """追加一条 run 事件；失败返回 None（调用方不因 journal 失败而中断轮次）。

    seq 分配与 `last_seq` 更新在同一事务；唯一冲突最多重试 3 次。
    epoch 非空时为 fencing 写入：run 当前 lease_epoch 不匹配则拒绝。
    """
    if run is None:
        return None
    if event_type not in EVENT_TYPES:
        logger.warning("未知运行事件类型被拒绝: %s", event_type)
        return None
    from .models import AssistantRun, AssistantRunEvent

    data, _ = _fit_payload(event_type, _sanitize(event_type, payload))
    event = None
    for _attempt in range(3):
        try:
            with transaction.atomic():
                current = AssistantRun.objects.select_for_update().get(pk=run.pk)
                if epoch is not None and current.lease_epoch != epoch:
                    return None
                seq = current.last_seq + 1
                event = AssistantRunEvent.objects.create(
                    run_id=run.pk, seq=seq, type=event_type, payload=data,
                    schema_version=EVENT_SCHEMA_VERSION,
                )
                AssistantRun.objects.filter(pk=run.pk).update(last_seq=seq)
                run.last_seq = seq
            break
        except IntegrityError:
            event = None
            continue
    if event is None:
        logger.warning("运行事件 seq 分配失败 run=%s type=%s", getattr(run, "pk", None), event_type)
        return None

    # 提交后推送轻量实时信封（不携带 payload，客户端按 after_seq 取日志）。
    session_id = _run_session_id(run)
    run_id, seq = run.pk, event.seq

    def _push():
        try:
            from . import events
            events.emit(session_id, "run_event",
                        {"run_id": run_id, "seq": seq, "type": event_type})
        except Exception as exc:  # noqa: BLE001
            logger.warning("运行事件实时推送失败 run=%s seq=%s: %s", run_id, seq, exc)

    try:
        transaction.on_commit(_push)
    except Exception:  # noqa: BLE001 — 无事务上下文时直接执行
        _push()
    maybe_snapshot(run)
    return event


def read_events(run, after_seq=0, limit=200):
    """读取 seq > after_seq 的事件，返回 (events, has_more)。"""
    from .models import AssistantRunEvent
    try:
        after = max(0, int(after_seq or 0))
    except (TypeError, ValueError):
        after = 0
    try:
        limit = max(1, min(int(limit or 200), MAX_READ_LIMIT))
    except (TypeError, ValueError):
        limit = 200
    rows = list(AssistantRunEvent.objects.filter(
        run_id=_run_id(run), seq__gt=after).order_by("seq")[:limit + 1])
    has_more = len(rows) > limit
    return [serialize_event(event) for event in rows[:limit]], has_more


def serialize_event(event):
    return {
        "seq": event.seq,
        "type": event.type,
        "payload": event.payload or {},
        "schema_version": event.schema_version,
        "created_at": event.created_at.isoformat() if event.created_at else None,
    }


def current_last_seq(run):
    from .models import AssistantRun
    row = AssistantRun.objects.filter(pk=_run_id(run)).values_list("last_seq", flat=True).first()
    return row or 0


def is_terminal(run):
    from ..models import TaskRecord, TaskStatus
    status = TaskRecord.objects.filter(pk=run.task_record_id).values_list(
        "status", flat=True).first()
    return status in (TaskStatus.SUCCESS, TaskStatus.FAILED, TaskStatus.CANCELLED,
                      TaskStatus.RECOVERY_REQUIRED)


# ─── 快照 ───────────────────────────────────────────────────────────────────

def _normalize_approvals(value):
    """兼容旧快照的 approval_id 字符串列表，统一为可折叠的 dict 列表。"""
    out = []
    for item in value or []:
        if isinstance(item, str):
            out.append({"approval_id": item, "tool_use_id": "", "tool": "",
                        "status": "pending"})
        elif isinstance(item, dict) and item.get("approval_id"):
            out.append(dict(item))
    return out


def _fold_state(state, event_rows):
    """把事件折叠进快照状态（只保留执行事实，不存正文）。"""
    tools = {}
    for item in state.get("tools") or []:
        if isinstance(item, dict) and item.get("tool_use_id"):
            tools[item["tool_use_id"]] = dict(item)
    outcome = state.get("outcome")
    budget = dict(state.get("budget") or {})
    approvals = _normalize_approvals(state.get("pending_approvals"))
    approved_pending = _normalize_approvals(
        state.get("approved_pending_consumption"))
    plan = dict(state.get("plan") or {"plan_id": None, "cursor": None})
    for event in event_rows:
        payload = event.payload or {}
        if event.type == "tool_call":
            tool_use_id = payload.get("tool_use_id")
            if not tool_use_id:
                continue
            tools[tool_use_id] = {
                "tool_use_id": tool_use_id,
                "name": payload.get("name") or "",
                "args_hash": payload.get("args_hash") or "",
                "seq": event.seq,
                "completed": False,
            }
            budget["tool_calls"] = int(budget.get("tool_calls") or 0) + 1
        elif event.type == "tool_result":
            tool_use_id = payload.get("tool_use_id")
            if not tool_use_id:
                continue
            item = tools.get(tool_use_id) or {
                "tool_use_id": tool_use_id, "name": payload.get("name") or "",
                "args_hash": "", "seq": event.seq,
            }
            item.update({
                "completed": True,
                "is_error": bool(payload.get("is_error")),
                "result_hash": payload.get("result_hash") or "",
                "reusable": isinstance(payload.get("result_text"), str),
            })
            tools[tool_use_id] = item
        elif event.type == "approval_required":
            approval_id = payload.get("approval_id")
            if approval_id and not any(a["approval_id"] == approval_id
                                       for a in approvals):
                approvals.append({
                    "approval_id": approval_id,
                    "tool_use_id": payload.get("tool_use_id") or "",
                    "tool": payload.get("tool") or "",
                    "status": "pending",
                })
        elif event.type == "approval_decided":
            approval_id = payload.get("approval_id")
            decision = payload.get("decision") or ""
            for item in list(approvals):
                if item["approval_id"] != approval_id:
                    continue
                approvals.remove(item)
                if decision == "approved":
                    item["status"] = "approved_pending_consumption"
                    approved_pending.append(item)
        elif event.type == "approval_consumed":
            approval_id = payload.get("approval_id")
            approved_pending[:] = [a for a in approved_pending
                                   if a["approval_id"] != approval_id]
        elif event.type == "plan_updated":
            plan = {
                "plan_id": payload.get("plan_id"),
                "cursor": payload.get("cursor"),
                "step_count": payload.get("step_count"),
                "status": payload.get("status"),
            }
        elif event.type in ("run_finished", "run_failed", "run_cancelled"):
            outcome = payload.get("outcome") or event.type.replace("run_", "")
            if payload.get("cost") is not None:
                budget["cost"] = str(payload.get("cost"))
        elif event.type == "recovery_required":
            outcome = "recovery_required"
    items = list(tools.values())[-500:]
    folded = dict(state)
    folded["tools"] = items
    folded["outcome"] = outcome
    folded["tool_calls"] = len(items)
    folded["completed_tools"] = sum(1 for item in items if item.get("completed"))
    folded["pending_approvals"] = approvals
    folded["approved_pending_consumption"] = approved_pending
    folded["plan"] = plan
    folded["budget"] = budget
    return folded


def _context_digest(run):
    spec = run.run_spec if isinstance(getattr(run, "run_spec", None), dict) else {}
    return stable_hash(spec.get("context") or {})


def _plan_digest(run):
    try:
        from .models import Plan, PlanStatus
        plan = (Plan.objects.filter(session_id=run.session_id, status=PlanStatus.ACTIVE)
                .order_by("-id").first())
        if plan is None:
            return ""
        return stable_hash({"id": plan.pk, "steps": plan.steps, "status": plan.status})
    except Exception:  # noqa: BLE001 — 计划摘要失败不阻断快照
        logger.exception("运行快照计划摘要失败 run=%s", getattr(run, "pk", None))
        return ""


def write_snapshot(run):
    """强制写入/更新快照（恢复前与轮次收尾调用）。"""
    if run is None:
        return None
    from .models import AssistantRunEvent, AssistantRunSnapshot
    existing = AssistantRunSnapshot.objects.filter(run_id=run.pk).first()
    after = existing.last_seq if existing else 0
    base = existing.state if existing and isinstance(existing.state, dict) else {}
    rows = list(AssistantRunEvent.objects.filter(run_id=run.pk, seq__gt=after).order_by("seq"))
    state = _fold_state(base, rows)
    snapshot, _ = AssistantRunSnapshot.objects.update_or_create(
        run_id=run.pk,
        defaults={
            "last_seq": current_last_seq(run),
            "state": state,
            "context_digest": _context_digest(run),
            "plan_digest": _plan_digest(run),
        },
    )
    return snapshot


def maybe_snapshot(run):
    """每 N 个事件或 N 秒写一次快照；失败只记日志。"""
    if run is None:
        return None
    try:
        from .models import AssistantRunSnapshot
        existing = AssistantRunSnapshot.objects.filter(run_id=run.pk).first()
        every = max(1, _setting("ASSISTANT_RUN_SNAPSHOT_EVENTS", 50))
        seconds = max(1, _setting("ASSISTANT_RUN_SNAPSHOT_SECONDS", 300))
        last_seq = current_last_seq(run)
        if existing is None:
            # 首个快照等到达到事件阈值（轮次收尾另有强制快照），避免每条 run 都多写一行
            return write_snapshot(run) if last_seq >= every else None
        if last_seq - existing.last_seq >= every:
            return write_snapshot(run)
        if (timezone.now() - existing.updated_at).total_seconds() >= seconds:
            return write_snapshot(run)
    except Exception:  # noqa: BLE001
        logger.exception("运行快照写入失败 run=%s", getattr(run, "pk", None))
    return None


def resume_state(run):
    """加载快照并重放其后事件，返回恢复视图与未完成工具调用。"""
    from .models import AssistantApproval, AssistantRunEvent, AssistantRunSnapshot
    snapshot = AssistantRunSnapshot.objects.filter(run_id=run.pk).first()
    base = snapshot.state if snapshot and isinstance(snapshot.state, dict) else {}
    after = snapshot.last_seq if snapshot else 0
    rows = list(AssistantRunEvent.objects.filter(run_id=run.pk, seq__gt=after).order_by("seq"))
    state = _fold_state(base, rows)
    # 审批表是状态权威：事件写入前崩溃也不能把待审批调用当成未知副作用。
    approvals = list(AssistantApproval.objects.filter(
        run_id=run.pk, status__in=["PENDING", "APPROVED", "REJECTED"]).values(
        "id", "tool_use_id", "status", "tool_name"))
    approval_ids = {a["tool_use_id"] for a in approvals}
    unknown = [item for item in state.get("tools") or []
               if not item.get("completed")
               and item.get("tool_use_id") not in approval_ids]
    return {
        "snapshot_last_seq": after,
        "last_seq": current_last_seq(run),
        "state": state,
        "unknown_tools": unknown,
        "approvals": approvals,
    }


# ─── 租约与 fencing ─────────────────────────────────────────────────────────

def _lease_seconds():
    return max(5, _setting("ASSISTANT_RUN_LEASE_SECONDS", 60))


def acquire_lease(run, owner=None):
    """获取租约：epoch + 1，刷新到期时间。TaskRecord 的 PENDING→RUNNING 抢占
    仍是互斥主闸；租约用于崩溃接管与 fencing，因此总是递增 epoch 接管。"""
    if run is None:
        return None
    from .models import AssistantRun
    owner = owner or f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"
    owner = owner[:200]
    with transaction.atomic():
        current = AssistantRun.objects.select_for_update().get(pk=run.pk)
        epoch = current.lease_epoch + 1
        expires = timezone.now() + timedelta(seconds=_lease_seconds())
        AssistantRun.objects.filter(pk=run.pk).update(
            lease_owner=owner, lease_expires_at=expires, lease_epoch=epoch)
    run.lease_owner = owner
    run.lease_expires_at = expires
    run.lease_epoch = epoch
    return epoch


def renew_lease(run, epoch):
    """续租；epoch 已被接管返回 False（旧 worker 应停止）。"""
    if run is None or epoch is None:
        return False
    from .models import AssistantRun
    updated = AssistantRun.objects.filter(pk=run.pk, lease_epoch=epoch).update(
        lease_expires_at=timezone.now() + timedelta(seconds=_lease_seconds()))
    return bool(updated)


def lease_valid(run, epoch):
    if run is None or epoch is None:
        return True
    from .models import AssistantRun
    return AssistantRun.objects.filter(pk=run.pk, lease_epoch=epoch).exists()


def release_lease(run, epoch):
    if run is None or epoch is None:
        return
    from .models import AssistantRun
    AssistantRun.objects.filter(pk=run.pk, lease_epoch=epoch).update(
        lease_owner=None, lease_expires_at=None)


def start_heartbeat(run, epoch):
    """后台心跳续租（默认 15 秒）；返回 stop 事件，调用方收尾时 set()。"""
    stop = threading.Event()
    if run is None or epoch is None:
        return stop
    interval = max(1, _setting("ASSISTANT_RUN_LEASE_HEARTBEAT_SECONDS", 15))

    def _beat():
        while not stop.wait(interval):
            try:
                if not renew_lease(run, epoch):
                    stop.set()
                    return
            except Exception:  # noqa: BLE001
                logger.exception("运行租约续期失败 run=%s", run.pk)

    thread = threading.Thread(target=_beat, name=f"assistant-run-lease-{run.pk}", daemon=True)
    thread.start()
    return stop


def _lease_active(run):
    from .models import AssistantRun
    row = AssistantRun.objects.filter(pk=run.pk).values(
        "lease_owner", "lease_expires_at").first()
    if not row or not row["lease_owner"] or not row["lease_expires_at"]:
        return False
    return row["lease_expires_at"] > timezone.now()


# ─── 幂等查询 ───────────────────────────────────────────────────────────────

def find_completed_tool_result(run, tool_name, args_hash):
    """按 (run, tool, args_hash) 查找已完成的工具结果（恢复时避免重复副作用）。

    返回 tool_result 事件 payload；未命中返回 None。只看本 run。
    """
    if run is None or not args_hash:
        return None
    from .models import AssistantRunEvent
    calls = {}
    rows = AssistantRunEvent.objects.filter(
        run_id=run.pk, type__in=["tool_call", "tool_result"]).order_by("seq")
    for event in rows:
        payload = event.payload or {}
        tool_use_id = payload.get("tool_use_id")
        if not tool_use_id:
            continue
        if event.type == "tool_call":
            calls[tool_use_id] = payload
            continue
        call = calls.get(tool_use_id)
        if call and call.get("args_hash") == args_hash and call.get("name") == tool_name:
            return payload
    return None


def lookup_tool_result(run, tool_use_id):
    if run is None or not tool_use_id:
        return None
    from .models import AssistantRunEvent
    rows = AssistantRunEvent.objects.filter(
        run_id=run.pk, type="tool_result").order_by("-seq")
    for event in rows:
        payload = event.payload or {}
        if payload.get("tool_use_id") == tool_use_id:
            return payload
    return None


# ─── 恢复 ───────────────────────────────────────────────────────────────────

def _mark_recovery(run, reason, *, changes=None, tools=None):
    from ..models import TaskRecord, TaskStatus
    from .models import AssistantSession
    detail = _RESUME_ERRORS.get(reason, reason)
    TaskRecord.objects.filter(pk=run.task_record_id).update(
        status=TaskStatus.RECOVERY_REQUIRED,
        completed_at=timezone.now(),
        error_message=detail[:2000],
    )
    AssistantSession.objects.filter(
        pk=run.session_id, running_task_id=run.task_record_id).update(running_task=None)
    append_event(run, "recovery_required", {
        "reason": reason,
        "changes": list(changes or []),
        "tools": list(tools or []),
    })
    try:
        write_snapshot(run)
    except Exception:  # noqa: BLE001
        logger.exception("恢复失败快照写入失败 run=%s", run.pk)


def _current_spec(run):
    """按当前配置重新构建 RunSpec（与 runner 同一构建路径）。"""
    from . import runner
    from .run_spec import build_collaboration_run_spec, build_run_spec
    session = run.session
    record = run.task_record
    budget = runner.budget_of(session)
    stored = run.run_spec or {}
    mode = (stored.get("config") or {}).get("mode") or "single"
    if mode == "collaboration":
        roles = (stored.get("context") or {}).get("roles") or []
        return build_collaboration_run_spec(session, record, budget=budget, roles=roles)
    model = None
    try:
        from .planning import estimate_task_complexity
        from apps.ai_gateway.router import select_model_for_task
        complexity = estimate_task_complexity(
            runner._latest_user_text(session), context_entries=session.messages.count())
        model = select_model_for_task(session.agent_config, complexity)
    except Exception:  # noqa: BLE001 — 选档失败不影响契约比较（与 runner 同义）
        logger.exception("恢复契约选档失败 run=%s", run.pk)
    return build_run_spec(
        session, record,
        system_prompt=runner.system_prompt(session),
        prompt_template=runner.prompt_template(session),
        tool_specs=runner._tool_specs_for_session(session),
        budget=budget, model=model, mode="single",
    )


def _dispatch_turn(record_id):
    from ..models import TaskType
    from ..pipeline.dispatcher import TASK_NAME_MAP, send_task
    send_task(TASK_NAME_MAP[TaskType.ASSISTANT_TURN], args=[record_id])


def _find_tool_use(message, tool_use_id):
    for block in (getattr(message, "content", None) or []):
        if isinstance(block, dict) and block.get("type") == "tool_use" \
                and block.get("id") == tool_use_id:
            return block
    return None


def _recovery_policy(run):
    """按冻结 RunSpec 构造恢复期策略引擎（与执行期同 profile/fingerprint）。"""
    from .policy import PolicyEngine, policy_fingerprint
    config = (run.run_spec or {}).get("config") or {}
    profile = config.get("policy_profile") or ""
    tool_names = list(config.get("tool_names") or [])
    return PolicyEngine(
        profile, fingerprint=policy_fingerprint(profile=profile, run=run),
        tool_names=tool_names)


def _on_approval_recovered(run, record, approval):
    """恢复窗口补建待审批：任务回到等待态并释放 running_task。"""
    from ..models import TaskRecord, TaskStatus
    from .models import AssistantSession
    TaskRecord.objects.filter(
        pk=record.pk, status__in=[TaskStatus.RUNNING, TaskStatus.PENDING,
                                  TaskStatus.FAILED, TaskStatus.RECOVERY_REQUIRED]).update(
        status=TaskStatus.WAITING_APPROVAL, completed_at=None, error_message="")
    AssistantSession.objects.filter(
        pk=run.session_id, running_task_id=record.pk).update(running_task=None)
    append_event(run, "approval_required", {
        "approval_id": approval.pk,
        "tool": approval.tool_name,
        "tool_use_id": approval.tool_use_id,
        "args_hash": approval.args_hash,
        "risk": approval.risk,
        "effect": approval.effect,
        "reason": approval.reason,
        "expires_at": approval.expires_at.isoformat() if approval.expires_at else "",
        "policy_fingerprint": approval.policy_fingerprint,
    })
    try:
        from . import events
        events.emit(run.session_id, "approval_required", {
            "approval_id": approval.pk,
            "tool": approval.tool_name,
            "tool_use_id": approval.tool_use_id,
            "risk": approval.risk,
            "effect": approval.effect,
            "reason": approval.reason,
            "expires_at": approval.expires_at.isoformat() if approval.expires_at else "",
        })
    except Exception:  # noqa: BLE001 — 实时通道失败不阻断恢复
        logger.exception("恢复审批实时事件失败 run=%s", run.pk)


def _journal_policy_denied(run, tool_use_id, tool_name, decision, *, reason=None):
    """为恢复窗口被策略拒绝的调用写 tool_result（模型可见 policy_denied）。"""
    text = json.dumps({
        "error": "policy_denied",
        "reason": reason or decision.reason,
        "tool": tool_name,
        "matched_rule": decision.matched_rule,
    }, ensure_ascii=False)
    append_event(run, "tool_result", {
        "tool_use_id": tool_use_id, "name": tool_name, "is_error": True,
        "result_hash": text_hash(text), "result_size": len(text),
        "result_text": text[:2000],
    })


def _persist_resolved_tool_messages(run, record, message_ids):
    """恢复期补写 TOOL 消息：仅当该 assistant 消息的全部 tool_use 都有结果。

    否则保留悬空状态，等下一次审批恢复或人工处理；不越过审批直接执行。
    """
    if not message_ids:
        return
    from . import runner
    from .models import AssistantMessage, MessageRole
    for message_id in message_ids:
        message = AssistantMessage.objects.filter(
            pk=message_id, session_id=run.session_id).first()
        if message is None:
            continue
        uses = [b for b in (message.content or [])
                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("id")]
        if not uses:
            continue
        results = []
        complete = True
        for block in uses:
            found = lookup_tool_result(run, block["id"])
            if found is None:
                complete = False
                break
            text = found.get("result_text")
            if not isinstance(text, str):
                text = json.dumps({"recovered": True, "detail": "结果内容未保留"},
                                  ensure_ascii=False)
            item = {"type": "tool_result", "tool_use_id": block["id"], "content": text}
            if found.get("is_error"):
                item["is_error"] = True
            results.append(item)
        if not complete:
            continue
        tool_message = runner._save(
            run.session, MessageRole.TOOL, results, record)
        runner._tree_sync(run.session, MessageRole.TOOL, results, tree=None)
        try:
            from . import events
            events.emit(run.session_id, "message",
                        runner._message_event(tool_message))
        except Exception:  # noqa: BLE001
            logger.exception("恢复 TOOL 消息实时事件失败 run=%s", run.pk)


def _recover_unknown_execution_calls(run, record, unknown):
    """崩溃窗口（tool_call 已写、审批未建）中的 execution 调用恢复。

    返回 (waiting_approval, blocked_tools, resolved_message_ids)：
    - ask：补建 PENDING，任务等待（不再继续派发）；
    - deny：写 policy_denied 结果，恢复后由模型调整；
    - allow/无参数：仍不自动重试（记入 blocked，由调用方转恢复确认）。
    """
    from . import runner
    from . import approvals as approval_service
    from .models import ApprovalStatus, AssistantApproval
    from .policy import ASK, DENY
    from .tool_manifest import manifest_for
    engine = _recovery_policy(run)
    blocked, resolved_messages = [], set()
    for item in unknown:
        tool_use_id = item.get("tool_use_id") or ""
        name = item.get("name") or ""
        manifest = manifest_for(name)
        if manifest is None or manifest.confirmation_stage != "execution":
            blocked.append(name or "<unknown>")
            continue
        # 已消费但无结果：可能已执行后崩溃，不能凭新审批重放副作用。
        if AssistantApproval.objects.filter(
                run=run, tool_use_id=tool_use_id,
                status=ApprovalStatus.CONSUMED).exists():
            blocked.append(name or "<unknown>")
            continue
        message = runner._message_for_tool_use(run.session, tool_use_id)
        block = _find_tool_use(message, tool_use_id) if message is not None else None
        if block is None:
            blocked.append(name or "<unknown>")
            continue
        args = block.get("input") or {}
        decision = engine.decide(
            name, args, manifest=manifest, user=run.session.user,
            context={"run": run})
        if decision.effect == DENY:
            _journal_policy_denied(run, tool_use_id, name, decision)
            resolved_messages.add(message.pk)
            continue
        if decision.effect != ASK:
            blocked.append(name or "<unknown>")
            continue
        if not runner._approval_available(run.session, record):
            _journal_policy_denied(
                run, tool_use_id, name, decision, reason="approval_unavailable")
            resolved_messages.add(message.pk)
            continue
        try:
            approval = approval_service.create_approval(
                run, run.session, message, tool_use_id=tool_use_id,
                tool_name=name, args=args, decision=decision,
                effect=manifest.effect)
        except approval_service.ApprovalError:
            logger.exception("恢复补建审批失败 run=%s tool_use=%s", run.pk, tool_use_id)
            blocked.append(name or "<unknown>")
            continue
        _on_approval_recovered(run, record, approval)
        return True, blocked, resolved_messages
    return False, blocked, resolved_messages


def resume_run(run, *, dispatch=True):
    """校验并恢复一轮运行；返回可直接作为 API 响应的 dict（含 HTTP 状态）。"""
    from ..models import TaskRecord, TaskStatus
    from .tool_manifest import manifest_for
    record = run.task_record
    base = {"run_id": run.pk, "task_record_id": record.pk}
    if not run.run_spec:
        _mark_recovery(run, "missing_run_spec")
        return {**base, "ok": False, "reason": "missing_run_spec", "status": 409}
    # 惰性过期：等待中的审批过期后任务按失败处理，不能继续派发。
    try:
        from . import approvals as approval_service
        approval_service.expire_stale(session=run.session)
        record.refresh_from_db(fields=["status", "completed_at", "error_message"])
    except Exception:  # noqa: BLE001 — 过期清理失败不阻断恢复判定
        logger.exception("恢复前审批过期清理失败 run=%s", run.pk)
    if record.status in (TaskStatus.SUCCESS, TaskStatus.CANCELLED):
        return {**base, "ok": False, "reason": "not_resumable", "status": 409}
    if record.status in (TaskStatus.PENDING, TaskStatus.RETRYING):
        return {**base, "ok": True, "dispatched": False, "reason": "already_queued", "status": 202}
    if record.status == TaskStatus.RUNNING and _lease_active(run):
        return {**base, "ok": False, "reason": "running", "status": 409}
    if record.status not in (TaskStatus.RUNNING, TaskStatus.FAILED, TaskStatus.RECOVERY_REQUIRED,
                             TaskStatus.WAITING_APPROVAL):
        return {**base, "ok": False, "reason": "not_resumable", "status": 409}

    try:
        current = _current_spec(run)
    except Exception:  # noqa: BLE001 — 构建失败按不可恢复处理
        logger.exception("恢复契约构建失败 run=%s", run.pk)
        _mark_recovery(run, "spec_build_failed")
        return {**base, "ok": False, "reason": "spec_build_failed", "status": 409}

    ok, changes = compatible(run.run_spec, current)
    if not ok:
        _mark_recovery(run, "incompatible", changes=changes)
        return {**base, "ok": False, "reason": "incompatible", "changes": changes, "status": 409}

    from .models import ApprovalStatus, AssistantApproval, AssistantSession

    # 待审批未决：不派发，任务转/保持 WAITING_APPROVAL。
    pending = (AssistantApproval.objects.filter(
        run=run, status=ApprovalStatus.PENDING).order_by("requested_at").first())
    if pending is not None:
        if record.status == TaskStatus.RUNNING:
            TaskRecord.objects.filter(
                pk=record.pk, status=TaskStatus.RUNNING).update(
                status=TaskStatus.WAITING_APPROVAL, completed_at=None,
                error_message="")
        AssistantSession.objects.filter(
            pk=run.session_id, running_task_id=record.pk).update(running_task=None)
        return {**base, "ok": True, "dispatched": False,
                "reason": "waiting_approval", "approval_id": pending.pk, "status": 202}

    # 没有待决审批却停留在等待态：状态不一致，转恢复确认而非盲目重跑。
    decided = AssistantApproval.objects.filter(
        run=run, status__in=[ApprovalStatus.APPROVED,
                             ApprovalStatus.REJECTED]).exists()
    if record.status == TaskStatus.WAITING_APPROVAL and not decided:
        _mark_recovery(run, "approval_missing")
        return {**base, "ok": False, "reason": "approval_missing", "status": 409}

    # 过期/取消是审批的终态：不得通过恢复窗口重新补建同调用的审批。
    if not decided and AssistantApproval.objects.filter(
            run=run, status__in=[ApprovalStatus.EXPIRED,
                                 ApprovalStatus.CANCELLED]).exists():
        return {**base, "ok": False, "reason": "approval_expired", "status": 409}

    state = resume_state(run)
    retry, blocked, execution_unknown = [], [], []
    for item in state["unknown_tools"]:
        manifest = manifest_for(item.get("name") or "")
        # execution 阶段未完成的调用即使 idempotent 也不能自动重试：
        # 崩溃可能发生在 tool_call 与审批创建之间，必须重算 policy 后审批/拒绝。
        if manifest is not None and manifest.confirmation_stage == "execution":
            execution_unknown.append(item)
        elif manifest is not None and manifest.idempotent:
            retry.append(item.get("name") or "")
        else:
            blocked.append(item.get("name") or "<unknown>")
    resolved_messages = set()
    if execution_unknown:
        waiting, execution_blocked, resolved_messages = _recover_unknown_execution_calls(
            run, record, execution_unknown)
        blocked.extend(execution_blocked)
        if waiting:
            try:
                write_snapshot(run)
            except Exception:  # noqa: BLE001
                logger.exception("补建审批后快照写入失败 run=%s", run.pk)
            return {**base, "ok": True, "dispatched": False,
                    "reason": "waiting_approval", "status": 202}
    if blocked:
        tools = sorted(set(blocked))
        _mark_recovery(run, "unknown_tool_result", tools=tools)
        return {**base, "ok": False, "reason": "unknown_tool_result", "tools": tools,
                "status": 409}
    if resolved_messages:
        # policy_denied 已写入 journal；补齐 TOOL 消息，模型恢复时不面对悬空 tool_use。
        _persist_resolved_tool_messages(run, record, sorted(resolved_messages))

    epoch = acquire_lease(run)
    dispatched = False
    if dispatch:
        with transaction.atomic():
            updated = TaskRecord.objects.filter(
                pk=record.pk, status__in=[TaskStatus.RUNNING, TaskStatus.FAILED,
                                          TaskStatus.RECOVERY_REQUIRED,
                                          TaskStatus.WAITING_APPROVAL],
            ).update(status=TaskStatus.PENDING, completed_at=None, error_message="",
                     started_at=None, celery_task_id="")
            if updated:
                from .models import AssistantSession
                AssistantSession.objects.filter(pk=run.session_id).update(
                    running_task_id=record.pk, updated_at=timezone.now())
                transaction.on_commit(lambda: _dispatch_turn(record.pk))
            dispatched = bool(updated)
    try:
        write_snapshot(run)
    except Exception:  # noqa: BLE001
        logger.exception("恢复后快照写入失败 run=%s", run.pk)
    # 恢复预占的租约交还给即将启动的 worker（worker 会再取新 epoch）
    release_lease(run, epoch)
    return {
        **base,
        "ok": True,
        "dispatched": dispatched,
        "lease_epoch": epoch,
        "replayed_from_seq": state["snapshot_last_seq"],
        "last_seq": state["last_seq"],
        "safe_retry_tools": sorted(set(retry)),
        "status": 202,
    }


# ─── 保留与清理 ─────────────────────────────────────────────────────────────

def prune_events(days=None):
    """删除终态 run 超过保留期的 events；快照与 run 摘要保留。"""
    from ..models import TaskStatus
    from .models import AssistantRun, AssistantRunEvent
    retention = max(1, int(days if days is not None
                           else _setting("ASSISTANT_RUN_EVENT_RETENTION_DAYS", 30)))
    cutoff = timezone.now() - timedelta(days=retention)
    run_ids = AssistantRun.objects.filter(
        task_record__status__in=[TaskStatus.SUCCESS, TaskStatus.FAILED,
                                 TaskStatus.CANCELLED, TaskStatus.RECOVERY_REQUIRED],
    ).values_list("pk", flat=True)
    deleted, _ = AssistantRunEvent.objects.filter(
        run_id__in=run_ids, created_at__lt=cutoff).delete()
    logger.info("运行事件清理完成：保留 %s 天，删除 %s 行", retention, deleted)
    return deleted


__all__ = [
    "EVENT_TYPES", "RunFencedError", "append_event", "read_events", "serialize_event",
    "current_last_seq", "is_terminal", "write_snapshot", "maybe_snapshot", "resume_state",
    "acquire_lease", "renew_lease", "lease_valid", "release_lease", "start_heartbeat",
    "find_completed_tool_result", "lookup_tool_result", "resume_run", "prune_events",
    "tool_args_hash", "payload_max_bytes",
]
