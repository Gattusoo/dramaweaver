# Design

## Overview

AI Gateway 是所有 AI 调用的统一入口。通过适配器层屏蔽各家 API 差异，路由层实现模型选择+熔断+限流，降级层实现 A+B 混合 failover，成本层记录每次调用费用。

## 架构

    Celery 任务层 (ScriptTask / ImageTask / TTSTask / VideoTask)
         |
         v
    +------------------------------------------+
    |              AI Gateway                   |
    |                                          |
    |  +--------+ +--------+ +--------+       |
    |  | 路由层  | | 降级层  | | 限流层  |       |
    |  +--------+ +--------+ +--------+       |
    |  +--------+ +--------+ +--------+       |
    |  | 熔断器  | | 重试层  | |成本统计 |       |
    |  +--------+ +--------+ +--------+       |
    +--------------------+---------------------+
                         |
    +--------+ +---------+ +---------+ +--------+
    |  LLM   | |   TTS   | |  IMAGE  | | VIDEO  |
    | 适配器  | |  适配器  | |  适配器  | | 适配器  |
    +--------+ +---------+ +---------+ +--------+
    OpenAI     Azure       DALL-E      可灵 API
    DeepSeek   CosyVoice   SD/ComfyUI  海螺 API
    Qwen       FishSpeech  Flux        Runway API
    Claude     ElevenLabs  即梦 API    Pika API

## 适配器统一接口

### LLMAdapter
- generate(prompt, system, params) -> {text, usage, model}
- stream_generate(prompt, system, params) -> Iterator[{text, usage}]

### ImageAdapter
- generate(prompt, ref_images, params) -> {image_bytes, url, usage}
- supports_reference() -> bool

### TTSAdapter
- synthesize(text, voice_id, params) -> {audio_bytes, duration, usage}
- list_voices() -> [VoiceInfo]

### VideoAdapter
- image_to_video(image_url, params) -> {task_id}
- check_status(task_id) -> {status, progress}
- retrieve_result(task_id) -> {video_bytes, url, duration}
（云端视频生成是异步的，需要轮询）

## 路由决策流程

1. 读取 AgentConfig 中的主模型 FK -> 确定 AIModel -> 确定 AIProvider
2. 检查熔断器状态: OPEN 则跳过该 provider
3. 检查限流: 超过 RPM 或并发数则等待或降级
4. 调用适配器 -> 成功则记录成本返回
5. 失败则重试（指数退避: 1s, 2s, 4s），重试耗尽后降级

## A+B 降级链解析

1. 读 AgentConfig 的配方级 failover 字段（方案 A）
2. 有值 -> 按数组顺序尝试
3. 为空 -> 查同 type 的 active AIProvider 按 priority 排序（方案 B）
4. 跳过已尝试的 + 熔断中的 provider

## 熔断器状态机

    CLOSED (正常) --错误计数>=阈值--> OPEN (熔断,不发请求)
    OPEN --冷却时间到--> HALF_OPEN (放1个探测请求)
    HALF_OPEN --探测成功--> CLOSED
    HALF_OPEN --探测失败--> OPEN (更长的冷却)

状态存 Redis（多 worker 共享）

## 限流（Redis 实现）

- RPM: INCR provider:{id}:rpm, EXPIRE 60s, 超限则拒绝/排队
- 并发: INCR provider:{id}:conc, 请求完 DECR, 超限则排队
- 排队策略: 短暂等待(5s)后仍超限则降级

## 文件影响

- shortplay/ai_gateway/__init__.py
- shortplay/ai_gateway/adapters.py (4类适配器 + 各家实现)
- shortplay/ai_gateway/router.py (路由决策 + 降级链解析)
- shortplay/ai_gateway/circuit_breaker.py (熔断器)
- shortplay/ai_gateway/rate_limiter.py (Redis限流)
- shortplay/ai_gateway/cost_tracker.py (成本计算)
- shortplay/views.py (AIGatewayViewSet, ProviderViewSet等)
- pyproject.toml (redis, httpx)
- settings.py (Redis配置)
