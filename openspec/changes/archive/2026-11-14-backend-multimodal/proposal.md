# Proposal: 后端多模态能力（Phase 2.3 / P1）

## Why

图片生成是"盲生成"：生成完不知道画面是否符合分镜要求、有没有变形/错字/风格漂移，只能靠人逐张看。Phase 2.3 接入视觉模型，让系统能分析生成图、对照剧本打分、给出可执行的改进方向，并把低质量资产标记出来，把"盲生成"变成"可校验生成"。

## What Changes

- 网关新增视觉调用：`AIGateway.vision()` + `build_vision_chain()`（只走 `capabilities.supports_vision` 的模型）；适配器支持 image content block（OpenAI 兼容 `image_url` / Claude `source`）。
- 新增 `vision.py`：`analyze_image`（结构化描述）、`compare_with_script`（一致性分数）、`suggest_improvements`（改进建议）、`review_asset`（质检结论 + 是否需重生成）。
- 新增工具 `analyze_generated_image`：agent 可主动分析本剧已生成图片（只读）。
- 图片生成任务接入自动质检：生成后写 `asset.metadata.quality`（issues / consistency / suggestions / needs_regeneration），不自动重生成（重生成仍走用户确认）。
- 成本控制：`assistant_budget.max_vision_cost` 限定单次视觉分析费用；超限降级为不做视觉分析（`skipped=True`）。
- 视觉反馈循环：`review_asset` 在低分时给出 prompt_patch；实际重生成由提案/确认路径执行（成本有界，不自动循环）。

## Impact

- 能力：`ai-gateway/vision`（ADDED）、`production/asset-vision-review`（ADDED）
- 代码：`apps/ai_gateway/{gateway.py,router.py,adapters.py}`、`apps/creation/assistant/{vision.py,tools.py}`、`apps/creation/tasks.py`
- 兼容：开关默认关闭（`ENABLE_MULTIMODAL` + `ENABLE_VISION_UNDERSTANDING`）；关闭时行为与现状一致
- 前端：质检结果展示归 `shortplayweb/openspec`
- 真实环境：视觉模型 E2E 需用户配置支持 `supports_vision` 的模型后验证
