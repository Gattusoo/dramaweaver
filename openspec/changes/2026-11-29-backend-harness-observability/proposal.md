# Proposal: Harness 可观测性（指标 / 审计 / 回放 / 告警）

> ❄️ **冻结待重审（2026-12-07）**：MVP 期间不实施本变更任何任务；待 `2026-12-07-backend-shortplay-agent-mvp` 结论落地后按「成片贡献导向」裁决 keep/重写/废弃。见 D-032。

> 父计划：Agent Harness 跨领域改造（P2-3）。依赖 P1-2 事件日志。

## Why

当前只有 trace span，缺少运行级可观测性：

- 无法回答“工具成功率多少、哪类调用无效、审批要等多久”。
- 没有审计账本，谁批准了什么、执行了什么无法追溯。
- 没有回放，线上异常只能靠日志猜。
- 没有告警：预算超限、重复投递、审批超时、恢复失败都是静默的。
- 评测（evaluation）与生产指标脱节。

## What Changes

### 1. 指标

`apps/creation/assistant/metrics.py`：

| 指标 | 维度 | 用途 |
|------|------|------|
| `tool_calls_total` | tool / effect / status | 调用量、成功率 |
| `tool_invalid_total` | tool / error_code | 无效调用（schema/策略/计划） |
| `tool_latency_ms` | tool | p50/p95/p99 |
| `run_total` | status | 成功/失败/取消/恢复 |
| `run_duration_ms` | profile | 轮次时长 |
| `tokens_total` | model / tier | 输入/输出 token |
| `cost_total` | play / model | 费用 |
| `approval_wait_ms` | tool / risk | 审批时长 |
| `approval_total` | status | 批准/拒绝/超时 |
| `recovery_total` | result | 恢复成功/失败 |
| `compaction_total` | trigger | 压缩次数/节省 token |
| `plan_step_total` | status | 计划步骤完成/失败 |

- 本地：从 journal 派生 + 进程内聚合。
- 共享：每日 rollup 表 `AssistantMetricDaily`（date, name, dimensions, value），避免全表扫描。
- 导出：`GET /api/assistant/metrics/summary?from=&to=&group_by=`；Prometheus 文本格式可选。

### 2. 审计账本 `AssistantAuditLog`

| 字段 | 说明 |
|------|------|
| `id` | PK |
| `actor_id` | 用户/系统 |
| `action` | `tool_call / approval / plan_approve / skill_approve / extension_enable / config_change` |
| `target_type / target_id` | 对象 |
| `run_id` | 关联运行 |
| `tool_name` | 工具 |
| `decision` | allow/ask/deny/approve/reject |
| `args_hash` | 参数 hash，**不存参数正文** |
| `result` | success/error/denied |
| `ip / user_agent` | 请求来源 |
| `created_at` | — |

- **追加写**，不提供更新/删除 API；数据库层回收权限。
- 保留 1 年（可配置）。
- 与 P1-1 审批、P2-1 扩展、P2-2 技能审核联动。

### 3. 回放

- `GET /api/assistant/runs/{run_id}/replay?after_seq=`：返回时间线（事件 + 工具调用 + 审批 + 计划步骤 + 压缩）。
- 回放只读，不重新执行工具。
- 支持按类型过滤、按 step_id 聚焦。
- 前端回放页已迁移至 `shortplayweb` `frontend-observability-replay-consumption`（2026-12-02）；本变更只定义 API 与数据形状。

### 4. 告警

`apps/creation/assistant/health.py` 周期检查：

| 告警 | 条件 | 级别 |
|------|------|------|
| 预算超限 | 单 run 费用 > 阈值 | high |
| 审批超时 | PENDING 超过 `expires_at` | medium |
| 重复投递 | 同 `idempotency_key` 多次 | high |
| 恢复失败 | `recovery_total{result=failed}` 激增 | high |
| 工具错误率 | 5 分钟 > 阈值 | medium |
| journal 延迟 | 实时流落后 journal | low |

- 本地：写 `AssistantAlert` 表 + 管理端列表；共享：可接 webhook（可选，不默认外发）。
- 告警去重/静默窗口，避免刷屏。

### 5. Trace 与评测

- trace 增加 `run_id / plan_id / step_id / approval_id / extension` 属性。
- 评测集运行产出同一套指标，支持对比版本。
- 关键路径采样：默认 100% 本地，共享可配置采样率。

### 6. 数据与隐私

- 指标只存聚合/维度，不存 prompt/输出正文。
- 审计只存 hash 与决策，不存参数值。
- 回放 payload 走 P1-2 白名单，敏感字段脱敏。
- 保留策略：指标 90 天、审计 1 年、回放 30 天（与 journal 一致）。

## Non-goals

- 不引入完整 APM/外部 SaaS。
- 不做实时大屏（可后续）。
- 不做跨租户对比。
- 不记录对话正文。

## Capabilities

- ADDED `assistant/observability`：指标、审计、回放、告警。
- MODIFIED `assistant/trace`：统一 trace 字段与采样。
- MODIFIED `assistant/evaluation`：评测与生产指标同源。

## Impact

- 新增 `metrics.py`、`audit.py`、`health.py`。
- 新模型：`AssistantMetricDaily`、`AssistantAuditLog`、`AssistantAlert`。
- 新迁移（三表 + 索引）。
- `apps/creation/assistant/views.py`、`urls.py`、`serializers.py`：指标/审计/回放/告警 API。
- `docs/API.md`：端点与字段。
- 测试：指标计算、审计不可变、告警去重、回放只读。
- 前端 OpenSpec：已迁移至 `shortplayweb` `frontend-observability-replay-consumption`（2026-12-02）。

## Acceptance

- [ ] 工具成功率、p95 延迟、token、费用、审批时长可按时间/工具/模型查询。
- [ ] 每次审批/工具调用/技能审核都有审计记录，且不可修改。
- [ ] 回放不执行工具、不产生费用。
- [ ] 六类告警可触发、可去重、可静默。
- [ ] 指标/审计/回放均不含 prompt 或参数正文。
- [ ] 保留策略生效，过期数据可清理。

## Risks

| 风险 | 缓解 |
|------|------|
| 指标基数爆炸 | 维度白名单 + 每日 rollup |
| 审计 PII | 只存 hash/决策；正文隔离 |
| 回放误执行 | 只读路径，不接执行器 |
| 告警疲劳 | 去重/静默/分级 |
| 存储增长 | 保留策略 + rollup + 归档 |

## Dependencies

- P1-2 事件日志（唯一事实源）。
- P1-1 审批、P2-1 扩展、P2-2 技能治理（审计对象）。
