# Design

## Context

见 proposal.md - Why。前端 `frontend-play-assistant` 的 tasks 备注列出了一组「需后端序列化器提供」的字段。这份清单属于后端契约规划，按仓库边界迁入本变更。2026-11-14 核对现网代码确认全部已实现，本设计只记录这些字段的语义与依赖关系，供主 spec 固化。

## Decisions

### D1：会话字段由服务端派生，不接受客户端写入

`running_task_id` 取 `active_task(session)` 的 id（无运行中轮次为 `null`）；`last_cursor` 取 Redis Stream 最新 cursor（初始 `"0-0"`）；`max_cost` 取当前生效 `assistant_budget.max_cost`，未配置为 `null`，配置时以字符串返回（Decimal 精度）。

- **理由**：三者都是运行时/配置派生值，客户端写入没有意义；前端刷新后据此续接事件流、显示费用上限。
- **替代**：让前端自行计算（被否——cursor 在 Redis、运行态在 TaskRecord，前端无法可靠推导）。

### D2：提案展示字段由服务端计算，payload 保持原样

`target_label` 按 `kind` 生成中文展示名（大纲 / 第 N 集剧本 / 第 N 集 · 场景 M / … · 镜头 K / 角色 · 名字 等）；`impacted_summary` 对 `impacted_asset_ids` 按 `asset_type` 计数，无影响资产返回 `{}`；`base_snapshot` 为提案生成时目标的字段快照，随提案序列化返回，供前端渲染 diff 与展示过期原因。

- **理由**：展示名与计数依赖关联对象（Episode/Scene/Shot/Character/Asset），逐条在前端拼装会产生 N+1 请求与角色/场景命名不一致；服务端已有 `propose_*` 工具写入的快照。
- **替代**：前端按 `kind` + 目标 id 再请求关联对象（被否——N+1 且跨权限边界）。

### D3：apply 409 携带最新 status，依赖错误信封透传

提案 apply 冲突时视图返回 `{detail, status: proposal.status}`（HTTP 409）。统一渲染器需把 `status` 透传到信封顶层，前端才能不额外回查就切到 STALE。

- **依赖**：`platform/api-conventions` 的错误体附加字段透传，已在 `2026-11-14-backend-error-envelope-extra` 落地（`CustomJSONRenderer` 错误分支保留非冲突顶层字段）。
- **兼容**：未带附加字段的错误输出不变；本契约只在 409 冲突响应上使用。

### D4：AgentConfig 助手字段写读不对称

写侧使用 `assistant_model_id`（PrimaryKeyRelatedField，`source="assistant_model"`，write_only）；读侧使用 `assistant_model`（嵌套 `AIModelSerializer`，read_only）。`assistant_failover` 接受 AIModel id 数组，`assistant_budget` 接受 `{max_cost, max_iterations, max_tool_calls}`。`assistant_model_id` 与 failover 中的模型均须 `capabilities.supports_tools=true`。

- **理由**：前端表单编辑只需要 id（避免整对象回传），列表展示需要模型名/Provider 等嵌套信息；与既有主模型（`llm_model` / `llm_model_id`）的约定保持一致。
- **替代**：统一返回 id（被否——前端需要二次查模型才能显示名称）。

## Risks / Trade-offs

- [序列化器重构误删/改名上述字段] → 主 spec 固化字段清单 + 契约回归测试；前端类型层同步会显式报错
- [impacted_summary 为空对象] → 前端按可选字段处理，不渲染影响区（与既有约定一致）
- [max_cost 字符串 / null 双形态] → 前端直接展示字符串，不做浮点运算；null 表示未配置上限

## Migration Plan

无迁移。契约为现网行为，spec 固化 + 测试补充即可；回滚 = 还原 spec/测试提交（不改生产代码）。

## Open Questions

（无）
