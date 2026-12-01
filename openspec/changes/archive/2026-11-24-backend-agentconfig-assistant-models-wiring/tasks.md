# Tasks

## 1. 序列化器接线

- [x] 1.1 `AgentConfigSerializer.Meta.fields` 补 `assistant_models`；新增 `validate_assistant_models`：dict 校验（非 dict 400）、键白名单 `small|medium|large`（未知键 400）、档位值为 AIModel pk 或 null、指向模型须 `model_type=LLM` + `is_active=true` + 供应商启用；`medium`/`large` 另须 `capabilities.supports_tools=true`（`small` 允许无工具模型，供压缩/摘要以 `supports_tool_calls=False` 消费），不满足 400 带字段级错误
  - **交叉约束（来自 `2026-11-25-backend-user-credentials-consumption-gaps` §3.3）**：三档模型还须调用 `apps.ai_gateway.credentials.is_model_usable_for_user(request.user, model)`，不可用 → 400 字段错误使用 helper 的 reason；与 `AgentConfigSerializer.validate()` 既有的主模型/降级链可用性校验保持一致
  - 验证：PATCH `{"assistant_models": {"small": 1, "medium": 2, "large": 3}}` 成功回显；`{"mid": 1}` 400；`{"small": null}` 成功（PATCH 按档合并，仅清 small）；`{"small": <无工具 LLM>}` 成功；非 LLM / medium·large 无工具 / 停用模型各 400；含他人 custom 模型或本人无凭证 custom 模型 400
- [x] 1.2 读侧确认：GET 详情/列表回显 `assistant_models` 原始 dict；未配置回显 `{}`（模型 default）
  - 验证：未配置配方 GET 返回 `{}`；配置后 PATCH 其他字段不丢失 assistant_models
- [x] 1.3 既有用例回归：agent-config 套件全绿；`assistant_model_id` 工具调用校验行为不变
  - 验证：`pytest apps/creation/tests/test_agent_config*.py`（或等价位置）通过

## 2. 契约文档

- [x] 2.1 `docs/API.md`：配方字段清单补 `assistant_models`（三档语义、空=单档回退、校验规则）；与 `select_model_for_task` 的复杂度分档说明互相引用
  - 验证：文档与实现一致（抽查 PATCH 行为）
