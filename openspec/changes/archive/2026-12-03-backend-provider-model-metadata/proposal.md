# Proposal: 供应商模型元数据透传（上下文 / 免费 / 多模态）

> ✅ **解冻并归档（2026-12-08）**：用户指令解除冻结；后端与跨仓验收均已完成（前端 badges 3.6 真实后端冒烟 23/23 通过）。按 metadata → capability 顺序先行归档；capability 仍待 MVP 结论，D-032 对其余 change 继续生效。

> 由前端「AI 供应商模型分类标签」需求立项。遵循「后端改动落后端 openspec，由后端实现」：本变更的后端实施范围以 tasks.md 为准；前端已在 `shortplayweb` 的 `frontend-provider-model-badges` 中按可选字段展示。
>
> **归档顺序**：本 change 先于 `2026-12-03-backend-provider-model-capability` 归档（对方 proposal.md:128–130 已声明）；两者都修改 `model_catalog.py` 与 `ai-gateway/provider-management` capability，按 metadata → capability 顺序提交与归档，避免 spec delta 互相覆盖。

## Why

前端 AI 供应商页需要展示模型的只读分类标签：类型、多模态、供应商免费、上下文。当前后端发现接口只透传 `model_name / display_name / model_type`：

- `_live_openai_models` / `_live_claude_models` 丢弃了上游返回的 `context_length`、`pricing`、`architecture` 等元数据。
- `KNOWN_MODELS` 静态清单只有部分 `cost_config`，没有 `context_window` / `is_free` / `supports_vision`。
- 结果：前端即使支持标签，真实后端也没有数据可展示；只能显示模型类型。

## What Changes

- 在 `AIModel.capabilities`（已有自由 JSON，不改表结构）中约定以下可选键：
  - `context_window`：正整数 tokens；仅当上游明确返回时写入。
  - `is_free`：布尔；仅当上游明确表示供应商侧免费时写入。
  - `supports_vision`：布尔；仅当上游模型架构明确支持图像输入时写入。
- 实时发现（OpenAI 兼容 / Claude）解析上游 `/models` 响应中的显式字段并映射到上述键；缺失字段不写、不推断。
- 静态 `KNOWN_MODELS` 为已知模型补充上述键（按官方文档，不按模型名猜）。
- `GET /api/ai-gateway/providers/{id}/models/` 返回的 `models[]` 继续携带 `capabilities` / `cost_config`；`AIModelSerializer` 不变。
- 导入模型时保留这些 `capabilities`（现有 `import_provider_models` 已从发现结果取 `capabilities`，需确认 live 结果也带上）。

## Non-goals

- 不改 `AIModel` 表结构；不新增一等字段。
- 不按模型名/供应商名猜测上下文、免费或模态。
- 不把「供应商免费」换算成平台积分价；平台计费仍走 billing 闸。
- 不保证所有供应商都提供元数据；缺失时前端不展示。

## Capabilities

- ADDED `ai-gateway/provider-management`：发现结果携带可选能力元数据（落在既有 provider-management capability；不新建 `provider-model-discovery`，避免同一发现契约两处定义）。

## Impact

- `apps/ai_gateway/model_catalog.py`：live 映射与静态清单。
- `apps/ai_gateway/tests/test_model_discovery.py`：新增透传/缺省测试。
- 前端 `shortplayweb` 依赖此变更；后端未完成前，前端只验证「缺省不误标」。

## 验证

- 隔离 Django + 假 OpenAI/OpenRouter 兼容端点，返回 `context_length` / `pricing` / `architecture`，断言发现结果 `capabilities` 映射正确。
- 上游缺字段时断言不写 `context_window` / `is_free` / `supports_vision`。
- `pricing.prompt === 0 && pricing.completion === 0` 才可映射 `is_free=true`；部分字段为 0 不算。
