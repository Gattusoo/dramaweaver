# Tasks

## 1. 依赖与配置

- [x] 1.1 添加 redis, httpx 到 pyproject.toml
- [x] 1.2 settings.py 配置 Redis 连接（CACHE 配置）
- [x] 1.3 uv sync 安装依赖

## 2. 适配器层

- [x] 2.1 定义 LLMAdapter 接口（generate, stream_generate）
- [x] 2.2 实现 OpenAILLMAdapter, DeepSeekLLMAdapter, QwenLLMAdapter
- [x] 2.3 定义 ImageAdapter 接口（generate, supports_reference）
- [x] 2.4 实现 DALL_EImageAdapter, SDImageAdapter(ComfyUI), FluxImageAdapter
- [x] 2.5 定义 TTSAdapter 接口（synthesize, list_voices）
- [x] 2.6 实现 CosyVoiceTTSAdapter, AzureTTSAdapter
- [x] 2.7 定义 VideoAdapter 接口（image_to_video, check_status, retrieve_result）
- [x] 2.8 实现至少一个 VideoAdapter（可灵或海蝶 API）

## 3. 路由与降级

- [x] 3.1 实现 AIGateway 主入口（接收 task_type + agent_config，返回结果）
- [x] 3.2 实现路由层（读 AgentConfig 主模型 -> 熔断检查 -> 限流检查）
- [x] 3.3 实现 A+B 降级链解析（配方级 failover -> 全局 priority）
- [x] 3.4 实现指数退避重试（1s, 2s, 4s）
- [x] 3.5 降级时跳过已尝试 + 熔断中的 provider

## 4. 熔断器

- [x] 4.1 实现 CircuitBreaker 类（CLOSED/OPEN/HALF_OPEN 三态）
- [x] 4.2 Redis 存储 provider 健康状态（consecutive_errors, state, last_failure_time）
- [x] 4.3 配置阈值（error_threshold=5, cooldown_seconds=30）

## 5. 限流

- [x] 5.1 实现 RPM 限流（Redis INCR + EXPIRE）
- [x] 5.2 实现并发数限流（Redis INCR/DECR）
- [x] 5.3 实现排队等待逻辑（5s 超时后降级）

## 6. 成本统计

- [x] 6.1 实现 CostCalculator（LLM按token / IMAGE按张 / TTS按秒 / VIDEO按秒）
- [x] 6.2 每次调用后创建 CostRecord
- [x] 6.3 更新 TaskRecord.cost 和 Asset.cost

## 7. API 端点

- [x] 7.1 AIProviderViewSet CRUD（IsAdminOnly 权限）
- [x] 7.2 AIModelViewSet CRUD（IsAdminOnly 权限）
- [x] 7.3 AgentConfigViewSet CRUD + clone 端点
- [x] 7.4 GET /api/ai-gateway/status/（Provider 健康看板）
- [x] 7.5 POST /api/ai-gateway/providers/{id}/test/（连接测试）

## 8. 验证

- [x] 8.1 测试适配器调用（至少 LLM + IMAGE 各一家）
- [x] 8.2 测试降级链（主模型失败后自动切换）
- [x] 8.3 测试熔断器（连续失败后 OPEN，冷却后 HALF_OPEN）
- [x] 8.4 测试限流（超 RPM 后降级）
- [x] 8.5 测试成本统计（CostRecord 正确创建）

## 依赖关系

- 前置: backend-data-model, backend-auth-permissions
- 后续: backend-pipeline-engine, backend-production-steps
