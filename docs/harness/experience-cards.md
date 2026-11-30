# Harness 经验卡片

> 版本：v0.1（2026-11-29）
> 说明：卡片只增不改号；结论变化写 `decision-log.md`，卡片状态标注“见 D-xxx”。

## 卡片模板

```markdown
## HX-NNN 标题

- **状态**：观察中 / 评估中 / 已决策 / 已立项 / 实施中 / 已验证 / 复访 / 退役
- **决策**：已采纳 / 改造采纳 / 暂缓 / 不采纳
- **证据等级**：E1 / E2 / E3 / E4
- **来源**：产品/文档/源码
- **观察**：一句话事实
- **机制**：为什么有效
- **对本项目**：适用/不适用/需要改造
- **落地**：OpenSpec change 或“无”
- **验证**：指标或测试
- **复访触发**：什么情况下重新评估
```

---

## HX-001 微内核与扩展边界

- **状态**：已立项
- **决策**：改造采纳
- **证据等级**：E2 / E1（Pi、dsh）
- **来源**：Pi 的 minimal core + extensions；dsh 的 everything-is-a-plugin；Claude Code 的 skills/plugins/MCP
- **观察**：成熟 harness 把“循环/会话/工具执行”留在核心，把工具、技能、钩子、外部集成放到扩展层。
- **机制**：核心越小，越容易测试、替换与恢复；扩展层隔离变化，避免每次接能力都改主循环。
- **对本项目**：方向正确，但**不采纳“Agent Loop 本身也是插件”**。当前是 Django 单体，循环与任务内核强耦合；先把扩展边界放在工具/技能/钩子，保留 `run_assistant_turn` 为核心。
- **落地**：`2026-11-29-backend-harness-extension-hub`（P2-1）
- **验证**：新增扩展不改核心循环；扩展禁用/回滚不影响既有工具；钩子异常不拖垮轮次。
- **复访触发**：扩展数量 > 20、需要多团队并行开发、循环需要多实现切换。

## HX-002 会话树与分支导航

- **状态**：已验证
- **决策**：已采纳
- **证据等级**：E1 / E2
- **来源**：Pi 的 JSONL 会话树（id + parent_id）；Claude Code 的 resume/fork；dsh 的 Session Log
- **观察**：会话不是线性聊天记录，而是可导航的树；分支、压缩、摘要都是树上的条目。
- **机制**：保留分叉历史，允许回到任意节点继续；摘要与压缩不破坏原始记录。
- **对本项目**：已有 `session_tree.py` 与 JSONL 存储，方向一致。P1-2 的事件日志不要另造第二套“会话树”，只记录执行事实，与树通过 `run_id/message_id` 关联。
- **落地**：既有 `assistant/session`、`assistant/tree-session`；P1-2 做关联。
- **验证**：navigate/fork 不丢数据；压缩后仍能回到原分支；事件可按 run 重放。
- **复访触发**：多设备/远程会话、跨项目迁移、树文件格式升级。

## HX-003 压缩与渐进披露

- **状态**：已验证
- **决策**：已采纳
- **证据等级**：E1 / E2
- **来源**：Pi 的 compaction entries；Claude Code 的 compaction/microcompaction；Codex 的上下文压缩；Hermes 的技能渐进加载
- **观察**：上下文不是“塞得越多越好”，而是“保留关键组 + 按需加载技能/工具说明”。
- **机制**：压缩按组保留 tool_use/tool_result 完整性；技能先给描述，命中后再加载正文；重要性高的消息受保护。
- **对本项目**：已有 `Compactor`、`find_cutoff_point`、技能渐进披露。缺口是**可观测性**：压缩节省了多少 token、是否切断了工具组，目前没有指标。
- **落地**：既有；P2-3 补指标。
- **验证**：压缩后工具组完整率 100%；token 节省可度量；重要消息不丢失。
- **复访触发**：上下文窗口变化、压缩触发频繁、出现工具结果被截断的事故。

## HX-004 工具面分层与延迟暴露

- **状态**：已立项
- **决策**：已采纳
- **证据等级**：E2 / E1
- **来源**：Pi 的 `direct/model-only/codemode/deferred/hidden`；Hermes 的 toolsets/tool deferral/tool_search；Codex 的动态工具规划
- **观察**：工具不是越多越好；按任务暴露、延迟加载、必要时搜索工具，比一次性给 40+ 个更稳定。
- **机制**：减少 schema 噪声与误选；把“有什么工具”从固定列表变成按 profile/计划/检索决定。
- **对本项目**：当前默认 32 个工具全局暴露。P0-1 先做 profile 过滤（默认关闭，影子观测）；P1-3 用计划约束工具面；后续再评估 `tool_search`。
- **落地**：`2026-11-29-backend-harness-tool-manifest`（P0-1）、`2026-11-29-backend-harness-plan-ir`（P1-3）
- **验证**：每轮工具数下降；无效工具调用率下降；任务完成率不下降。
- **复访触发**：工具数 > 40、模型工具选择准确率下降、出现“工具太多导致忽略关键工具”。

## HX-005 工具元数据与能力 profile

- **状态**：已立项
- **决策**：已采纳
- **证据等级**：E1 / E2
- **来源**：dsh 的 scoped tool registry；OpenClaw 的 tool policy；Codex 的工具协议
- **观察**：工具需要的不只是 name/schema，还需要“类别、风险、是否写入、是否花钱、是否可逆、是否需要确认”。
- **机制**：元数据是策略、冻结、审计、扩展、UI 的共同基础；没有元数据，权限只能写死在代码里。
- **对本项目**：40 个工具目前只有 name/description/schema。P0-1 增加 `ToolManifest` 与 6 个 profile，默认不改变工具面。
- **落地**：`2026-11-29-backend-harness-tool-manifest`（P0-1）
- **验证**：39/39 覆盖；未知工具 fail-closed；profile 子集正确；现有工具面不变。
- **复访触发**：新增工具类型、需要按角色/租户配置工具、接入 MCP。

## HX-006 RunSpec 冻结运行契约

- **状态**：已立项
- **决策**：已采纳
- **证据等级**：E1 / E2
- **来源**：dsh 的 per-step frozen `ToolStep`；Codex 的 `ThreadConfigSnapshot`
- **观察**：一次运行依赖 prompt、工具面、技能、模型路由；这些输入必须在运行开始时冻结，否则无法复现与恢复。
- **机制**：用 hash 记录“这一轮用了哪一版”，恢复时比较兼容性；不兼容就不自动续跑。
- **对本项目**：原计划 P0-2 存入 `TaskRecord.input_summary`，但该字段会在重派/恢复克隆时被复制，且用户不可见。改为并入 P1-2 第一阶段：RunSpec 存 `AssistantRun`，先交付用户可读运行摘要，事件日志与恢复在第二阶段。
- **落地**：`2026-11-29-backend-harness-event-journal`（P1-2 第一阶段；原 P0-2 已并入）
- **验证**：每轮有 `run_spec` 与 `run_spec_hash`；配置字段变化可检测；用户摘要展示模型/工具/技能/耗时/费用/失败原因；随机围栏归一化后 prompt hash 稳定。
- **复访触发**：prompt 版本化、工具热更新、技能多版本、跨模型路由。

## HX-007 策略与审批分离

- **状态**：已立项
- **决策**：已采纳
- **证据等级**：E1 / E2
- **来源**：dsh 的 permission presets（sandbox 与 approval 分离）；OpenClaw 的 read-only/guarded/workspace/full；Codex 的 Never/OnRequest/Granular/UnlessTrusted；Claude Code 的 permission modes
- **观察**：成熟 harness 把“能做什么”（sandbox/工具边界）与“要不要问”（approval）分开，不混成一个开关。
- **机制**：策略层输出 allow/ask/deny；沙箱决定执行边界；审批决定是否暂停等人。三者独立演进。
- **对本项目**：内容写入已有提案，但执行动作没有审批；`TaskStatus` 也没有 `WAITING_APPROVAL`。P1-1 增加 `PolicyEngine` 与 `AssistantApproval`，**内容写入仍走提案，执行动作走审批**。
- **落地**：`2026-11-29-backend-harness-policy-approvals`（P1-1）
- **验证**：只读 allow；生成 ask；未知 deny；critical 不自动；审批后恢复。
- **复访触发**：新增高风险工具、企业角色权限、跨租户部署。

## HX-008 审批绑定精确参数

- **状态**：已立项
- **决策**：已采纳
- **证据等级**：E2 / E1
- **来源**：OpenClaw 的 exec approvals 绑定 exact command/cwd/env hash；Codex 的 granular approval
- **观察**：审批不能只绑定“工具名”，必须绑定“这一次调用的精确参数”。
- **机制**：`args_hash + run_id + policy_version` 防止参数替换、跨轮复用、规则变更后旧审批生效。
- **对本项目**：P1-1 的 `AssistantApproval` 采用 `args_hash + run_id + tool_name + policy_version`，单次消费、过期失效。
- **落地**：`2026-11-29-backend-harness-policy-approvals`（P1-1）
- **验证**：参数变化旧审批不可用；审批不可重放；过期不执行。
- **复访触发**：工具参数含密钥/动态引用、需要“记住此选择”的长期授权。

## HX-009 事件日志作为事实源

- **状态**：已立项
- **决策**：已采纳
- **证据等级**：E1 / E2
- **来源**：dsh 的 Session Log；OpenClaw 的 audit/OTel；Codex 的 JSONL+SQLite
- **观察**：实时流是加速器，不是事实源；事实源必须是可回放、可恢复的持久日志。
- **机制**：先写日志再推送；推送失败可由客户端按 `after_seq` 补齐；恢复从日志重建。
- **对本项目**：当前 `events.py` 明确“仅实时推送”，TTL 24h/1000 条。P1-2 新增 `AssistantRunEvent`，实时流降级为加速器。
- **落地**：`2026-11-29-backend-harness-event-journal`（P1-2）
- **验证**：断线补齐不丢不重；推送失败不丢事件；journal 延迟可见。
- **复访触发**：事件量增长、需要跨机重放、审计保留期变化。

## HX-010 恢复、幂等与 fencing

- **状态**：已立项
- **决策**：已采纳
- **证据等级**：E1 / E2
- **来源**：dsh 的崩溃恢复保留中断轮次；OpenClaw 的 per-session mailbox + `activeWriterRunId` fencing；Codex 的 resume
- **观察**：恢复不是“重跑整轮”，而是“从最后一个完成步骤继续”；副作用工具必须有幂等键，写入必须有 fencing。
- **机制**：lease + epoch 防止旧 worker 写入；`idempotency_key` 防重复；副作用结果未知时转人工恢复，不自动重试。
- **对本项目**：P1-2 用 `AssistantRun` + `lease_epoch` + `idempotency_key`；未知结果进 `RECOVERY_REQUIRED`。
- **落地**：`2026-11-29-backend-harness-event-journal`（P1-2）
- **验证**：kill worker 可恢复；重复副作用 0；旧 worker 写入被拒。
- **复访触发**：多 worker/分布式执行、跨机恢复、任务时长显著增加。

## HX-011 计划 IR 与执行约束

- **状态**：已立项
- **决策**：已采纳
- **证据等级**：E2 / E1
- **来源**：Claude Code 的 Plan Mode；dsh 的 workflow/jobs；Codex 的动态计划
- **观察**：计划如果只是文本建议，模型可以无视；计划要成为可校验、可约束执行的 IR。
- **机制**：步骤、依赖、工具、预算、验收条件结构化；校验后才执行；失败只能四选一恢复。
- **对本项目**：`planning.py` 目前是建议性文本，`advance_plan_for_tool` 启发式推进。P1-3 引入 `PlanIR` + validator + 工具面约束。
- **落地**：`2026-11-29-backend-harness-plan-ir`（P1-3）
- **验证**：非法计划被拒；未声明工具被拒；失败不推进；预算超限停止。
- **复访触发**：计划过强导致任务无法完成、模型频繁 `plan_violation`、需要多 Agent 计划协商。

## HX-012 子代理上下文隔离

- **状态**：部分验证
- **决策**：已采纳
- **证据等级**：E2
- **来源**：Claude Code 的 subagents；Codex 的多 Agent；Hermes 的 subagents
- **观察**：子代理的首要价值不是“更多智能”，而是“隔离上下文、并行探索、限制工具面”。
- **机制**：子代理只读、独立上下文、独立预算；结果回到主循环，不污染主上下文。
- **对本项目**：已有 `multi_agent.py`，角色工具面限定为只读白名单。保持“子代理只读”；P1-3 可让子代理产出计划候选，但不直接写。
- **落地**：既有 `assistant/multi-agent`；P1-3 计划候选。
- **验证**：主上下文 token 下降；子代理不越权写；协作成本可 cap。
- **复访触发**：需要写能力子代理、团队协作、跨会话委派。

## HX-013 学习治理与技能版本

- **状态**：已立项
- **决策**：已采纳
- **证据等级**：E2 / E3（Hermes 部分为 README 级）
- **来源**：Hermes 的自改进循环（experience → skills）；Claude Code 的 skills；本项目 `learning.py`
- **观察**：自学习很强，但没有治理就会污染运行；“学到”不等于“应该生效”。
- **机制**：候选 → 审核 → 版本 → 激活 → 回滚；运行冻结版本；未批准不加载。
- **对本项目**：当前学习可能自动注入。P2-2 改为候选制，默认人工审核；RunSpec 记录技能版本。
- **落地**：`2026-11-29-backend-harness-learning-governance`（P2-2）
- **验证**：未批准技能不生效；可回滚；运行中变更不影响已开始 run。
- **复访触发**：候选积压、自动批准误放、跨用户技能共享需求。

## HX-014 MCP 与扩展生态

- **状态**：已立项
- **决策**：改造采纳
- **证据等级**：E2
- **来源**：Claude Code 的 MCP/plugins；Pi 的 extensions/packages；Hermes 的 40+ tools/toolsets
- **观察**：外部工具生态能快速扩展能力，但必须统一策略、命名空间、超时、审计与隔离。
- **机制**：扩展 manifest + 工具映射 + 统一策略入口；MCP 只做 allowlist；不进程内加载不可信代码。
- **对本项目**：当前只有 registry 纯函数沙箱。P2-1 做 Extension 协议、MCP 适配、SkillPackage；不做插件市场。
- **落地**：`2026-11-29-backend-harness-extension-hub`（P2-1）
- **验证**：MCP 工具不能绕过策略；扩展故障隔离；可禁用/回滚。
- **复访触发**：需要第三方分发、签名、市场、跨租户扩展。

## HX-015 沙箱与信任边界

- **状态**：部分验证
- **决策**：改造采纳
- **证据等级**：E1 / E2
- **来源**：Codex 的 Seatbelt/bubblewrap+seccomp/Windows sandbox；OpenClaw 的 trusted gateway/untrusted execution；dsh 的 scoped registry；本项目 `registry.py`
- **观察**：没有单一“万能沙箱”；成熟方案是“能力剥夺 + 资源边界 + 出口代理”分层。
- **机制**：子进程隔离、import 白名单、builtins 裁剪、超时/输出上限、环境变量清空、网络 allowlist。
- **对本项目**：已有 `python -I` + AST/import 白名单 + 超时/输出上限；**不声称 Windows 内存/CPU 隔离**。P2-1 补 MCP 命令/域名 allowlist 与环境变量隔离。
- **落地**：既有 `assistant/tool-registry`；`2026-11-29-backend-harness-extension-hub`（P2-1）
- **验证**：逃逸测试；越权 import/网络/文件全拒绝；沙箱成本可接受。
- **复访触发**：企业多租户、需要强隔离、Windows Job Object/容器方案成熟。

## HX-016 可观测、审计与回放

- **状态**：已立项
- **决策**：已采纳
- **证据等级**：E1 / E2
- **来源**：OpenClaw 的 audit/OTel；Codex 的日志/追踪；Claude Code 的 trace；dsh 的 Session Log
- **观察**：没有指标与审计，权限、成本、恢复都只是“设计上应该有效”。
- **机制**：指标从事件日志派生；审计只追加、只存 hash；回放只读；告警按阈值与去重。
- **对本项目**：当前只有 trace。P2-3 补工具成功率、审批时长、恢复率、成本、审计账本与回放。
- **落地**：`2026-11-29-backend-harness-observability`（P2-3）
- **验证**：关键指标可查；审计不可改；回放不产生费用；告警可去重。
- **复访触发**：需要外部 APM、SLO 考核、合规审计。

## HX-017 网页运行时替代 PTY

- **状态**：已立项
- **决策**：已采纳
- **证据等级**：E2 / E3（Alma 闭源部分按 E3）
- **来源**：Alma 作为 herdr 的 GUI 客户端；herdr-core 持久终端运行时；OSC 7501 状态协议；SSH 多机
- **观察**：Alma/herdr 的价值是“持久运行时 + 多端附着”，不是“终端”本身。网页可以复用运行时语义，但不需要 PTY。
- **机制**：后端 worker 持有进程；事件日志记录状态；SSE/WebSocket 推送；`after_seq`/`Last-Event-ID` 恢复；多端只读订阅。
- **对本项目**：P3 画布采用“后端 worker + P1-2 journal + SSE + 恢复”；**不引入 PTY/herdr**。桌面/手机远程是可选 P3c。
- **落地**：`2026-11-29-backend-harness-canvas-protocol`（P3-1）、`2026-11-29-backend-harness-canvas-web-runtime`（P3-2）
- **验证**：刷新/断线恢复；多端订阅；取消幂等；无终端依赖。
- **复访触发**：需要桌面端/手机端远程控制、需要本地文件系统访问、需要 SSH 多机。

## HX-018 反模式清单

- **状态**：长期有效
- **决策**：不采纳
- **证据等级**：E1–E3
- **来源**：Pi/OpenClaw/Alma/Hermes/dsh 的边界与取舍
- **观察**：以下模式在别的产品成立，但不适合当前项目：
  1. **Pi 无内置权限系统** → 短剧有付费生成与内容写入，必须有策略与审批。
  2. **Alma/herdr 无沙箱/权限经纪** → 企业/多用户场景不可接受。
  3. **Hermes 40+ 工具全量暴露 + 自动技能注入** → 会造成误选与污染；必须先 profile + 治理。
  4. **dsh 把 Agent Loop 也做成插件** → 当前 Django 单体收益低、复杂度高；先扩展工具/技能/钩子。
  5. **Coding Agent 直接改文件** → 短剧内容写入必须走提案/审批，不能直接落库。
  6. **早期做插件市场/评分/审核流** → 无真实用户生态，先做本地试验床。
  7. **把 coding agent 的队列/进程拓扑直接搬来** → 运行时拓扑参考 ComfyUI/SillyTavern/Flamenco/herdr。
- **对本项目**：作为评审清单；新方案若命中以上模式，必须给出反例与边界。
- **落地**：无；纳入设计与代码评审。
- **验证**：评审中不再重复讨论已被拒绝的方案。
- **复访触发**：项目进入企业多租户、出现新的强隔离需求、生态规模足够大。
