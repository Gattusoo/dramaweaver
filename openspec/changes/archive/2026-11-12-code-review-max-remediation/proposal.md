# Proposal: /code-review max 全量审查剩余项修复

## Why

`/code-review max` 对全量业务代码做了一次深度审查，报出 14 项问题。其中 4 项（`/start/` 越权、`is_template` 租户泄漏、publish 缺成片视频校验、`production_stats` 误计 in_progress）已于本次快修落地并通过回归测试。本变更收纳剩余 10 项，分三个集群：

### A. ai_gateway 安全与正确性集群（admin 范围，但影响凭证/计费安全）

1. **provider_test SSRF**：`/providers/{id}/test/` 不校验 `base_url`，管理员可让服务器请求任意内网地址（含云 metadata `169.254.169.254`），且把原始 `str(exc)` 回显给客户端，泄露内网拓扑。`base_url` 是普通 URLField，无 `check_url` 校验，流入所有适配器的 httpx 调用。
2. **api_key 明文返回**：`AIProviderSerializer` 把 `api_key_encrypted` 原样返回（可写、未脱敏），任何 admin GET 都在 JSON 里拿到各供应商的 live API key。字段名带 encrypted 但存储与传输均未加密（`adapters.get_api_key` 当明文读）。
3. **非幂等重试双计费**：重试循环对 IMAGE/VIDEO/TTS 这类**服务端已受理即计费**的非幂等生成，在 5xx/超时时整段重跑。FluxImageAdapter 超时但 provider 已受理+计费 → 重试再生成一张图、再计一次费，且留下孤儿 task id 不轮询。
4. **generate() 解析脆弱**：`OpenAICompatLLMAdapter.generate` 直接索引 `data['choices'][0]['message']['content']`，provider 返回 200+error envelope / `choices:[]` / `content:null`（带 tool_calls 时）时抛 KeyError/IndexError/TypeError，烧光重试后降级。兄弟方法 `chat()` 用 `(data.get('choices') or [{}])[0]` 已防御，`generate()` 没对齐。

### B. 字幕与成本正确性（用户可达）

5. **字幕翻译行号错位**：`translate_subtitle_track` 把 LLM 输出行按位置 `lines[i]` 映射到 cue，不校验返回行数==条目数。LLM 多输出一句前言 → 全部翻译错位一格，超出的条目静默回退中文。
6. **TTS 成本按镜头数而非秒数**：`estimate_generation_cost` 与 `preview.cost_estimate` 把 TTS 单价 × 对白镜头**个数**，忽略实际对白时长。5 个 ~10s 对白镜头：估算 0.02×5=0.10，真实 0.02×50s=1.00，~10× 低估，可压掉 `requires_confirm`（阈值 ¥1.00）安全门。
7. **字幕烧录 fallback 偏移**：`_align_subtitles` fallback 仅按 `starts[0]` 整体偏移、保留各条原始 start/end，忽略 per-shot 段落起点与 xfade 重叠。条目数≠对白镜头数时（如分镜重做后某对白镜头 IMAGE 未 READY → 段缺失），烧录字幕在 xfade 压缩时间线上漂移。

### C. 运维与韧性

8. **import_provider_models 计数不准**：`imported` 在 `bulk_create` 前就把每个目标名 append，重复名被计两次，`ignore_conflicts=True` 静默丢弃的冲突被误标为 imported，返回计数与实际插入行数不符。
9. **流水线 task 无 autoretry/time_limit**：所有 `@shared_task` 未声明 `autoretry_for`/`max_retries`/`time_limit`，dispatcher 用 `send_task` 不带重试/超时选项。LLM 503 → TaskRecord FAILED 后无自动重试，流水线卡在 SCRIPTING；长 i2v / ffmpeg 仅靠内部 1800s 超时，无 Celery time_limit 兜底，可无限占用 worker。
10. **熔断 record_failure 非原子**：INCR 后 read-state 再 check-then-act，两个并发失败可都走 CLOSED→OPEN 分支各调一次 `_open`，把 cooldown_until 往后推一个周期，延迟恢复。

## What Changes

### A. ai_gateway 安全与正确性

- **SSRF 防护**：`base_url` 入库前经 `check_url`（拒绝私有/回环/链路本地/云 metadata 段，仅允许 http/https）；`provider_test` 复用该校验，失败返回 400 而非发起请求；错误回显改为分类文案（"连接超时"/"鉴权失败"/"不可达"），不回显原始 `str(exc)`。
- **api_key 脱敏**：`AIProviderSerializer` 的 `api_key_encrypted` 改为 write-only（POST/PUT 接收明文写入，GET 返回脱敏占位如 `••••••••` 或布尔 `has_key`）；适配器读取侧不变。
- **非幂等重试**：区分 `provider_type`——LLM（幂等，可重试）/ IMAGE·VIDEO·TTS（非幂等）：后者的 5xx/超时仅记失败降级，不整段重跑；或改为有限单次重试且记孤儿 task 供回收。
- **generate() 解析对齐 chat()**：`(data.get('choices') or [{}])[0]` 取首 choice，`message.content` 缺失时降级为空串而非抛异常；200+error envelope 识别 `data.get('error')` 并抛为业务错误。

### B. 字幕与成本正确性

- **翻译行映射**：`translate_subtitle_track` 校验 `len(lines)==len(entries)`；不等时按 cue 起止时间做对齐容错（或要求 LLM 按编号输出并在解析时按编号匹配），前言/合并行不污染 cue。
- **TTS 成本按时长**：`estimate_generation_cost`/`cost_estimate` 的 TTS 项改为单价 × Σ 对白时长（秒，从 shot.dialogue 或音频时长估算），而非 × 镜头数；VIDEO 同理按资产时长。
- **字幕烧录对齐**：`_align_subtitles` fallback 在条目数≠镜头数时，按每条 cue 的相对偏移逐条对齐到对应 shot 段落起点，而非整体 `starts[0]` 偏移。

### C. 运维与韧性

- **import 计数**：`import_provider_models` 先去重目标名，`bulk_create` 后按实际 `created` 计数（或比对前后行数），`imported`/`skipped`/`failed` 与 DB 实际一致。
- **task 韧性**：给流水线 `@shared_task` 加 `autoretry_for=(AIGatewayError, httpx.TimeoutException, ...)` + `max_retries` + `soft_time_limit`/`time_limit`；dispatcher `send_task` 透传重试/超时选项。重试不与 TaskRecord FAILED 冲突（重试内不标 FAILED，仅最终失败标）。
- **熔断原子性**：`record_failure` 的 INCR→check→open 用 Redis 事务（MULTI/EXEC 或 Lua）或 `INCR` 后基于返回值原子判断（INCR 返回值即该次失败序号，仅返回值==threshold 的那次调 `_open`），消除双开。

## Non-goals

- **不重构 ai_gateway 凭证存储**为独立 secrets manager（仅做 GET 脱敏 + 写入保持现状；真加密/KMS 另立变更）。
- **不重写字幕翻译为时间轴对齐算法**（仅修行数校验与编号匹配，保证不错位；高质量对齐待真实 LLM 评测）。
- **不改熔断器为分布式锁**（用 INCR 返回值的原子语义即可，不引入 Redlock）。
- **不把流水线 task 改为 Celery group/chord**（仅补重试/超时声明，调度结构不变）。
- 4 项已快修项（`/start/`、`is_template`、publish 视频、production_stats）不在本变更范围。
