# Tasks: 供应商模型元数据透传

## 1. 实时发现映射

- [x] 1.1 `_live_openai_models` 解析 `context_length` / `architecture` / `pricing`，映射到 `capabilities.context_window` / `supports_vision` / `is_free`
- [x] 1.2 `_live_claude_models` 仅在响应显式提供时映射；缺失不写
- [x] 1.3 字段类型异常/缺失时忽略，不影响模型列表返回

## 2. 静态清单

- [x] 2.1 `KNOWN_MODELS` 为官方文档明确的模型补充 `context_window` / `is_free` / `supports_vision`
  > 实施注记：现有静态清单仅含 IMAGE/TTS/VIDEO，官方文档未给出可核实的 context/free/vision 键；按 2.2 保持空，不按名称推断。
- [x] 2.2 未核实的模型保持空 `capabilities`，不按名称推断

## 3. 导入与序列化

- [x] 3.1 `import_provider_models` 确认 live/static 的 `capabilities` 均落库
- [x] 3.2 `GET /api/ai-gateway/providers/{id}/models/` 与 `AIModelSerializer` 契约不变（仅自由 JSON 内容变化）

## 4. 测试与联调

- [x] 4.1 `test_model_discovery.py` 增加完整元数据映射测试
- [x] 4.2 增加缺字段/部分零价/非法类型测试，断言不推断
- [x] 4.3 前端 `frontend-provider-model-badges` 真实后端正例验收（多模态/免费/上下文）
  > 跨仓任务：在 `shortplayweb` 验收，本仓不代做。2026-12-08 验收通过：badges change 14/14；`npm run smoke:backend -- --test provider_discovery_smoke` 23/23（隔离 Django :8011、临时 sqlite、stub Celery，无付费生成）；正例 `context_window=128000` / `supports_vision` / `is_free` 徽标与导入回读均通过；证据见 `shortplayweb/openspec/changes/frontend-provider-model-badges/evidence.md` 与 `test-results/observability/smoke-backend.jsonl`（2026-12-08T13:45:33Z）。

## 依赖

- 前端 change：`shortplayweb/openspec/changes/frontend-provider-model-badges`
- 前端在真实后端完成前只验证「缺省不误标」；正例标记 blocked。
