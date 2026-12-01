# Tasks: /code-review max 全量审查剩余项修复

## A. ai_gateway 安全与正确性

- [x] A.1 **SSRF 防护**：新增 `security.validate_base_url(url)`（仅 http/https；硬封链路本地/云 metadata；私网/回环需 `AI_GATEWAY_ALLOW_LOCAL_BASE_URL=True` 放行，本地 Ollama/ComfyUI 场景）；`AIProviderSerializer.validate_base_url` 入库前校验；`provider_test` 对存量 base_url 复验（失败 400 不发起请求）；错误回显改 `classify_test_error` 分类文案（超时/鉴权失败/不可达/HTTP N），不回显 `str(exc)`
  - 验证：test_review_remediation.ValidateBaseUrlTests×10 + ProviderCrudSsrfTests×4 + ProviderTestSsrfTests×3 + ClassifyTestErrorTests ✓
- [x] A.2 **api_key 脱敏**：`AIProviderSerializer.api_key_encrypted` 改 `write_only=True`，GET 返回 `has_key` SerializerMethodField；适配器读取侧不变
  - 验证：ProviderCrudSsrfTests（GET 不含明文 key；has_key 真假两态）✓
- [x] A.3 **非幂等重试**：`gateway._try_provider` 对 `provider_type∈{IMAGE,VIDEO,TTS}` 的 5xx/超时 `break` 不重跑（LLM/CHAT 保持指数退避；429 被拒未受理仍重试）
  - 验证：NonIdempotentRetryTests（IMAGE/TTS 单次尝试，LLM 3 次尝试）✓
- [x] A.4 **generate() 解析对齐**：新增 `adapters.raise_on_error_envelope`（200+error→业务 RuntimeError）；`OpenAICompatLLMAdapter.generate` 用 `(data.get('choices') or [{}])[0]` + `message.get('content') or ''`；`from_openai_response`（chat 路径）同样加 error envelope 检查
  - 验证：GenerateParsingTests×4（error envelope / choices:[] / content:null / 正常）✓

## B. 字幕与成本正确性

- [x] B.1 **翻译行映射**：`translate_subtitle_track` 按 `_NUMBERED_LINE` 正则编号匹配（"1." / "1、" / "1:" / "1）"），前言/尾注按溢出丢弃，缺失条目回退原文且其余不偏移
  - 验证：test_distribution SubtitleTranslationTest（前言不错位/行数不足回退/乱序编号匹配）✓
- [x] B.2 **TTS 成本按时长**：`cost_estimator.estimate_generation_cost` 用 `_strip_punct(对白)/4字每秒` 估语音时长（每条保底 0.5s），breakdown 带秒数；`preview.cost_estimate` 按秒类型（AUDIO/VIDEO/PREVIEW/TRAILER）优先读资产实测 `metadata.duration_seconds`，AUDIO 无实测兜底对白字数，完全无时长兜底 1s/资产
  - 验证：test_cost_estimator（speech_seconds 断言 + 长对白过阈值测试）+ test_preview（VIDEO 实测 90s×3=135.00 过确认阈值）✓
- [x] B.3 **字幕烧录对齐**：`_align_subtitles` 数量匹配但缺段时逐条补位（缺段条目接前一条目末尾，其余按各自段落起点）；数量不匹配（分镜重做）时按比例缩放到合成时间线 `[首段起点, total]`（调用点传 total）
  - 验证：test_ffmpeg_quality.SegmentAndEncodeTests（缺段补位 + 比例缩放两测试）✓

## C. 运维与韧性

- [x] C.1 **import 计数**：`import_provider_models` 目标名保序去重（重复计入 skipped）；`bulk_create` 后按 DB 实际存在对账（`model_name__in=targets` 回查），ignore_conflicts 丢弃的不计入 imported
  - 验证：ImportCountingTests（重复名去重计数与 DB 行数一致；重复导入全 skipped）✓
- [x] C.2 **task 韧性**：`_TASK_RETRY` 策略（`autoretry_for=_TRANSIENT_ERRORS`[网关链耗尽/httpx 超时传输/连接超时]、`max_retries=3`、指数退避 jitter、`soft_time_limit=1800`/`time_limit=1900`）套用到全部 15 个流水线 `@shared_task`（tasks.py sed 批量）；`_run` 经 `_retry_pending` 镜像 Celery autoretry 判定（autoretry_for 内 + 非直接调用 + 名额未耗尽）：重试挂起时保持 RUNNING 不落 FAILED，耗尽/直接调用落 FAILED。重试/超时经 task-class 配置全局生效（优于 send_task 逐条传参，覆盖重试派发路径）。`run_assistant_turn`（runner）有独立生命周期+重复投递守卫，不纳入
  - 验证：TaskResilienceTests×5（镜像判定三态/挂起保 RUNNING/耗尽落 FAILED/直接调用落 FAILED/全任务策略挂载）✓
- [x] C.3 **熔断原子性**：`record_failure` CLOSED→OPEN 跃迁前 `set_nx(transition, ex=cooldown)` 抢占本周期唯一名额——并发越界失败只有抢到者 `_open`（不重复后推 cooldown_until）；抢占者崩溃名额随 TTL 自愈；`record_success`/`reset` 清除名额
  - 验证：BreakerTransitionAtomicityTests（模拟交错不重复打开 + 名额归还可再打开）✓

## D. 收尾

- [x] D.1 全量 `apps.ai_gateway`(96) + `apps.creation`(606) + `apps.distribution`(15) 测试绿，共 717
- [x] D.2 `openspec validate 2026-11-12-code-review-max-remediation` 通过
