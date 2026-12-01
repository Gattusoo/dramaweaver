# Design: 成本优化

## D1 多级模型选择

- `assistant_models = {small, medium, large}` 三档 AIModel pk。`select_model_for_task(config, complexity)` 阈值：<0.4 / 0.4–0.7 / >0.7（与 MEMORY_L3_TIERS 复杂度分档一致）。
- 档位模型须 supports_tools（走 `build_chat_chain` 同款过滤）；未配置档位回退 `assistant_model`，再回退候选链首。
- runner 接线：本轮复杂度已在 `_maybe_collaborate` 前算过，传给 gateway.chat(model=...)（既有参数，零签名变更）。
- compaction/session_tree 摘要：`summary_model`（既有）> `assistant_models.small` > 默认链。

## D2 SmartCache

- key = SHA-256(model_id + 规范化 messages + system)；`payload_digest` 单独存（同 key 查命中计数用）。
- 只缓存 CHAT：LLM 纯文本可重放；IMAGE/TTS/VIDEO 受理即计费，缓存会绕过扣费语义。
- TTL 惰性判定（读时 created_at + ttl < now → miss）；写时顺带清理过期行（上限 SMART_CACHE_MAX_ROWS）。
- 原子性：get-or-put 用 `update_or_create`（cache_key 唯一）。
- 失败安全：try/except 包裹，任何缓存异常降级为直连（对齐反馈注入/L3 注入的容错模式）。

## D3 语义缓存

- 字符 bigram Jaccard（零依赖）：`set(a[i:i+2] for i in range(len(a)-1))` 交集/并集比。
- 只在同 model 内比对（同 model 的 key 前缀段查询，行数上限内全扫）；>0.85 命中（实测近重复 0.75-0.82、无关 ≈0，0.85 为干净分界）。
- 关闭时 `semantic` 查询侧完全不执行；误命中风险由默认关闭 + prompt 高度重复场景（同剧批量改写）兜底。

## D4 批量处理

- `plan_batch(descriptions)`: 拼接为编号清单单次 prompt；超 10 条切分多批（单批 10 条上限）。
- 只覆盖对白/描述类**提案生成**（propose_episode_script_edit batch 参数），不触碰派发管线（IMAGE/TTS 受理即计费不可回滚）。

## D5 成本报告

- 月度窗口按 CostRecord.created_at 聚合；缓存命中从 SmartCache.hit_count 取增量。
- A/B 复用 StrategyExperiment（kind=cost_comparison），报告端点输出两组 CostRecord 均值。

## D6 开关与配置

- `SMART_CACHE_ENABLED` / `SEMANTIC_CACHE_ENABLED` / `BATCH_GENERATION_ENABLED` 默认 false
- `SMART_CACHE_TTL_S=3600` / `SMART_CACHE_MAX_ROWS=500`
- 全部进 settings + env.example；FeatureFlagWiringTests 模式测试
