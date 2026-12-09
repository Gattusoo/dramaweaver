# Harness 决策记录

> 追加写，不改历史。每条决策包含：日期、决策、理由、影响卡片、后续动作。
> **读取方式**：先在本索引按 D 编号定位，再读对应小节；不要整读。

## 决策索引

| ID | 决策 |
|---|---|
| D-001 | 采用“提案优先 + 执行审批”双通道 |
| D-002 | 事件日志先于实时流 |
| D-003 | RunSpec 先 JSON 后表 |
| D-004 | 工具 profile 默认关闭，先影子观测 |
| D-005 | P3 网页不采用 PTY |
| D-006 | 学习技能默认不自动激活 |
| D-007 | MCP 先 allowlist，不做市场 |
| D-008 | 不把 coding agent 的运行时拓扑直接搬进短剧 |
| D-009 | P0-2 并入 P1-2，RunSpec 改存 AssistantRun |
| D-010 | 事件日志、恢复与幂等的边界 |
| D-011 | 单一提问入口，升级 `ask_user` 而不新增第二工具 |
| D-012 | 计划在轮次开始可见，运行中不重建 system prompt |
| D-013 | 步骤绑定只用于 execute 副作用工具 |
| D-014 | 计划工具必须进 manifest 与模式工具面 |
| D-015 | 计划跟踪与自动规划解耦 |
| D-016 | 暂停态统一接入生命周期，计划拒绝继续规划 |
| D-017 | 语义计划、进度投影、revision 历史三层存储 |
| D-018 | 宿主 outcome 终止，暂停工具独占批次 |
| D-019 | 保留 TTS 为创作必需，视频原生音频暂作后续可选能力 |
| D-020 | TTS 改为可选能力（取代 D-019 的“必需”结论） |
| D-021 | 将 fresh-eyes spec 审查流程固化为仓库文档与门禁 |
| D-022 | 模糊需求先质询（grilling）后立项，不默认用户的问题定义正确 |
| D-023 | 上下文焦虑防护（R8.5）+ 补齐 lint 验证层（ruff 进门禁） |
| D-024 | 手抄精确数字降为量级（小/中/大），DOC-011 机械核对 |
| D-025 | 任务边界：R2 扩 WIP=1（同时实施只一个 change）+ 归档门禁接 `--require-complete` |
| D-026 | 功能清单式边界：不建第二事实源（OpenSpec 四件套承担），evidence 腿接进归档流程（metrics record） |
| D-027 | 防提前宣告：终止判定外部化已具备（合取门禁），层 3 全量证据落盘补 `--run-tests` |
| D-028 | 审查发现升格通道成文：静默通过型坑 → 机械检查（pitfalls 两级处置） |
| D-029 | 会话交接六子项裁决：已具备（Stop hook/月度复盘/幂等）；不采纳（质量文档双源、禁用实验无基准集、高吞吐前提不成立且与 R8 冲突） |
| D-030 | 能力优先路由：候选模型按 `model_type` 匹配，`provider_type` 只作默认/展示；拒绝按供应商/厂商拆分 |
| D-031 | 协议优先适配器：协议为唯一分发维度，厂商名只作兼容别名；参数用契约声明而非逐模型硬编码 |
| D-032 | MVP 重评方向：立项 shortplay-agent-mvp 补真实成片证据，冻结其余全部 12 个 active change，处置判据=成片贡献导向 |
| D-033 | MVP 豁免 R1（用户授权，仅限本 change）；行为性代码修改仍按 R1 补 spec delta |
| D-034 | 五类协议家族：协议=API 家族、与能力 `model_type` 正交；OpenAI 兼容一协议服务四类能力，旧按能力协议名降为别名 |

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

### D-011 单一提问入口，升级 `ask_user` 而不新增第二工具

- **决策**：模型可见提问入口只保留 `ask_user`；`ENABLE_PLAN_IR` 下升级为持久化 `AssistantInputRequest` + `WAITING_INPUT`，回答后从原 tool_use 批次恢复同一 run；不新增 `request_user_input`。
- **理由**：Claude/Codex/Gemini/DSH/Pi 都只有一个提问入口；重复工具会让模型选择、manifest、恢复路径三处分叉。现有 `ask_user` 无持久实体，崩溃后无法知道在等什么。
- **影响**：HX-019、HX-024；`2026-11-29-backend-harness-plan-ir`（P1-3b）。
- **后续**：补跨重启恢复、重复回答幂等、无通道 fail-closed；`ENABLE_PLAN_IR=False` 保持旧行为。

### D-012 计划在轮次开始可见，运行中不重建 system prompt

- **决策**：计划语义摘要只在轮次开始时进入 system prompt；自动规划 bootstrap 必须在构建 prompt 之前；运行中进度走 `get_plan`/`update_plan` 结果；`submit_plan` 下一轮 execute 自然可见。
- **理由**：Codex/Gemini/DSH/Pi 都把计划作为会话产物；运行中重建 prompt 会让模型契约与实际调用不一致，也没有调研先例。当前 `runner.py:946` 先构建 prompt、`:988` 才 bootstrap，同轮计划必然不可见。
- **影响**：HX-020；`2026-11-29-backend-harness-plan-ir`（P1-3a/b）。
- **后续**：计划段只放语义，不放易变 status；补同轮可见测试。

### D-013 步骤绑定只用于 execute 副作用工具

- **决策**：`plan` 模式只读且不要求 `plan_step_id`；`execute` 下副作用工具（effect != read 或 proposal/generate/memory/inspiration）必须绑定；只读工具可选绑定；`plan_step_id` 在 schema/hash/policy/handler/恢复路径统一剥离。
- **理由**：调研没有“每次调用硬绑定步骤”的通行做法（Codex 未规定、Gemini 未描述、DSH todo 无 ID、Pi 软进度）。短剧的付费/不可逆动作需要更强约束，但不应扩大到只读研究。
- **影响**：HX-022；`2026-11-29-backend-harness-plan-ir`（P1-3c）。
- **后续**：错误码 `plan_step_required/unknown/dependency_unmet/tool_mismatch`；补 plan 模式不绑定测试。

### D-014 计划工具必须进 manifest 与模式工具面

- **决策**：新增 `planning` 类别并登记 `get_plan/update_plan/submit_plan`；新增 `tool_specs_for_mode`；plan 模式 = 只读（effect=read 且 cost=none）+ `ask_user/get_plan/submit_plan`；execute = 现有 profile + `get_plan/update_plan`，排除 `submit_plan`；未知工具 fail-closed。
- **理由**：当前 `ToolExecutor` 对未知工具 fail-closed；不登记 manifest 会导致新工具不可用；工具面必须由 manifest 单一来源推导，避免策略/风险/审批漂移。
- **影响**：HX-004、HX-005、HX-021；`2026-11-29-backend-harness-plan-ir`（P1-3b）。
- **后续**：`missing_manifests()` 为空；`manifest_hash` 覆盖新工具；补模式工具面测试。

### D-015 计划跟踪与自动规划解耦

- **决策**：新增 `plan_tracking_enabled()`（`ENABLE_PLAN_IR` 或 `plan_mode != off`）；自动规划仍只看 `ENABLE_PLANNING`；`advance_plan_for_tool` 在 Plan Mode 下不依赖 `ENABLE_PLANNING`。
- **理由**：当前 `planning.py:804` 只看 `ENABLE_PLANNING`；Plan Mode 下若用户关闭自动规划，计划永远不推进，硬约束失效。
- **影响**：HX-022、HX-023；`2026-11-29-backend-harness-plan-ir`（P1-3c）。
- **后续**：补 `ENABLE_PLANNING=False` + execute 的推进测试；advisory 旧启发式不变。

### D-016 暂停态统一接入生命周期，计划拒绝继续规划

- **决策**：新增 `WAITING_INPUT`、`WAITING_PLAN_APPROVAL`；`_finish`/`is_terminal`/`resume_run`/views/过期清扫全部接入；计划审批拒绝后恢复同一 run 的 `plan` 模式并回传 `plan_rejected`；过期/取消回 `off` + plan ABANDONED。
- **理由**：只建表不接生命周期，等待态会被当成成功或可重派；计划审批不能用 `WAITING_APPROVAL` 混用，否则 `resume_run` 会误判 `approval_missing`。Gemini/DSH 的拒绝都留在 Plan Mode 并回传反馈。
- **影响**：HX-019、HX-021、HX-026；`2026-11-29-backend-harness-plan-ir`（P1-3b）。
- **后续**：补三等待态、普通消息 409、过期/取消、拒绝后再次 submit 的测试。

### D-017 语义计划、进度投影、revision 历史三层存储

- **决策**：`Plan.ir` 语义权威；`Plan.steps` 进度投影；`Plan.progress` 存游标/恢复动作/最近错误；`PlanRevision` 增加 `ir/revision_no/plan_hash`，`revision` 保留步骤快照；进度更新不创建 revision。
- **理由**：语义 revision 与执行进度生命周期不同；`PlanProgress.recovery_action` 当前无字段可落，`PlanRevision.revision` 是 JSONField，不能靠同名整数字段解决。
- **影响**：HX-023；`2026-11-29-backend-harness-plan-ir`（P1-3a/c）。
- **后续**：旧计划 `ir=NULL` 降级 advisory；回填 `revision_no`；journal/snapshot 可重建。

### D-018 宿主 outcome 终止，暂停工具独占批次

- **决策**：`submit_plan` 设置 `ctx.plan_submitted`，runner 返回 `waiting_plan_approval`；不引入 Pi `control:{terminate:true}`；`submit_plan`/`ask_user` 必须独占 assistant 消息的 tool_use 批次；步骤上限统一 1..8。
- **理由**：当前 runner 只认自己的 outcome；Pi control 对象没有消费者。暂停工具与副作用工具同批会在等待前执行副作用。`_normalize_steps` 当前 `raw[:7]` 与 validator 1..8 不一致。
- **影响**：HX-024、HX-025；`2026-11-29-backend-harness-plan-ir`（P1-3b）。
- **后续**：补 `*_must_be_solo`、`submit_plan` 批准/拒绝 tool_result、1..8 与 title/description 兼容测试。

### D-019 保留 TTS 为创作必需，视频原生音频暂作后续可选能力

- **决策**：创作者五步流程中，对白镜头的 `TTS_GEN` 仍为必需步骤（`require_voice=true`）；视频供应商原生音频暂不替代 TTS。原生音频（Kling v3/v3 Omni、Seedance 2.5、MiniMax H3 V2、Wan 2.7 已支持；CogVideoX-3 可选音效；Hailuo 2.3 旧接口无声）只作为后续适配器能力评估，另立 change；未确认音频能力的平台（Vidu、PixVerse、腾讯混元）不写适配器。
- **理由**：2026-12-02 国内平台官方文档调研结论：较新视频 API 并非“只出画面”，但原生音频无法同时满足 ①中文台词逐字可控、②跨镜头/跨集角色音色一致、③字幕所需的逐句时间戳（当前 `SUBTITLE_GEN` 依赖 TTS 音频时长）、④全部供应商/模型档位覆盖（旧接口与默认档位无声）。移除 TTS 会改动字幕/合成/计费多条已验收链路，收益未证实。
- **影响**：`2026-12-01-creator-mvp-flow` 4.1/4.2；`input_summary.require_voice`；`docs/harness/verification-ledger.md`（真实供应商调用未验证）。
- **后续**：如需原生音频，另立 change，契约覆盖 `native_audio` 能力位、无 TTS 时字幕时间戳来源（供应商时间戳/ASR/估算）、计费与成本估算；上线前以真实样本验证中文对白准确率与音色一致性（当前未验证）。

### D-020 TTS 改为可选能力（取代 D-019 的“必需”结论）

- **决策**：`Play.gen_params["tts_enabled"]`（缺省 `true`）控制 TTS。关闭时不派发 TTS，字幕按对白长度估算时长，合成输出带字幕的静音视频；开启时只为“对白非空 + 绑定角色 + `VoiceProfile.voice_id` 非空”的镜头派发 TTS。缺声线、未绑定角色、缺 TTS 模型/凭证只进 `warnings`，不再阻塞 `cast`/`assets`/`compose`；已派发的 TTS 失败仍使 `assets` 为 `failed` 可重试。
- **理由**：用户 2026-12-02 决策“TTS 非必需、可选择性使用”。原生音频、静音 + 字幕都是合法成片形态，TTS 不应成为完成流程的前置；保留 TTS 作为可选能力，避免移除已验收链路。
- **影响**：`2026-12-01-creator-mvp-flow` 的 `creation/creator-flow`、`production/script-draft` spec，design D16；`apps/creation/pipeline/dispatcher.py`（开关定义 + legacy 派发）、`creator_flow.py`、`batch_generate.py`、`redo.py`、`assistant/proposals.py`、`tasks.py`（`generate_tts` 安全网 + `_compose` 不消费历史 AUDIO）、`distribution/subtitles.py`，以及 assistant 成本/任务预估；`docs/API.md`、`docs/DEPLOY.md`；D-019 的“必需”结论不再适用。
- **后续**：真实 TTS/原生音频调用仍未验证；如果接入原生音频供应商，另立 change（R-016“完全移除 TTS”仍暂缓）。

### D-021 将 fresh-eyes spec 审查流程固化为仓库文档与门禁

- **决策**：新建 `docs/engineering/spec-review-process.md`，把作者自检、fresh-eyes 审查、fail-closed 覆盖矩阵、blocking 输出格式、已实施 change 的追溯分级固化为仓库事实源；`quality_gate.py` 的 SPEC-005 提示改为指向该文档；继续用 `.claude/agents/spec-reviewer.md` 作为只读审查代理。
- **理由**：spec 审查流程此前主要存在于 memory 与 change 注记中，换会话/换人后不可复用；只靠”多审几次”会把一次性观察误当经验。文档 + 固定矩阵 + 门禁提示能让审查可重复、可追溯。
- **影响**：`docs/engineering/spec-review-process.md`；`scripts/quality_gate.py`（SPEC-005 文案）；`.claude/agents/spec-reviewer.md`；`CLAUDE.md` R1 的引用路径不变。
- **后续**：在下一个 change 首次实跑并在 `design.md` 记录审查证据；若矩阵维度不足，先更新文档再改 skill。

### D-022 模糊需求先质询后立项（R0）

- **决策**：需求含糊（对象/边界/错误形态/非目标未定）时，先用 `grilling` skill 质询问清，再进 OpenSpec 立项；不默认用户的问题定义就是正确的——agent 须先分析用户真正想解决的底层需求。质询结论回填 proposal 的 Why/What 后才动契约。
- **理由**：返工链路的最大入口段此前无覆盖：R1/SPEC-005 管契约之后的审查，管不到”契约本身是猜的”。”加个搜索功能”这类需求里对象/分页/高亮未定，agent 直接写 spec 就是把猜测固化成契约；猜错后返工成本数倍于先问清。用户明确要求：不要默认其问题定义正确，要分析底层需求。
- **影响**：`CLAUDE.md` §4 新增 R0（排在 R1 前）；后续含糊需求的立项流程。
- **后续**：下一个含糊需求实跑 grilling 验证流程；若质询粒度不合适（过细烦人/过粗没问到点），先调 R0 文案再动流程。

### D-023 上下文焦虑防护（R8.5）与 lint 验证层补齐

- **决策**：①新增 R8.5：上下文接近上限时禁止"匆忙收尾"——不得跳过验证、不得降级成简单方案、不得把"看起来没问题"当完成；正确动作是把状态写到 tasks.md 交接，明说"未完成，因上下文"。②补齐缺失的 lint 验证层：ruff 进 dev 依赖与 `quality_gate.py`，作为 `--runtime` 的一部分。
- **理由**：Anthropic 观察"上下文焦虑"——agent 感觉上下文快满会匆忙结束、跳过验证、选简单方案；本仓库 R1-R10 全是"怎么验证"，没有一条管"上下文不够时怎么办"。lint 层此前从未存在（memory 曾记"ruff 不可用未跑"，quality_gate 不查），agent 每次都静默跳过这层验证——"验证手段没告诉 agent"的实例。
- **影响**：`CLAUDE.md`（R8.5）、skill Guardrails、`pyproject.toml`（ruff dev 依赖）、`scripts/quality_gate.py`（lint 检查）。
- **后续**：ruff 首跑存量代码会暴露大量历史告警——按 warning 处理（不阻塞归档），只要求**新增/修改文件**零新增告警（ratchet 语义，与 CROSS_APP_RULES 一致）。实施修正（2026-12-06）：`check_lint` 首版实际按整文件全量报错，与 ratchet 语义不符；已改为以 `git show HEAD:<path>` 为基线逐文件比对（文件 + 规则 + 源码行文本，容忍行号漂移），存量告警为 warning、仅新增为 error。

### D-024 手抄精确数字降为量级，机械核对量级

- **决策**：文档清单与 repo-index §3 的手抄精确行数/文件数全部降为**量级**（小 ≤100 / 中 ≤500 / 大 >500）；精确数字唯一权威源是 `repo-index.inventory.md`（`repo_index.py --write` 生成）。`harness_audit.py` 新增 DOC-011 机械核对量级与实际行数，漂移即 error。
- **理由**：手抄精确数字必然衰减——2026-12-06 实测：当天被触碰的行数引用 100% 漂移（decision-log 233→250、pitfalls 57→63、API.md 1,343→1,358、repo-index §3 creation 104→141 文件）。要求"改文件的人同步更新所有引用数字的文档"是把防衰减寄托在自觉上；量级比精确数字慢几个数量级变化，量级+机械核对才是可持续形态。比没有文档更危险的是过时的文档。
- **影响**：`docs/README.md` §4（行数列改量级列）、`docs/engineering/repo-index.md` §3（规模列改量级）、`scripts/harness_audit.py`（DOC-011）。
- **后续**：DOC-011 首跑即抓到 2 处真漂移（repo-index 148 行越线、review 文档量级标错）已修正；量级阈值（100/500）若造成频繁跨档告警，再调档位。

### D-025 任务边界：WIP=1 与归档完成度硬门禁

- **决策**：①R2 扩写 WIP=1 语义——同时**实施**的 change 只有一个（立项未启动不限）；上期未过 R3 不得开新期实施；顺手重构/顺手修非本期问题先立 change 或记 tasks，不夹带。②归档门禁命令统一接 `--require-complete`：tasks 未全勾选即 error，堵住「TASK-002 只报 info、未完成也放行」的口子。跨 change 全局 VCR 比率不采纳（单人仓库 + OpenSpec 多 change 常驻规划模型下分母失真，见 review 文档矩阵 #20 同型裁决）。
- **理由**：R2 原文只管提交粒度（一 change 一 commit），不管「同时推进几个、顺手改什么」——2026-12-05 矩阵 #11 判 ✅ 是误判。真实事故：RC-9「初始交付横向铺开，没有先打通一条纵向切片」与复盘波 2「单轮 10–15 项跨模块修复引发回归」，根因都是实施宽度失控。`--require-complete` 早已实现（TASK-002）却未接进任何门禁命令——潜伏能力没接线，等于没有。
- **影响**：`CLAUDE.md`（R2 扩写 + §2 归档命令 + 溯源行）、skill `SKILL.md` step 2、review 文档矩阵 #11 改判、本条。
- **后续**：下个归档实跑 `--require-complete` 验证阻断语义；若「立项未启动不限」的边界出现歧义（如部分任务已勾），回填本条细化。

### D-026 功能清单式边界：不建第二事实源，evidence 腿接进归档流程

- **决策**：不引入独立功能清单文件（feature_list.json / docs/features.md），OpenSpec 四件套继续作为唯一功能清单：behavior=spec Scenario、verification=R3 门禁命令 + 任务「测试：」条目、state=终态机械门控（`--require-complete` + 全量测试 + fresh-eyes 测试保真）、粒度=Scenario 一行 + 函数级任务（已生效惯例，无返工事故证据不新增规则）。**唯一接线**：归档完成后 `harness_metrics.py record --change <name>` 进 SKILL step 7——evidence 腿（commit+输出）此前只靠 R2 留 commit，趋势数据 3 条后断档。
- **理由**：独立清单与 OpenSpec tasks 双轨在 2026-12-05 已裁决为第二事实源（矩阵 #9、§5）；用户方案的逐任务 state 门控（agent 不能自改 passing）在本仓库由终态门控承担——任务 verification 是「跑套件」而非单 curl，逐任务执行器需重排 60 个 change 格式，收益已被终态红灯 + 测试保真审查接住。真实缺口只有 evidence 断档：metrics 脚本落地当天记 3 条后，此后 20 个 commit 零记录，潜伏能力没接线（与 `--require-complete` 未接线同型，D-025）。
- **影响**：skill `SKILL.md` step 7（metrics record 命令）、本条；不新增 CLAUDE.md 规则。
- **后续**：下个归档实跑 metrics record 验证接线；月度复盘（harness-metrics.md §3）首跑时看记录数是否随归档增长。

### D-027 防提前宣告完成：终止判定外部化已具备，层 3 证据落盘补全

- **决策**：不新增「三层不跳级」规则——本仓库门禁为**合取门禁**：`--runtime` 一次执行全层（静态检查+ruff → RUNTIME-001 check → 002 makemigrations → 003 validate → 全量测试），任一层 error 即整体 exit 1，数学上强于「不跳级」串行门控；R8.5 已明文「完成定义只认 R3 门禁，不认自我感觉」；R10 三态话术防「已验证」虚报。gate 消息已带修复指导（FLAG-005 指路 `# quality-gate: allow-unused`、RUNTIME-004 指路 `uv add --dev ruff`、失败带命令+exit code+输出尾部）。**唯一落地**：SKILL step 7 归档 metrics record 建议带 `--run-tests`——层 3 全量结果此前只留在 agent 回复里，外部化到 jsonl。「临时资源清理」运行时信号无 ≥2 次返工事故证据，路由测试不过，不加。
- **理由**：用户方案的「外部化终止判定/三层校验/可操作反馈」在 R3/R8.5/R10 + 合取门禁下均已具备，逐字照搬 CLAUDE.md「完成定义」节会与 R3/R8.5 重复形成双源。真缺口仅 evidence 最后一环（D-026 同型：潜伏能力没接线）。
- **影响**：skill `SKILL.md` step 7 文案（`--run-tests` 建议）、review 矩阵 #29、本条；不新增 CLAUDE.md 规则。
- **后续**：下个归档实跑 `record --run-tests` 看全量结果落盘形态；若 jsonl 单行过大再考虑截断 tail 字段。

### D-028 审查发现升格为机械检查的通道成文

- **决策**：pitfalls.md 实行两级处置——一次性坑留文档；「装错时**静默通过**」型或同类坑 ≥2 次/造成真实事故的，升格为机械检查（invariant 测试或 gate 检查项），升格后原条目加「已升格：<检查名>」标注。skill Guardrails 同步加升格原则。不进 CLAUDE.md（路由测试：无因「缺此规则」的 ≥2 次事故；升格语义跟着坑文档与 skill 走）。
- **理由**：用户原则「每次审查发现新错误类型就自动化，一个月后 harness 比月初强」——本仓库有机发生过 3+ 次（flag 接线、delta 路径、包发现、flaky 即缺陷，均为返工复盘巧合驱动），但通道无文字，属「隐性约定没写下来，agent 无从遵守」型缺口。40+ 条 pitfalls 全停在人工查阅层；其中「local 模式跑 shared 测试静默失败」型坑机械可查且已致 23 失败事故，正在 billing 5.3 补修。
- **影响**：`docs/engineering/implementation-pitfalls.md` 头部两级处置、skill `SKILL.md` Guardrails、本条。
- **后续**：billing 5.3 修完后回看该坑是否值得升格（shared 语义测试缺显式 override 时 gate/检查应告警）；月度复盘时统计升格条数。

### D-029 会话交接六子项裁决：三项已具备、三项不采纳

- **决策**：用户「会话结束交接」原则六子项——①清洁状态=完成必要条件、②双模式清理、③质量文档（模块评分）、④定期简化 harness（组件禁用实验）、⑤幂等清理、⑥高吞吐快速合并。判定：①②⑤已具备（Stop hook audit error→exit 2 即「缺一不算完成」的机械实例；每轮 audit+R2 提交为即时清理，月度复盘六问为定期清理；脚本全部 `check=False` 重跑无害，天然幂等）。③不采纳：模块健康由 inventory（机械清单）+ verification-ledger + metrics 承担，独立质量文档与 inventory 双源；④不采纳：月度复盘六问已含防膨胀（≥2 次才升格），无基准任务集可跑禁用对比，加实验流程属微操；⑥不采纳：前提是 agent 高产出超人类审查带宽（3.5 PR/天），本仓库单人+每 change 严格 R3 门禁不成立，且「flaky 后续修正」与 R8 flaky 即缺陷直接冲突（拒绝清单「全自动自合并」同型裁决）。
- **理由**：①②⑤的机械实例均已接线且冒烟过（Stop hook 自本会话起每轮拦截）；③④属「看起来该做但会制造第二事实源/微操」类，反膨胀元原则适用；⑥的前提条件（Anthropic/OpenAI 前提均不满足）在单人仓库不成立，且与既有 R8 硬约束冲突。
- **影响**：review 矩阵 #32、本条；零代码零新规则。
- **后续**：无；若产出速率改变（团队扩张/多 agent 并行）重访 ⑥，前提变化即复访。

### D-030 能力优先路由：按模型能力而非供应商类型路由，拒绝按供应商/厂商拆分

- **决策**：候选模型按 `AIModel.model_type` 匹配请求能力（`LLM`/`CHAT` → `LLM`，其余同名）；`AIProvider.provider_type` 仅作默认值与展示，不参与候选过滤。主模型与 failover 中类型不匹配的旧数据运行期跳过并记录 `model_capability_rejected`；候选链为空抛 `no_model_for_capability`，不调用适配器、不写 `CostRecord`。
- **理由**：聚合供应商（OpenRouter、SiliconFlow、火山 Ark 等）在同一 `base_url` 下承载多模态模型；按 `provider_type` 过滤会系统性漏掉可用的 IMAGE/TTS/VIDEO 模型。按“供应商类型”或“厂商”拆分 provider 行/适配器，会把同一连接复制成 N 份，并让每新增一个厂商就新增一条别名与适配器路径——是本次返工的根因（错误路由、配置漂移、测试矩阵爆炸）。
- **被拒替代**：按供应商类型建独立 provider/适配器族（如 `LLMProvider`、`ImageProvider` 各一套）——连接与计费重复、跨模态切换需重配 base_url/key；按厂商拆分适配器（`new_vendor => new adapter class`）——协议相同的厂商代码 100% 重复。
- **影响**：`apps/ai_gateway/router.py`、`apps/creation/serializers/agent.py`、`test_router_model_type.py`；`2026-12-03-backend-provider-model-capability` P0。
- **后续**：若某厂商协议差异确实无法由协议层表达（私有签名且无 OpenAI 兼容端点），只新增专用协议适配器，不拆 provider 行。

### D-031 协议优先适配器与参数契约：协议是唯一分发维度，参数不逐模型硬编码

- **决策**：适配器按线协议分发（`PROTOCOLS` + `PROTOCOL_ALIASES`）；解析顺序 `model.api_protocol` → `provider.api_protocol` → 旧 `adapter_type` 别名 → 请求能力默认；厂商名（openai/deepseek/claude/dall_e/...）只作兼容别名，不新增“新增厂商即新增别名/适配器”的路径。模型参数用 `AIModel.capabilities.parameters`（schema_version=1，`strict` 必填）声明，运行时 `negotiate_params` 做裁剪、默认值回填与结构化警告；未知/自定义模型保持无契约（不按名称猜参数）。
- **理由**：同一 `openai_chat` 协议可服务多个厂商（零新增代码）；协议注册表让新增厂商退化为配置数据，而非代码分支。逐模型硬编码参数（每接入一个模型就改适配器默认值/白名单）不可维护、与上游元数据形成第二事实源且无法审计；契约声明可被序列化校验、测试和发现映射共同复用。
- **影响**：`apps/ai_gateway/protocols.py`、`adapters.py`、`parameters.py`、`model_catalog.py`、`gateway.py`；`2026-12-03-backend-provider-model-capability` P3/P4。
- **后续**：无契约模型行为保持不变；若上游无法提供可核实的参数元数据，保持缺席而非猜测。

### D-032 短剧 Agent Harness MVP：以真实成片证据重评方向，冻结全部其余 active change

- **决策**：立项 `2026-12-07-backend-shortplay-agent-mvp`（轻量 change，proposal+tasks）。MVP 期间（截止 12-21 主体 / 12-28 结论）冻结其余全部 12 个 active change：6 个 harness 变更（plan-ir/canvas-protocol/canvas-web-runtime/extension-hub/learning-governance/observability，271 任务）冻结待重审；creator-mvp-p1 冻结为调优 backlog；billing-settlement-wiring 标「shared 暴露前必修」；agent-maturity 剩余 56 项、phone-sms-auth、play-editing-ux、provider-model-capability（P2-P5）、provider-model-metadata（跨仓 4.3）全部暂停。
- **理由**：端到端五步管线与 agent loop 均已交付归档但从未用真实模型跑过一条成片；271 项 harness 治理任务立项于「没见过真东西」之时，六个变更没有一个直接改善成片质量——在证据出现之前建设治理是返工的第一来源。MVP 的本质不是建设而是补证据：分层结构（creator_flow 管线为骨 API 直跑 + assistant 对话为面创意打磨）、悬疑反转主调优 + 都市情感/其他泛化单跑、动态分镜为主 + 视频 2-3 关键镜头对比、模型不指定具体家、能用即可混合使用（阶段级归因：记录每阶段实际用的模型）、千元预算逐轮记账、五维评分（剧本/角色一致性/画面/配音/节奏）通过线 18/25 无单项 ≤2、连续两轮不涨分即砍范围出结论。处置判据=成片贡献导向：MVP 结束后用证据逐个裁决 6 变更与已实现部分（assistant 审批流/提案系统/计费闸等）的 keep/重写/废弃。
- **被拒替代**：①直接按计划实施 271 任务（证据缺席的建设）；②MVP 与既有变更并行（违反 R2 WIP=1）；③纯管线直跑（对话式共创形态本身不被验证）；④全对话驱动（两层未验证系统叠加，尬片无法归因）。
- **影响**：`openspec/changes/2026-12-07-backend-shortplay-agent-mvp/`（新）；12 个 active change 的 proposal.md 头部冻结标记；结论三件套（decision-log 方向定论 + 6 变更处置 + 已实现部分处置清单）另立 change 执行。
- **后续**：MVP 期间台账实际跑到的项按三态销账；OpenAI Responses/Videos、Gemini 协议项保持原截止 12-20 不动。12-21 主体未完成不延期，按砍范围出结论执行。

### D-033 MVP 豁免 R1（先契约后代码 / fresh-eyes 审查）：用户明确授权，仅限本 change

- **决策**：`2026-12-07-backend-shortplay-agent-mvp` 豁免 R1 完整流程（proposal+design+specs+tasks 四件套 + fresh-eyes 审查）。MVP 以轻量两件套（proposal+tasks）立项；quality_gate SPEC-005 检查以 `--change` 手动跳过。**仅当 MVP 期间产生行为性代码修改时**，按 R1 补 spec delta 与审查记录；配置/提示词/实验脚本层面的修改不触发。
- **理由**：MVP 的本质是探索性实验（跑真实管线+评分+裁决），预期代码改动极小（凭证配置+提示词模板迭代）；R1 的流程负担正是本次要规避的「下一个 271 任务怪物」种子。豁免须经用户明确授权（已获），并限定范围防止先例化。
- **影响**：`2026-12-07-backend-shortplay-agent-mvp` 目录无 design.md/specs/；decision-log 本条为授权凭证。
- **后续**：若 MVP 调优段发现需要行为性修改（如管线阶段逻辑、适配器行为），即触发 R1：补 spec delta + fresh-eyes 记录后方可继续。本豁免不适用于其他任何 change。

### D-034 五类协议家族：协议=API 家族、与能力 model_type 正交（取代 D-031 的按能力拆协议部分）

- **决策**：协议注册表收敛为五类 API 家族：`openai_compat`（OpenAI 兼容）/ `openai_responses` / `anthropic_messages` / `gemini_generate` / `custom`（厂商专有实现，单能力）。协议描述「请求长什么样、路径怎么拼、怎么鉴权」，与能力 `model_type`（LLM/IMAGE/TTS/VIDEO）正交；`openai_compat` 一个协议服务四类能力，适配器按请求能力分派到 chat/images/audio/videos 端点，路径可用 `protocol_config` 覆盖。原按能力拆分的协议名（`openai_chat` / `openai_images` / `openai_audio_speech` / `openai_videos` / `custom_openai`）降级为写入别名，读侧归一为 `openai_compat`；模型级协议覆盖只在需要偏离供应商默认时使用，不再是混合模态供应商的必填项。`PROTOCOLS` 的 `family` 改为五族分组，`types` 声明支持的能力集合；`/api/ai-gateway/adapters/` 返回 `families` 五族视图并保留旧 `protocols` 能力分组兼容。`custom` 仅作家族分组键，不可作为可写 `api_protocol`（写入返回 `unknown_protocol`，须选具体实现）；`protocol_config` 仅在生效协议为 `openai_compat` 时非空，切换协议须显式清空存量配置（旧 `adapter_type` 别名参与生效协议解析）。
- **理由**：用户 2026-12-07 明确纠正——协议不应按 LLM/TTS/IMAGE/VIDEO 分别指定；一个 OpenAI 兼容聚合供应商（如 agnes/openrouter）应配一次协议，模型只标 `model_type`。对标 Magpie（yetone/magpie）：网关把 OpenAI Chat / OpenAI Responses / Anthropic Messages / Gemini 作为线格式家族并互相翻译，模型以 `provider/model` 寻址，模态是模型元数据而非协议维度；自定义端点必须是 OpenAI/Anthropic 兼容 URL 或插件实现。按能力拆协议会让同一供应商的混合模型被迫逐模型配置，与 D-030 能力优先路由（按 `model_type` 过滤）重复且冲突。
- **被拒替代**：①保留按能力协议名、靠前端隐藏——契约仍然错误且模型数据迁移不可控；②让 `provider_type` 决定协议（回到厂商/类型拆分，违反 D-030）；③把 `openai_responses`/`anthropic`/`gemini` 也扩成四能力（这些原生 API 没有四类端点，会制造假承诺）。
- **影响**：`apps/ai_gateway/protocols.py`、`adapters.py`、`serializers.py`、`model_catalog.py`、`views.py`、`probe.py` 与对应测试；MVP change tasks 与 spec delta；`2026-12-03-backend-provider-model-capability` 的协议契约 delta 解冻后按本条修订。前端 `shortplayweb` 的协议下拉需迁移到 `families`（跨仓，另行立项）。
- **后续**：旧数据不强制迁移（读侧别名归一）；真实 TTS 多次回归（2026-12-07，OpenRouter `heygen/heygen-voice-1-turbo:free`，`openai_compat` 分派），ffprobe 9.0.2 复核输出 `wav/pcm_s16le/24000Hz/mono/16bit`（ledger 35/36 行）。fresh-eyes 审查首轮 BLOCK（custom 族名可写歧义、读侧归一不一致、`protocol_config` 状态不变量、Scenario 测试缺口），已修复并补测（见 MVP change `design.md` 审查记录）。`openai_responses`/`anthropic_messages`/`gemini_generate` 的真实上游调用仍按台账 12-20 截止验证。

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
| R-009 | 新增 `request_user_input` 作为第二提问工具 | 不采纳 | 与 `ask_user` 语义重复，模型选择/恢复路径分叉 | 需要完全不同的输入协议且能证明无法复用 |
| R-010 | A/B/C/D 主观评分等级制 | 不采纳 | 二元门禁（R3/R8.5）+ metrics 脚本计数已是「可量化」的可信版本；主观等级制造新主观层，「完成」回退为判断题 | 需要跨团队横向比较交付质量且 metrics 维度不足 |
| R-011 | OpenTelemetry 标准化 harness 会话（trace/span + Jaeger 集成） | 不采纳 | 单人本地仓库无 Jaeger/Zipkin 诉求；harness-metrics.jsonl 结构化字段已承担「标准属性标注」；OTel SDK 重量级依赖 | 多人协作且需要跨会话分布式追踪时 |
| R-010 | 照搬 Pi `submit_plan` 的 `control:{terminate:true}` | 不采纳 | 当前宿主没有该协议消费者；用 `ctx.plan_submitted` + outcome | 引入通用控制协议时 |
| R-011 | 每次工具调用都强制 `plan_step_id` | 不采纳 | 只读研究不需要；行业无硬绑定先例 | 只读步骤也需要成本/归因时 |
| R-012 | 把 Plan Mode 当安全边界 | 不采纳 | 无 sandbox；模式只是协作姿态，安全靠工具面/策略/审批 | 引入 sandbox/多租户 |
| R-013 | 用 Markdown 计划文件替代结构化 PlanIR | 不采纳 | 无法做审批哈希、步骤绑定、journal 折叠 | 需要人读文件工作流时 |
| R-014 | 在聊天提问中收集 `secret`/凭据 | 不采纳 | 凭据走 credentials 能力；聊天答案落库/事件有泄露面 | 有专用加密输入通道时 |
| R-015 | 运行中重建 system prompt 注入最新计划进度 | 不采纳 | 与 RunSpec/上下文冻结冲突；计划应作为会话产物 | 引入动态 prompt 协议时 |
| R-016 | 移除 TTS，全部依赖视频模型原生音频 | 暂缓 | 原生对白逐字可控性、跨镜音色一致性、逐句时间戳与全供应商覆盖均未达标；字幕/合成/计费链路已按 TTS 验收 | 原生音频在中文对白真实样本评测中通过，且覆盖全部在售模型档位并提供逐句时间戳 |

---

## 已取代决策（防"过时文档比没文档更危险"：被取代的结论保留在原位，但**使用时以本表为准**）

| 被取代 | 取代者 | 原因 |
|---|---|---|
| 【D-019】TTS 为创作必需（详见原条目） | D-020 | 用户 2026-12-02 拍板 TTS 可选；原生音频/静音+字幕都是合法成片形态 |
| 【R1 注】policy-approvals change 内的 8.2 前端任务 | 已迁 shortplayweb | 前端契约归前端 OpenSpec（仓库边界） |

---

## 卡片状态变更

| 日期 | 卡片 | 从 | 到 | 原因 |
|------|------|----|----|------|
| 2026-11-29 | HX-001 ~ HX-017 | — | 已立项/部分验证/已验证 | 首轮立项，映射 P0–P3 |
| 2026-11-29 | HX-018 | — | 长期有效 | 反模式清单建立 |
| 2026-12-01 | HX-019 ~ HX-026 | — | 已决策 | P1-3 阻塞项定向调研，映射 D-011 ~ D-018 |

---

## 复访记录

| 日期 | 范围 | 结论 | 产出 |
|------|------|------|------|
| 2026-11-29 | 首轮 harness 研究（Pi/Hermes/dsh/OpenClaw/Alma/Codex/Claude Code） | 形成 18 条经验与 10 个 OpenSpec 变更 | 本目录 + `openspec/changes/2026-11-29-*` |
| 2026-12-01 | P1-3 阻塞项定向调研（Claude/Codex/Gemini/Pi/DSH/OpenAI Agents SDK/LangGraph） | 形成 HX-019 ~ HX-026、D-011 ~ D-018；确定 `ask_user` 单入口、执行期副作用绑定、暂停态生命周期、三层存储 | `docs/research/plan-ir-blocker-decisions.md`；P1-3 三件套 0/83 |

---

## 变更日志

- **v0.1（2026-11-29）**：建立经验库；18 条卡片；8 条决策；8 条拒绝/暂缓；映射 10 个 OpenSpec 变更。
- **v0.2（2026-11-29）**：D-009 将 P0-2 并入 P1-2；HX-006 改由 P1-2 第一阶段落地。
- **v0.3（2026-11-30）**：P1-2 第二阶段实施；新增 D-010（journal/恢复/幂等边界）与运维文档 `run-journal-operations.md`。
- **v0.4（2026-12-01）**：P1-3 阻塞项定向调研；新增 HX-019 ~ HX-026、D-011 ~ D-018、R-009 ~ R-015；P1-3 三件套更新为 0/83。
- **v0.5（2026-12-02）**：视频 API 原生音频调研；新增 D-019（保留 TTS，原生音频暂作后续可选能力）与 R-016；调研来源为国内平台官方文档，真实调用未验证。
- **v0.6（2026-12-02）**：用户拍板 TTS 可选；新增 D-020（`tts_enabled` 开关、缺省开、缺声线/模型不阻塞、静音合成），取代 D-019 的“必需”结论。
- **v0.7（2026-12-05）**：新增 D-021（fresh-eyes spec 审查流程固化到 `docs/engineering/spec-review-process.md` 与 SPEC-005 提示）。
- **v0.8（2026-12-06）**：新增 D-022（模糊需求先质询后立项，CLAUDE.md 新增 R0；同日归档 harness P0-1/P1-1/P1-2/change-set 四变更并同步主计划）。
- **v0.9（2026-12-06）**：新增 D-030（能力优先路由，拒绝按供应商/厂商拆分）与 D-031（协议优先适配器与参数契约，拒绝逐模型硬编码）；由 `2026-12-03-backend-provider-model-capability` 实施引出。
- **v0.10（2026-12-07）**：新增 D-032（MVP 重评方向：立项 `2026-12-07-backend-shortplay-agent-mvp`，冻结其余全部 12 个 active change，处置判据=成片贡献导向）与 D-033（MVP 豁免 R1，用户授权，仅限本 change）。
- **v0.11（2026-12-07）**：新增 D-034（五类协议家族：协议=API 家族、与 `model_type` 正交；OpenAI 兼容一协议服务四类能力，旧按能力协议名降为别名；取代 D-031 的按能力拆协议部分）。
