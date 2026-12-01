# Proposal: 后端提案树 · 多方案 · 剧本版本分支（Phase 2.4 / P1）

## Why

现在的提案是"单线单方案"：一次只能给一个改法，用户要么接受要么放弃；剧本改动也只有"最新版本"，无法并行试几条创作路线，更无法对比与合并。Phase 2.4 补齐短剧创作最需要的能力：提案可形成父子链、同一目标可并存多个备选方案供对比择优、剧本可按分支演进并三方合并。

## What Changes

- `AssistantProposal` 扩展：`parent`（提案父子链）、`alternative_group`（同组备选）、`alternative_label`（方案标签）。
- 提案树：`GET /api/assistant/proposals/{id}/tree/`（父链 + 子提案 + 同组备选）。
- 方案对比：`POST /api/assistant/proposals/compare/ {ids}`（并排差异 + 受影响资产 + 成本估算，保持调用方顺序）。
- 方案选择：`POST /api/assistant/proposals/{id}/select/`（应用选中方案，其余备选标记 STALE）。
- 多方案生成：工具 `propose_multiple` + `variants.py`；风格轴 pacing/tone/structure/ending；多样性阈值 0.7，重复方案重试一次后丢弃；`ENABLE_MULTI_PROPOSAL` 开关。
- 剧本版本分支：`ScriptVersion`（分支 + 版本 + 父版本 + 内容快照）、`CharacterVersion`（角色设定快照 + 受影响资产）。
- 版本 API：列表/创建/建分支/对比/三方合并（冲突必须显式解决），角色版本列表与记录。
- 同组备选共存：`create_proposal(stale_siblings=False)` 使多方案可并存待选。

## Impact

- 能力：`assistant/proposal-tree`（ADDED）、`assistant/script-versioning`（ADDED）
- 代码：`apps/creation/assistant/{models.py,proposals.py,variants.py,script_versions.py,views.py,serializers.py,tools.py}`、`application/{urls.py,settings.py}`、迁移 0010
- 数据：2 张新表 + 提案 3 个新字段
- 兼容：版本 API 与提案树默认可用（无副作用）；多方案生成默认关闭
- 前端：对比面板归 `shortplayweb/openspec`
