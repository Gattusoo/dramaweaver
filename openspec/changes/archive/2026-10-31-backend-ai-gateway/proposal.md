# Proposal

## Why

生产链路的每一步都依赖 AI 模型调用（LLM 生成剧本、TTS 合成语音、图像模型生成画面、视频模型图生视频）。需要一个统一的 AI 网关层屏蔽各家 API 差异、实现多 provider 降级、熔断保护、限流控制和成本统计。AI Gateway 是 pipeline-engine 和 production-steps 的前置依赖。

## What Changes

- 实现 4 类 AI 适配器（LLM / TTS / IMAGE / VIDEO）统一接口，屏蔽各家 API 差异
- 实现路由层：从 AgentConfig 读取主模型 -> 熔断检查 -> 限流检查 -> 调用适配器
- 实现 A+B 混合降级：配方级 failover_chain（方案 A）为空时 fallback 全局 provider.priority（方案 B）
- 实现熔断器（Circuit Breaker）：CLOSED / OPEN / HALF_OPEN 三态，状态存 Redis
- 实现 Redis 限流：RPM（每分钟请求数）+ 并发数控制
- 实现指数退避重试
- 实现成本统计：每次调用计算费用并写入 CostRecord
- 实现 Provider 健康状态 API（GET /api/ai-gateway/status/）
- 实现 AIProvider / AIModel CRUD API
- 实现 AgentConfig CRUD + 克隆 API

## Capabilities

### New Capabilities

- `ai-gateway/adapters`: 4 类适配器统一接口——LLMAdapter（generate/stream）、ImageAdapter（generate/supports_reference）、TTSAdapter（synthesize/list_voices）、VideoAdapter（image_to_video/check_status/retrieve_result），各家 provider 实现各自适配器
- `ai-gateway/routing-failover`: 路由与降级——3 层路由决策（模型选择 -> 熔断检查 -> 限流检查）、A+B 混合降级链解析、熔断器三态状态机、Redis RPM+并发限流、指数退避重试
- `ai-gateway/cost-tracking`: 成本统计——按模型类型计算费用（LLM 按 token、IMAGE 按张、TTS/VIDEO 按秒）、写入 CostRecord、关联 TaskRecord
- `ai-gateway/provider-management`: 供应商管理——AIProvider/AIModel CRUD API、AgentConfig CRUD + 克隆 API、连接测试端点、Provider 健康看板 API

### Modified Capabilities

无（新增网关层，调用 data-model 中的 AIProvider/AIModel/AgentConfig 实体）

## Impact

- **代码**: `shortplay/ai_gateway/`（新增包: adapters.py, router.py, circuit_breaker.py, rate_limiter.py, cost_tracker.py）、`shortplay/views.py`（AIGatewayViewSet, AIProviderViewSet, AIModelViewSet, AgentConfigViewSet）
- **依赖**: redis（Celery 也需要）、httpx 或 aiohttp（异步 HTTP 调用）
- **配置**: settings.py（Redis 连接配置）、pyproject.toml（redis, httpx）
- **前置**: backend-data-model, backend-auth-permissions
