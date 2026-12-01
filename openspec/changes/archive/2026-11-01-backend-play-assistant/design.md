# Design

## Overview

    前端面板 ── POST /messages/ ──► Django View ── 创建 TaskRecord(ASSISTANT_TURN)
        ▲                                │ .delay()
        │ GET /events/?cursor=           ▼
        └──────── Redis Stream ◄── Celery run_assistant_turn
                                         │ loop: gateway.chat() → tools → ...
                                         ▼
                                ORM（只读） / AssistantProposal（写）

agent 不直接修改业务数据，写类工具只生成 AssistantProposal。真正落库只发生在用户调用 apply 接口时，这条路径和 LLM 无关。

## D1 数据模型

    AssistantSession
      play FK, user FK, agent_config FK(null)
      title, status: ACTIVE | ARCHIVED
      total_cost Decimal, total_tokens int
      created_at, updated_at

    AssistantMessage
      session FK, seq int（会话内递增）
      role: user | assistant | tool
      content JSON        # Anthropic 风格 content blocks，原样回放给模型
      task_record FK(null) # 本条消息所属轮次
      created_at

    AssistantProposal
      session FK, message FK, play FK
      kind: OUTLINE | EPISODE_SCRIPT | SCENE | SHOT
      target_asset FK(null), target_scene FK(null), target_shot FK(null)
      base_version int     # 生成提案时目标资产的版本号
      payload JSON         # 新的文本或结构化字段，仅限白名单字段
      summary text         # agent 对修改的说明
      impacted_asset_ids JSON
      status: PENDING | APPLIED | DISCARDED | STALE
      applied_asset FK(null), applied_by FK(null), applied_at

    AgentConfig += assistant_model FK(AIModel, null), assistant_failover JSON,
                   assistant_budget JSON  # {max_cost, max_iterations, max_tool_calls}
    TaskType    += ASSISTANT_TURN

一轮对话对应一条 TaskRecord，取消、失败、费用统计都沿用现有机制，费用看板也能直接看到助手的开销。

## D2 Gateway tool calling

`LLMAdapter.chat(messages, system, tools, parameters) -> {content_blocks, stop_reason, usage, model}`

- 统一使用 Anthropic 风格的 content blocks（text / tool_use / tool_result）。OpenAICompatLLMAdapter 内部负责与 `tool_calls` / `role=tool` 互转
- `Gateway.chat(agent_config, *, play, task_record, ...)` 复用熔断、限流、降级和计费逻辑；降级链取 `assistant_failover`，没配置时取 `llm_failover`，并过滤掉不支持工具调用的模型（判断依据是 `AIModel.capabilities.supports_tools`，使用已有的 JSON 字段，无需迁移）
- V1 不做 token 级流式输出。每次模型返回后整块推送文本，延迟可以接受，降级逻辑也简单。真正的流式输出放到 V2

## D3 Agent 循环（Celery）

    run_assistant_turn(record_id):
      session = record → session；play 从 session 取，不信任模型传入的 play_id
      for i in range(max_iterations):
          check cancelled → emit("cancelled") 并退出
          check session.total_cost < max_cost，否则 emit("budget_exceeded")
          resp = gateway.chat(history, tools=TOOLS)
          保存 assistant 消息，emit("message", blocks)
          if stop_reason != tool_use: break
          for call in tool_uses:
              result = TOOLS[call.name](session, **call.input)  # 参数做 schema 校验
              保存 tool_result，emit("tool_result" / "proposal")
      emit("done")

- 同一会话同一时刻只允许一个运行中的轮次，POST messages 时如果已有在跑的轮次，返回 409
- 历史裁剪：保留最近 N 轮，更早的 tool_result 替换成摘要占位，避免上下文过长
- 工具结果中的资产文本属于不可信数据，放在 tool_result 里，不拼进 system prompt

## D4 工具集（V1）

只读：

| 工具 | 返回 |
|---|---|
| get_play_overview | 标题、类型、状态、集数、角色列表、当前检查点 |
| get_outline | 最新 READY 大纲文本与 asset_id、version |
| get_episode_script(episode_number) | 剧本文本、场景列表 |
| get_scene(scene_id) | 场景字段与镜头列表 |
| get_task_status | 最近 TaskRecord 摘要 |
| get_cost_summary | 本剧费用汇总 |

写（只生成提案）：

| 工具 | 可改字段 |
|---|---|
| propose_outline_edit | text |
| propose_episode_script_edit(episode_number) | text、scenes[].{description, mood, location, time_of_day} |
| propose_scene_edit(scene_id) | description、mood、location、time_of_day |
| propose_shot_edit(shot_id) | dialogue、visual_prompt、action_note、emotion_tag |

提案创建时计算 impacted_asset_ids，依据是 AssetDependency 加上层级关系（大纲 → 所有剧本，场景 → 下属镜头的分镜、图片、音频、视频）。

## D5 事件流

Redis Stream key：`assistant:session:{id}`，事件格式为 `{type, seq, data}`，type 取值 `message | tool_call | tool_result | proposal | error | budget_exceeded | cancelled | done`。保留 24 小时，持久化数据以数据库为准。

- `GET /events/?cursor=<id>&wait=25`：XREAD BLOCK 长轮询，返回事件列表和新的 cursor
- 不做 SSE 主通道：WSGI 下 SSE 和长轮询一样都会占用 worker，而长轮询更好鉴权，断线重连也更简单

## D6 提案应用

`POST /api/assistant/proposals/{id}/apply/  {redo?: bool}`

    transaction.atomic + select_for_update(play)
    1. can_write_play(user, play)，否则 403
    2. play.status ∈ {PAUSED_AT_*, COMPLETED}，否则 409
    3. proposal.status == PENDING；目标当前 READY 版本 != base_version → 标记 STALE，返回 409
    4. 新建 Asset(version = max+1, READY, metadata.text, metadata.source="assistant",
       metadata.proposal_id)，旧版本标记 SUPERSEDED
    5. 同步结构化字段：Scene / Shot 使用 update，不使用 get_or_create
    6. 同一目标的其他 PENDING 提案标记 STALE
    7. redo=true 时，对受影响的最小粒度调用 pipeline.redo（会产生费用，前端需二次确认）
    8. 写 ReviewLog(decision=MODIFIED, comment=summary)

处于 PAUSED_AT_* 时，应用提案不会自动 approve，继续流水线仍然走原来的审核按钮。

## D7 权限

- 会话：只有本人可读写，管理员可读
- 提案：短剧成员可见，只有 can_write_play 的用户可以 apply 或 discard
- 消息接口限流：每用户每分钟 10 条，复用 rate_limiter

## D8 实施修正（对照现有代码核对后补充）

- **前置修复已完成**：created_by/owner 写入、approve 条件 UPDATE 幂等（`checkpoints._claim_resume` + `CheckpointConflict` → 409）、声线解绑、`Asset._bump_version` 版本递增均已在代码中，`test_assistant_prereqs.py` 覆盖；任务组 0 只做验证
- **模型放在 shortplay 应用内**：`shortplay/assistant/models.py` 定义，由 `shortplay/models.py` 末尾导入，迁移仍在 shortplay（不新增 INSTALLED_APPS 与独立迁移链）
- **事件流后端**：`ai_gateway.redis_client` 的存储抽象只有 KV，没有 Stream。`assistant/events.py` 自带后端：配置 Redis 时用 XADD/XREAD BLOCK（`MAXLEN~1000`，key TTL 24h）；未配置 Redis 时用进程内实现（条件变量支持阻塞读）。无 Redis 时 Celery 本就只能 eager 同进程执行，因此进程内实现语义一致；cursor 统一为 Redis Stream ID 格式 `ms-seq`
- **提案过期判定**：Scene/Shot 没有版本化资产，`base_version` 只对 OUTLINE / EPISODE_SCRIPT 有意义。提案另存 `base_snapshot`（目标可编辑字段的当前值），apply 时任一不一致即 STALE
- **apply 不触发流水线**：新资产变为 READY 会经 post_save 进入 `handle_asset_ready`（大纲 READY 会派发全部分集剧本）。apply 在实例上设置 `_skip_pipeline_dispatch`，`_asset_post_save` 遇到该标记跳过派发；版本递增、旧版本 SUPERSEDED、current_* 外键照常
- **剧本提案中的场景**：只更新已存在的 scene_number（`update`），不新建、不删除；提案时出现不存在的 scene_number 直接返回工具错误
- **redo 最小粒度**：SHOT → `redo_shot`，SCENE → `redo_scene`，EPISODE_SCRIPT → 对该集每个场景 `redo_scene`（不能用 `redo_episode`，它会重新生成剧本、覆盖刚应用的内容），OUTLINE 不支持 redo（重新生成全部剧本会覆盖已有编辑），请求 redo 时返回 400
- **轮次互斥**：`AssistantSession.running_task` 外键 + 行锁判定；记录处于终态或 RUNNING 超过 15 分钟（worker 崩溃）视为空闲。派发用 `transaction.on_commit`，避免 worker 读不到未提交的 TaskRecord
- **取消**：`run_assistant_turn` 不用通用 `_run`（其成功收尾会把 CANCELLED 覆盖成 SUCCESS），自行管理生命周期；PENDING → RUNNING 用条件 UPDATE，未开始就被取消的轮次直接结束
- **历史一致性**：重建历史时，没有对应 tool_result 的 tool_use（轮次中途失败/取消）补一条 `is_error` 的占位 tool_result，保证 tool_use/tool_result 成对
- **费用**：模型调用的 CostRecord 以 `provider_type=LLM` 记账（ProviderType 无 CHAT），关联 ASSISTANT_TURN TaskRecord；会话累计费用 = 该会话所有轮次 TaskRecord.cost 之和

## Risks

- 提案中的文本可能和 Scene/Shot 结构化字段不一致：apply 时以 payload 为准，统一写回两边
- 模型不支持 tools：配置保存时校验 supports_tools，运行时降级链为空则直接报错，不会静默退化成纯文本
