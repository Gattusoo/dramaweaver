# Proposal: 积分钱包与计费体系

> 承接权限架构决策 3/7/8/9 与压测补充决策 16/17/18。依赖 `2026-11-16-backend-play-membership`（属主计费）与 `2026-11-16-backend-user-credentials`（服务费事件）。

## Why

开放注册后平台承担模型/渲染/存储成本，无计费 = 无限消耗（决策 Why 原文）。现状缺口：

- `apps/billing/` 不存在——没有任何钱包、流水、预扣结构
- 现有成本体系只有"记录"没有"约束"：TaskRecord/CostRecord 记 ¥，`assistant_budget` 是会话级软上限；无账户级余额、无预扣、无退款路径
- 决策 8 要求预扣/结算/退回三段式 + 只追加流水；决策 7 要求资源限额（并发/每日时长/存储）；决策 9 要求降级链标注双轨单价与回退开关
- 压测补充决策：注册冷启动赠金（16）、积分=分且 ¥ 字段零迁移（17）、自带 Key 按次服务费（18）

## What Changes

### A. 积分钱包与只追加流水

- 新 app `apps/billing`：`Wallet`（user 唯一，balance int 分）+ `WalletEntry`（只追加：wallet / type ∈ {grant, hold, settle, refund, adjust, fee} / amount 分（按类型正负）/ ref 类型+ID / balance_after / created_at）
- **三段式**：任务派发前 `hold`（预扣 = 预测成本）→ 完成时 `settle`（按实际对账，差额 `refund` 或补扣）→ 失败时整额 `refund`；hold 行带过期回收（防泄漏挂死余额）
- 结算单价：平台模型按 `AIModel.cost_config` 折算分；服务费消费凭证变更的 `service_fee` 事件（`SERVICE_FEE_PER_CALL`）；渲染按成片时长（分/秒，配置）；存储按 GB·月（第二期，本期只建计量事件）
- **展示层换算**（决策 17）：API 一律回"分"（int），前端自行 ÷100 显示 ¥ 或显示"积分"；`assistant_budget` 等 ¥ 口径字段**零迁移零换算**（预算语义与账户余额正交：预算是"单次会话/任务的 ¥ 上限"，余额是"账户的总额度"）

### B. 注册赠金与发放

- 注册事务内 `grant` 一笔 `REGISTER_GRANT_POINTS`（默认 1000 分 = ¥10，可调可关=0）
- 管理员手动发放/调整端点（`adjust`，附备注，写审计）；充值结构预留（`grant` 带 source 字段）——本期不做支付集成

### C. 资源限额（决策 7）

- 并发：渲染 2 / AI 生成 10（每用户，按属主计），超出排队——**复用现有 Celery 队列 + 新增计数闸**（渲染与 AI 分队列已有决策）
- 每日渲染时长上限（按属主）；存储配额（按属主，第二期清理任务）
- 数值进配置；平台管理员可按用户覆盖（`UserQuotaOverride`）
- **预扣与槽位的顺序**（压测缺口 E）：先取并发槽位、再预扣积分——拿不到槽位不产生预扣，杜绝"预扣后卡槽位"的死锁；槽位释放与预扣失败都要幂等

### D. 降级链双轨标注与回退开关（决策 9）

- 降级链节点已带 `source`（凭证变更交付）；本变更补：节点带单价（平台模型折积分价 / 我的渠道显示服务费率），事件流每次降级写任务记录并推送（用了哪个模型、扣多少）
- `ENABLE_CROSS_ROUTE_FALLBACK` 默认关闭：配方的降级链跨"平台→我的渠道"回退默认拒绝，配方显式开启才允许；我的渠道→平台方向默认允许
- 编辑触发的生成按属主配方与属主渠道/积分执行（解析链在凭证变更已按属主，此处计费同侧）

### E. 中间态行为定义（压测缺口 B6/B7）

| 情形 | 行为 |
|---|---|
| 属主余额不足预扣 | 402 + 业务码 4001（积分不足），任务不派发 |
| 运行中余额耗尽 | 不中断在途任务（hold 已冻结额度）；新任务 402 |
| 冻结剧 | 生成/发布入口 4003（成员变更已交付；计费侧不重复判） |
| 成员大额消费 | 单任务 settle ≥ `OWNER_ALERT_THRESHOLD_POINTS`（配置）时向属主推事件（站内信通道第二期，本期事件埋点） |
| 模型改价 | settle 按调用时现价，hold 按派发时价；差额走 refund/补扣 |

## Capabilities

### New Capabilities

- `billing/wallet`：钱包、只追加流水、预扣三段式、赠金、发放审计
- `billing/quotas`：并发/每日时长限额、按用户覆盖、槽位-预扣顺序

### Modified Capabilities

- `platform/configuration`：计费与限额配置项族（赠金/服务费/费率/阈值/开关）
- `platform/api-conventions`：402/4001/4003/4029 业务错误码族与错误信封语义

## Impact

- **新 app**：`apps/billing`（models/serializers/views/tasks/tests 包组织，对齐决策 13）
- **代码**：任务派发入口（assistant runner / pipeline dispatcher / production tasks）插入预扣闸与限额闸；事件系统复用既有 `events.emit`
- **迁移**：Wallet/WalletEntry/UserQuotaOverride 建表；无存量回填（新账户）
- **前端**：钱包页/流水列表/充值占位/降级链单价展示/402 提示——落前端 openspec
- **行为变更**：所有生成任务从"免费"变为"需要余额"（赠金兜底新用户；存量测试账户需管理员发放）
- 顺序：三个变更的最后一个；归档后 Phase 3 的"成本优化"（3.3 智能缓存/动态模型选择）与其衔接

## Non-goals

- 不做支付集成与充值流程（grant 结构预留）
- 不做存储计费结算（只埋计量事件；清理任务第二期）
- 不做站点内信/通知通道（属主告警本期只埋事件）
- 不做团队版工作空间分账
- 不改 assistant_budget 语义（¥ 预算上限与账户余额正交，零迁移）
