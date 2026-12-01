# Proposal: 计费错误契约、启动预检与降级链定价字段对齐

> 由前端会话在 `shortplayweb` 的 `frontend-billing-wallet-consumption` 第 7 节真实后端验收（隔离 Django + 临时 sqlite、共享模式、`ENABLE_BILLING_HOLD=true`，2026-11-25，API + 浏览器共 43 项）中发现，按「后端改动落后端 openspec，由后端实现」惯例立项：**只写规划文档，不改 .py / 迁移 / 配置**。前端对应变更：`shortplayweb/openspec/changes/frontend-billing-wallet-consumption`。

## Why

钱包账本与派发闸的主体语义已按 spec 工作（注册赠金 1000、hold→settle/refund、按用户覆盖每日渲染、管理员 adjust 写审计、403/404/400），但错误契约与前端可消费字段和既有 spec 不符。前端目前只能靠 `reason`、中文文案前缀与兜底降级，真实后端与 mock 行为分裂：

1. **402 未发 4001 / needed / balance。**
   `_assistant_billing_gate`（`apps/creation/assistant/views.py:500-531`）余额不足返回 HTTP 402 `{detail, reason:"insufficient_points"}`；`CustomJSONRenderer` 的 `HTTP_TO_CODE` 无 402 映射（`apps/core/utils/renderers.py:20-30`），信封落 `code=4000`，且不携带 `needed`/`balance`。与 `billing/wallet`「余额不足拒绝」及 `platform/api-conventions`「积分不足」要求的 `code=4001` + `needed`/`balance` 不一致。前端只能展示后端 detail 文本，无法结构化显示金额。
2. **4029 无 emitter。**
   每日渲染超限只发生在 pipeline 异步派发（`apps/creation/pipeline/dispatcher.py:96-105`）：接口返回 202 + `{task_record_id}`，TaskRecord 置 FAILED；没有任何同步端点产出 4029。`billing/quotas` 同时存在「超限返回 402/4029」与「TaskRecord 置 FAILED（4029 语义）」两种表述，边界未写清。前端无法用业务码区分每日额度与积分不足。
3. **start 成功但实际未派发。**
   `POST /api/plays/{id}/start/`（`apps/creation/views/play.py:338-366`）先 `transition(DRAFT→OUTLINING)`，`post_save` 信号同步调 `dispatch_outline`；`_billing_gate` 拒绝时只把 TaskRecord 置 FAILED 并返回，视图仍 200 + `status=OUTLINING`。真实验收复现：余额 0 时 start 返回 200、Play 进入 OUTLINING、无生产任务运行，仅留下一条 FAILED TaskRecord。启动响应无法承载 402，前端只能在控制台事后提示。
4. **降级链定价字段不可消费。**
   `annotate_chain_with_source`（`apps/ai_gateway/router.py:233-256`）已实现并测试，但未接到消费端点；AIProvider 读序列化（`apps/ai_gateway/serializers.py:39-40`）暴露了 `visibility`（前端据此推导 platform/credential），但**没有暴露服务费率**，前端只能显示「我的渠道 · 服务费率未提供」。
5. **adjust 校验文案英文。**
   `WalletAdjustSerializer`（`apps/billing/serializers/wallet.py:29-42`）的 note 必填依赖 DRF 默认文案，`LANGUAGE_CODE="en-us"`（`application/settings.py:327`）；真实后端缺 note 返回 `data.errors.note: ["This field is required."]`，前端字段错误优先展示，中文界面出现英文。

影响：前端计费消费已上线（钱包页/管理员钱包/错误提示/来源标签），但真实后端与产品 spec 的差异使 4001/4029 专属文案、金额回显与启动失败提示都无法按设计工作；修复后端后前端无需改动即可自动获得这些能力。

## What Changes

- **同步 402 契约**：assistant 余额不足响应顶层携带 `reason`、`needed`、`balance`，并设置 `response.business_code = 4001`；渲染器 `HTTP_TO_CODE` 增加 `402 → 4001` 默认映射，同步每日额度拒绝显式 `business_code = 4029` + `reason="daily_render_exhausted"`。异步 pipeline 派发闸维持 FAILED TaskRecord（HTTP 202），文档明确「同步 402 / 异步 FAILED」两条路径。
- **start 预检**：启动前预检计费（每日渲染时长、预扣估算、余额、槽位），拒绝时返回 402/4001（含 needed/balance）、402/4029 或 409/4090（reason=`quota_exceeded`），Play 保持 DRAFT 且不产生 TaskRecord；通过后才 `transition`。派发闸仍是最终权威，竞态窗口内仍可能留下 FAILED TaskRecord（前端已有兜底）。
- **AIProvider 读字段**：新增 `service_fee_per_call`（platform 行 null=按用量计价；custom 行取 `SERVICE_FEE_PER_CALL`，int 分/次）。`visibility` 既有回显保持；运行期降级事件的 source/price 标注按 `ai-gateway/credentials` 既有要求。
- **adjust 文案**：`WalletAdjustSerializer` 用显式中文 `error_messages`（amount 整数且≠0、note 必填/非空白/≤200），不依赖全局 `LANGUAGE_CODE`。
- **文档**：`docs/API.md` 错误码表补 402 默认 4001、4029 仅同步每日额度；明确 `needed`/`balance` 在信封顶层（`data=null`）；补 start 预检行为、pipeline 失败任务文案前缀、`service_fee_per_call` 字段。
- **测试**：上述形状全部补回归（信封 code/字段、start 不迁移、provider 费率、中文校验）。

## Non-goals

- 不改钱包账本、流水类型、预扣顺序、结算/退款语义与注册赠金。
- 不为 AI 槽位实现排队（当前超限即 FAILED 与 spec「AI 超出排队」的差异另案评估，本变更只在 quotas spec 中把现状边界写清）。
- 不为 TaskRecord 增加 `error_code` 字段（迁移成本；前端已按中文前缀识别，稳定业务码需求另案）。
- 不在本变更修改前端代码或前端 mock。
- 不改既有 4003 冻结路径（已通过 `response.business_code` 正确工作）。

## Capabilities

- `billing/wallet`（MODIFIED：余额不足拒绝——同步 402 携带 4001/needed/balance，异步路径改写失败任务）
- `billing/quotas`（MODIFIED：资源限额与派发闸、派发闸接线——同步预检与异步 FAILED 两条路径的边界）
- `platform/api-conventions`（MODIFIED：业务错误码——402 默认 4001、4029 显式覆盖、needed/balance 顶层）
- `pipeline/state-machine`（MODIFIED：Play 状态枚举——start 预检拒绝不迁移，Play 保持 DRAFT）
- `ai-gateway/provider-management`（MODIFIED：AIProvider CRUD——读回 `service_fee_per_call`）

## Impact

- `apps/core/utils/renderers.py`：新增 4001/4029 常量、402 默认映射。
- `apps/creation/assistant/views.py`：402 响应字段与 `business_code`。
- `apps/creation/views/play.py`：start 预检。
- `apps/billing/services/gate.py` / `apps/billing/services/wallet.py`：预检只读入口（不写流水）。
- `apps/ai_gateway/serializers.py`：AIProvider 读字段。
- `apps/billing/serializers/wallet.py`：中文校验文案。
- `docs/API.md` + 相应测试（`apps/creation/tests/`、`apps/billing/tests/`、`apps/ai_gateway/tests/`）。
- 无破坏性迁移；前端既有按 `reason`/文案的识别保持兼容，新增 code/金额字段为增量。