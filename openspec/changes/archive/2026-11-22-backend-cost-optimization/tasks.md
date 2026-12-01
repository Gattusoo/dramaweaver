# Tasks

> 主计划 3.3 缺口收尾（3.3.2/3.3.3/3.3.4/3.3.5/3.3.6/3.3.7/3.3.10/3.3.11）。3.3.1/3.3.8/3.3.9 已有（estimate_task_complexity / estimate_task_cost / 预算提前终止）。

## 1. 模型与迁移

- [x] 1.1 `AgentConfig.assistant_models` JSONField（{small, medium, large} AIModel pk，缺省空 dict）；`SmartCache`（provider_type/model/cache_key 唯一/cache_value/payload_digest/hit_count/last_hit_at/created_at）；迁移 `0022` 前滚/回滚 + `makemigrations --check` 干净；验证：两模型可建可查、cache_key 唯一约束生效。

## 2. 多级模型选择（3.3.2 / 3.3.3）

- [x] 2.1 `router.select_model_for_task(agent_config, complexity, *, supports_tools=True)`：阈值 <0.4/0.4–0.7/>0.7 三档；档位未配置回退 `assistant_model`；`supports_tools` 过滤与 assistant 候选链一致；验证：三档各命中/未配置回退/无 supports_tools 模型跳过三组用例。
- [x] 2.2 runner 接线：助手轮首次模型调用按本轮复杂度选档传 `model=`；`compaction.py`/`session_tree.py` 摘要优先 small 档（兼容既有 `summary_model` pk 配置，`assistant_models.small` 次之）；验证：接线后既有 runner/compaction/session_tree 回归绿 + 摘要选档断言。

## 3. SmartCache 精确缓存（3.3.4 / 3.3.5）

- [x] 3.1 `smart_cache.py`：`cache_key(model, messages, system)`（规范化序列化 + SHA-256）/ `get_cached` / `put_cached` / TTL 惰性判定 / 写时清理过期行（`SMART_CACHE_MAX_ROWS`）；验证：命中递增/过期 miss/异常降级直连三组单测。
- [x] 3.2 gateway 接线：`_route` CHAT 候选循环前查询，命中返回原响应；IMAGE/TTS/VIDEO 不查；`ENABLE_SMART_CACHE` 关闭时零查询零写入；验证：双调用第二次命中且无新 CostRecord；非 CHAT 类型不写缓存。

## 4. 语义缓存（3.3.6）

- [x] 4.1 `similarity(a, b)` 字符 bigram Jaccard（零依赖）；同模型行内比对，>0.85 命中；`ENABLE_SEMANTIC_CACHE` 关闭时查询侧完全不执行；验证：近重复文本命中/无关文本不命中/关闭零暴露三组单测。

## 5. 批量处理（3.3.7）

- [x] 5.1 `batching.py` `plan_batch(descriptions)`（单批 10 条上限切分）+ `propose_episode_script_edit` batch 参数接线；`ENABLE_BATCH_GENERATION` 关闭时按普通单条处理；验证：10 镜头合并 ≤2 次调用断言（mock 网关）+ 开关关闭回退 + 批量提案带 `batch_shot_count` 元数据。

## 6. 成本报告与 A/B（3.3.10 / 3.3.11）

- [x] 6.1 `GET /api/analytics/cost-optimization/report/?month=`（admin）：缓存命中率、模型档位分布（CostRecord 按 model 聚合）、批量节省估算；无数据返回零计数；验证：有数据/无数据/权限三组用例。
- [x] 6.2 `cost_comparison` 实验类型 + 报告端点输出两组 CostRecord 均值对比；样本不足明示；验证：对比结论/样本不足两组用例。

## 7. 配置、文档与验收

- [x] 7.1 `ENABLE_SMART_CACHE`/`ENABLE_SEMANTIC_CACHE`/`ENABLE_BATCH_GENERATION`（默认 false）+ `SMART_CACHE_TTL_S=3600` + `SMART_CACHE_MAX_ROWS=500` 进 settings + env.example；配置接线测试（默认值 + 模板含键）。
- [x] 7.2 docs/API.md：成本优化报告端点、批量提案参数、多级模型选择配置说明、缓存开关行为。
- [x] 7.3 回归：gateway / router / runner / compaction / session_tree / analytics 既有套件分批全绿；全量套件通过。
- [x] 7.4 验收：`openspec validate --strict` 通过；`validate --all` 全绿；Django check + makemigrations --check 干净；主计划规划表追加本变更行（3.3 转已交付）。
