"""助手运行日志的周期任务（P1-2 第二阶段）。"""
from celery import shared_task


@shared_task(name="shortplay.assistant.prune_run_events")
def prune_run_events(days=None):
    """清理终态 run 的过期事件；快照与 run 摘要保留。"""
    from .run_journal import prune_events

    return {"deleted": prune_events(days)}


@shared_task(name="shortplay.assistant.expire_stale_approvals")
def expire_stale_approvals(limit=1000):
    """过期执行审批清扫（shared 由 beat 调度；local 入口惰性调用）。"""
    from .approvals import expire_stale

    return {"expired": expire_stale(limit=limit)}
