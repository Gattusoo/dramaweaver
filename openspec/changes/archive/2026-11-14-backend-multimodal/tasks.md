# Tasks

> 对应主升级计划 `2026-11-11-agent-maturity-upgrade` Phase 2.3。前端质检结果展示在 `shortplayweb/openspec`。

## 1. 网关视觉调用

- [x] 1.1 `build_vision_chain`：只保留 `capabilities.supports_vision` 模型，复用降级顺序
- [x] 1.2 `AIGateway.vision()`：图片 + 文本 → 文本；无候选时抛明确错误
- [x] 1.3 适配器支持 image block（OpenAI `image_url` / Claude `source`），本地 `/media` 路径转 base64

## 2. 视觉服务

- [x] 2.1 `analyze_image`：结构化描述（场景/人物/构图/氛围/文字/问题）
- [x] 2.2 `compare_with_script`：一致性分数 + 符合/不符合点，阈值 0.8
- [x] 2.3 `suggest_improvements`：改进建议 + `prompt_patch`
- [x] 2.4 `review_asset`：质检结论（含 needs_regeneration），预算为 0 时 skipped
- [x] 2.5 工具 `analyze_generated_image`（只读、按剧隔离）

## 3. 流程接入

- [x] 3.1 图片生成任务接入自动质检，写 `asset.metadata.quality`，失败不影响任务
- [x] 3.2 低质量只标记 + 给建议，不自动重生成（重生成仍走确认路径）
- [x] 3.3 视觉预算 `assistant_budget.max_vision_cost` 降级

## 4. 验证

- [x] 4.1 单元测试：路由过滤、图片编码、分析与一致性、建议、预算降级、工具隔离
- [x] 4.2 集成测试：生成任务质检写入、开关关闭无行为、失败静默
- [x] 4.3 回归：全量后端测试通过；`openspec validate` 通过
