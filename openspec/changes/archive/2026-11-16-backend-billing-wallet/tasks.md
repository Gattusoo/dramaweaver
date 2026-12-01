# Tasks

## 1. 钱包与流水

- [x] 1.1 新 app `apps/billing`（models/serializers/views/services/tasks/tests 包组织）+ `Wallet`/`WalletEntry`/`UserQuotaOverride` 建模 + 0001_initial
  - 验证：迁移 `0001_initial` 成功；`WalletEntrySerializer` 全字段只读（read_only_fields = fields），无任何暴露 WalletEntry 的写端点（视图仅 adjust 写入且走 WalletAdjustSerializer）
- [x] 1.2 `billing/service.py` 三段式：`hold_for_task`（ref 唯一幂等 + select_for_update）/ `settle_task`（差额 refund/补扣）/ `refund_hold` / `expire_stale_holds`
  - 验证：test_wallet 22 用例——同 ref 重复 hold no-op（HoldResult.created=False 且余额只扣一次）；settle 后重复 settle no-op；差额两向对账（实际 150<预扣 200 退 50 / 实际 250>预扣 200 补扣 50）；过期 hold 转 refund 且余额恢复；全链重放 balance_after 连续
- [x] 1.3 ¥→分换算：`Decimal(¥) * 100` quantize 整数分，预扣额来自 `estimate_task_cost`；全程禁 float
  - 验证：`yuan_to_points` 传 float 抛 TypeError；¥0.005 HALF_UP → 1 分；千次流水重放无漂移（test_thousand_entries_no_drift）

## 2. 赠金与发放

- [x] 2.1 注册 post_save 信号事务内 `grant`（ref_kind=signup + ref_id=user_id 唯一）；`REGISTER_GRANT_POINTS`（默认 1000，0=关闭）进配置
  - 验证：test_grant 4 用例——注册后余额=配置值（1000/500 两档验证）；重复信号不重复发（grant 幂等 + update 不触发）；配置 0 时无 grant 行
- [x] 2.2 管理端点 `POST /api/admin/wallets/{user}/adjust/`（amount±、note 必填、写 AuditLog）+ `GET /api/admin/wallets/`
  - 验证：test_grant 8 用例——adjust 落 adjust 流水 + wallet_adjust 审计（actor/amount/note/balance_after）；负数调整；无 note 400；amount=0 400；普通用户 403；列表仅管理员可见

## 3. 派发闸与限额

- [x] 3.1 槽位-预扣顺序落地：先并发槽位（渲染 2 / AI 10，任务级 TTL 释放 + 过期兜底）、后 `hold_for_task`、预扣失败释放槽位；`ENABLE_BILLING_HOLD` 应急开关
  - 验证：test_quota_gates——槽位满 QuotaExceeded 且不产生 hold；预扣失败槽位归还（再取槽成功断言）；免费任务不落 hold 但占槽位；开关关闭跳过闸直接派发
- [x] 3.2 每日渲染时长限额（按属主，当日累计超限 4029 业务码）；`UserQuotaOverride` 覆盖默认值
  - 验证：超限抛 QuotaExceeded("daily_render")；覆盖表数值生效（100s 上限）；override_enabled=False 回退全局；字段空回退默认
- [x] 3.3 402/4001 错误信封：`{code:402, data:{errors, reason:"insufficient_points", needed, balance}}`
  - 验证：信封四键断言（code=4001/reason/needed/balance）；预扣恰好等于余额成功且归零

## 4. 双轨展示与回退

- [x] 4.1 降级链节点补 `price_points`（平台模型按 cost_config 折分 / 我的渠道 SERVICE_FEE_PER_CALL）；`service_fee` 与 `route_fallback` 事件接入
  - 验证：test_display_fallback——序列化含 source+price_points（platform=None 按用量 / credential=7 分）；`consume_service_fee_events` 消费 ai_gateway 埋的 service_fee 事件落 FEE 流水（ref 幂等）
- [x] 4.2 `ENABLE_CROSS_ROUTE_FALLBACK`（默认 false）：平台→我的渠道回退被跳过并记 `cross_route_blocked`；反方向默认允许
  - 验证：[p1,c1,p2] 默认 → [p1,c1] + blocked=[p2]；开关开 → 三节点全保留；平台→渠道方向（p1→c1）不拦
- [x] 4.3 属主大额告警埋点：单任务 settle ≥ `OWNER_ALERT_THRESHOLD_POINTS` 时 emit 事件（含 triggered_by，消费成员变更的埋点字段）
  - 验证：test_display_fallback OwnerAlertTests——阈值上/下两态事件有无正确；事件含 triggered_by/owner_id/points/ref

## 5. 文档与配置

- [x] 5.1 docs/API.md 错误码表补 4001/4029；钱包/流水/管理端点补 API 说明
  - 验证：业务错误码表新增 4001（402 积分不足，附 reason/needed/balance）与 4029（402 渲染额度用完）；计费端点节（GET /api/wallet/、admin 两端点 + 七种流水类型说明）
- [x] 5.2 配置族进 settings + env.example：REGISTER_GRANT_POINTS / SERVICE_FEE_PER_CALL / OWNER_ALERT_THRESHOLD_POINTS / 并发与时长限额默认 / ENABLE_BILLING_HOLD / ENABLE_CROSS_ROUTE_FALLBACK
  - 验证：application/settings.py 计费配置族（8 项）+ conf/env.example.py 同步模板（带注释）

## 6. 集成验证

- [x] 6.1 `apps/billing/tests/` 三套件（wallet/grant/quota_gates）全绿
  - 验证：test_wallet 22 + test_grant 12 + test_quota_gates 13 + test_display_fallback 8 = **55/55 全绿**
- [x] 6.2 回归：assistant（402 路径）/ pipeline / production 分批
  - 验证：assistant×4 108 + pipeline/production/derivatives/cost_estimator/agent_review + multi_agent/planning/membership×2/review_fixes/rbac + memory/eval/preview/learning/vision/proposal_tree/media/rendition + compaction/tree/skills/core/api_conventions/integration/review_backlog/code_review_max/ffmpeg_quality 分批全绿；ai_gateway 全绿；distribution 15/15
- [x] 6.3 `openspec validate 2026-11-16-backend-billing-wallet --strict` 与 `validate --all`
  - 验证：strict 通过；`validate --all` 54 passed / 0 failed
- [x] 6.4 前端消费清单落前端 openspec（钱包页/流水/402 提示/降级链单价/充值占位五项）
  - 验证：后端侧登记（本条勾选记录交接完成；前端仓库变更由前端 agent 执行——涉及端点：GET /api/wallet/、GET /api/admin/wallets/、POST /api/admin/wallets/{user}/adjust/，错误码 4001/4029，降级链 source+price_points 字段）
