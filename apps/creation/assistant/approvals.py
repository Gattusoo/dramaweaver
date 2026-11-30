"""执行审批服务（Harness P1-1）。

- 审批只绑定 (run, tool_use_id)，参数/策略/付款方变化即失效。
- approve/reject 是原子 CAS；审批通过后由调用方入队恢复，执行前再消费。
- 审批表是状态权威；journal 只写审计事件（approval/required/decided/consumed）。
- 无交互通道的 ask 不创建 pending；这里只处理有人可批准的调用。
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import run_journal
from .models import ApprovalStatus, AssistantApproval

logger = logging.getLogger(__name__)

APPROVAL_TTL_SECONDS = 900
_SENSITIVE_HINTS = (
    "api_key", "apikey", "secret", "password", "authorization",
    "credential", "access_token", "refresh_token", "token",
)


class ApprovalError(Exception):
    """审批业务错误；code 供 API 返回 reason。"""
    code = "approval_error"

    def __init__(self, message="", *, code=None):
        super().__init__(message or self.code)
        if code:
            self.code = code


class ApprovalPermission(ApprovalError):
    code = "approval_payer_mismatch"


class ApprovalInvalid(ApprovalError):
    code = "approval_invalidated"


class ApprovalUnavailable(ApprovalError):
    code = "approval_unavailable"


def resolve_payer(session):
    """BYO 下付款方是会话用户；无会话用户则不创建审批（fail-closed）。

    billing/credentials 后续应复用该口径：谁发起会话、谁承担模型费用。
    """
    user = getattr(session, "user", None)
    return user if getattr(user, "pk", None) else None


def approval_ttl_seconds() -> int:
    try:
        return max(30, int(getattr(settings, "ASSISTANT_APPROVAL_TTL_SECONDS",
                                   APPROVAL_TTL_SECONDS)))
    except (TypeError, ValueError):
        return APPROVAL_TTL_SECONDS


def _redact(value, *, depth=0):
    if depth > 4:
        return "…"
    if isinstance(value, dict):
        out = {}
        for key, item in list(value.items())[:50]:
            text_key = str(key)
            if any(hint in text_key.lower() for hint in _SENSITIVE_HINTS):
                out[text_key] = "***"
            else:
                out[text_key] = _redact(item, depth=depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [_redact(item, depth=depth + 1) for item in list(value)[:20]]
    if isinstance(value, str):
        return value if len(value) <= 200 else value[:200] + "…"
    return value


def args_summary(args) -> dict:
    """脱敏/截断的参数摘要；完整参数不落审批表。"""
    if not isinstance(args, dict):
        return {}
    return _redact(args)


def create_approval(run, session, message, *, tool_use_id: str, tool_name: str,
                    args, decision, effect: str | None = None,
                    resume_seq: int | None = None) -> AssistantApproval:
    """创建/复用该调用的 PENDING 审批；同一 (run, tool_use_id) 只有一条。"""
    if run is None:
        raise ApprovalUnavailable("运行身份缺失，无法创建审批")
    payer = resolve_payer(session)
    if payer is None:
        raise ApprovalUnavailable("付款方不可用，无法创建审批")
    args_hash = run_journal.tool_args_hash(tool_name, args or {})
    defaults = {
        "session": session,
        "play": session.play,
        "tool_name": tool_name,
        "assistant_message": message,
        "args_hash": args_hash,
        "args_summary": args_summary(args),
        "risk": decision.risk,
        "effect": effect or "write",
        "stage": decision.stage or "execution",
        "status": ApprovalStatus.PENDING,
        "scope": AssistantApproval.SCOPE_ONCE,
        "policy_fingerprint": decision.policy_fingerprint,
        "payer": payer,
        "requested_by": getattr(session, "user", None),
        "reason": decision.reason,
        "expires_at": timezone.now() + timedelta(seconds=approval_ttl_seconds()),
        "resume_seq": resume_seq or run_journal.current_last_seq(run),
    }
    approval, created = AssistantApproval.objects.get_or_create(
        run=run, tool_use_id=tool_use_id, defaults=defaults)
    if not created:
        if approval.status in (ApprovalStatus.APPROVED, ApprovalStatus.CONSUMED):
            raise ApprovalInvalid("审批已处理，请重新发起", code="approval_not_pending")
        # 同一调用重复 ask：参数/策略变化时原地重置为新的 PENDING，仍只保留一条。
        if approval.args_hash != args_hash or approval.status != ApprovalStatus.PENDING:
            for field, value in defaults.items():
                if field in ("session", "play"):
                    continue
                setattr(approval, field, value)
            approval.status = ApprovalStatus.PENDING
            approval.decided_by = None
            approval.decided_at = None
            approval.decision_reason = ""
            approval.consumed_at = None
            approval.save()
    return approval


def _emit_decision(approval, decision: str, actor_id=None, reason: str = ""):
    payload = {
        "approval_id": approval.pk,
        "tool_use_id": approval.tool_use_id,
        "decision": decision,
        "actor_id": actor_id,
        "reason": (reason or "")[:500],
    }
    try:
        run_journal.append_event(approval.run, "approval_decided", payload)
    except Exception:  # noqa: BLE001 — 审计失败不阻断审批
        logger.exception("审批决策事件写入失败 approval=%s", approval.pk)
    try:
        from . import events
        events.emit(approval.session_id, "approval_decided", {
            "approval_id": approval.pk,
            "tool_use_id": approval.tool_use_id,
            "decision": decision,
            "reason": (reason or "")[:500],
        })
    except Exception:  # noqa: BLE001 — 实时通道失败不影响审计
        logger.exception("审批决策实时事件失败 approval=%s", approval.pk)


def _emit_consumed(approval):
    try:
        run_journal.append_event(approval.run, "approval_consumed", {
            "approval_id": approval.pk,
            "tool_use_id": approval.tool_use_id,
        })
    except Exception:  # noqa: BLE001
        logger.exception("审批消费事件写入失败 approval=%s", approval.pk)


def _fail_waiting_task(approval, *, reason: str):
    """审批过期/作废时把等待中的任务置失败（只处理仍在等待的那个轮次）。"""
    from ..models import TaskRecord, TaskStatus
    from .models import AssistantSession
    updated = TaskRecord.objects.filter(
        pk=approval.run.task_record_id, status=TaskStatus.WAITING_APPROVAL).update(
        status=TaskStatus.FAILED, completed_at=timezone.now(),
        error_message=(reason or "审批请求已过期")[:2000])
    if updated:
        AssistantSession.objects.filter(
            pk=approval.session_id,
            running_task_id=approval.run.task_record_id).update(running_task=None)
        try:
            run_journal.append_event(approval.run, "run_failed", {
                "error": (reason or "审批请求已过期")[:500],
                "recoverable": False,
            })
            run_journal.write_snapshot(approval.run)
        except Exception:  # noqa: BLE001
            logger.exception("审批过期收尾事件失败 approval=%s", approval.pk)
        try:
            from . import events
            events.emit(approval.session_id, "approval_expired", {
                "approval_id": approval.pk,
                "tool_use_id": approval.tool_use_id,
            })
            events.emit(approval.session_id, "done", {"outcome": "failed"})
        except Exception:  # noqa: BLE001
            logger.exception("审批过期实时事件失败 approval=%s", approval.pk)


def _mark_expired(approval):
    now = timezone.now()
    updated = AssistantApproval.objects.filter(
        pk=approval.pk, status=ApprovalStatus.PENDING).update(
        status=ApprovalStatus.EXPIRED, decided_at=now,
        decision_reason="审批已过期")
    if not updated:
        return False
    approval.status = ApprovalStatus.EXPIRED
    approval.decided_at = now
    approval.decision_reason = "审批已过期"
    _emit_decision(approval, "expired", None, "审批已过期")
    _fail_waiting_task(approval, reason="审批已过期，任务未执行")
    return True


def expire_stale(*, session=None, limit=200) -> int:
    """惰性过期：shared 由 beat 调用，local 在入口调用。返回处理条数。"""
    query = AssistantApproval.objects.filter(
        status=ApprovalStatus.PENDING, expires_at__lte=timezone.now())
    if session is not None:
        query = query.filter(session=session)
    count = 0
    for approval in query.select_related("run")[:max(1, limit)]:
        if _mark_expired(approval):
            count += 1
    return count


def waiting_approval(session):
    """会话当前等待中的审批（先惰性过期）。"""
    expire_stale(session=session)
    return (AssistantApproval.objects.filter(
        session=session, status=ApprovalStatus.PENDING)
        .select_related("run", "run__task_record")
        .order_by("requested_at").first())


def pending_for_task(task):
    return (AssistantApproval.objects.filter(
        run__task_record_id=getattr(task, "pk", None),
        status=ApprovalStatus.PENDING)
        .select_related("run").order_by("requested_at").first())


def pending_or_approved_for_run(run):
    return AssistantApproval.objects.filter(
        run=run, status__in=[ApprovalStatus.PENDING, ApprovalStatus.APPROVED])


def validate_context(approval) -> tuple[bool, str]:
    """恢复/决策前校验：payer、play、写权限与预算仍一致。"""
    session = approval.session
    if session is None or approval.payer_id != session.user_id:
        return False, "approval_payer_changed"
    if approval.play_id != session.play_id:
        return False, "approval_play_changed"
    try:
        from ..permissions import can_write_play
        if not can_write_play(session.user, session.play):
            return False, "approval_permission_revoked"
    except Exception:  # noqa: BLE001 — 权限查询失败按失效处理（fail-closed）
        logger.exception("审批权限校验失败 approval=%s", approval.pk)
        return False, "approval_permission_revoked"
    try:
        from .runner import over_budget
        if over_budget(session):
            return False, "approval_budget_exceeded"
    except Exception:  # noqa: BLE001 — 预算读取失败不阻断（由执行期预算兜底）
        logger.exception("审批预算校验失败 approval=%s", approval.pk)
    return True, ""


def decide(approval: AssistantApproval, *, user, decision: str,
           reason: str = "", expected_args_hash: str = "") -> AssistantApproval:
    """approve/reject 原子 CAS；只允许 payer。返回更新后的审批。"""
    if decision not in ("approved", "rejected"):
        raise ApprovalInvalid("未知审批决定", code="approval_invalid_argument")
    expired = invalidated = False
    invalid_reason = ""
    with transaction.atomic():
        row = AssistantApproval.objects.select_for_update().select_related(
            "run", "session", "session__user", "session__play").get(pk=approval.pk)
        if row.expires_at <= timezone.now() and row.status == ApprovalStatus.PENDING:
            updated = AssistantApproval.objects.filter(
                pk=row.pk, status=ApprovalStatus.PENDING).update(
                status=ApprovalStatus.EXPIRED, decided_at=timezone.now(),
                decision_reason="审批已过期")
            if updated:
                row.status = ApprovalStatus.EXPIRED
                row.decided_at = timezone.now()
                row.decision_reason = "审批已过期"
                expired = True
            else:
                row.refresh_from_db()
        else:
            if user is None or row.payer_id != getattr(user, "pk", None):
                raise ApprovalPermission("只有付款方可以审批")
            if row.status != ApprovalStatus.PENDING:
                code = "approval_consumed" if row.status == ApprovalStatus.CONSUMED \
                    else "approval_not_pending"
                raise ApprovalInvalid("审批已处理", code=code)
            if expected_args_hash and expected_args_hash != row.args_hash:
                raise ApprovalInvalid("审批参数已变化", code="approval_invalidated")
            ok, invalid_reason = validate_context(row)
            if not ok:
                AssistantApproval.objects.filter(
                    pk=row.pk, status=ApprovalStatus.PENDING).update(
                    status=ApprovalStatus.CANCELLED, decided_at=timezone.now(),
                    decision_reason=f"审批上下文已变化：{invalid_reason}")
                row.status = ApprovalStatus.CANCELLED
                row.decided_at = timezone.now()
                row.decision_reason = f"审批上下文已变化：{invalid_reason}"
                invalidated = True
            else:
                row.status = (ApprovalStatus.APPROVED if decision == "approved"
                              else ApprovalStatus.REJECTED)
                row.decided_by = user
                row.decided_at = timezone.now()
                row.decision_reason = (reason or "")[:2000]
                row.save(update_fields=["status", "decided_by", "decided_at",
                                        "decision_reason", "updated_at"])
    if expired:
        _emit_decision(row, "expired", None, "审批已过期")
        _fail_waiting_task(row, reason="审批已过期，任务未执行")
        raise ApprovalInvalid("审批已过期", code="approval_expired")
    if invalidated:
        _emit_decision(row, "cancelled", None, row.decision_reason)
        _fail_waiting_task(row, reason=f"审批上下文已变化：{invalid_reason}")
        raise ApprovalInvalid("审批上下文已变化，请重新发起", code="approval_invalidated")
    _emit_decision(row, decision, getattr(user, "pk", None), row.decision_reason)
    return row


def consume(approval: AssistantApproval, *, tool_use_id: str, args_hash: str,
            policy_fingerprint: str) -> AssistantApproval:
    """执行前一次性消费：APPROVED→CONSUMED。失败不得执行。"""
    updated = AssistantApproval.objects.filter(
        pk=approval.pk,
        status=ApprovalStatus.APPROVED,
        tool_use_id=tool_use_id,
        args_hash=args_hash,
        policy_fingerprint=policy_fingerprint,
    ).update(status=ApprovalStatus.CONSUMED, consumed_at=timezone.now())
    if not updated:
        row = AssistantApproval.objects.get(pk=approval.pk)
        if row.status == ApprovalStatus.CONSUMED:
            code = "approval_consumed"
        elif row.status != ApprovalStatus.APPROVED:
            code = "approval_not_pending"
        elif row.policy_fingerprint != policy_fingerprint:
            code = "approval_policy_changed"
        else:
            code = "approval_invalidated"
        raise ApprovalInvalid("审批不可用", code=code)
    approval.refresh_from_db()
    _emit_consumed(approval)
    return approval


def cancel_approval(approval, *, reason: str = "审批已作废") -> bool:
    """作废单条未消费审批（策略变化/参数变化/拒绝执行）。"""
    if approval is None:
        return False
    updated = AssistantApproval.objects.filter(
        pk=approval.pk,
        status__in=[ApprovalStatus.PENDING, ApprovalStatus.APPROVED]).update(
        status=ApprovalStatus.CANCELLED, decided_at=timezone.now(),
        decision_reason=(reason or "")[:2000])
    if updated:
        approval.status = ApprovalStatus.CANCELLED
        _emit_decision(approval, "cancelled", None, reason)
    return bool(updated)


def cancel_for_task(task, *, reason: str = "轮次已取消") -> int:
    """取消某轮次下所有未消费审批（取消/权限收回/play 删除）。"""
    approvals = list(AssistantApproval.objects.filter(
        run__task_record_id=getattr(task, "pk", None),
        status__in=[ApprovalStatus.PENDING, ApprovalStatus.APPROVED])
        .select_related("run"))
    count = 0
    for approval in approvals:
        updated = AssistantApproval.objects.filter(
            pk=approval.pk,
            status__in=[ApprovalStatus.PENDING, ApprovalStatus.APPROVED]).update(
            status=ApprovalStatus.CANCELLED, decided_at=timezone.now(),
            decision_reason=(reason or "")[:2000])
        if updated:
            approval.status = ApprovalStatus.CANCELLED
            _emit_decision(approval, "cancelled", None, reason)
            count += 1
    return count


def expire_for_run(run) -> int:
    return AssistantApproval.objects.filter(
        run=run, status=ApprovalStatus.PENDING,
        expires_at__lte=timezone.now()).update(
        status=ApprovalStatus.EXPIRED, decided_at=timezone.now(),
        decision_reason="审批已过期")


__all__ = [
    "ApprovalError", "ApprovalPermission", "ApprovalInvalid", "ApprovalUnavailable",
    "ApprovalStatus", "resolve_payer", "approval_ttl_seconds", "args_summary",
    "validate_context", "create_approval", "decide", "consume", "cancel_approval",
    "cancel_for_task", "expire_stale",
    "expire_for_run", "waiting_approval", "pending_for_task",
    "pending_or_approved_for_run",
]
