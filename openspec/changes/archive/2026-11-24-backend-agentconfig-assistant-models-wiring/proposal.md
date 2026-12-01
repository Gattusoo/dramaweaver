# Proposal: AgentConfig 多级助手模型序列化接线

> 由前端会话按「后端改动落后端 openspec，由后端实现」惯例立项：只写规划文档，不改 .py / 迁移。前端对应消费变更为 `shortplayweb/openspec/changes/frontend-cost-optimization-consumption`（任务 2.2）。

## Why

后端 `2026-11-22-backend-cost-optimization`（已归档）交付了多级模型选择：`AgentConfig.assistant_models` JSONField（`apps/creation/models/agent.py:34`，`{small, medium, large}` 三档 AIModel pk），`select_model_for_task(agent_config, complexity, ...)`（`apps/ai_gateway/router.py:221`）已接线 runner 首调（`runner.py:630-633`，复杂度 <0.4 → small、0.4-0.7 → medium、>0.7 → large）与 compaction/session_tree 摘要（固定 small 档，`compaction.py:479-486`）。

但 `AgentConfigSerializer` 的 `fields` 白名单**不含 `assistant_models`**（`apps/creation/serializers/agent.py:97-108`）——通过 API 提交该字段被 ModelSerializer 静默忽略，读侧也不回显。结果：

- 三档模型**不可经 API 配置**，只能进数据库手改，`agent-maturity-upgrade` 3.3.2/3.3.3「多级模型选择」对配置者不可达；
- 前端成本优化消费变更的配置 UI（提交 `assistant_models`）无法交付——加了控件就是「保存必静默丢失」。

与 `max_collab_cost`（phase2 修复）/`max_tool_attempts` 三字段（`2026-11-16-backend-assistant-harness-budget-wiring` 修复）的缺口**同构**：消费方读取、序列化器不接的错配。这是该模式在本仓库的第三次复发。

## What Changes

- `AgentConfigSerializer.Meta.fields` 补 `assistant_models`（读写对称：提交可写、响应回显）。
- 校验 `validate_assistant_models`：值为 dict，键仅接受 `small` / `medium` / `large`（多余键 400）；每档值为 AIModel pk 或 null（清空档位）；指向的模型须为 `model_type=LLM`、`is_active=true` 且供应商启用；`medium`/`large` 另须 `capabilities.supports_tools=true`，`small` 允许无工具模型（供压缩/摘要以 `supports_tool_calls=False` 消费），否则 400。PATCH 按档合并，`null` 删除该档；`{}` 清空全部；PUT 整体替换。
- 缺省语义保持：空 dict / 缺省字段 = 单档回退（`select_model_for_task` 已实现，不动）。
- 不加迁移（字段与迁移 `0022_agentconfig_assistant_models` 已存在）。

## Non-goals

- 不改 `select_model_for_task` / runner / compaction 的选档逻辑（行为已交付且 `test_cost_optimization` 覆盖）。
- 不动 SmartCache/语义缓存/批量处理的任何接线。
- 不做 `summary_model` 的退役（既有 pk 配置继续优先，属后端既有兼容语义）。

## Capabilities

### Modified Capabilities

- `data-model/ai-config`：`AgentConfig 助手模型字段契约` 的 `assistant_models` 三档字典纳入序列化白名单与校验（requirement 正文补三档契约 + scenario；现有 requirement 已含 assistant_budget 白名单，本变更只扩 assistant_models 维度）。

## Impact

- **代码**：`apps/creation/serializers/agent.py`（fields +1 行、validate 函数 +~20 行）。
- **测试**：新增——PATCH `assistant_models` 三档成功并回显；空 dict 成功；null 清档成功；未知键 400；非 LLM / 不支持工具 / 停用模型 400；既有 agent-config 用例保持绿。
- **兼容性**：纯放宽（新增可写字段），存量配置不受影响；未配置时读侧回显 `{}`（模型 default=dict）。
- **前端联动**：解封 `frontend-cost-optimization-consumption` 任务 2.2（多级模型配置提交）的后端前置。
