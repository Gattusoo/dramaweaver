# 全周期返工复盘：Bug、返工、回滚与重复修改（2026-10-12 ~ 2026-12-01）

> 范围：仓库可取证的全生命周期。最早工件为 2026-10-12（`.idea`）和 2026-10-13（`openspec/`、`.agents/`），首个归档变更为 2026-10-31；**2026-08 ~ 09 在仓库内没有任何记录，不能纳入统计**。因此“最近四个月”只能覆盖到有实证的约 7 周；本文不虚构 8–9 月事件。
> 数据源：`openspec/changes/archive/` 55 个归档变更、proposal/design/tasks、`docs/harness/`、会话记忆、测试日志、git 记录、`backup/2026-11-01/src.zip` 与 `_migrate/` 迁移工件
> 口径说明：本文最初是 2026-11 复盘，现扩展为全周期；11 月子口径保留用于对比。“缺陷数”按各 proposal 自述条目合计，存在跨变更重叠，**不用于精确求和**；用于识别模式与优先级。

---

## 阅读指引

| 你想知道 | 读 |
|---|---|
| 结论与关键数字 | §0 一页结论 |
| 数据是否可信 | §1 数据口径与限制 |
| 返工发生的时间线 | §2 全周期时间线与返工波次 |
| 某类缺陷的定义 | §3 缺陷/返工分类 |
| 根因（RC-1 ~ RC-10） | §4 根因分析 |
| 回滚与重复修改 | §5 专项 |
| 哪些做法不要推翻 | §6 |
| 已落地的预防体系 | §7 |
| 30 天计划 / 度量 | §8 / §9 |
| 具体返工事件 | §10 附录 |
| 何时重审本文 | §11 复访触发 |

---

## 0. 一页结论

1. **返工不是“项目做久了才变复杂”，而是初始交付后第 1 天就出现的结构性反馈。**
   全周期 55 个归档变更中，**20 个是修复/补洞/返工**（36.4%；其中 11 月子口径 19/48 = 39.6%）；按文档自述合计约 **80 项**缺陷/缺口（分簇计数存在重叠，不用于求和；另有 2 处同日测试语义返工），其中至少 6 项会造成 500 或能力静默失效。初始 11 个功能变更在 10-31 / 11-01 归档，**11-02 一天内就出现 7 个 fix 变更**，覆盖 AI 网关、流水线、分发、权限、媒体和 spec；其中字幕修复当天又被第二个修复变更修了 4 处。**全周期 36.4% 与 11 月 39.6% 接近，说明返工没有随项目成熟自然下降；它是流程属性，不是早期学习曲线。**
2. **“最近四个月”只有约 7 周可取证。**
   仓库最早工件是 2026-10-12/13，首个归档变更是 10-31；2026-08 ~ 09 没有任何代码、提交或 OpenSpec 记录。本文因此覆盖 **2026-10-12 ~ 2026-12-01**，不会把 8–9 月写成“无返工”或虚构事件；也不能用本期基线去证明更早阶段的趋势。
3. **返工集中在 5 类、10 个根因**：权限/租户隔离、接线漂移（字段/开关/错误码/文档）、状态机生命周期、测试形状失真、归档/规格流程；根因从 RC-1 到 RC-10。前 3 类都**已经复发 2–3 次**，且第一次复发都发生在 11-02 前后。
4. **“测试全绿”不是可靠信号。**
   83 个测试文件、最近记录约 1960 个测试方法；但全量首次真正全绿是 **2026-11-21**（1569 用例，1090s）。更早的“全量通过”曾因 `dvadmin/system/__init__.py` 缺失而让 `unittest discover` 静默漏掉 9 个 system 测试；结构性迁移时还留下了“301 个测试”的搬迁日志与当前规模之间 6 倍以上的发现口径差。Phase 1 的 15 项缺陷中，多数是“测试只覆盖了自己构造的形状”。
5. **回滚能力被高估。**
   git 只有 6 个 commit；11-24 的 initial commit 含 314 文件/67,676 行；10-31 ~ 11-23 的 **50 个归档变更**在首个 commit 之前就已经完成。`openspec/` 与 `.agents/` 被 `.gitignore` 排除（`git ls-files` 为 0）。没有一次 `git revert`，真正的整体回退点是 `backup/2026-11-01/src.zip` + db/media，而不是 git；回滚主要靠“开关默认关闭”，但至少 3 次开关接线缺陷让这个杠杆部分失效。
6. **修复本身会引入回归。**
   11-02 `fix-subtitle-dispatch` 当天又被 `fix-subtitle-review-findings` 修了 4 个真实缺陷；Phase 0 修复 4.4 引入的会话树快照判断回归，在 Phase 1 专项审查中才被发现。没有“修复后同类扫描 + 全量回归”的硬门禁，返工会以“修一个、坏一个”的形式继续。
7. **可以自动化的部分比想象中多。**
   本次已落地：项目规则 `CLAUDE.md`、门禁脚本 `scripts/quality_gate.py`、不变量测试 `apps/core/system/tests/test_engineering_invariants.py`（含新增的包发现检查）、Skill `.claude/skills/backend-change-quality-gate/SKILL.md`。

---

## 1. 数据口径与限制

### 1.1 为什么不能只看 git

- **仓库不是从 2026-08 开始的**：最早文件 mtime 为 2026-10-12（`.idea`），`openspec/`、`.agents/` 为 10-13；首个归档变更为 10-31。8–9 月没有任何可取证记录，本文不纳入。
- **规划期与交付期是分开的**：6 个 10-31 变更的 `.openspec.yaml` mtime 为 10-13，第 7 个（`video-composition-enhancements`）为 10-31；7 个均在 10-31 归档，11-01 再归档 4 个。`backup/2026-11-01/src.zip` 是迁移前快照（202 个条目，`shortplay/` 70 个 `.py`、`openspec/` 122 个文件）。
- **首个 commit 之前已完成 50 个变更**：2026-11-24 的历史被压缩为 `Initial commit: DramaWeaver backend`（314 文件、67,676 行）。10-31 ~ 11-23 的 50 个归档变更没有独立 commit 历史。
- 当前全仓只有 6 个 commit：
  - `e276628` initial（11-24，314 文件）
  - `5b85ecb` 整合权限框架（11-24，111 文件但仅 +163/−165）
  - `818d61e` 前端验收缺口（11-25，18 文件 +1581/−36）
  - `065717c` compact 权限（11-29，4 文件 +113）
  - `1c2d47a` harness 事件日志/审批（11-30，42 文件 +8665/−110）
  - `43dbfb7` 同日测试修正（11-30，2 文件 +27/−2）
- `openspec/` 与 `.agents/` 在 `.gitignore` 中（`git ls-files openspec .agents` 为 0）。也就是说，**规划事实源、变更记录、agent skill 都没有进版本库**。更讽刺的是，自称“跑完即删”的 `_migrate/migrate.py`、`_migrate/migrate_tests.py` 反而被 initial commit 收进了版本库。这直接导致：
  - 无法用 `git log`/`git bisect` 定位返工引入点；
  - 无法用 `git revert` 做变更级回滚；
  - 复盘只能依赖文档自述、测试日志与备份 zip，缺陷数存在乐观偏差。
- **全周期唯一的整体回退点**是 `backup/2026-11-01/`（`src.zip` + `db.sqlite3` + `media/`），不是 git tag。它覆盖了 restructure 之前的状态，但不能按单个 change 回滚。

### 1.2 因此本文的统计方式

- **变更数**：`openspec/changes/archive/` 下全部 55 个目录；11 月子口径为 48 个（不含 10-31 的 7 个）。
- **返工变更**：标题/Why 明确为 fix、remediation、wiring、consumption-gaps、permission 补洞或结构性迁移的变更；全周期 20 个，11 月 19 个。
- **缺陷数**：各 proposal 的 Why/What Changes 中列出的确认项；同一缺陷被多个变更引用时可能重复。早期 11-02 的 7 个 fix 变更贡献约 15 项，已包含在约 80 项总数内。
- **测试基线**：`_migrate/test_full.log` 记录 restructure 时 301 个测试；会话记忆记录 11-14 约 769、11-21 全量 1569（1090s）、近期约 1960。本次未重跑全量，测试数沿用这些记录；静态收集口径差异列入 W1 核对。
- **时间线文件**：`backup/2026-11-01/src.zip` 的条目数用于还原迁移前形状；`_migrate/migrate.py` 的替换规则用于确认迁移是机械改写而非重写业务逻辑。

---

## 2. 全周期时间线与返工波次

| 日期 | 主要变更 | 性质 | 关键信号 |
|---|---|---|---|
| 10-12/13 | `openspec/`、`.agents/` 初始化；6 个核心变更起草 | 筹划 | 项目只有空脚手架；依赖顺序为 data-model → auth → ai-gateway → pipeline → production/distribution |
| 10-31 | data-model、auth-permissions、pipeline-engine、production-steps、distribution-subtitle、ai-gateway、video-composition-enhancements | 初始交付波 0 | 单应用 `shortplay`（models 980 行、tasks 1800 行、views 600 行）；15 个实体、7 步流水线一次性铺开 |
| 11-01 | assistant-toolset、ffmpeg-derivatives、ffmpeg-quality、play-assistant | 初始交付波 0 | 总计 11 个功能变更；没有一条“单剧端到端 + 权限 + 计费 + 状态”的纵向切片 |
| 11-02 | **7 个 fix 变更** + restructure-dvadmin | 返工波 1 | 熔断 4xx、DNS rebinding、媒体跨剧、RBAC spec、broker 发送失败、字幕派发/审查 5 项；缺 `dvadmin/system/__init__.py` 导致 9 个测试静默漏测；字幕修复当天又被修 4 处 |
| 11-11 | harness-resilience、public-api | 功能 | 为后续 Phase 1 能力铺底 |
| 11-12 | **assistant-aux-loop-fixes、code-review-max-remediation**、play-gen-params | 返工波 2 | 3 项收尾 + 14 项 max 审查缺陷 |
| 11-14 | **phase0-max-review（14）、phase2-review（10）** + 6 个功能变更 | 返工波 2 | 数据隔离、幂等、记忆、规划、压缩、开关、依赖锁 |
| 11-15 | **phase1-max-review（15）、phase2-budget-remediation（4）** | 返工波 2 | Phase 1 首次专项深审；发现 Phase 0 修复引入的回归 |
| 11-16 | **harness-budget-wiring（3 字段）** + billing-wallet、play-membership、user-credentials | 功能 + 补洞 | “消费方读取、序列化器拒绝”第 1 次复发 |
| 11-18 | local-creative-workbench（46 任务） | 功能 | 本地优先工作台闭环 |
| 11-20 | billing-wiring、layered-memory、pipeline-awareness、realtime-events、tool-registry-sandbox | 功能 + 接线 | dispatch_gate 长期零调用后才接线；realtime 引入 ID 定宽缺陷 |
| 11-21 | agent-feedback-inspiration、tool-marketplace | 功能 | 写测试暴露 4 处生产缺陷；“flaky”实为并发真缺陷；全量首次全绿 |
| 11-22 | asset-generation-optimization、cost-optimization、trust-autonomy | 功能 | 顺手修复 11-20 引入的 SQLiteStreams ID 缺陷 |
| 11-23 | novel-film-workbench（35 任务） | 功能 | 归档后补 17 处 Purpose 占位 |
| 11-24 | **agentconfig-assistant-models-wiring** | 补洞 | “消费方读取、序列化器不接”第 3 次复发 |
| 11-25 | **compact-write-permission、billing-error-contract、member-reaccept、credentials-gaps** | 返工波 3 | 4 个变更全部由前端真实后端验收发现 |
| 11-29/30 | harness policy-approvals、event-journal、tool-manifest | 功能 + 实施 | 审批语义变更后，同日修正 2 处测试语义（`43dbfb7`） |

**波次特征**：

- **波 0（10-13 ~ 11-01）**：先规划 11 个变更，按 data-model → auth → ai-gateway → pipeline → production/distribution 的依赖顺序横向交付。每一层都有 proposal/spec/测试，但没有一条纵向切片把“创建剧 → 生成一镜 → 权限 → 计费 → 状态 → 事件 → 前端契约”串起来。**初始交付完成后的第 1 天就进入波 1**。
- **波 1（11-02）**：功能交付后由 `/code-review max` 与 spec 校验触发的安全/韧性/迁移修复。7 个 fix 变更覆盖 AI 网关、流水线、分发、权限、媒体、spec；restructure 本身又引入包发现缺陷（9 个测试漏收集）。**修复的修复**（subtitle dispatch → subtitle review findings）在同一天发生。
- **波 2（11-12 ~ 11-16）**：按 Phase 做专项 max 审查，单轮 10–15 项；修复范围大、跨模块，且开始出现“修复引入回归”。
- **波 3（11-20 ~ 11-25）**：集成/全量测试/前端真实后端验收暴露缺口；单点缺陷减少，但“最后一公里”接线问题集中。
- **波 4（11-29 ~ 11-30）**：新 harness 能力实施；语义变更导致既有测试需要同日返工。

四波的类型在变（安全/韧性 → 状态/权限 → 接线/集成 → 语义/测试），但每波仍有 7–15 项确认缺陷；**返工率没有随波次自然下降**。

---

## 3. 缺陷/返工分类

> 同一事件可能同时属于多个簇；计数用于排序，不用于求和。

| 簇 | 代表事件 | 文档确认条目（约） | 主要根因 |
|---|---|---:|---|
| **初始交付策略** | 11 个功能变更在 10-31/11-01 横向铺开；1 天后 7 个 fix；字幕派发→审查同日返工；单应用 `models.py` 980 行、`tasks.py` 1800 行、`views.py` 600 行 | 约 12 | RC-9 |
| **权限/租户隔离** | 评估跨租户泄漏；`tree/navigate` 缺写权限；`compact` 缺写权限；凭证可绑定他人供应商；配方可引用他人私有模型；媒体跨剧引用；成员重邀 500；platform 行 PATCH 400 先于 403 | 12 | RC-2 |
| **接线漂移** | `max_collab_cost`、`max_tool_attempts` 三字段、`assistant_models` 均“消费方读取、序列化器拒绝”；`service_fee_per_call` 未暴露；`SMART_CACHE_ENABLED` 与 `ENABLE_SMART_CACHE` 命名错配；ToT/Reflexion 开关未接线；402/4001/4029 错误契约 | 14 | RC-1 |
| **状态机/生命周期** | 计划步骤永不推进；停滞时钟被 note 刷新；提案合并把删除变空场景；`apply_selected` 死参数；轮次重投递改写终态；`WAITING_APPROVAL/INPUT/PLAN_APPROVAL` 需接入 `_finish/is_terminal/resume/views/expiry`；成员 removed→re-invite；start 先迁移后预检 | 10 | RC-3 |
| **测试形状/验证失真** | 压缩测试构造顶层 `tool_use_id`，生产写入 `{"blocks":[...]}`；分支摘要测试用生产从不写的条目类型；缺 `__init__.py` 导致 9 个 system 测试被静默跳过；审批语义变更后同日改测试；workspace_manifest “flaky”实为并发真缺陷 | 8 | RC-4 |
| **结构性迁移** | `shortplay` → `dvadmin/` + `apps/`（快照 70 个 `.py`、约 300 测试）；缺 `system/__init__.py` 静默漏测 9 个；`docs/API.md`/代码注释旧路径残留；一次性迁移脚本入库 | 4 | RC-10 |
| **数据/成本正确性** | 新剧提案预估 0 元；TTS 按镜头数而非秒数；`ASSISTANT_TURN` 低估约 16 倍；字幕翻译行号错位；对白变化未作废旧字幕；Asset 自动 SUPERSEDE 使 status 不可作 diff 字段 | 7 | RC-4 / RC-5 |
| **并发/幂等/韧性** | `_atomic_write` 共享 tmp 名；限流并发槽租约泄漏；熔断 `record_failure` 非原子；broker 不可用留下 PENDING 空 `celery_task_id`；SQLiteStreams ID 未定宽；轮次重投递非幂等 | 7 | RC-5 |
| **安全** | provider_test SSRF；DNS rebinding TOCTOU；`api_key_encrypted` 明文回显；凭证/配方越权；媒体跨剧 | 5 | RC-2 |
| **归档/规格流程** | `specs/billing/specs/quotas` 野目录；billing 与 credentials 归档顺序互相覆盖；11 处 Purpose 占位；一个 spec 文件只能对一个 capability；P0-2 并入 P1-2；P1-3 调研后重写为 0/83 | 6 | RC-6 |
| **跨端/环境验收** | 6 个变更由前端真实后端验收立项；Redis/Edge TTS/真实 worker kill/真实模型仍为“待用户环境验证” | 6 | RC-7 |
| **提交/历史** | 6 个 commit；initial 314 文件/67k 行；单 commit 42 文件/+8665；`openspec/`、`.agents/` 被 gitignore | 4 | RC-8 |

**集中度**：归档变更的 proposal/design 中，`serializers/agent.py` 被 7 个变更提及，`assistant/views.py` 7 个，`pipeline/dispatcher.py` 6 个，`runner.py` 5 个。这些是“高频接缝”，不是普通文件。

---

## 4. 根因分析

### RC-1 横切契约没有单一事实源

**机制**：一个能力要穿过“配置 → 序列化器 → 运行时 → API 文档 → 前端”五层。每层都有自己的白名单/默认值/命名；任何一层漏接，能力就静默失效，而且每层的单测都能通过。

**证据**：

- `max_collab_cost`：运行时读取，序列化器白名单拒绝（11-15）。
- `max_tool_attempts` / `max_total_tool_attempts` / `tool_retry_backoff_ms`：同样缺口（11-16），proposal 自己写“同构”。
- `assistant_models`：模型字段、迁移、runner 选档都已交付，序列化器 `fields` 不含它（11-24）；proposal 写“这是该模式在本仓库的第三次复发”。
- `service_fee_per_call`：`annotate_chain_with_source` 已实现并测试，消费端点未暴露（11-25）。
- `SMART_CACHE_ENABLED` vs `ENABLE_SMART_CACHE`：消费方读错名字，`getattr(..., False)` 永远为 False，开关形同不存在（11-22）。
- ToT/Reflexion 开关：声明了但无人读；竞争模式可绕过开关（11-14 phase0）。
- 402/4001/4029：渲染器无 402 映射，前端只能靠中文文案兜底（11-25）。

**为什么测试没拦住**：测试分别覆盖“运行时函数”和“序列化器”，但没有一条测试从 API 入口提交字段、再从运行时读回。每层都绿，链路是断的。

**预防**：

- 规则：任何新增字段/开关/错误码，必须同时有“写侧—读侧—消费侧”三点接线，并补一条端到端契约测试。
- 自动化：`scripts/quality_gate.py` 双向检查 flag 定义/消费/命名漂移；`test_engineering_invariants.py` 把检查变成测试。
- Skill：`backend-change-quality-gate` 的“Wiring”步骤强制逐项核对。

### RC-2 权限与租户边界靠端点手工复制

**机制**：权限不是 middleware/permission class，而是每个 `@action` 里手写 `_own()`、`can_write_play()`、`get_object()`。94 个 `@action`、47 处 `can_write_play` 调用、24 处 `get_queryset`；每新增一个写端点，就多一次“漏写/顺序错”的机会。

**证据**：

- `tree/navigate` 缺 `can_write_play` 与 `active_task`，只读成员仍可触发付费摘要（phase1 F）。
- `compact` 是唯一漏网的会话写操作：只 `_own()` + `active_task`，被降级 viewer 仍可压缩并触发付费摘要（11-25）。
- `UserProviderCredentialSerializer.validate_provider` 只校验 `visibility=custom`，不校验 `created_by`；可为他人私有供应商建凭证（11-25）。
- `AgentConfigSerializer` 不调用 `is_model_usable_for_user`，可引用他人私有模型（11-25）。
- 媒体文件只做 MEDIA_ROOT 边界检查，不校验剧归属（11-02）。
- 评估聚合不带 `?play` 时跨租户（phase0 A）。
- `AIProviderViewSet.perform_update` 行级权限在 serializer 之后，platform 行 PATCH 返回 400 而非 403（11-25）。
- 成员 removed 行保留 + `UniqueConstraint(play,user)`，重新受邀接受时 `create` 撞唯一约束 500（11-25）。
- viewer POST 子资源时，序列化器 `UniqueTogetherValidator` 先于 `perform_create` 守卫，400 抢在 403 前（工作台实施坑）。

**为什么测试没拦住**：多数测试只测“owner 正常路径”；viewer/removed/other-tenant/anonymous 的 403/404 矩阵没有逐端点覆盖。UI 已按 `canWrite` 禁用按钮，所以正常操作不暴露，只有 API 直调才暴露。

**预防**：

- 规则：校验顺序固定为 **认证 → 对象权限 → 序列化器校验 → 业务状态**；每个写端点必须有 owner/viewer/removed/other-user/anonymous 五类用例，至少覆盖 403/404。
- 自动化：门禁脚本对写 `@action` 做权限 token 审计；后续可升级为路由级权限矩阵测试。
- 设计：新端点优先用 `PlayScopedViewSet` / 统一 `require_play_write()`，不要在 action 内手写。

### RC-3 状态机是隐式的，新状态只接一半

**机制**：`TaskStatus`、`PlayStatus`、`ProposalStatus`、`MemberStatus` 等枚举没有集中分类。新增一个状态后，要分别接 `_finish`、`is_terminal`、`active_task`、`waiting_task`、`resume_run`、views、过期清扫、前端。漏一处，状态就被误判为“空闲/成功/可重派”。

**证据**：

- 计划步骤永远无法完成：写工具只能把已 `IN_PROGRESS` 的步骤置 `COMPLETED`，首个动作是 `propose_*` 的计划永不推进（phase1 C）。
- 停滞检测被 note-only 变更刷新，重试坏工具的 agent 永远不触发放弃（phase1 C）。
- 提案合并把“一方删除场景、另一方未改”合并成空场景；`apply_selected(discard_others=False)` 是死参数（phase2 B）。
- 轮次重投递只识别 RUNNING，已 SUCCESS/FAILED 的记录会被改写为 `cancelled`（phase0 A）。
- `WAITING_APPROVAL` 新增时，决策日志专门记录“只建表不接生命周期，等待态会被当成成功或可重派”（D-016）；`WAITING_INPUT`/`WAITING_PLAN_APPROVAL` 同样需要接入。
- 成员 removed 后重新受邀 500（11-25）。
- `start` 先 `DRAFT→OUTLINING` 再派发，计费闸拒绝时 Play 已迁移、无任务运行（11-25）。

**为什么测试没拦住**：测试通常只测“新增状态的一条路径”，没有遍历枚举成员并断言“每个状态在终止/等待/活跃三类中恰好归一类”。

**预防**：

- 规则：新增状态必须同时更新“状态分类表 + 生命周期消费者 + 枚举矩阵测试”。
- 自动化：建议下一步增加 `TaskStatus` 矩阵测试（本报告落地清单中的 Week 2 项）。
- 设计：等待态与终态用显式集合，不用散落的 `if status == ...`。

### RC-4 测试验证的是“实现形状”，不是“契约”

**机制**：测试用手工构造的 fixture 匹配当前代码的写入形状；一旦生产路径改变，测试仍然绿。全量套件又常被分批运行，跨套件污染和静默跳过被掩盖。

**证据**：

- `test_compaction.py` 手工构造顶层 `tool_use_id`，生产写入是 `{"blocks":[...]}`，id 嵌在 block 内；套件全绿，压缩切割点实际退化（phase1 A）。
- 分支摘要测试使用 runner 从不写入的条目类型；摘要从上线起就是空的（phase1 A）。
- `dvadmin/system/__init__.py` 缺失使 `dvadmin.system` 成为 namespace 包，`unittest discover` 崩溃、9 个测试在全量中被静默跳过；此前“全量通过”未真实覆盖（11-02）。
- 审批语义变更后，`inspiration_save`/`chain_tools` 的旧测试仍按“直接执行”断言，同日 `43dbfb7` 修正为“暂停→批准→恢复”。
- `workspace_manifest` 的并发测试被当作 flaky；单独复跑 5 次 1 失败，实为共享 tmp 名的生产缺陷（11-21）。
- 限流 `MemoryStore` 模块级状态跨套件泄漏，导致同批运行 2 个 429；单套件绿（11-29/30）。

**为什么测试没拦住**：测试不是从 spec 的 scenario 生成的，而是从实现反推的；没有“通过生产写入路径造数据”的约束；没有“全量单进程一次跑完”的硬门禁。

**预防**：

- 规则：**测试必须走生产写入路径**；禁止手工构造“代码当前形状”的 fixture。Flaky = 生产缺陷，不允许重跑/忽略。
- 规则：归档前必须有一次全量单进程运行（或明确记录未跑原因与风险）。
- 自动化：门禁脚本检查任务完成度、spec 路径、flag 接线；全量测试仍靠命令与纪律。

### RC-5 修复局部化，没有“同类扫描”

**机制**：发现一个缺陷后，只修当前实例，不搜索同一模式的其他实例；下一个变更在相邻位置再犯一次。

**证据**：

- `tree/navigate` 补了 `can_write_play`，但 `compact` 没补；两个都是会话写操作（phase1 F vs 11-25）。
- 凭证属主校验补了 `UserProviderCredentialSerializer`，但 `AgentConfigSerializer` 的模型引用没补（11-25 同一变更内两个缺口）。
- 序列化器白名单缺口连续 3 次：`max_collab_cost` → `max_tool_attempts` → `assistant_models`。
- 媒体跨剧修复只覆盖生成产物；共享素材库的访问控制另有一套，边界未统一（11-02）。
- 熔断 4xx 修复只改 `_try_provider`；`record_failure` 的非原子性在 11-12 max 审查中才被单独发现。

**为什么测试没拦住**：修复用例只覆盖被报的那一条路径；没有“同类端点/同类字段/同类状态”的扫描清单。

**预防**：

- 规则：修一个缺陷后，必须回答“同类的下一个在哪里”，并把扫描结果写进 tasks/测试；至少补一条类级回归。
- Skill：`backend-change-quality-gate` 的“Same-class scan”步骤强制 grep 同类模式。
- 自动化：门禁脚本的权限/flag 审计就是“类级扫描”的机械化版本。

### RC-6 归档/规格流程手工合并，路径与顺序无校验

**机制**：OpenSpec 归档是文本合并；delta 路径、capability 冲突、Purpose 占位、归档顺序都靠人记。一次写错路径，就会产生野目录；两个变更改同一 requirement，后归档的会整段覆盖前一个。

**证据**：

- `2026-11-20-backend-billing-wiring` 的 delta 写成 `specs/billing/specs/quotas/`，归档后落入 `openspec/specs/billing/specs/quotas/spec.md` 野目录，需手工搬移并补 Purpose。
- `billing-error-contract-alignment` 与 `user-credentials-consumption-gaps` 都 MODIFIED `ai-gateway/provider-management` 的同一 requirement；直接先后归档会后者覆盖前者，需先合并 delta 再按序归档。
- 11-23 归档后补了 17 处 Purpose 占位（6 个新 capability + 11 处历史遗留），`validate --all --strict` 才全绿。
- “一个 spec delta 文件只能对一个 capability”在 trust-autonomy 与后续变更中重复踩坑。
- P0-2 先规划后并入 P1-2；P1-3 在调研后从原计划重写为三阶段 0/83。

**为什么测试没拦住**：`openspec validate` 能查语法，但查不出“路径多一层 specs”“两个 active change 改同一 capability”“归档顺序会覆盖”。

**预防**：

- 自动化：`scripts/quality_gate.py` 检查 delta 路径深度、嵌套 `specs`、MODIFIED 对应主 spec 是否存在、active change capability 重叠。
- 流程：同一 capability 的多个变更，必须在 proposal 写“归档顺序/合并策略”；归档前先跑门禁。
- Skill：归档 skill 已有 sync 检查；本项目门禁补“路径/重叠”两项。

### RC-7 跨端与真实环境验收滞后

**机制**：后端测试用 mock/fixture/隔离 DB；前端真实后端验收才是第一次端到端。环境相关路径（Redis、Celery、Edge TTS、真实模型、worker kill、Windows）被标记为“待用户环境验证”，但没有阻塞发布的门禁。

**证据**：

- 11-25 的 4 个变更全部由前端会话在“隔离 Django + 临时 sqlite + 真实后端”验收中发现。
- 11-24 `assistant_models` 接线同样由前端消费变更暴露。
- `docs/harness/run-journal-operations.md` 明确真实 worker kill 恢复为 journal 级模拟。
- 记忆中的 `redis-edge-tts-pending-verification`：仅 fakeredis/mock 验证。
- 本地模式（SQLite/单 worker）与 shared 模式的差异，多次靠“用户环境验收”兜底。

**为什么测试没拦住**：没有后端自有的“真实 HTTP + 真实序列化 + 真实权限”契约 smoke；前端验收承担了本该后端负责的最后一公里。

**预防**：

- 规则：每个新/改端点，后端必须先跑一条“真实 HTTP 请求 + 真实 DB + 真实权限”的契约 smoke，再交给前端。
- 流程：建立“未在真实环境验证”台账，记录 owner、环境、截止日期；发布前逐项关闭或明确接受风险。
- 自动化：门禁脚本可输出本次变更涉及的端点清单，提醒补 smoke。

### RC-8 提交粒度与历史管理失败

**机制**：工作区长期累积多个变更，只在里程碑提交；提交被 squash/amend；规划与 skill 目录被 gitignore。结果是返工不可归因、不可 bisect、不可 revert。

**证据**：

- 全仓 6 个 commit；initial commit 314 文件/67,676 行。
- `1c2d47a` 一个 commit 42 文件/+8665，包含事件日志、审批、迁移、测试、文档多个主题。
- `5b85ecb` 111 文件但仅 +163/−165（重命名/移动），说明大量结构变更没有独立历史。
- `openspec/`、`.agents/` 被 `.gitignore` 排除；规划事实源不在版本库。
- 没有任何 `git revert`；回滚只能手工改代码或靠开关。

**为什么测试没拦住**：这不是测试问题，是版本控制纪律问题。

**预防**：

- 规则：一个 OpenSpec change = 一个（或按任务组多个）commit；commit message 带 change 名；归档时打 tag。
- 规则：归档前不 squash；需要整理历史时用 `git rebase --onto` 保留可 revert 的边界。
- 规则：`openspec/` 与 `.agents/` 必须进版本库（或独立仓库），不能只存在于本地。
- 自动化：门禁脚本检查 `git check-ignore openspec`、HEAD commit 文件数、change 是否有对应 commit。

### RC-9 初始交付横向铺开，没有先打通一条纵向切片

**机制**：在“空脚手架 + 15 个实体 + 7 步流水线”的背景下，项目先在 10-13 起草 6 个核心变更，10-31 / 11-01 共归档 11 个，再按 data-model → auth → ai-gateway → pipeline → production/distribution 的依赖顺序横向交付。每一层都写 spec、写测试、跑单层测试，但没有一个 change 对“创建剧 → 生成一镜 → 权限 → 计费 → 状态 → 事件 → 前端契约”做端到端闭环。横切契约（权限顺序、状态分类、字段接线、错误码）只能在层与层的接缝处暴露，而接缝没有被任何单层测试覆盖。

**证据**：

- `2026-10-31-backend-data-model` 的 Why 明确写“当前项目仅有空的 Django 脚手架，无任何数据模型”；同一天归档 7 个变更，11-01 再归档 4 个。
- 11-02 一天内出现 7 个 fix 变更，覆盖 AI 网关（熔断 4xx）、安全（DNS rebinding、媒体跨剧）、流水线（broker 发送失败、字幕派发）、权限（RBAC spec）、测试（`dvadmin/system/__init__.py` 缺失）。
- `fix-subtitle-dispatch` 当天又被 `fix-subtitle-review-findings` 修了 4 个真实缺陷，属于**修复的修复**；这说明缺陷不是“后来才变复杂”，而是第一版接缝就没有端到端验证。
- 初始 11 个变更中，没有一条 tasks 要求“从 API 入口创建资源，到异步任务产生副作用，再到前端读取字段”的完整 smoke。

**为什么测试没拦住**：每个变更的测试都只覆盖自己那一层。data-model 测字段，pipeline 测状态转换，ai-gateway 测适配器，distribution 测字幕；没有测试跨层提交一个字段并观察它在运行时被消费。单层全绿，链路是断的。

**预防**：

- 新子系统的第一个 change 必须是**纵向切片**：一个真实用户故事，穿过 API → 权限 → 业务状态 → 异步任务 → 计费 → 事件 → 前端契约。后续能力再横向复制这条切片。
- 每个 Phase 的 `tasks.md` 增加一条 "vertical slice smoke"；没有 smoke 不得宣告 Phase 完成。
- 切片测试必须从 API 入口提交、经生产写入路径、在运行时读回；禁止只测模型方法或适配器。

### RC-10 结构性迁移只验证“能跑”，不验证“测试真的被收集、旧路径真的清零”

**机制**：`shortplay` 单应用（`models.py` 980 行、`tasks.py` 1800 行、`views.py` 600 行）一次性迁到 `dvadmin/` + `apps/`，涉及约 40 个业务模块、70 个 `.py`（含测试）、约 300 项测试。搬迁用 `_migrate/migrate.py` 做机械替换，验证方式是“`manage.py check` 通过 + 分批跑测试”，但没有验证：
- 每个新包目录是否都有 `__init__.py`（否则 `unittest discover` 不把它当包）；
- 迁移前后测试收集数是否一致；
- 旧模块路径是否从文档/注释中清零；
- 一次性脚本是否已删除。

**证据**：

- `2026-11-02-fix-subtitle-dispatch` 的 proposal 写明：补 `dvadmin/system/__init__.py`，缺失使 `dvadmin.system` 成为 namespace 包，`unittest discover` 崩溃、该应用 9 个测试在全量中被静默跳过——此前的“全量通过”没有真实覆盖 system。
- `_migrate/migrate.py` 与 `_migrate/migrate_tests.py` 开头都写“跑完即删”，但两者仍被 initial commit 收入版本库；`_migrate/test_full.log` 记录搬迁时只发现 301 个测试。
- `docs/API.md` 表头长期写 `shortplay/urls.py`、`views.py` 等旧路径；`apps/creation/assistant/models.py` 长期写“迁移仍属 shortplay”；`apps/creation/models/__init__.py` 长期引用 `shortplay/models.py`。本次复盘已修正文档与注释，但 `_migrate/` 仍未删除。
- 迁移前后没有“应收集 N 个、实际收集 N 个”的断言；301 → 当前约 1960 的增长也没有配套的发现规则检查。

**为什么测试没拦住**：缺失 `__init__.py` 时，`unittest discover` 会把该目录当作 namespace 包，测试根本不会被收集；没有“测试收集数”断言，全量测试仍然会报 OK。文档和注释也没有测试覆盖。

**预防**：

- 结构性迁移的 tasks 必须包含：迁移前后测试收集数对比；每个 Python 包目录有 `__init__.py`；`grep shortplay/` 清零（任务名/表名/项目名除外）；一次性脚本在迁移完成后删除；`docs/API.md` 等入口文档的表头与旧路径同步更新。
- 已落地 `PackageDiscoveryTests`（见 §7.3）：随全量测试检查每个含 `.py` 的包目录都有 `__init__.py`。
- 迁移类变更的 Gate 报告必须写明“迁移前 / 迁移后测试数”，差异必须解释；禁止用“分批跑过”替代收集数核对。

---

## 5. 回滚与重复修改专项

### 5.1 回滚

| 类型 | 全周期实际情况 | 结论 |
|---|---|---|
| 代码级 `git revert` | 0 次 | 历史被压缩，无法按变更回滚 |
| 提交级 amend/squash | initial commit、`5b85ecb`、`e276628` 均有 amend/压缩痕迹；10-31 ~ 11-23 的 50 个变更在首个 commit 之前完成 | 回滚边界被抹掉 |
| 备份级回滚 | 11-02 restructure 前打包 `backup/2026-11-01/src.zip`、`db.sqlite3`、`media/`，这是全周期唯一可用的整体回退点 | 有效但原始；依赖手工解压，不能按 change 回滚 |
| 决策级回滚 | P0-2 并入 P1-2；P1-3 调研后重写；embedding 依赖移除；`ENABLE_SMART_CACHE` 删除后重新实现；记忆 spec 从“不自动注入”改为“安全注入”；归档顺序修正 | 决策回滚本身是健康的，但成本高 |
| 特性级回滚 | 大量变更声明“开关默认关闭，关闭时零行为变化” | 方向正确，但 3 次开关接线缺陷让杠杆部分失效 |
| 修复引入回归 | 11-02 字幕修复当天被第二个修复再生 4 处；Phase 0 修复 4.4 的会话树快照判断，在 Phase 1 审查中被发现 | 缺少“修复后全量回归”硬门禁 |

**结论**：本项目真正的回滚单位不是 commit，而是“开关 + 手工补丁 + 一个源码 zip”。这在单人本地开发可行，但一旦变更跨 40+ 文件、历史被压缩，回滚成本会指数上升。**先恢复提交粒度，再谈回滚能力。**

### 5.2 重复修改

| 重复模式 | 次数 | 代表 |
|---|---:|---|
| 序列化器白名单漏字段 | 3 | `max_collab_cost`、`max_tool_attempts` 三字段、`assistant_models` |
| 会话写操作漏权限 | 2 | `tree/navigate`、`compact` |
| 凭证/模型引用越权 | 2 | 凭证绑定他人 provider、配方引用他人模型 |
| 状态新增只接一半 | 4+ | `WAITING_APPROVAL`、`WAITING_INPUT`、`WAITING_PLAN_APPROVAL`、`RECOVERY_REQUIRED` |
| 归档 spec 路径/顺序 | 3 | `specs/specs` 野目录、同 requirement 覆盖、Purpose 占位 |
| 开关命名/接线 | 3 | `SMART_CACHE_ENABLED`、ToT、Reflexion |
| 测试形状失真 | 3+ | compaction、branch summary、审批语义 |
| 错误码/信封不一致 | 2 | 402→4001、400 vs 403 vs 500 |
| 修复的修复（同日） | 1 | `fix-subtitle-dispatch` → 同日 `fix-subtitle-review-findings`（5 项审查，4 真实） |

**结论**：重复修改不是“同一个文件改了很多次”这么简单；它是**同一类接缝缺少统一入口**。文件集中度（`serializers/agent.py` 7 次、`assistant/views.py` 7 次）只是症状。

### 5.3 修复引入回归的机制

1. 修复在局部函数内完成，未重跑全量；
2. 修复改变了数据形状/判定语义，但既有测试仍按旧形状构造；
3. 审查只覆盖“被报的那条路径”，没有同类扫描；
4. 归档前没有“全量单进程 + 契约 smoke”硬门禁。

最早的样本不是 Phase 0 → Phase 1，而是 11-02 当天：`fix-subtitle-dispatch` 被 `fix-subtitle-review-findings` 修了 4 处；Phase 0 → Phase 1 只是同一机制在更大范围上的放大版。**修复的修复是全周期反复出现的模式，不是偶发。**

---

## 6. 已经有效的做法（不要推翻）

复盘的目的不是否定现有流程，而是把有效的部分变成硬约束：

- **OpenSpec change 驱动**：proposal/design/specs/tasks 四件套让返工有据可查；问题在于归档合并太手工。
- **依赖顺序规划**：data-model → auth → ai-gateway → pipeline → production/distribution 的顺序是对的，避免了循环依赖；问题是没有在同一条链上做端到端验证。**顺序正确不等于接缝正确。**
- **`/code-review max`**：8 个变更由它触发，确实找到了 500、越权、静默失效级缺陷；问题在于发生在归档之后。
- **decision-log / experience cards**：D-009、D-010、D-016 等记录了关键取舍，避免重复讨论；问题是没有覆盖“工程流程”本身。
- **开关默认关闭 + 影子观测**：是正确的灰度策略；问题是要有“开关真的接线”的测试。
- **分批回归 + 全量测试**：最终在 11-21 证明有效；问题是要把“全量单进程一次通过”设为归档门禁，而不是可选项。
- **前端真实后端验收**：确实发现了最后一公里缺口；问题是它承担了后端本该自测的职责。
- **“写测试暴露 4 处生产缺陷”**（11-21）：证明测试先行/同步写测试有效；应制度化。

---

## 7. 预防体系（本次已落地）

| 产物 | 防止的根因 | 用法 |
|---|---|---|
| `CLAUDE.md` | RC-1 ~ RC-10 | 每次会话自动加载；10 条不可协商规则（RC-9/RC-10 落在 R7 与自检清单） |
| `scripts/quality_gate.py` | RC-1、RC-2、RC-6、RC-8 | `python scripts/quality_gate.py --change <name>`；归档前必跑 |
| `apps/core/system/tests/test_engineering_invariants.py` | RC-1、RC-6、RC-10 | 随全量测试自动运行；flag 双向接线 + spec 路径 + 包发现检查 |
| `.claude/skills/backend-change-quality-gate/SKILL.md` | RC-1 ~ RC-10 | 标记任务完成/归档前调用；逐步清单 |
| 本报告 | 全部 | 复盘依据与复访基线 |

### 7.1 规则层（CLAUDE.md）

10 条规则，覆盖：

1. 先读 OpenSpec 再写代码；
2. 一个 change 一个 commit；
3. 归档前跑门禁 + 全量测试；
4. 权限校验顺序；
5. 状态机穷尽接线；
6. 开关/字段端到端接线；
7. 测试走生产写入路径；新子系统/Phase 先做纵向切片 smoke；结构性迁移必须对比迁移前后测试收集数、包 `__init__.py` 齐全、旧路径清零；
8. Flaky 即缺陷；
9. 修一个、扫描一类；
10. 未真实验证不得声称已验证。

### 7.2 自动化层（`scripts/quality_gate.py`）

默认静态检查（不需要 Django/DB）：

- **Spec delta 路径**：拒绝 `specs/specs`、深度异常；MODIFIED 必须有主 spec。
- **Capability 重叠**：多个 active change 改同一 capability 时警告，提示归档顺序/合并策略。
- **Feature flag 双向接线**：定义 ↔ 消费 ↔ 命名漂移 ↔ 已删除开关；支持 `dj_settings` 等别名。
- **写端点权限审计**：对 `@action(methods=[post/put/patch/delete])` 检查方法内/类级权限 token；警告需人工确认。
- **任务完成度**：`--change` 时统计 `tasks.md` 勾选；`--require-complete` 时未完成即失败。
- **Git 卫生**：`openspec/` 是否被忽略、HEAD commit 是否过大、change 是否有对应 commit。

`--runtime` 追加：

- `manage.py check`
- `manage.py makemigrations --check --dry-run`
- `openspec validate --all --strict`

### 7.3 测试层（`test_engineering_invariants.py`）

随 `manage.py test apps` 自动运行，把三类最容易复发的模式变成红灯：

- flag 消费方必须在 settings 定义；settings 定义的 flag 必须有消费方（或有注释豁免）；
- flag 命名漂移（`SMART_CACHE_ENABLED` ↔ `ENABLE_SMART_CACHE`）必须失败；
- active change 的 spec delta 路径必须是归档安全形状；
- **包发现**：每个含 `.py` 的包目录必须有 `__init__.py`；缺失时 `unittest discover` 会静默漏测（RC-10 的直接回归）。

### 7.4 Skill 层（`backend-change-quality-gate`）

在“标记任务完成/归档”前调用，步骤包括：

1. 读 change 四件套；
2. 跑门禁脚本；
3. 跑受影响测试 + 全量（或记录未跑原因）；
4. 权限矩阵；
5. 状态机矩阵；
6. 接线核对（字段/开关/错误码/文档）；
7. 同类扫描；
8. 提交/归档纪律；
9. 未验证项台账；
10. 结构性迁移（迁移前后测试收集数、包 `__init__.py`、旧路径清零、一次性脚本清理）；
11. 输出 Gate 报告。

### 7.5 流程层

- **一个 change 一个 commit**：commit message 含 change 名；归档时 tag。
- **归档门禁**：门禁脚本无 error + `openspec validate --all --strict` + 全量测试通过 + 前端契约 smoke（如涉及）。
- **未验证台账**：Redis/Celery/Edge TTS/真实模型/worker kill 等，记录 owner/环境/截止日期。
- **同类扫描**：修复类变更必须在 tasks 中写“同类位置清单”。
- **结构性迁移**：迁移前后测试收集数对比；每个包 `__init__.py`；`grep` 旧路径清零；一次性脚本删除；入口文档表头同步。

---

## 8. 30 天落地计划

| 周 | 动作 | 产出/验收 |
|---|---|---|
| W0 | 清理结构性迁移债务：删除或归档 `_migrate/` 一次性脚本；修正 `docs/API.md` 表头与两处 `shortplay` 注释；跑包发现不变量（本次已完成文档/注释/不变量，`_migrate/` 删除待确认） | `grep shortplay/` 仅剩任务名/表名/项目名；包发现测试通过 |
| W1 | 采用 `CLAUDE.md`；对 3 个已完成未归档变更（change-set、event-journal、tool-manifest）跑门禁后再归档 | 门禁 0 error；归档不产生野目录 |
| W2 | 给 `TaskStatus` 加枚举矩阵测试；给 assistant/play 写端点加权限矩阵测试 | 每个状态/端点至少一条负向用例 |
| W3 | 为 top 10 端点补真实 HTTP 契约 smoke；建立未验证台账 | 前端验收前后端先跑 smoke |
| W4 | 统计返工率、缺陷逃逸率、首次全绿率；复访本报告 | 指标有基线，下一月对比 |

---

## 9. 度量

| 指标 | 定义 | 全周期基线（11 月子口径） | 目标 |
|---|---|---:|---:|
| 返工变更占比 | 修复/补洞变更 / 归档变更 | 20/55 = 36.4%（11 月 19/48 = 39.6%） | < 20% |
| 首个返工波间隔 | 初始交付完成 → 第一波 fix | 10-31/11-01 交付 → 11-02 7 个 fix = **1 天** | 先纵向切片，再横向铺开 |
| 缺陷逃逸率 | 归档后发现的缺陷 / 总缺陷 | 高（Phase 0/1/2 均在归档后专项审查） | 逐月下降 |
| 首次全绿率 | 归档前全量单进程一次通过的比例 | 11-21 才首次全量全绿；11-02 的“全绿”缺 9 个测试 | 100% |
| 结构性迁移漏测 | 迁移后未收集的测试数 | 9 个 system 测试（缺 `__init__.py`） | 0 |
| 接线缺陷数 | 字段/开关/错误码漏接 | 约 14 | 0 |
| 权限负向覆盖 | 有 viewer/removed/other-tenant 用例的写端点比例 | 未统计 | 100% |
| 归档修复次数 | 归档后手工修 spec 路径/顺序 | 3+ | 0 |
| Commit 粒度 | 每个 change 的 commit 数 | 6 commits / 55 changes；50 个变更在首个 commit 前 | ≥ 1 |
| 未验证项 | 真实环境待验证条目 | 6+ | 有 owner/日期，发布前清零 |

---

## 10. 附录：返工事件索引

| 日期 | 变更 | 类型 | 主要问题 | 根因 |
|---|---|---|---|---|
| 10-31/11-01 | 初始 11 个功能变更 | 初始交付 | 横向铺开，无纵向切片；1 天后出现 7 个 fix | RC-9 |
| 11-02 | restructure-dvadmin-skeleton | 结构性迁移 | 单应用拆迁；缺 `system/__init__.py` 静默漏测 9 个；旧路径残留；迁移脚本入库 | RC-10 |
| 11-02 | fix-circuit-breaker-4xx | 修复 | 4xx 被计入熔断 | RC-5 |
| 11-02 | fix-dns-rebinding-toctou | 修复 | 校验与连接之间的 DNS rebinding | RC-2 |
| 11-02 | fix-media-play-scoping | 修复 | 媒体跨剧引用 | RC-2 |
| 11-02 | fix-rbac-roles-scenario | spec 修复 | 缺 Scenario | RC-6 |
| 11-02 | fix-send-failure-redispatch | 修复 | broker 失败留下 PENDING 永久阻塞 | RC-5 |
| 11-02 | fix-subtitle-dispatch | 修复 | 字幕任务从未派发；补 `system/__init__.py` 后才发现 9 个测试漏收集 | RC-1/RC-10 |
| 11-02 | fix-subtitle-review-findings | 修复 | 旧字幕烧进新视频、并发重复、回调失败 | RC-5 |
| 11-12 | assistant-aux-loop-fixes | 修复 | 规划死代码、分支摘要不可见、树 ID 漂移 | RC-1/RC-3 |
| 11-12 | code-review-max-remediation | 修复 | SSRF、api_key 明文、非幂等重试、字幕错位、TTS 成本等 14 项 | RC-2/RC-4 |
| 11-14 | phase0-max-review-remediation | 修复 | 跨租户、重投递、记忆、规划、压缩、开关、依赖锁 14 项 | RC-3/RC-4/RC-1 |
| 11-14 | phase2-review-remediation | 修复 | 工具配对、协作历史、提案合并、技能可见性、预算 10 项 | RC-3/RC-5 |
| 11-15 | phase1-max-review-remediation | 修复 | 压缩/树/规划/成本/解析/权限 15 项；含 Phase 0 回归 | RC-4/RC-2 |
| 11-15 | phase2-multi-agent-budget-remediation | 修复 | 预算三层叠加失效 | RC-1 |
| 11-16 | harness-budget-wiring | 补洞 | 3 个预算字段不可配置 | RC-1 |
| 11-24 | agentconfig-assistant-models-wiring | 补洞 | `assistant_models` 不可配置 | RC-1 |
| 11-25 | compact-write-permission | 补洞 | viewer 仍可压缩并触发付费摘要 | RC-2 |
| 11-25 | billing-error-contract-alignment | 补洞 | 402/4001/4029、start 预检、费率字段 | RC-1/RC-3 |
| 11-25 | play-member-reaccept-unique | 修复 | removed 成员重新受邀 500 | RC-3 |
| 11-25 | user-credentials-consumption-gaps | 补洞 | 凭证/配方越权、重复凭证 500、403 顺序 | RC-2 |
| 11-30 | 43dbfb7 | 测试返工 | 审批语义变更后旧测试未同步 | RC-4 |

---

## 11. 复访触发

出现以下任一情况，复访本报告并更新指标：

- 再次出现“消费方读取、序列化器/端点不接”的接线缺陷；
- 再次出现 viewer/removed/other-tenant 越权；
- 新增 `TaskStatus`/`PlayStatus` 等状态；
- 归档后手工修 spec 路径或顺序；
- 全量测试连续两次未一次通过；
- 单次 commit 超过 20 文件或 1000 行；
- 前端验收再次成为后端缺口的首次发现点；
- 再次出现包迁移/目录重排，或测试收集数与上次全量不一致；
- 全量报 OK 但某个应用 0 测试、测试数下降，或新增应用未被发现；
- 初始交付/新 Phase 完成后 1 天内出现跨层修复。
