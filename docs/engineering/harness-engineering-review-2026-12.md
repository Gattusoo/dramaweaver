# Harness Engineering 最佳实践与项目对照（2026-12-05）

> 目的：把外部成熟的 harness engineering 实践，与当前仓库的规则 / skill / 门禁 / 索引 / 记忆 / 台账体系对照，
> 找出**可借鉴项、已具备项、缺口、以及不应照搬项**。
> 方法：只读官方文档与工程博客；只提炼机制，不照搬产品形态。
> 结论先说：当前体系在“规则、门禁、渐进披露”上已接近最佳实践；主要缺口在
> **执行强制（hooks）、独立审查（subagents）、会话启动/交接（bootstrap/progress）、文档与指令的机械校验**。
> 2026-12-05 第二轮补充：加入 AGENTS.md / OpenAI Codex、GitHub Spec Kit、12-Factor Agents、
> Claude Code memory / skills / subagents、Anthropic 多智能体研究等来源，并在 §4.1 给出逐项落地建议。

## 0. 一句话结论

本项目已经具备“harness engineering”的骨架：`CLAUDE.md`（121 行）+ `quality_gate.py` + `backend-change-quality-gate` skill（主文件 101 行 + 5 个 references）+ OpenSpec 契约 + `repo-index` + 文档地图。下一步不应继续加规则，而应把**已写下的规则变成可执行的门禁**，并补上**独立审查**与**会话启动/交接**两个缺口。

## 1. 范围与定义

Harness engineering 指围绕 agent 的环境与反馈回路，而不只是提示词：

- **指令层**：CLAUDE.md / `.claude/rules/` / AGENTS.md
- **能力层**：skills、tools、MCP、subagents
- **验证层**：测试、linters、quality gate、hooks
- **上下文层**：渐进披露、compaction、memory、文档索引
- **可观测层**：日志、trace、指标、验证台账
- **协作层**：单 change 单 commit、独立审查、worktree 隔离

本报告只讨论**开发期 harness**（帮助 agent 在本仓库正确迭代）；不讨论产品运行时 harness（assistant runner / 队列 / 事件流），后者已有 `docs/harness/` 经验库。

## 2. 外部实践摘要

### 2.1 OpenAI：Harness Engineering

来源：OpenAI 工程博客（三工程师、约百万行代码、约 1500 个 PR 的实践）。

核心结论：

- **仓库是唯一事实源**：设计记录、执行计划、产品规格、架构、质量与安全指引都进版本库；聊天、外部文档、人脑里的信息对 agent 不可见。
- **顶层指令是地图，不是手册**：`AGENTS.md` 保持约 100 行；深层内容放 `docs/`，由 agent 按指针读取。
- **机械规则优于口头规则**：用 linter/结构测试强制边界、依赖方向、结构化日志、命名、文件大小；lint 错误附带修复指引。
- **自审 + 跨 agent 审查**：Codex 审自己的改动，再请求本地/云端其他 agent 审查，循环到通过。
- **可观测性是 harness 的一部分**：每个 worktree 独立 telemetry（logs/metrics/traces），用可度量目标（启动 <800ms、关键路径 span <2s）驱动修复。
- **持续清理**：后台 agent 找漂移、刷新质量分、提窄重构；人类负责优先级和验收标准。
- **失败归因**：agent 失败先当作“缺工具、缺文档、缺 guardrail”，让 agent 写修正，而不是只改提示词。

### 2.2 Anthropic：Effective Harnesses for Long-Running Agents

来源：Anthropic 工程博客。

核心结论：

- **两个角色**：initializer agent 首次搭脚手架；coding agent 后续每个 session 从干净上下文继续。
- **四个外部化状态工件**：`init.sh`（启动环境）、`claude-progress.txt`（进度/阻塞/下一步）、结构化 feature list（JSON，初始全失败，只允许改 pass 状态）、git history。
- **每个 session 固定动作**：读 progress/feature list/git → 跑 `init.sh` 做冒烟 → 只做一个最高优先级未完成项 → 端到端验证 → 标记通过 → 描述性 commit + 更新 progress。
- **失败模式**：想一次做完、提前宣布完成、把 bug 留给下个 session、没验证就标记完成、每次重新学习怎么启动。
- **关键原则**：把“完成了吗”从主观判断变成对 feature list + 端到端检查的机械核对。

### 2.3 Anthropic：Context Engineering

来源：Anthropic 工程博客（Effective context engineering for AI agents）。

核心结论：

- 上下文是**稀缺注意力预算**；更多 token 可能降低召回（context rot），目标是“最小的高信号 token 集合”。
- **渐进披露**：保留轻量引用（路径、查询、链接），需要时再加载细节。
- **笔记**：让 agent 把进度、决策、依赖写到上下文之外，之后重新加载。
- **压缩**：保留架构决策、未解决 bug、实现细节；丢弃冗余工具输出。
- **子代理**：有界任务交给干净上下文的 subagent，返回 1k–2k token 的蒸馏结果。
- **工具**：最小、不重叠、描述清晰、返回高信号、错误可操作。

### 2.4 Anthropic：Building Effective Agents / Writing Tools for Agents

- **从最简单方案开始**：单次 LLM 调用 + 检索/工具/记忆往往够用；只有评估证明收益时才加多步系统。
- **工作流 vs agent**：可预测任务用固定工作流；开放任务才让模型决定步骤。
- **常见模式**：prompt chaining、routing、parallelization、orchestrator-workers、evaluator-optimizer。
- **工具设计**：像设计用户产品；命名清晰、描述完整、token 高效、错误信息给出修正方法；用真实任务做 eval，避免工具膨胀和重叠。
- **guardrails**：人类检查点、停止条件、迭代上限；安全敏感场景用独立筛查调用。

### 2.5 Claude Code 官方最佳实践

- **CLAUDE.md 保持短**：只写 Claude 无法从代码推断的内容——精确的测试/类型检查/单测命令、容易误用的旧模式、团队决策、已经纠正过两次的事情；目标 <200 行。
- **按路径生效的规则**放 `.claude/rules/`（`paths:` frontmatter），只在处理匹配文件时加载。
- **团队流程放 skill**：skill 描述常驻、正文按需加载，比塞进 CLAUDE.md 更省上下文。
- **给 Claude 一个可运行的 pass/fail 检查**：测试、构建退出码、linter、脚本 diff、截图；要求提供证据（命令 + 输出）。
- **零例外的规则用 hooks/permission rules**，不要只写在 CLAUDE.md：`PreToolUse` 阻止危险操作、`Stop` hook 在检查未通过时阻止结束。
- **独立审查用 subagent**：fresh context 的 reviewer 不受产出推理影响；`/code-review` 是内置实现。
- **会话启动/交接**：长任务要有启动脚本、进度记录、干净提交；这些是 Anthropic long-running harness 的核心。

### 2.6 GitHub Spec Kit：Spec-driven development

- **四阶段**：Specify（问题、用户、期望结果，不先定技术）→ Plan（栈、架构、约束、合规、性能）→ Tasks（小而可独立验证）→ Implement（逐任务或并行，每阶段有人的检查点）。
- **规格、技术计划、任务清单是权威参考**；需求变化先更新规格，再重新生成计划与任务，避免 agent 在未对齐的假设上继续实现。
- **适用与成本**：适合新功能、存量系统改造；前期规格与评审会增加流程开销，Markdown 规格多了以后需要索引与归档管理。
- **对本项目**：OpenSpec 的 `proposal / design / specs / tasks` 是同一思想的项目化实现；不要另引入 Spec Kit，避免双轨。

### 2.7 12-Factor Agents

- **核心立场**：可靠的生产级 agent 主要是“普通软件 + 在明确节点调用 LLM”，而不是把控制权交给开放式“prompt + tools”循环。
- **12 个因子**：自然语言转工具调用、自己拥有 prompt、自己拥有上下文窗口、工具即结构化输出、统一执行状态与业务状态、launch/pause/resume API、人机接触也用工具调用、自己拥有控制流、把错误压缩进上下文、小而专注的 agent、多入口触发、把 agent 做成无状态 reducer。
- **对本项目**：产品侧 assistant runtime（RunSpec、审批、事件日志、恢复）已接近这些原则；开发期 harness 只需坚持“自己拥有 prompt / context / control flow”，不引入第三方 agent 框架。

### 2.8 AGENTS.md 与 OpenAI Codex harness

- **AGENTS.md 是“给 agent 的 README”**：根目录放一份，monorepo 可在子目录放嵌套文件；离被编辑文件最近的 AGENTS.md 优先，直接的用户指令优先。
- **应包含**：项目概览与架构、安装/启动/构建/测试命令、代码风格与实现模式、测试与 CI 指引、安全约束、commit/PR 规范、发布/部署步骤。
- **Codex harness 的机制**：每个任务在隔离云沙箱中运行，默认断网，仓库内的 AGENTS.md 提供导航与命令，产出带文件/终端日志引用，必须留下干净 commit，最终仍需人工审查。
- **对本项目**：`CLAUDE.md` + `docs/engineering/repo-index.md` 已承担同样职责，无需再建 AGENTS.md 双入口；若未来接入 Codex 等其他 agent，再生成一份指向 `CLAUDE.md` 的薄 AGENTS.md。

### 2.9 Anthropic 多智能体研究系统

- **orchestrator-worker**：主 agent 保存计划并分派有界子任务，3–5 个 worker 并行，各自独立上下文，只回传压缩后的发现；主 agent 负责综合与决定是否继续。
- **成本**：普通 agent 约为聊天 4 倍 token，多智能体约为 15 倍；只适合高价值、可并行的广度研究，**不适合大多数编码任务**（编码需要共享上下文、紧密耦合）。
- **评估**：从约 20 条真实任务开始；同时评估结果与过程是否合理；LLM-as-judge + 人工抽查；对改变持久状态的任务用“end-state evaluation”。
- **对本项目**：`spec-reviewer` 作为单一职责的 fresh-context subagent 足够；代码实现保持单主 agent，只有代码库探索/外部研究有明显并行收益时才拆 worker。

### 2.10 Claude Code memory / skills / subagents 机制补充

- **CLAUDE.md**：每次会话加载，只写“代码里看不出来”的命令、约定、坑；目标 <200 行。`/doctor prompt-audit` 可检查过时/矛盾指令。
- **`.claude/rules/`**：按 `paths:` frontmatter 只在处理匹配文件时加载，适合子系统专属约束；不要把所有规则都迁过去。
- **Skills**：描述常驻、正文按需加载、references 再次按需加载；SKILL.md 建议 <500 行（本项目自定 ≤120），重复流程放 skill 而不是 CLAUDE.md。
- **Subagents**：独立上下文、工具受限、返回摘要；适合隔离高噪声输出、并行研究、独立审查。Claude Code 文档明确提醒：subagent 不适合“为了让答案更好”而委派，每个 subagent 都有 token 成本。
- **Hooks / permissions**：零例外规则用 `PreToolUse` / `Stop` hook 或 deny 规则；Stop hook 退出码 2 会把检查输出回传给 agent，阻止其结束。
- **上下文管理**：不相关任务之间 `/clear`；长任务用 `/compact` 保留决策与未解决 bug；并行独立工作用 worktree 隔离。

## 3. 对照矩阵：本项目现状

图例：✅ 已具备　◐ 部分具备　❌ 缺口　⛔ 不建议照搬

| # | 实践 | 本项目现状 | 判断 | 建议 |
|---|---|---|---|---|
| 1 | 仓库是唯一事实源 | OpenSpec + `docs/README.md` + `repo-index` + `decision-log` + `verification-ledger`；但 spec-review 流程主要留在 memory/change 注记 | ◐ | 把 `spec-review-process` 落成 `docs/engineering/` 正式文档，并在 `decision-log` 记 D-xxx |
| 2 | 顶层指令短小（<200 行） | `CLAUDE.md` 现为**技术栈/架构约定 + 验证命令 + 仓库边界 + 硬约束 + 入口地图**（约 81 行）；行为规则的执行清单归 skill `references/`，子系统专属规则归 `.claude/rules/`；维护约定见文件 §6 | ✅ | 保持；把行数预算纳入机械检查 |
| 3 | 顶层指令是地图，深层内容按指针加载 | `docs/README.md` + 文档章节索引 + skill references | ✅ | 保持；新增文档必须登记到 docs map |
| 4 | 团队流程放 skill | `backend-change-quality-gate` 101 行 + 5 个 references，按条件加载 | ✅ | 保持；spec 审查流程也可做成 skill/agent |
| 5 | 路径专属规则用 `.claude/rules/` | 无 `.claude/rules/`；所有规则在 CLAUDE.md | ❌ | 当出现“只对某子系统生效”的规则时（如 AI Gateway 协议、billing），再迁入；不要为迁移而迁移 |
| 6 | 可运行的 pass/fail 检查 | `quality_gate.py`、`manage.py test apps`、不变量测试、`openspec validate` | ✅ | 保持；在 Gate 报告中要求命令 + 输出证据 |
| 7 | 零例外规则用 hooks/permission rules | 无 `.claude/settings.json`、无 hooks；规则全靠模型遵守 | ❌ | P0：加最小 hooks（见 §4），不要把所有规则都做成 hook |
| 8 | 独立审查（fresh-eyes/subagent） | R1 要求 fresh-eyes，SPEC-005 检查证据；但没有标准 subagent 定义 | ◐ | P0：新增只读 `spec-reviewer`/`code-reviewer` agent，固定评审提示词与输出格式 |
| 9 | 结构化 feature list / 完成清单 | OpenSpec `tasks.md` + spec Scenario 已是 feature list；`quality_gate` 检查完成度 | ✅ | 不引入第二份 JSON feature list（避免双事实源） |
| 10 | `init.sh` + 进度日志 + 会话启动冒烟 | 无 bootstrap 脚本；会话启动靠读 CLAUDE.md/索引 | ❌ | P0：新增 `scripts/harness_bootstrap.py`：打印分支/工作区/active changes/待验证项，跑快速检查 |
| 11 | 每 session 只做一个 feature + 结束提交 | OpenSpec tasks 粒度与 R2 提交纪律已有，但 R2 只管提交粒度、不管「同时实施几个 change」；RC-9 横向铺开与波 2 跨模块修复正是 WIP>1 事故 | ◐→✅ | 2026-12-06 已补：R2 扩写 WIP=1（同时实施只一个，D-025）；归档命令接 `--require-complete`（tasks 未全勾即 error） |
| 12 | 可观测性（logs/metrics/traces/质量分） | 产品有 `run_journal`/`trace`/成本；开发期只有 `quality_gate` 输出，无趋势记录 | ◐ | P1：增加 `docs/engineering/harness-metrics.md` 或脚本记录 gate error/warning、测试时长、返工次数 |
| 13 | 持续清理/漂移检测 agent | 有维护约定与 `/doctor prompt-audit`，无定期任务 | ◐ | P2：用 `/loop` 或定时 agent 每周跑文档/索引/验证台账审计 |
| 14 | 工具设计（产品 assistant） | `assistant/tools.py`、`tool_manifest.py`、`policy.py`、`assistant/evaluation.py` 已有 | ◐ | P1：按“命名/描述/token/错误信息”审计一轮工具，补真实任务 eval |
| 15 | worktree 隔离 / 并行 agent | 单工作区；Claude Code 支持 `EnterWorktree` | ◐ | P1：并行 change 时用 worktree；单 change 不必 |
| 16 | 自审 + 跨 agent 审查 | R1 fresh-eyes + `/code-review` 可用；无固定 reviewer agent | ◐ | P0 与 #8 合并；code review 用 fresh subagent |

### 3.1 第二轮补充对照（2026-12-05）

| # | 实践 | 本项目现状 | 判断 | 建议 |
|---|---|---|---|---|
| 17 | AGENTS.md 分层指令，最近文件优先 | 仅有 `CLAUDE.md`；单仓库单根目录；`repo-index` 提供深层导航 | ✅ 等价 | 不新增 AGENTS.md，避免双入口；接其他 agent 时再做薄适配 |
| 18 | Spec-driven 四阶段 + 人工检查点 | OpenSpec `proposal → design → specs → tasks → implement → archive` | ✅ | 保持；需求变化先改 delta，不直接改代码定义契约 |
| 19 | 12-Factor：own prompt / context / control flow | 产品 assistant runtime 自研；开发流程规则在 CLAUDE.md + skill | ✅ | 不引入第三方 agent 框架；继续用显式状态与事件 |
| 20 | 长任务进度外置（progress file） | `harness_bootstrap.py` 可重建状态；OpenSpec tasks + git log 承担进度 | ◐ | 不新增第二事实源；如需要只加 `docs/harness/session-notes.md`（可选） |
| 21 | 独立审查 subagent | `spec-reviewer` 已有；代码 diff 用 `/code-review` | ◐ | 保持一个 reviewer 即可，不重复造 code-reviewer |
| 22 | 架构边界机械检查 | `test_engineering_invariants.py` 已查 flag/包发现/openspec 路径；无跨 app 导入边界检查 | ◐ | P1：用 AST 增加“允许依赖方向 + 禁止私有跨 app 导入”测试 |
| 23 | 工具/子系统的真实任务 eval | `assistant/evaluation.py` 记录任务指标；无固定 20 条 eval 任务集 | ◐ | P1：建小型真实任务集，改工具/提示词前后对比 |
| 24 | 开发期可观测性与趋势 | `quality_gate.py` 有单次输出；无历史趋势记录 | ❌ | P1：`scripts/harness_metrics.py` 记录 error/warning/耗时/测试数 |
| 25 | 连续清理/漂移检测 | 无定时任务 | ❌ | P2：每周跑 `harness_audit.py` + 文档链接 + 验证台账到期提醒 |
| 26 | 并行工作 use worktree | 当前单工作区 | ◐ | P2：多个独立 change 并行时用 worktree；单 change 不必 |
| 27 | 全自动自合并 / 跳过人工审查 | 不适用 | ⛔ | 保持人工归档与合并 |
| 28 | 为每个 worktree 建 telemetry 栈 | 不适用 | ⛔ | 不引入；产品侧已有 run_journal/trace |
| 29 | 防提前宣告：外部化终止判定 + 三层校验 + 可操作错误反馈 | R3/R8.5/R10 三态 + 合取门禁（`--runtime` 全层任一 error 即失败）+ gate 消息带修复指导 + metrics evidence（D-026/027）；「临时资源清理」信号无事故证据不加 | ✅ | 保持；归档 metrics record 建议带 `--run-tests`（D-027） |
| 30 | 跑通完整流程才算真正验证（架构边界先行 + e2e 层 + 审查反馈提升） | `CROSS_APP_RULES` 机械执行 + e2e 套件（dual_mode/creator_flow_smoke）+ 三要素消息；审查→检查升格通道 2026-12-06 成文（D-028，pitfalls 两级处置） | ✅ | 保持；月度复盘统计升格条数 |
| 31 | 可观测性（信号采集/冲刺合同/评分/OTel） | 信号=metrics 脚本采集（D-026/027）+ bootstrap 环境节；冲刺合同=四件套（Non-goals 13/13）+ validate --strict + fresh-eyes，强于自由格式合同；评分=三态+metrics 计数（R-010 拒主观等级）；OTel=R-011 拒（jsonl 已结构化，无 Jaeger 诉求） | ✅/⛔ | 保持；无新落地 |
| 32 | 会话结束交接（清洁状态/双模式清理/质量文档/定期简化/幂等/高吞吐合并） | 清洁状态=Stop hook 机械实例（audit error→exit 2）+ R3/R8.5；双模式=每轮 audit+R2 提交 / 月度复盘六问；质量文档=inventory+ledger+metrics 已承担（拒双源）；定期简化=复盘六问含防膨胀（拒禁用实验：无基准集）；幂等=脚本 check=False 天然幂等；高吞吐=前提不成立（单人+R8 冲突，D-029） | ✅/⛔ | 保持；无新落地 |

## 4. 建议路线图（按投入产出排序）

> 状态（2026-12-05）：P0 第 1–4 项已实施（`harness_bootstrap.py`、`spec-reviewer` agent、`harness_audit.py`、`.claude/settings.json` + `claude_guard.py` hooks）；P1 第 5–9 项已实施（`spec-review-process.md`、`.claude/rules/`、跨 app 依赖测试、`harness_metrics.py`、assistant 工具 eval）。

### P0：低成本、直接补缺口（建议本周）

1. **`scripts/harness_bootstrap.py`（会话启动）**
   - 输出：当前分支、工作区变更、active changes 及 tasks 完成度、`verification-ledger` 中临近截止的未验证项、最近一次 quality_gate 结果。
   - `--check`：跑 `python manage.py check` 与 `python scripts/quality_gate.py`（静态）。
   - 对应 Anthropic 的 `init.sh` + 会话启动冒烟，减少每次重新摸索状态。

2. **`.claude/agents/spec-reviewer.md`（只读、fresh-eyes）**
   - frontmatter：只读工具（Read/Grep/Glob），不继承作者上下文。
   - 提示词：读 change 四件套，用 fail-closed 覆盖矩阵核对字段/错误码/端点，输出 blocking/non-blocking 清单。
   - 与 R1、SPEC-005 配套；`/code-review` 继续用于代码 diff。

3. **`scripts/harness_audit.py`（指令与文档卫生）**
   - 检查：`CLAUDE.md` ≤150 行、`SKILL.md` ≤120 行、单个 reference ≤80 行；`docs/README.md` 链接存在；decision-log 索引数量 == D 标题数量；README 卡片索引数量 == HX 卡片数量；inventory HEAD 与当前 HEAD 是否一致。
   - 先作为独立脚本（不修改 `quality_gate.py`，避免与当前未提交的 SPEC-005 改动混在一起）；稳定后再接 `quality_gate.py --docs`。

4. **最小 `.claude/settings.json` hooks**
   - `PreToolUse`：阻止读取 `.env` / `.env.*`（放行 `.env.example` / `.sample` / `.template`），实现于 `scripts/claude_guard.py`。
   - `Stop`：运行 `scripts/harness_audit.py`，有 error 则 exit 2 阻止结束。
   - 注意：hook 只用于零例外规则；不要在 hook 里跑全量测试（太慢）。

### P1：一到两周（2026-12-05 已实施）

5. **`docs/engineering/spec-review-process.md` + `decision-log` D-021**：把 fresh-eyes 流程、fail-closed 覆盖矩阵、证据格式固化到仓库，避免只存在于 memory。
6. **`.claude/rules/` 路径规则**：为 AI Gateway（`apps/ai_gateway/**`）与 billing（`apps/billing/**`）各建一条，只放该子系统特有约束；其余规则留在 CLAUDE.md/skill。
7. **架构边界机械检查**：在 `apps/core/system/tests/test_engineering_invariants.py` 增加跨 app 导入检查，按 `repo-index` 的依赖方向拒绝私有跨 app 导入（例如 creation 直连 ai_gateway 内部实现）。
8. **harness 指标**：记录 `quality_gate` error/warning 数、全量测试时长、flaky 次数、fresh-eyes blocking 数、返工标记；每月复盘一次。
9. **产品 assistant 工具审计**：按 Anthropic “Writing tools for agents” 检查工具命名/描述/返回体/错误信息，补约 20 条真实任务 eval（先小后大）；已落地 `apps/creation/assistant/tool_eval.py`、`eval_assistant_tools` 与 `docs/engineering/assistant-tool-eval.md`。

### P2：可选

10. **持续清理循环**：用 `/loop` 或定时 agent 每周跑 `harness_audit.py` + 文档链接检查 + 验证台账到期提醒。
11. **worktree 并行**：多个独立 change 并行时使用 `EnterWorktree` 或 `claude -w`，每个 worktree 跑自己的测试；单 change 不引入。
12. **会话进度外置（可选）**：若长任务跨越多次会话，可增加 `docs/harness/session-notes.md`；默认不建，避免与 OpenSpec tasks 形成第二事实源。

### 4.1 逐项落地清单

| 优先级 | 建议 | 落地位置 | 验收信号 |
|---|---|---|---|
| P1 | 固化 spec-review 流程 | `docs/engineering/spec-review-process.md`、`docs/harness/decision-log.md` D-021 | 每个 change 定稿有覆盖矩阵与 fresh-eyes 记录；`quality_gate.py` SPEC-005 PASS |
| P1 | 子系统路径规则 | `.claude/rules/ai-gateway.md`、`.claude/rules/billing.md` | 只在匹配文件时加载；`harness_audit.py` 0 error |
| P1 | 架构边界机械检查 | `apps/core/system/tests/test_engineering_invariants.py` | 非法跨 app 导入让全量测试红灯；合法导入全绿 |
| P1 | harness 趋势指标 | `scripts/harness_metrics.py` + `docs/engineering/harness-metrics.md` | 每次 gate/test 追加时间、耗时、error/warning；月度可比较 |
| P1 | assistant 工具 eval | `apps/creation/assistant/tool_eval.py`、`eval_assistant_tools`、`docs/engineering/assistant-tool-eval.md` | 24 条真实任务可重复运行；改工具前后有对比结果 |
| P2 | 定期清理循环 | `/loop` 或定时任务 | 每周 `harness_audit.py`、文档链接、台账到期项均有输出 |
| P2 | 并行 worktree | `.worktreeinclude` + `EnterWorktree` / `claude -w` | 多个独立 change 不互相污染；各自测试通过 |
| P2 | 会话进度外置 | `docs/harness/session-notes.md`（可选） | `harness_bootstrap.py` 能恢复状态；不与 OpenSpec tasks 冲突 |

> 2026-12-05：以上 P1 行均已落地；P2 待定。

## 5. 不建议照搬的内容

| 实践 | 不采纳原因 |
|---|---|
| `feature_list.json` 与 OpenSpec tasks 双轨 | 会形成第二事实源；OpenSpec tasks + spec Scenario 已承担该职责 |
| 全自动自合并 / 跳过人工审查 | 本项目是单人/小团队 + 本地优先，归档门禁和人工判断仍必要；OpenAI 的前提是 agent 吞吐远大于人力 |
| 每个 worktree 一套 telemetry 栈 | 后端本地项目无 UI/浏览器自动化需求，成本高于收益；产品侧已有 run_journal/trace |
| 把所有规则都做成 hook | hook 只适合零例外规则；大量 hook 会让正常开发寸步难行 |
| 为了“多 agent”而多 agent | Anthropic 明确说从最简单方案开始；当前 skill + subagent reviewer 足够 |
| 同时维护 AGENTS.md 与 CLAUDE.md 双入口 | 当前只有 Claude Code；双入口会漂移；接入其他 agent 时再做薄适配 |
| 引入 Spec Kit 与 OpenSpec 双轨 | 两者职责同构，会形成第二事实源 |
| 把 subagent 当作“更好答案”的万能工具 | Claude Code 文档明确：subagent 适合隔离噪声/并行/独立审查，不是提升单任务答案质量 |
| 把 CLAUDE.md 写成架构文档 | 代码结构应由 `repo-index` + 代码本身回答；CLAUDE.md 只留不可推断的命令/约定/坑 |

## 6. 衡量是否变好

| 指标 | 目标 |
|---|---|
| `CLAUDE.md` 行数 | ≤150（当前约 81，技术栈/命令/硬约束 + 地图；行为清单归 skill） |
| `SKILL.md` 行数 | ≤120（当前 101） |
| quality_gate error | 0；warning 逐条确认 |
| fresh-eyes 审查 | 每个 spec 定稿前有记录；blocking 发现数可追踪 |
| 返工变更占比 | 低于 2026-11 的 39.6%，按月统计 |
| 会话启动成本 | `harness_bootstrap.py` 输出 ≤50 行；不依赖回忆 |
| 文档漂移 | `harness_audit.py` 0 error |
| assistant 工具选择 | exact_rate 先看趋势，目标 ≥0.8 且 forbidden=0（观察，不作硬门禁） |

## 7. 复访触发

- 连续 2 个 change 出现同类返工 → 更新本报告与 `decision-log`；
- `CLAUDE.md` 超过 150 行或 `SKILL.md` 超过 120 行 → 先删减再新增；
- 新增子系统（新 app/新协议）→ 评估是否需要 `.claude/rules/` 路径规则；
- 团队规模变化（>1 人并行）→ 评估 worktree 与 subagent 分工。

## Sources

- [OpenAI: Harness engineering](https://openai.com/index/harness-engineering/)
- [Anthropic: Effective harnesses for long-running agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)
- [Anthropic: Effective context engineering for AI agents](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)
- [Anthropic: Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)
- [Anthropic: Writing tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents)
- [Anthropic: Multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system)
- [Claude Code: Best practices](https://code.claude.com/docs/en/best-practices)
- [Claude Code: How Claude remembers your project](https://code.claude.com/docs/en/memory)
- [Claude Code: Skills](https://code.claude.com/docs/en/skills)
- [Claude Code: Subagents](https://code.claude.com/docs/en/sub-agents)
- [Claude Code: Settings files](https://code.claude.com/docs/en/settings)
- [AGENTS.md](https://agents.md/)
- [GitHub: Spec-driven development with Spec Kit](https://blog.github.com/ai-and-ml/generative-ai/spec-driven-development-with-ai-get-started-with-a-new-open-source-toolkit/)
- [12-Factor Agents](https://github.com/humanlayer/12-factor-agents)
- [OpenAI: Introducing Codex](https://openai.com/index/introducing-codex/)
