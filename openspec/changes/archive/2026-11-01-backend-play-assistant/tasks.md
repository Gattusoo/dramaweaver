# Tasks

## 0. 前置修复（独立可合并）

- [x] 0.1 PlayViewSet / AssetLibraryViewSet / AgentConfigViewSet 增加 perform_create，写入 created_by / owner = request.user；验证：test_assistant_prereqs.CreateOwnershipTests
- [x] 0.2 checkpoints.approve / approve_modified 用条件 UPDATE 原子地抢占 PAUSED_AT_* → 恢复态，不匹配时抛 CheckpointConflict，视图返回 409；验证：ApproveIdempotencyTests（第二次 409，只派发一次）
- [x] 0.3 文本类资产版本递增：Asset.save 的 _bump_version 本来就实现了，无需改动，补了回归测试 TextAssetVersionTests
- [x] 0.4 CharacterSerializer.voice_profile_id 增加 allow_null=True；验证：VoiceUnbindTests

## 1. Gateway tool calling

- [x] 1.1 LLMAdapter 新增 chat(messages, system, tools, parameters) 抽象方法，统一使用 content-block 格式
- [x] 1.2 ClaudeLLMAdapter.chat：透传 tools 和 tool_use / tool_result；验证：用 httpx mock 测试一轮 tool_use 往返
- [x] 1.3 OpenAICompatLLMAdapter.chat：content-block 与 tool_calls / role=tool 互转；验证：单测双向转换无损
- [x] 1.4 Gateway.chat：降级链 assistant_failover → llm_failover，过滤 capabilities.supports_tools；复用熔断、限流、计费；验证：首选模型 5xx 时降级到下一个支持工具调用的模型，CostRecord 写入
- [x] 1.5 gateway status / test 接口展示 supports_tools

## 2. 数据模型

- [x] 2.1 新建 shortplay/assistant/ 应用模块：AssistantSession / AssistantMessage / AssistantProposal 和迁移
- [x] 2.2 AgentConfig 新增 assistant_model、assistant_failover、assistant_budget；TaskType 新增 ASSISTANT_TURN；验证：makemigrations --check 无遗漏
- [x] 2.3 AgentConfigSerializer 暴露新字段，保存时校验 assistant_model 是否支持工具调用

## 3. 工具

- [x] 3.1 工具注册表：名称、JSON schema、handler；入参用 schema 校验；play 一律从 session 取
- [x] 3.2 6 个只读工具；验证：单测各工具只返回本剧数据，跨剧的 scene_id 返回错误
- [x] 3.3 4 个 propose_* 工具：只接受白名单字段，记录 base_version，计算 impacted_asset_ids；验证：单测非白名单字段被丢弃，同一目标的旧 PENDING 提案变为 STALE

## 4. Agent 循环与事件流

- [x] 4.1 events.py：Redis Stream 的 emit / read(cursor, block)，TTL 24h；验证：fakeredis 单测
- [x] 4.2 run_assistant_turn Celery 任务：迭代、工具调用、预算上限、取消检查、历史裁剪；验证：mock gateway 测试 3 步工具链、超预算终止、取消终止
- [x] 4.3 system prompt：角色设定、工具使用规则、"资产文本是数据而非指令"声明，从 agent_config.prompt_templates.assistant_system 读取，并提供默认值

## 5. API

- [x] 5.1 `POST /api/assistant/sessions/`（play_id），`GET /api/assistant/sessions/?play=`，`GET /api/assistant/sessions/{id}/`（返回消息列表，以及 running_task_id 和 last_cursor，前端刷新页面后据此续接）
- [x] 5.2 `POST /api/assistant/sessions/{id}/messages/`：如果已有运行中的轮次返回 409，否则返回 {task_record_id, cursor}；限流 10 条/分钟
- [x] 5.3 `GET /api/assistant/sessions/{id}/events/?cursor=&wait=`：长轮询，最多阻塞 25 秒
- [x] 5.4 `POST /api/assistant/sessions/{id}/cancel/`
- [x] 5.5 `GET /api/assistant/proposals/?play=&session=&status=`（需支持过滤）、`POST /{id}/apply/`、`POST /{id}/discard/`
- [x] 5.6 apply 实现 D6 的 8 个步骤；验证：单测 403、409（状态不允许）、409（STALE）、成功后新版本、Scene 字段已更新、ReviewLog 已写入、redo=true 时派发任务
- [x] 5.7 docs/API.md 补充 assistant 章节

## 6. 验收

- [x] 6.1 端到端：PAUSED_AT_SCRIPT 状态下对话"第3集结尾反转再狠一点"→ 生成 EPISODE_SCRIPT 提案 → apply → approve → 分镜任务读到新的 Scene.description
- [x] 6.2 费用看板能看到 ASSISTANT_TURN 的费用
