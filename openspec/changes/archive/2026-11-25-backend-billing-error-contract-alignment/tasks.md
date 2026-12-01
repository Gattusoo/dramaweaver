# Tasks

## 1. 同步计费错误契约（402 / 4001 / 4029）

- [x] 1.1 `apps/core/utils/renderers.py`：新增 `CODE_INSUFFICIENT_POINTS = 4001`、`CODE_RENDER_QUOTA = 4029`；`HTTP_TO_CODE` 增加 `402: CODE_INSUFFICIENT_POINTS`；保留 `response.business_code` 优先。
  - 验证：视图返回 HTTP 402 且未挂 `business_code` 时信封 `code=4001`；挂 4029 时为 4029；4003 冻结路径不变。
- [x] 1.2 `apps/creation/assistant/views.py` `_assistant_billing_gate`：`InsufficientPoints` 分支响应体加顶层 `needed`/`balance`（来自异常），设置 `resp.business_code = 4001`；保留 `detail` 现有可读文案与 `reason="insufficient_points"`。
  - 验证：余额 0 发送 → HTTP 402，信封 `{code:4001, msg, data:null, reason:"insufficient_points", needed, balance}`，无 hold 流水。
- [x] 1.3 同步每日额度拒绝（start 预检，见任务 2）：响应 HTTP 402、`business_code = 4029`、`reason="daily_render_exhausted"`、`detail` 含当日用量/上限。
  - 验证：覆盖率 `daily_render_seconds=1` 的属主启动 → code=4029；不显示成 4001。
- [x] 1.4 pipeline `_billing_gate` 维持 HTTP 202 + FAILED TaskRecord；`error_message` 前缀固定为「钱包余额不足：」「每日渲染时长超限：」「并发槽位已满：」，并在 `apps/creation/pipeline/dispatcher.py` 注释说明这是异步契约（同步 402 不适用于该路径）。
  - 验证：余额不足的生成任务 → 202、TaskRecord FAILED、无 hold；前缀与文档一致。

## 2. Play start 预检

- [x] 2.1 `apps/billing/services/gate.py` 新增只读预检入口（如 `preflight(owner, estimate_points, *, slot_kind=None, daily_seconds=None)`）：复用 `check_daily_render`、`estimate_task_cost` + `yuan_to_points`、槽位可用性判断；任何分支都**不写 WalletEntry**，槽位探针需立即释放。
  - 验证：预检失败后钱包流水条数与余额不变。
- [x] 2.2 `apps/creation/views/play.py` `start`：在 `state_machine.transition` 前调用预检；余额不足 → 402/4001（needed/balance/reason）、每日额度 → 402/4029、槽位满 → 409/4090（reason="quota_exceeded"）；拒绝时 Play 保持 DRAFT、不创建 outline TaskRecord；成功路径行为不变（transition + 信号派发）。
  - 验证：三类拒绝均不迁移状态、无 TaskRecord；正常启动仍 OUTLINING + outline 任务。
- [x] 2.3 竞态登记：预检通过后、派发前余额/槽位被并发消耗时仍可能 FAILED + OUTLINING；在代码注释与 design D2 记录，不引入状态回退或启动冻结协议。
  - 验证：设计与实现注释一致。

## 3. 降级链定价字段

- [x] 3.1 `apps/ai_gateway/serializers.py` AIProvider 读序列化新增 `service_fee_per_call`：platform → `null`，custom → `settings.SERVICE_FEE_PER_CALL`（int，默认 0）；字段只读、不进 write 校验。
  - 验证：普通用户 GET `/api/ai-providers/` 可读该字段；platform 行 null、custom 行 5（配置 5 时）；响应仍无 `api_key` 明文。
- [x] 3.2 确认运行期降级事件/任务记录仍带 source/price 标注（`annotate_chain_with_source` 既有要求）；本次不接 AgentConfig 链注解字段。
  - 验证：既有 `ai_gateway/tests/test_credentials.py` 相关用例通过。

## 4. adjust 校验文案

- [x] 4.1 `apps/billing/serializers/wallet.py` `WalletAdjustSerializer`：`amount` 显式 `required`/`invalid` 中文文案，保留「调整额不可为 0」；`note` 显式 `required`/`blank`/`max_length` 中文文案；不修改全局 `LANGUAGE_CODE`。
  - 验证：缺 note → `data.errors.note=["请填写调整原因"]`；空白 note 同；0 → 「调整额不可为 0」；非整数 → 「调整额必须为整数」。

## 5. 回归测试

- [x] 5.1 渲染器/assistant/start/provider/adjust 新增用例（对应任务 1–4 的验证项）落在既有测试目录。
  - 验证：`pytest apps/billing apps/creation/tests apps/ai_gateway/tests` 通过。
- [x] 5.2 既有计费与派发闸用例全绿：hold 幂等、settle/refund、每日累计、槽位顺序、`ENABLE_BILLING_HOLD=false` 旁路、4003 冻结。
  - 验证：目标测试文件全绿。
- [ ] 5.3 前端契约核对（不跑前端代码）：手工 curl 确认 402/202 两种响应形状与 `docs/API.md` 一致；把结果回写前端变更 7.1/7.3。
  - 验证：响应样例与文档逐字段一致。

## 6. 文档

- [x] 6.1 `docs/API.md`：错误码表 402 默认 `4001`（`needed`/`balance` 在**信封顶层**，`data=null`）；4029 仅同步每日额度（start 预检），异步渲染任务为 FAILED TaskRecord；补 start 预检 402/409 行为与「启动失败 Play 保持 DRAFT」；补 `service_fee_per_call`。
  - 验证：文档抽查与实现一致。
- [x] 6.2 `openspec/specs/billing/wallet|quotas、platform/api-conventions、pipeline/state-machine、ai-gateway/provider-management` 的变更 delta 与实现同步归档（实现完成后由后端走 archive）。已归档（2026-11-25）；`ai-gateway/provider-management` 与凭证变更的权限语义已合并为同一 requirement，避免先后归档互相覆盖。
  - 验证：`openspec validate 2026-11-25-backend-billing-error-contract-alignment --strict` 通过。