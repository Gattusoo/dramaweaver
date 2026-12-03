# Tasks: 供应商模型元数据透传

## 1. 实时发现映射

- [ ] 1.1 `_live_openai_models` 解析 `context_length` / `architecture` / `pricing`，映射到 `capabilities.context_window` / `supports_vision` / `is_free`
- [ ] 1.2 `_live_claude_models` 仅在响应显式提供时映射；缺失不写
- [ ] 1.3 字段类型异常/缺失时忽略，不影响模型列表返回

## 2. 静态清单

- [ ] 2.1 `KNOWN_MODELS` 为官方文档明确的模型补充 `context_window` / `is_free` / `supports_vision`
- [ ] 2.2 未核实的模型保持空 `capabilities`，不按名称推断

## 3. 导入与序列化

- [ ] 3.1 `import_provider_models` 确认 live/static 的 `capabilities` 均落库
- [ ] 3.2 `GET /api/ai-gateway/providers/{id}/models/` 与 `AIModelSerializer` 契约不变（仅自由 JSON 内容变化）

## 4. 测试与联调

- [ ] 4.1 `test_model_discovery.py` 增加完整元数据映射测试
- [ ] 4.2 增加缺字段/部分零价/非法类型测试，断言不推断
- [ ] 4.3 前端 `frontend-provider-model-badges` 真实后端正例验收（多模态/免费/上下文）

## 依赖

- 前端 change：`shortplayweb/openspec/changes/frontend-provider-model-badges`
- 前端在真实后端完成前只验证「缺省不误标」；正例标记 blocked。
