# Design

## Context

见 proposal.md 的 Why。约束：仓库无 git 元数据，无法用 diff 圈定范围；Phase 0 的能力开关默认全部关闭，因此缺陷大多只在开关打开或并发/重投递时暴露，单测覆盖不到。修复必须保持「开关默认关闭时行为与现在一致」，且不得引入新的依赖或外部服务。

## Goals / Non-Goals

**Goals**

- 用户可达路径（评估看板、记忆保存、轮次收尾）不再出现 5xx 或跨租户数据。
- 压缩、规划、会话树三条长期状态链在异常输入与并发下可自愈，不留永久性损坏。
- 每个声明的开关真实约束其能力，运维可通过环境变量启用/回滚。

**Non-Goals**

- 不重新引入向量检索/embedding（Phase 0 已明确移除）。
- 不改变开关默认值，不改变前端契约字段。
- 不处理需要真实 Redis/Celery/供应商环境才能验证的路径。
- 不重新引入 embedding / 向量检索能力（F 组只让锁文件与「已移除」的事实一致，不是恢复依赖）。

## Decisions

### D1 评估聚合的租户范围在查询层收敛

在 `aggregate_metrics` 内接受可访问短剧集合（而非仅可选 `play_id`），未指定短剧时用集合过滤。**替代方案**：在视图层拆成多次查询后合并——放弃，因为会重复扫表且趋势聚合需要统一分组。

管理员的集合取全量，复用现有角色判定，不新增权限概念。

### D2 轮次幂等以「状态机转换是否成功」为唯一判据

保留现有的 `filter(status=PENDING).update(...)` 原子抢占。抢占失败后读取当前状态：RUNNING → 直接返回 `duplicate`（现状正确）；终态 → 同样返回 `duplicate`，**且跳过 `_finish`/eval/trace 写入**。实现上把 `started` 与 `is_terminal` 统一为一个「本执行者是否拥有该轮次」的判断，`finally` 里只在拥有时收尾。

**替代方案**：用 Redis 分布式锁——放弃，引入外部依赖且现有原子更新已足够。

### D3 评估在终态落库后、trace 收尾前执行

顺序固定为：写终态（status/completed_at/error）→ 写 `output_summary`（含 outcome）→ 刷新 record → 跑 `turn_end` evals → `recorder.finish()` 并回填 trace。这样评估函数读到的字段全部是终态，且评估结果仍能进入 trace。

需要同时把 `output_summary` 的写入提前到 eval 之前（现状在 eval 之后）。

### D4 记忆注入改为「可注入但安全」，并同步修正 spec

现状代码与 spec 冲突（spec 写「SHALL NOT 自动拼入」，代码注入）。产品上注入是想要的（否则 agent 每轮都要先调 memory_read）。选择：**改 spec 为「可注入 + 安全约束」**，而不是删代码。注入区使用无法被正文构造的边界（如以随机 token 包裹的定界符），并把正文中的围栏字符转义。

工具名与版本号修正为实际注册的 `memory_save` 与完整 64 位版本号。

### D5 记忆保存自愈 + 超长拒绝

`save_memory` 改为 `get_or_create`（与读取路径一致），`select_for_update` 作用于已存在的行。超长时抛 `MemoryTooLarge`，并且**参数自动修复层对 `memory_save.content` 不做截断**——通过 schema 标注（如 `x-no-truncate`）或在 `resilience` 里对含 `maxLength` 的字符串一律不截断而返回可修复错误。

**替代方案**：放宽 schema 上限——放弃，会掩盖真正的超长写入。

### D6 计划修订幂等且不回退进行中步骤

- `_revise_steps` 保留 `IN_PROGRESS` 原状（只重置 `FAILED`）。
- `should_update_plan` 增加「上次修订后无状态变化」短路：记录 `Plan` 上已修订的进度快照（或比对 `PlanRevision.revision` 与新结果），无变化不创建 revision。
- 重复 ID 在 `_normalize_steps` 内去重（保留首次出现），并把 `depends_on`/`id` 解析包在逐项 try 中，畸形项丢弃而非整体失败。
- 计划长期 ACTIVE 时提供兜底：`maybe_plan` 的「已有活跃计划」判断加上「活跃计划已超过 N 轮无进度则允许新建/放弃旧计划」。

### D7 压缩切割以「工具调用配对」为单位

把 `find_cutoff_point` 的调整从「跳过 `tool_result`」改为「切割点必须落在消息组边界」：先按 `tool_use`/`tool_result` 配对（含中间的 reflection 等辅助条目）划分不可分割组，再在组边界上找满足保留阈值的位置。

- 若最新一组自身就 ≥ 保留阈值：允许把该组之前全部摘要，保留该组（即切割点=该组起始），这同时解决 D8。
- 若不存在任何合法边界：放弃压缩并 emit 可观察信号。

`compacted_history_blocks` 对无 `blocks` 的辅助条目本就跳过，配对完整后不再产生孤儿。

### D8 超大单条结果

并入 D7：`find_cutoff_point` 返回「合法边界索引」，当边界为最后一个组的起始时仍然合法（区别于现在的 `len(entries)` 哨兵）。调用方用边界语义而非长度比较判断是否可压。

### D9 导航改变模型上下文（flag 关闭时）

`_history_for_llm` 在无 compaction 条目时不再无条件 `build_history(session)`，而是先看会话树是否存在非默认的 `active_entry_id`（即发生过导航）。若发生过导航，用活动分支条目映射为历史；否则保持现有 DB 全量重建（性能更好，且线性会话两者等价）。

会话树在 flag 关闭时需要能反映新消息（见 D10），否则导航基准过期。

### D10 flag 关闭时树快照跟随数据库

`GET /tree/` 落盘前比较数据库消息数与快照条目数：快照较少则重建（确定性 ID 保证导航不漂移）。**替代方案**：flag 关闭时每轮都追加到树——放弃，会改变 flag 语义与写放大。

### D11 配置模板回退

`conf/__init__.py` 的回退改为按文件名加载（`importlib.util.spec_from_file_location`）或统一文件命名。选择按文件名加载，避免再出现「模块名与文件名不一致」类缺陷；同时保留对 `conf.env` 的常规导入。

### D12 开关对齐

- 反思改用 `ENABLE_REFLEXION`。
- 在 `settings.py` 补齐 `ENABLE_PLANNING_TOT`、`TOT_NUM_CANDIDATES`，并让 `planning.py` 读配置。
- 三个 `AGENT_*` 阈值改为读 settings（默认值不变）。
- 无人读取的开关（`ENABLE_PLAN_AND_SOLVE`/`ENABLE_WORKING_MEMORY`/`ENABLE_EPISODIC_MEMORY`/`ENABLE_SEMANTIC_MEMORY`/`ENABLE_AB_TESTING`）**删除**或在 design 中标注为「保留待用」并加注释说明未接线——选择删除，避免运维误以为可回滚。
- 竞争模式在 `ENABLE_AGENT_COMPETITION=false` 时返回 400（与 `competitive` 非法值同语义）。

### D13 锁文件与依赖事实对齐

以 `pyproject.toml` 为唯一事实来源重新生成 `uv.lock`（`uv lock`），使锁文件不再声明 `numpy`/`pgvector`/`sentence-transformers` 及其传递依赖（`torch`/`transformers`/`triton` 等约 1571 行）。依据：`apps/`、`application/`、`dvadmin/` 下对这三项零引用，且 2026-11-12 已删除唯一的消费方 `assistant/embedding.py`。

**替代方案**：把三项加回 `pyproject.toml` 以匹配锁文件——放弃，等于恢复一个已被判定为死代码的抽象层；若未来 P1/P2 确需向量检索，应作为新变更重新引入并同时提供调用方。

重新 lock 后需在本地执行一次 `uv sync`（`.venv` 当前仍装着旧依赖树，所以测试从未暴露该问题）。此项不影响运行时行为，不改变任何 capability 的 requirement。

### D14 进度记录与事实对齐

修正 `2026-11-11-agent-maturity-upgrade/tasks.md` 的 0.1：措辞改为记录「添加 → 后续随 embedding 脚手架移除」的真实历史，避免已勾选的错误描述继续误导后续会话。这是文档修复，不改任何行为。

## Risks / Trade-offs

- [改 spec 的「记忆不自动注入」] → 这是对既有契约的修改，需在归档时明确记录；前端/运维无感（注入是服务端行为）。
- [删除未接线的开关] → 若有外部部署已设置这些环境变量，变量会被忽略（不会报错）。低风险，且这些变量本来也不生效。
- [导航影响上下文] → 用户若误导航，模型会「忘记」后续对话。缓解：仅在用户显式导航后生效，且导航接口已有明确语义。
- [评估顺序调整] → 现有单测手工预置 `output_summary`，调整后仍需通过；需补一个「真实轮次」路径的用例，否则缺陷会重现。
- [计划兜底放弃旧计划] → 可能丢弃用户仍在推进的计划。缓解：阈值设得足够大（如 50 轮无进度），并 emit 事件。
- [重新 lock 触发全量依赖变更] → 若有人已在依赖旧锁文件的镜像/CI 上构建，重新 lock 后首次 `uv sync` 会卸载 torch 等包。缓解：本机 `.venv` 与部署环境均执行一次 `uv sync` 并跑全量测试确认；本次不新增任何依赖，只做删除，风险低于新增。
- [修正历史 tasks.md 勾选] → 会改变已归档变更的完成度统计（`openspec list` 的 completedTasks）。缓解：0.1 保持勾选（工作确实做过，只是结论已反转），只改措辞与补充后续记录，不把已完成的变更改回未完成。

## Migration Plan

无数据库迁移（不改模型字段；`Plan` 上的修订快照若需要持久化则用现有 `steps`/`PlanRevision` 推导，不新增列）。回滚：全部改动在开关关闭时行为不变，除 D1/D2/D3/D5/D11 属于无条件修复——回滚需回退代码。

依赖侧：F 组完成后本地执行 `uv sync`，确认 `.venv` 中不再有 `torch`/`transformers`/`numpy`/`pgvector`/`sentence_transformers`，并跑受影响测试套件；若发现任何运行期 ImportError，回滚方式为恢复旧 `uv.lock` 并重装（旧锁文件内容可从会话记录重建）。

## Open Questions

- D6 的「活跃计划无进度超过 N 轮」的 N 取值，以及是否需要 emit 事件供前端提示。
- D10 在 flag 关闭时的重建成本：会话很长时每次 `GET /tree/` 都全量重建是否可接受（可加「消息数未变则跳过」）。
