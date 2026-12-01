# Proposal: 流水线感知工具（Phase 3.5.3 轨道 2）

## Why

`GET /api/health/` 只给人类（worker 心跳、队列深度、FFmpeg 可用性），agent 循环内无法感知流水线状态：模型不知道当前剧处于哪个暂停态、哪些分集卡在素材生成、有没有待审核的资产——只能靠用户口述或盲目调用 get_task_status。主计划 3.5.3 的 pipeline_status/pipeline_next_steps 两个 agent 工具填补该缺口，让助手能主动回答"现在到哪了/下一步该做什么"，并与已有 `review_episode`、提案系统形成闭环（感知 → 建议 → 提案）。

## What Changes

- **`pipeline_status` 只读工具**：返回 `play_status`（含中文语义）、`episode_progress`（各分集状态与素材就绪度摘要）、`pending_reviews`（暂停态/待审核资产计数）、`active_tasks`（本剧进行中任务类型计数）。复用 `summary_play_status`/`EpisodeStatus`/`TaskStatus` 既有聚合，不新造状态机。
- **`pipeline_next_steps` 只读工具**：基于状态机合法转换表与暂停态语义，返回 `next_suggestions` 列表（如"剧本审核暂停中，通过审核后进入分镜"/"3 个分集在素材生成，等待完成后可合成"）。建议是**描述性**的（告诉用户流程走到哪、下一步是什么），不自动执行任何操作——执行仍走既有提案/审核通道。
- 两工具均为内置只读工具，无开关（对齐 get_task_status 等既有查询工具：只读、按 ToolContext 的 play 隔离、结果计入工具预算）。
- 不含 3.5.3 的 PipelineCheckpoint 模型 / pipeline_resume（既有 `checkpoints.py` 与 LocalTaskExecution 恢复机制已覆盖断点恢复语义，重建属重复）；不含资产预览/批量生成优化（属资产生成侧，留 3.5.3 其余子项）。

## 覆盖与延后（Phase 3.5.3 子项映射）

本变更实施：3.5.3.1（pipeline_status）、3.5.3.2（pipeline_next_steps）。
延后：3.5.3.3/3.5.3.4（PipelineCheckpoint/pipeline_resume——断点恢复已由工作台 C1/C2 的 LocalTaskExecution 租约 + RECOVERY_REQUIRED 覆盖，重复建设）、3.5.3.5-3.5.3.8（资产预览/版本对比/批量生成——资产生成侧优化，另行立项）。主计划任务不因此勾选或删除。

## Capabilities

### New Capabilities

- `assistant/pipeline-awareness`: 两个只读工具的状态语义、隔离边界与建议规则。

### Modified Capabilities

（无——工具经既有 `run_tool`/resilience 入口执行，计入预算，不接触写路径。）

## Impact

- **代码**：`apps/creation/assistant/tools.py`（两个新工具）、无迁移、无 settings。
- **API**：无新 REST 端点（工具面变更）。
- **依赖**：无。
- **前端边界**：无（纯 agent 能力）。
