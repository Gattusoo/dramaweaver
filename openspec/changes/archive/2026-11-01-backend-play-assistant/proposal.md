# Proposal

## Why

现有的"智能体"（AgentConfig）只是固定流水线的配置，用户想改某集台词、加强某个反转，只能手工 PATCH 资产文本，或者整段 redo。我们需要一个对话式创作助手：用户用自然语言描述修改意图，agent 读取短剧上下文后生成可审阅的修改提案，用户确认后以新版本落库。

## What Changes

- ai_gateway 新增 tool calling 能力：`LLMAdapter.chat()` 由 Claude 和 OpenAI 兼容适配器实现，降级链只在支持工具调用的模型之间切换
- AgentConfig 新增 `assistant_model`（可空，为空时回退到 `llm_model`）和会话预算字段
- 新增模型：AssistantSession、AssistantMessage、AssistantProposal；TaskType 新增 ASSISTANT_TURN，每轮对话对应一条 TaskRecord，费用复用 CostRecord
- 新增 Celery 任务 `run_assistant_turn`：执行 agent 循环，事件写入 Redis Stream，前端通过流式接口或长轮询订阅
- V1 工具集：只读查询，加上大纲、分集剧本、场景、镜头的文本改写提案；agent 不能直接写库，也不能触发重生成
- 提案应用接口：权限校验、状态门禁（仅 PAUSED_AT_* / COMPLETED）、base_version 乐观锁、新版本资产、同步 Scene/Shot 结构化字段，可选同时触发 redo
- 前置修复（已完成）：Play / AssetLibrary / AgentConfig 创建时补上 created_by / owner，approve 增加状态幂等校验，声线可置空解绑

## Non-goals

- agent 不会替代 state_machine 和 dispatcher，流水线编排保持不变
- V1 不提供图片、视频、TTS 重生成工具，也不提供角色、声线、审核、发布工具
- 不切换到 ASGI，也不引入 Django Channels

## Capabilities

### New Capabilities

- `assistant/session`：会话、消息、对话轮次执行与事件流
- `assistant/proposal`：提案生成、应用、丢弃与过期判定
- `ai-gateway/tool-calling`：多轮消息与工具调用的统一接口

### Modified Capabilities

- `pipeline`：approve 幂等；文本类资产版本递增
- `data-model`：AgentConfig 新增字段；创建接口自动写入归属用户

## Impact

- **代码**：shortplay/ai_gateway/adapters.py、gateway.py；新增 shortplay/assistant/（models、tools、runner、views）；tasks.py、views.py、urls.py、pipeline/checkpoints.py
- **依赖**：无新增，Redis 和 Celery 已经在用
- **前端**：对应 shortplayweb 的 frontend-play-assistant
