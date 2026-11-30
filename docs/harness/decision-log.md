# Harness 决策记录

> 追加写，不改历史。每条决策包含：日期、决策、理由、影响卡片、后续动作。

## 2026-11-29 建立经验库与首轮决策

### D-001 采用“提案优先 + 执行审批”双通道

- **决策**：内容写入继续走 `AssistantProposal`；执行类动作（生成、删除、发布等）走 `AssistantApproval`。两者不互相替代。
- **理由**：提案解决“内容是否正确/是否过期/影响哪些资产”，审批解决“这个动作现在要不要执行”。混在一起会双重确认或双重放行。
- **影响**：HX-007、HX-008；`2026-11-29-backend-harness-policy-approvals`。
- **后续**：P1-1 实施后补“审批等待时长/拒绝率”指标。

### D-002 事件日志先于实时流

- **决策**：P1-2 起，`AssistantRunEvent` 为事实源；现有实时流降级为加速器。先提交 journal，再推送实时流。
- **理由**：实时流 TTL 24h/1000 条，不能支撑恢复、审计与回放；推送失败不能丢事件。
- **影响**：HX-009、HX-010；`2026-11-29-backend-harness-event-journal`。
- **后续**：P2-3 从 journal 派生指标；评估旧 `AssistantEvent` 下线时机。

### D-003 RunSpec 先 JSON 后表

- **决策**：P0-2 将 RunSpec 写入 `TaskRecord.input_summary`，不建新表；P1-2 再迁移到 `AssistantRun`。
- **理由**：先低成本获得契约可见性，避免过早迁移；JSON 结构与表字段保持同构，便于迁移。
- **影响**：HX-006；`2026-11-29-backend-harness-run-spec`、`2026-11-29-backend-harness-event-journal`。
- **后续**：P1-2 迁移时保留旧 JSON 读取兼容。

### D-004 工具 profile 默认关闭，先影子观测

- **决策**：P0-1 增加 profile 过滤，但 `ENABLE_HARNESS_TOOL_PROFILES` 默认 `false`；先记录“如果按 profile 会露出哪些工具”，不改变默认工具面。
- **理由**：工具面收窄可能影响任务完成率；先观测再启用，避免回归。
- **影响**：HX-004、HX-005；`2026-11-29-backend-harness-tool-manifest`。
- **后续**：P1-3 计划约束稳定后，再评估默认开启。

### D-005 P3 网页不采用 PTY

- **决策**：P3 画布运行时使用“后端 worker + 事件日志 + SSE/WebSocket + 恢复”，不引入 PTY/herdr/终端复用器；桌面/手机远程列为可选 P3c。
- **理由**：浏览器不能持有进程；PTY 解决的是终端交互，不是画布运行；网页需要的是可重连、可回放、多端附着。
- **影响**：HX-017；`2026-11-29-backend-harness-canvas-web-runtime`。
- **后续**：若未来需要本地文件系统/SSH/桌面远程，再单独评估 relay/runtime。

### D-006 学习技能默认不自动激活

- **决策**：P2-2 起，学习只写 `SkillCandidate`，默认人工审核；高信任自动批准必须同时满足 trust/risk/安全校验/非 critical。
- **理由**：自动注入会污染后续运行，且难以追责；先保证可回滚与可审计。
- **影响**：HX-013；`2026-11-29-backend-harness-learning-governance`。
- **后续**：观察候选接受率与回滚率，再决定是否放宽自动批准。

### D-007 MCP 先 allowlist，不做市场

- **决策**：P2-1 只做 MCP 客户端 + 扩展协议 + SkillPackage；命令/域名 allowlist、env 清空、超时/输出上限；不做第三方市场、签名分发。
- **理由**：当前没有真实第三方生态；先保证安全边界与可运维性。
- **影响**：HX-014、HX-015；`2026-11-29-backend-harness-extension-hub`。
- **后续**：企业期若需要分发，再评估签名/审核/评分。

### D-008 不把 coding agent 的运行时拓扑直接搬进短剧

- **决策**：harness 层参考 Pi/Claude Code/Codex/dsh/OpenClaw；运行时/进程拓扑参考 ComfyUI/SillyTavern/InvokeAI/Flamenco/herdr。
- **理由**：coding agent 的“本地文件/终端/单进程”假设与短剧的付费生成、长任务、多端画布不同；跨层类比会得出错误结论。
- **影响**：全部卡片；尤其是 HX-010、HX-017。
- **后续**：新增运行时决策时，先标注属于哪一层。

### D-009 P0-2 并入 P1-2，RunSpec 改存 AssistantRun

- **决策**：原 P0-2 不再独立实施。RunSpec 作为 P1-2 第一阶段，写入 `AssistantRun.run_spec / run_spec_hash`，不写 `TaskRecord.input_summary`。第一阶段先交付用户可读运行摘要，第二阶段交付事件日志与恢复。
- **理由**：`input_summary` 在重派/恢复克隆时会被复制（`operations.py`、`recovery.py`），合成的 `ASSISTANT_TURN` 成功记录也不带 RunSpec；完整 prompt hash 受随机围栏影响。后台快照用户看不见，先交付可读摘要更符合体验。
- **影响**：HX-006、HX-009/010；`2026-11-29-backend-harness-event-journal`；原 `2026-11-29-backend-harness-run-spec` 已并入。
- **后续**：P1-2 实现时用配置字段全量 `compatible` 并返回变化项；上下文从 snapshot 恢复，不重新推导；不承诺用旧 prompt 重跑。

### D-010 事件日志、恢复与幂等的边界

- **决策**：Journal 是事实源，实时流只推送 `{run_id, seq, type}` 轻量信封；`tool_result` 事件保存发给模型的结果文本（受 64 KB payload 上限约束，超限丢弃 `result_text` 并标记 `truncated`），不保存 prompt/模型输出正文。恢复幂等按 `(run, 工具名, 参数 hash)` 复用已完成结果；有调用无结果的工具，只读（`idempotent=true`）可安全重试，副作用工具转 `RECOVERY_REQUIRED`，不自动重试。`TaskRecord` 的 `PENDING→RUNNING` 抢占仍是互斥主闸，`lease_epoch` 只做崩溃接管与旧 worker 写入 fencing；恢复入口为 owner/admin 的 `POST /api/assistant/runs/{id}/resume/`，重置为 `PENDING` 后重新派发，不自建回放执行器。
- **理由**：没有结果文本就无法在“已执行、未落消息”窗口内不重复副作用；按 `tool_call_id` 做键在恢复重跑时必然失配。把恢复建模为“校验 + 重新派发”复用现有 runner/历史重建，避免第二套执行器。
- **影响**：HX-001、HX-006、HX-017；`run_journal.py`、runner、`assistant/runs` API、`AssistantRunEvent/Snapshot`。
- **后续**：P1-1 审批与 P1-3 计划游标接入 snapshot 的 `pending_approvals` / `plan` 字段；真实 worker kill 的进程级验收留用户环境。

---

## 拒绝/暂缓清单

| ID | 方案 | 结论 | 理由 | 复访条件 |
|----|------|------|------|----------|
| R-001 | Pi 式“无内置权限系统” | 不采纳 | 短剧有付费生成与内容写入，必须 fail-closed | 无 |
| R-002 | Alma/herdr 式 PTY/终端复用器 | 不采纳（网页） | 网页只需运行态附着与恢复；PTY 增加部署复杂度 | 需要桌面/手机远程、SSH、本地文件 |
| R-003 | 学习技能自动注入 | 不采纳 | 污染运行、难追责 | 有严格评测与回滚机制后 |
| R-004 | 早期第三方插件市场/评分/审核流 | 暂缓 | 无真实用户生态 | 有外部开发者与分发需求 |
| R-005 | CRDT/多人实时协同编辑 | 暂缓 | 当前冲突用 revision + 409 足够 | 多人同时编辑成为主场景 |
| R-006 | 40+ 工具全量暴露 | 不采纳 | 误选与上下文噪声 | 模型工具选择准确率显著提升 |
| R-007 | Agent Loop 本身插件化（dsh 全插件） | 暂缓 | 当前 Django 单体收益低、复杂度高 | 多实现切换/多团队并行 |
| R-008 | 直接修改内容数据（跳过提案） | 不采纳 | 破坏 stale/impacted/审批体系 | 无 |

---

## 卡片状态变更

| 日期 | 卡片 | 从 | 到 | 原因 |
|------|------|----|----|------|
| 2026-11-29 | HX-001 ~ HX-017 | — | 已立项/部分验证/已验证 | 首轮立项，映射 P0–P3 |
| 2026-11-29 | HX-018 | — | 长期有效 | 反模式清单建立 |

---

## 复访记录

| 日期 | 范围 | 结论 | 产出 |
|------|------|------|------|
| 2026-11-29 | 首轮 harness 研究（Pi/Hermes/dsh/OpenClaw/Alma/Codex/Claude Code） | 形成 18 条经验与 10 个 OpenSpec 变更 | 本目录 + `openspec/changes/2026-11-29-*` |

---

## 变更日志

- **v0.1（2026-11-29）**：建立经验库；18 条卡片；8 条决策；8 条拒绝/暂缓；映射 10 个 OpenSpec 变更。
- **v0.2（2026-11-29）**：D-009 将 P0-2 并入 P1-2；HX-006 改由 P1-2 第一阶段落地。
- **v0.3（2026-11-30）**：P1-2 第二阶段实施；新增 D-010（journal/恢复/幂等边界）与运维文档 `run-journal-operations.md`。
