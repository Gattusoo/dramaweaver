# Proposal: 成本优化（主计划 3.3 缺口收尾）

## Why

主计划 3.3 成本优化 11 项中 3 项已交付（3.3.1 复杂度评估 / 3.3.8 成本预测 / 3.3.9 提前终止），剩余 8 项按双轨决议划入"企业扩展期"。用户决议（2026-11-22）：企业扩展期可本地实施项全部提前到当前实施，本变更覆盖 3.3.2/3.3.3/3.3.4/3.3.5/3.3.6/3.3.7/3.3.10/3.3.11 共 8 项，落地后 3.3 全组闭环。

## What Changes

### 1. 多级模型选择（3.3.2 / 3.3.3）

- `AgentConfig.assistant_models` JSONField（新迁移）：`{small, medium, large}` 三档 AIModel pk；缺省空 dict 回退 assistant_model 单档。
- `apps/ai_gateway/router.py` 新增 `select_model_for_task(agent_config, complexity, *, supports_tools=True)`：复杂度 <0.4 → small、0.4–0.7 → medium、>0.7 → large；档位未配置回退 assistant_model（再回退链首）。`supports_tools` 过滤与 assistant 候选链一致。
- 接线点：`runner.py` LLM 循环首次调用按本轮复杂度选档（复用 `_maybe_collaborate` 同款复杂度口径）；`compaction.py` 摘要/`session_tree.py` 分支摘要固定用 small 档（原 `summary_model` 语义升级，兼容既有 pk 配置）。

### 2. SmartCache 精确缓存（3.3.4 / 3.3.5）

- `apps/ai_gateway/models.py` 新增 `SmartCache`：provider_type/model/cache_key（SHA-256）/cache_value/payload_digest/hit_count/last_hit_at/created_at，`cache_key` 唯一索引。
- `apps/ai_gateway/smart_cache.py`（新）：`cache_key(model, messages, system)` 规范化序列化 + SHA-256；`get_cached(model, messages, system)` / `put_cached(model, messages, system, resp, ttl)` / `record_hit()`；过期惰性清理（读时判定 TTL，写时顺带清理 `SMART_CACHE_MAX_ROWS=500` 外的过期行）。
- 接线点：`gateway._route` CHAT 类型候选循环**前**查询（只缓存 CHAT——LLM 纯文本可重放，IMAGE/TTS/VIDEO 受理即计费不可缓存）；命中返回原响应并 `hit_count += 1`；`SMART_CACHE_ENABLED` 默认 false、`SMART_CACHE_TTL_S=3600` 进 settings + env.example。
- 失败安全：缓存层任何异常不阻断调用（log + 直接走模型）。

### 3. 语义缓存（3.3.6）

- 零依赖近似相似度（不重新引入 sentence-transformers，守住 uv.lock 瘦身成果）：`smart_cache.similarity(a, b)` = 字符 bigram Jaccard。
- 同 key 前缀（同模型）下相似度 >0.85 命中（bigram Jaccard 对中文近重复实测 0.75-0.82、无关文本 ≈0，0.85 为干净分界）。开关 `SEMANTIC_CACHE_ENABLED` 默认 false；关闭时查询侧完全不执行（与 L1 空段同型的零暴露语义）。
- 中文短文本（对白改写/分镜描述）bigram 覆盖率足够；文档明示这是近似方案，向量级精度留企业扩展期。

### 4. 批量处理（3.3.7）

- `apps/creation/assistant/batching.py`（新）：`plan_batch(shot_descriptions)` 将同场景多镜头合并为单次生成请求（描述拼接 + 分镜标记）；受 `BATCH_GENERATION_ENABLED` 默认 false 控制。
- 接线点：`propose_episode_script_edit` 新参数 `batch=True` 时走批量提案路径，生成的批量提案带 `batch_shot_count` 元数据；单镜头路径不变。
- 成本降低验证：mock 网关下断言 10 镜头合并为 ≤2 次调用（单次 prompt 上限切分）。

### 5. 成本优化报告（3.3.10）

- `GET /api/analytics/cost-optimization/report/?month=YYYY-MM`（admin）：月度聚合——缓存命中次数/命中率（SmartCache.hit_count 快照 + CostRecord 对比）、模型档位分布（CostRecord 按 model 聚合）、批量调用节省估算（批量提案计数 × 单次成本）。
- 数据来源全部既有表（CostRecord/SmartCache/TaskRecord），零新增埋点。

### 6. A/B 对比（3.3.11）

- 复用既有 `StrategyExperiment`（variants JSON + 报告端点）：新增 `cost_comparison` 实验类型，报告输出两组的 CostRecord 均值对比；不新建模型。

## Capabilities

### Changed

- `ai-gateway/chat`: 多级模型选择接线（select_model_for_task）
- `ai-gateway/smart-cache`（新 capability）: 精确 + 语义缓存
- `assistant/cost-optimization`（新 capability）: 批量处理、成本报告、A/B 对比

## Impact

- 代码：`router.py` / `gateway.py` / `models.py`（迁移 0022）/ `smart_cache.py`（新）/ `batching.py`（新）/ `runner.py` / `compaction.py` / `session_tree.py` / `analytics_views.py` / settings
- 兼容性：`assistant_models` 缺省空 dict 全部回退单档，行为与现状一致；两开关默认关，关闭时零行为变化；`summary_model` 既有 pk 配置继续有效
- 不受影响：计费/预算/熔断/限流链路（缓存命中不产生 CostRecord，省费即省扣）
- 风险：语义缓存近似相似度的误命中率（默认关闭 + 文档明示缓解）；缓存值膨胀（TTL + 行数上限缓解）
- 3.3.10"月度报告"、3.3.11"降本 30%"的生产统计口径待真实环境验证（本地验证逻辑正确性）
