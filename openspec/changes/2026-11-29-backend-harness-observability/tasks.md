# Tasks

## 1. 指标

- [ ] 1.1 `metrics.py`：指标名/维度白名单
- [ ] 1.2 从 journal 派生：工具成功率、延迟、token、费用、审批时长、恢复
- [ ] 1.3 `AssistantMetricDaily` rollup 表与聚合任务
- [ ] 1.4 `GET /api/assistant/metrics/summary`
- [ ] 1.5 Prometheus 文本导出（可选）
- [ ] 1.6 单测：聚合正确、维度受限、空数据

## 2. 审计

- [ ] 2.1 `AssistantAuditLog` 模型与索引
- [ ] 2.2 `audit.py` 追加写接口
- [ ] 2.3 接入工具调用/审批/计划/技能/扩展/配置
- [ ] 2.4 不提供更新/删除 API；DB 权限回收
- [ ] 2.5 `GET /api/assistant/audit/?actor=&action=&from=&to=`
- [ ] 2.6 单测：不可变、字段脱敏、权限

## 3. 回放

- [ ] 3.1 `GET /api/assistant/runs/{run_id}/replay`
- [ ] 3.2 时间线合并：事件/工具/审批/计划/压缩
- [ ] 3.3 过滤与 step 聚焦
- [ ] 3.4 只读：不接执行器
- [ ] 3.5 单测：回放不产生费用/副作用

## 4. 告警

- [ ] 4.1 `AssistantAlert` 模型
- [ ] 4.2 `health.py` 六类检查
- [ ] 4.3 去重/静默窗口/分级
- [ ] 4.4 管理端列表 API
- [ ] 4.5 webhook 可选，默认关闭
- [ ] 4.6 单测：触发/去重/静默

## 5. Trace 与评测

- [ ] 5.1 trace 增加 `run_id/plan_id/step_id/approval_id/extension`
- [ ] 5.2 采样率配置
- [ ] 5.3 评测与生产指标同源
- [ ] 5.4 单测：字段传播

## 6. 保留与隐私

- [ ] 6.1 保留策略：指标 90 天/审计 1 年/回放 30 天
- [ ] 6.2 清理任务
- [ ] 6.3 脱敏白名单
- [ ] 6.4 单测：过期清理、无正文泄漏

## 7. 测试与文档

- [ ] 7.1 指标/审计/回放/告警集成测试
- [ ] 7.2 `docs/API.md`：端点与字段
- [ ] 7.3 `openspec/specs/assistant/observability/spec.md`
- [ ] 7.5 运维手册：告警处理、保留策略

> 原 7.4 前端回放页/看板契约已迁移至 `shortplayweb` 仓库 `frontend-observability-replay-consumption`（2026-12-02）；本仓不再保留前端任务。
