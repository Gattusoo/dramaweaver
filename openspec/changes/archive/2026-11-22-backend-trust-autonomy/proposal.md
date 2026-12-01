# Proposal: 信任分级与渐进自主（主计划 3.2.5 / 3.2.6 / 3.2.12）

## Why

主计划 3.2 组剩余可本地实施三项：3.2.5 TrustLevel 模型、3.2.6 渐进自主（高信任用户高置信度提案自动批准）、3.2.12 降级方案（WebSocket 不可用时回退长轮询）。按用户决议（2026-11-22）企业扩展期可本地实施项全部提前，本变更为三组提前实施的第 2 组（第 1 组成本优化已归档）。落地后 3.2 组仅剩 3.2.10/3.2.11（压测，需真实环境）。

## What Changes

### 1. TrustLevel 模型（3.2.5）

- `apps/creation/assistant/models.py` 新增 `TrustLevel`：user FK（唯一）、trust_score（0-1，默认 0.5）、auto_approve_threshold（0-1，默认取 settings）、updated_at；表 `shortplay_trust_level`，迁移 `0023`。
- 信任分累积（design D1）：提案 apply（+0.02）与 discard/stale（-0.01）驱动分值向两端渐进，边界夹紧 [0,1]；**确定性累积，无 LLM 参与**。轮次成功不加分（避免刷分）。
- 读取端点：`GET /api/assistant/trust/` → 本人 `{trust_score, auto_approve_threshold, level}`（level ∈ cautious/standard/trusted）；写侧仅内部累积，无手工设置端点（平台管理员调整留企业扩展期）。

### 2. 渐进自主（3.2.6）

- 置信度来源（design D2）：提案的确定性置信度 = `payload.confidence`（agent 侧多方案竞争择优时已带 `decision.score/100`；无分数的普通提案不自动批准）。无分数 → 不参与自动批准。
- `proposals.apply_proposal` 入口前置检查：`should_auto_approve(user, proposal)` = `trust_score ≥ threshold` 且 `confidence ≥ AUTO_APPROVE_MIN_CONFIDENCE`（默认 0.8）且提案 kind 非结构性删除类（SHOT_DELETE 排除——删除不可逆不自动化）。
- 通过 → 跳过用户确认直接落库（复用既有 apply 全部校验：状态门禁/过期判定/版本一致性，**只省略"用户点击"这一步，不绕过任何安全校验**）；响应带 `auto_applied: true`。
- 语义澄清：现有 apply 是用户显式操作（POST apply），渐进自主是在**提案创建时**（`create_proposal`）评估——满足条件直接进 `apply_proposal` 链路，不产生 PENDING 等待。开关 `ENABLE_PROGRESSIVE_AUTONOMY` 默认 false，关闭时所有提案照旧 PENDING。
- 自动应用照常累积信任分（正反馈闭环）；自动应用的失败（apply_proposal 抛错）静默降级为 PENDING（不丢提案）。

### 3. 降级心跳（3.2.12）

- 后端侧既有事实：开关关闭时 WS 路由不挂载（4404）、messages 运行中保持 409、事件仍走长轮询——降级路径已存在。
- 本变更补客户端自动切换的判据端点：`GET /api/assistant/realtime/config/` → `{enabled: bool, mode: "ws"|"polling"}`（认证用户可读）。前端启动时探测：enabled=true 先试 WS（失败 fallback 长轮询），false 直接长轮询。
- Consumer 已有的静默轮询（空批每秒）即服务端存活信号，不加协议层心跳帧（避免既有客户端不兼容）。

## Capabilities

### Changed

- `assistant/trust-level`（新 capability）：信任分级与渐进自主
- `assistant/realtime-events`：降级判据端点

## Impact

- 代码：`models.py`（TrustLevel + 迁移 0023）/ `trust.py`（新：分数累积 + 自动批准判定）/ `proposals.py`（create_proposal 入口接自动批准）/ `views.py`（trust 端点 + realtime config 端点）/ settings（`ENABLE_PROGRESSIVE_AUTONOMY`、`AUTO_APPROVE_MIN_CONFIDENCE`、`TRUST_*` 阈值）
- 兼容性：开关默认关 → 全部提案照旧 PENDING，行为与现状一致；TrustLevel 表独立无既有耦合
- 风险：自动应用误批（置信度来源确定性分数 + 双阈值 + 删除类排除 + 默认关闭四层缓解）；信任分刷分（仅 apply/discard 事件驱动，单用户自我 apply 不加自身分——见 design D1 反刷分条款）
- 3.2.6 验证条款"自动批准率>50%"的生产统计待真实环境（本地验证逻辑正确性：高信任+高置信度 → 自动应用；任一不满足 → PENDING）
