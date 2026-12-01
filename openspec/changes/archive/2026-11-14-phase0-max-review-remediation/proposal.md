# Proposal: Phase 0 及 P0 能力 max 级审查缺陷修复

## Why

对 `2026-11-11-agent-maturity-upgrade` 的 Phase 0（基础设施准备）及其支撑的 P0 能力做 `/code-review max` 深审，确认 14 处缺陷：其中 7 项会让用户直接看到 500/数据被写坏/上下文永久损坏，其余让能力静默失效（指标恒为 0、开关形同虚设、导航不影响模型）。另发现 1 项依赖与进度记录不一致（见 Impact 的「不在本次范围」）。

## What Changes

### A. 数据隔离与幂等（用户可达，可跨租户泄漏或写坏终态）

- **评估聚合接口跨租户泄漏**：不带 `?play` 时聚合全部租户的 `EvaluationMetric`，任何登录用户可读到他人的成本/完成率/延迟。
- **轮次重投递改写终态**：Celery 重投一条已 SUCCESS/FAILED 的 `TaskRecord` 时，守卫只识别 RUNNING，导致 `outcome` 退化为 `cancelled`，`_finish` 覆盖状态与 `output_summary`，并为同一 `turn_id` 重复写入评估指标。
- **`turn_end` 评估读到空结果**：评估在 `output_summary` 落库之前执行，`task_completion` 对每一轮都记 0。

### B. 记忆正确性

- **新剧保存记忆 500**：保存路径假定 `AssistantMemory` 行已存在，直接 `get()` 抛 `DoesNotExist`。
- **超长记忆被静默截断**：参数自动修复把正文截到 schema 上限后当作成功保存，尾部内容丢失且新版本号使旧内容不可恢复。
- **注入 system prompt 的格式不安全**：记忆正文中的代码围栏可提前闭合注入块（持久化提示注入）；提示中给出的工具名不存在；展示的版本号是截断值，回传必然冲突。

### C. 规划生命周期

- **步骤永远无法完成**：每次工具调用后的修订把刚置为 `IN_PROGRESS` 的步骤重置回 `PENDING`，计划停在 ACTIVE，`PlanRevision` 无界增长，且抑制该会话后续所有新计划。
- **步骤规整假设模型输出干净**：`depends_on` 非列表、`id` 非数字会抛异常并被静默吞掉（计划丢失）；重复 `id` 使步骤状态来回抖动。

### D. 上下文与会话树

- **压缩产生孤儿 `tool_result`**：真实条目顺序为 `tool_use → reflection → tool_result`，切割点落在 reflection 时，压缩后留下没有配对 `tool_use` 的 `tool_result`，此后每次模型调用都被供应商拒收（压缩条目已落盘，无法自愈）。
- **单条超大结果使自动压缩永久拒绝**：单条结果即可达到保留阈值，切割点落到末尾被误判为「落在工具结果内」，上下文持续增长直到供应商报超长。
- **导航不影响模型上下文**：压缩关闭（默认）时模型历史始终按消息序号全量重建，`/tree/navigate` 与 `/tree/fork` 对模型不可见，「从此处继续」仍带着被放弃的分支。
- **`/tree` 快照不刷新**：压缩关闭时快照只在文件不存在时落盘一次，之后新增消息永不进入树，导航到新消息失败。

### E. 配置与开关

- **配置模板回退失效**：本地配置缺失时导入的模板模块名与实际文件名不一致，全新检出无法启动。
- **功能开关未真正生效**：反思由规划开关而非反思开关控制；ToT 开关与候选数配置从未定义（无法通过环境变量开启）；多个已声明开关与阈值无人读取，实际生效的是代码字面量；竞争模式可绕过其开关。

### F. 依赖锁与进度记录一致性

- **依赖锁与声明不一致**：`uv.lock` 仍声明 `numpy`/`pgvector`/`sentence-transformers`（连带 `torch`/`transformers`/`triton` 等 1571 行），而 `pyproject.toml` 已于 2026-11-12 随 embedding 脚手架一并移除这三项。锁文件未重新生成，`uv lock --check` 与 `uv sync --locked` 均失败，锁安装路径不可用。本地 `.venv` 从未 re-sync，因此测试全绿掩盖了该问题。
- **进度记录与事实不符**：`2026-11-11-agent-maturity-upgrade/tasks.md` 的 0.1 仍为「添加依赖：numpy；验证：pyproject.toml 已更新」且已勾选，而依赖实际已被移除；embedding 脚手架的清理只记录在会话记忆里，openspec 中无痕迹。

## Capabilities

### New Capabilities

- `assistant/evaluation`：评估指标的聚合查询与租户可见性（看板只返回当前用户可访问短剧的数据）。

### Modified Capabilities

- `assistant/session`: 新增轮次投递幂等要求（重复投递的终态轮次 SHALL NOT 被改写）。
- `assistant/eval-hooks`: 明确 `turn_end` 触发时评估函数可观察到的终态数据（`output_summary`/`status`/`completed_at` 已落库）。
- `assistant/memory`: 修正「记忆不自动拼入 system prompt」与现行设计冲突（改为可注入但必须安全转义）；新增保存不依赖预存行、超长不静默截断、注入内容与版本号可用。
- `assistant/planning`: 修订不得回退进行中步骤且需节流；步骤规整须对畸形输出健壮并拒绝重复 ID。
- `assistant/tree-session`: 新增压缩配对完整性、超大条目可压缩、导航改变模型上下文、flag 关闭时树快照跟随数据库增长。
- `platform/configuration`: 新增配置模板缺失时的回退必须可用；新增功能开关与阈值必须真实约束其能力。

F 组（依赖锁与进度记录一致性）不改变系统可观察行为，仅为依赖与文档一致性修复，因此不新增/修改任何 capability 的 requirement；其工作项记录在 tasks.md。

## Impact

- 代码：`apps/creation/assistant/{views,evaluation,runner,project_memory,resilience,planning,compaction,session_tree}.py`、`conf/__init__.py`、`application/settings.py`
- 测试：`apps/creation/tests/{test_assistant,test_planning,test_compaction,test_session_tree,test_project_memory,test_eval_hooks}.py`（含新增用例）
- 依赖与文档：`uv.lock`（重新生成，移除已废弃的 embedding 依赖树）、`openspec/changes/2026-11-11-agent-maturity-upgrade/tasks.md`（0.1 措辞与勾选状态修正）
- 行为兼容：`GET /api/assistant/evaluation/` 未指定 `?play` 时由「全租户」改为「当前用户可见短剧」；记忆正文超限由「静默截断成功」改为「返回校验错误」；竞争模式在开关关闭时由「请求体即可启用」改为「拒绝或降级」。
- 部署影响：重新 lock 后 `.venv` 需执行一次 `uv sync`，`torch`/`transformers` 等约 1571 行锁条目消失，安装体积显著下降；当前代码对这三项零引用，故不影响运行时。
- 不改变 Phase 0 任何功能开关的默认值（仍全部默认关闭）。
