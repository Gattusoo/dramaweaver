# Design: 流水线感知工具

## Context

`GET /api/health/`（工作台 C2）是给人类的系统自查（worker/队列/FFmpeg），不回答"这部剧做到哪了"。agent 侧现有的 get_task_status 只查单个任务记录，没有全局视图。3.5.3 的意图是让 agent 循环内可感知流水线状态并给出下一步建议。项目里已有一切底层语义：`PlayStatus` 转换表（state_machine.py）、`summary_play_status` 聚合、Episode/Asset 状态、`review_episode` 确定性审查——本变更只做组装，不新造机制。

## Goals / Non-Goals

- Goals：`pipeline_status`（状态快照）与 `pipeline_next_steps`（下一步建议）两个只读工具；建议规则与状态机一致；测试覆盖各暂停态/进行态/终态。
- Non-Goals：不自动执行任何流程操作（建议是描述性的，执行走提案/审核通道）；不建 PipelineCheckpoint/pipeline_resume（LocalTaskExecution 租约 + RECOVERY_REQUIRED 已覆盖）；不做资产预览/批量生成（另立项）；不加开关（只读查询工具，对齐 get_task_status 先例）。

## D1 pipeline_status：三层聚合，全部复用既有语义

```
{
  play_status: "PAUSED_AT_SCRIPT",
  play_status_label: "分集剧本审核暂停",
  episode_progress: [
    {episode_number, status, status_label, asset_ready, asset_total}, ...
  ],
  pending_reviews: {paused: true, reviewable_assets: 2},
  active_tasks: {GENERATE_IMAGE: 3, GENERATE_AUDIO: 1}
}
```

- `play_status`：直接读 `play.status`（summary_play_status 已在流水线各写路径维护，工具不做重算——重算有写副作用，只读工具禁止）。
- `episode_progress`：各分集 status + 该分集镜头数与 READY 素材数（`AssetStatus.READY` 计数）。
- `pending_reviews`：暂停态标记（status 以 PAUSED_ 开头）+ 待审核资产计数（`REVIEWING`/待审状态，按实际 AssetStatus 枚举）。
- `active_tasks`：本剧 TaskRecord 非 PENDING 非 RUNNING 计数按 task_type 分组（复用 TaskStatus 语义，排除终态与 RECOVERY_REQUIRED——后者单列 `recovery_required` 提示人工介入）。

## D2 pipeline_next_steps：状态机驱动的建议规则

建议列表按 play_status 映射（与 `TRANSITIONS` 合法转换表一致）：

| play_status | 建议 |
|---|---|
| DRAFT | 尚未开始：从大纲生成开始（可用助手对话产出大纲提案） |
| OUTLINING | 大纲生成中：等待任务完成后进入审核 |
| PAUSED_AT_OUTLINE | 大纲审核暂停：审核通过后进入分集剧本阶段 |
| SCRIPTING | 分集剧本生成中：等待完成后进入审核 |
| PAUSED_AT_SCRIPT | 剧本审核暂停：审核通过后进入分镜阶段 |
| STORYBOARDING | 分镜生成中 |
| ASSET_GEN | 素材生成中：等待全部素材完成后可进入合成 |
| PAUSED_AT_ASSETS | 素材审核暂停：审核通过后进入合成 |
| COMPOSING | 视频合成中 |
| COMPLETED | 已完成：可发布或逐镜头重做 |
| PUBLISHED | 已发布（终态） |

每条建议附 `source_status`（当前态）与可选 `hint`（如暂停态附待审核计数、RECOVERY_REQUIRED 存在时附"有任务需人工确认恢复"）。规则表是纯函数（dict 映射），未知状态兜底"当前状态 {status}，无建议"。

## D3 隔离与预算

- ToolContext 已带 `ctx.play`，天然按剧隔离（get_task_status 同模式）。
- 两工具只读：不 save、不 transition、不 emit——`pipeline_status` 不调 `summary_play_status`（其内部有 `play.save`），只读 `play.status` 字段。
- 计入既有工具预算与韧性计数（内置工具默认路径，无特殊处理）。

## Risks / Trade-offs

- **R1 建议过时**（状态在工具返回后立即变化）——可接受：建议是描述性的，用户操作时以实际状态门禁为准（409 兜底）。
- **R2 大剧集查询开销**（episode_progress 逐集计数）——单剧分集数个位到十位数，N+1 用 `annotate` 消除即可。

## Open Questions

（无。）
