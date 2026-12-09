# Design：MVP 期间协议家族收敛（D-034 补充设计）

> 本文件仅为 D-033 触发的行为性修改补充设计与审查记录，不改变 MVP 轻量启动方式的其余部分。
> 契约见同 change `specs/ai-gateway/adapters/spec.md`、`model-discovery/spec.md`、`rate-limit/spec.md`；决策见 decision-log D-034。

## 0C：openai_compat 全能力实时发现（2026-12-07 用户反馈「图像/视频拉不到模型」）

问题：`fetch_provider_models` 原以 `provider_type == "LLM"` 决定实时拉取资格
（TTS 有 OpenRouter 特例），IMAGE/VIDEO 供应商一律回退静态清单——IMAGE 只有
dall-e-3/gpt-image-1，VIDEO 为空，混合模态聚合供应商（agnes）的图像/视频模型
拉不到。

方案：实时拉取资格改为按**协议家族**：

- `openai_compat`（含协议为空/别名解析）：所有 provider_type 尝试
  `GET {base_url}/models`；类型建议沿用三档（upstream_metadata / 
  name_heuristic / unknown），不因供应商类型强制覆盖。
- `openai_responses` / `anthropic_messages` / `gemini_generate`：LLM 线格式，
  沿用 `provider_type=LLM` 判定。
- `custom` 家族实现：无标准目录端点，只走静态清单。
- OpenRouter TTS 特例目录（`/audio/speech/models`）**优先**于通用 `/models`：
  TTS 供应商先试特例，不适用（非 openrouter.ai 返回 None）或失败再走通用
  路径，两者都失败回退静态。任何异常不抛 500。

覆盖（`test_model_discovery.py` 58 tests OK / ai_gateway 350 OK）：
IMAGE 供应商 live + 三档建议、VIDEO 404 回退（断言确实尝试 `/models`）、
custom 不拉取（断言零请求）、TTS 特例优先（特例成功不发通用请求）、特例
形状不可识别/失败回退通用、两目录均失败回退静态、`models_path` 覆盖（仅
openai_compat 生效）、未配置协议走特例。真实环境：provider 10/11
（base_url 补 `/v1` 后）`source=live` 12 模型，`agnes-image-*`→IMAGE、
`agnes-video-*`→VIDEO（name_heuristic/low）；provider 5 TTS 特例回归 44 模型。

## 0D：Agnes 视频 JSON 协议（2026-12-08 单镜头验证）

问题：model 36 `agnes-video-2.5-flash`（provider 10 `openai_compat`）走
`OpenAIVideosAdapter` 的 multipart 创建，被上游 `POST /v1/videos` 以
「该接口仅支持 Content-Type: application/json」拒绝；`input_reference` 是
禁止字段。真实请求探测（2026-12-08）得到创建契约：

- 必填 `model` / `prompt` / `mode`；`mode` 有效值至少含 `text`（文生视频）、
  `keyframe`（首尾帧）、`reference`（参考素材）；本期仅使用 `text` / `keyframe`。
- 图生视频：`mode="keyframe"` + `first_frame=<绝对 http(s) 图片 URL>`（可选
  `last_frame`）；`image_url` / `image_urls` / `first_frame_image` /
  `input_reference` 均被拒；`size` 只允许 `720P`，`quality` 是响应字段且
  作为请求字段被拒。
- `seconds` 可提交，整数范围 [4, 12]（上游原始探测：`3` → 400
  `min=4,max=12`；`10` 创建成功）；不提交时默认 `"5"`。适配器会先把
  请求时长裁剪到 [4, 12] 再发送，不会把 3 这类越界值发给上游。
- 创建返回 `{id, task_id, status:"queued", seconds:"5", size:"720P"}`；
  轮询 `GET /v1/videos/{id}` 的状态为 `queued` → `in_progress` → `completed`
  （不是 OpenAI 适配器假定的 `processing`）。`metadata.url` 给出结果地址，
  但仅作诊断；`GET /v1/videos/{id}/content` 直接返回 mp4 字节。
- 免费档有速率限制：短时间重复提交会返回 429。VIDEO 属非幂等生成，适配器
  与网关均不对**同一节点**重试或重新提交（若配置了其他 VIDEO 候选，路由层
  仍可能降级到下一节点并提交新任务）；适配器直接抛错，需人工重跑（单镜头
  验证时会遇到，等待配额恢复即可）。
- 免费档视频队列会满：创建返回 503 `video_queue_full`（2026-12-09 实测三次，
  原始 JSON 请求与适配器路径一致）；同样不重试，需等队列恢复后重跑
  （3.1b 因此待重试）。
- 实测 keyframe 任务约 128s 完成；产物 720x720 h264 24fps 5.18s（跟随首帧
  方形比例，合成阶段按 `_cover(canvas)` 裁成竖屏）；同模型 `text` 任务
  1280x720 h264 5.18s，说明方形输出来自首帧而非模型上限。

方案：新增 `custom` 家族单能力实现 `agnes_video`（VIDEO），由模型级
`api_protocol` 覆盖（provider 10 保持 `openai_compat` 服务 LLM/IMAGE）。
注册表（`PROTOCOLS` + `PROTOCOL_ADAPTERS`）、写侧（仅 VIDEO 可写）、
`/adapters/` families 展示与运行时错配拒绝一并生效；custom 家族只走静态
目录，因此该键推荐模型级使用；provider 级写侧允许（`provider_type=VIDEO`），
但目录为静态空清单，不作为推荐用法。

- 创建：JSON `POST {base}/videos`，body 只从白名单构造（`model` /
  `prompt` / `mode` / `first_frame` / `last_frame` / `seconds`），不复制
  gateway parameters，避免带入 `image_url` 等上游禁忌字段。
- `prompt` 为空时发送固定默认微运动文案（上游强制非空；管线仅在
  ShotDirecting 时注入 prompt，关键镜头实验须显式提供运镜/动作描述）。
- `duration` 取整并裁剪到 [4, 12] 作为 `seconds` 字符串；发生裁剪记
  `param_invalid` 警告（复用既有 warning 体系）。
- 轮询 id 取创建响应的 `id`（缺失回退 `task_id`）并校验为不含 `/` 的非空
  字符串；状态映射 `queued`→`pending`、`in_progress`→`processing`、
  `completed`→`completed`、`failed`→`failed`，
  `canceled`/`cancelled`/`expired` 视为失败，未知状态继续轮询；
  `wait=False` 只提交并返回 `pending=true` + `task_id`（管理端连通性测试）。
- 完成后取 `/content` 字节为 `video_bytes`，`duration_seconds` 取创建或
  轮询响应的 `seconds` 数值；`metadata.url` 不用于下载（避免绕过 SSRF）。
- 超时/轮询上限沿用视频默认（300s）；实测 128s，留余量。管理端连通性测试
  以 `wait=False` 传占位 URL，若上游在提交期校验图片可达性可能报错，属已知
  风险（真实调用走管线资产 URL）。
- 若模型参数契约为 strict 且未在 capabilities 声明 `last_frame_image`，
  既有协商机制会裁剪该参数；需要尾帧时须在模型契约中声明。

未决：管线仍按「配置了 `video_model` 即全镜头 i2v」触发，3.2 的
「全量 20 镜跑 vs 按镜头开关」决策未做；本次只做单镜头验证与协议实现。
2026-12-09 用户决定「先 B 后 A」：先加按镜头选择器跑 2-3 个关键镜头，
再评估是否全量 20 镜（见 0E）。

## 0E：按镜头图生视频选择器（3.2 实验 B，2026-12-09）

问题：管线当前只要 `AgentConfig.video_model` 非空就对**每个**有画面的
Shot 调用图生视频（`_compose` → `_make_segment` → `_video_segment`）。
3.2 要先验证 2-3 个关键镜头相对 Ken Burns 的效果差距；全量 20 镜在免费档
队列上耗时不可控，且单镜失败会静默降级，难以归因。

方案：复用 `Play.gen_params`（已有 JSONField 与 PATCH 写路径，无需迁移、
无前端依赖），新增键 `video_shot_ids`；合成时解析为本集的选择集合，
`_make_segment` 仅对命中的 Shot 调用 `_video_segment`。`_video_segment`
本身不改（协议/降级/计费守卫保持原样）。

语义（契约见 change `specs/production/video-composition/spec.md`）：

- 键缺省或 `null`：沿用既有行为——video_model 非空即全量尝试 i2v。
- 整数数组：元素是 Shot PK；仅本集命中者尝试 i2v，其余 Ken Burns。
- 空数组：本集全部 Ken Burns（显式关闭，不发起 VIDEO 调用）。
- 元素必须是整数（bool 不算），且必须属于该剧；否则合成（含预览）
  fail-closed，报明确错误，不发起 VIDEO、不创建 VIDEO/PREVIEW 资产、
  不改 Episode 成片字段（校验在读取本集 shots 后、临时目录与任何素材
  下载前进行；无分镜/缺画面也先报选择器错误）。
- 属于本剧其他分集的 ID 在当次分集合成时忽略（多分集共用一个 Play 级键）。
- 重复 ID 按集合去重；选择器不影响镜头顺序、画面计划时长、配音/字幕
  对齐与失败降级（音效/BGM/转场由配方与素材决定，选择器不读写它们，
  不在本契约的比较范围内）。
- `compose_video` / `render_preview` 产出的 VIDEO/PREVIEW 资产
  `metadata.i2v_shots` 记录实际成功使用图生视频的 Shot ID 列表，
  按分集镜头顺序排列；失败降级的镜头不列入，预览恒为空列表。
  `_export_composition` 等剪辑导出路径不在本契约范围。真实跑片后据此
  判断是否发生静默降级（免费档队列 503/超时会降级）。
- 预览仍 `allow_i2v=False`：即使选中也不调用图生视频。
- `video_shot_ids` 不进 `resolve_gen_params` 的 `effective`：该层结果会写入
  IMAGE 资产的生成规格与指纹，视频选择变化不应使图片复用失效；docs 明确它
  仅由合成消费，实际结果经 `metadata.i2v_shots` 回显。

不做 `Shot` 字段/迁移的理由：本次是效果对比实验，改为独立字段需要迁移、
序列化/端点、权限与前端接线（R2 WIP=1 下跨仓成本高）；若 3.3 结论为保留，
另立 change 转正（`Shot.video_enabled` 或等价字段）并在 tasks 5.5 拆除本捷径。

真实运行注意：Agnes 免费档队列可超过适配器默认 300s 轮询上限（2026-12-09
实测一次提交在 300s 内未完成、恢复轮询后 completed）。3.2c 跑片时在 worker
进程设 `AGNES_VIDEO_POLL_CEILING`（如 900）并检查成片 `i2v_shots` 是否
等于所选镜头，避免把静默降级误判为视频生效。3.2c 实测：选集 [9,13,24]，
三次 i2v 整链成功，compose 882.8s，`i2v_shots=[9,13,24]`，新成片
74.7s/1080x1920；镜内帧差显著高于 Ken Burns（细节见 tasks 3.2c）。

用户指出：协议不应按 LLM/TTS/IMAGE/VIDEO 各指定一套，而应按 API 家族区分
（OpenAI 兼容 / OpenAI Responses / Anthropic 兼容 / Gemini 兼容 / 自定义）。
Magpie（yetone/magpie）的网关做法可作参照：网关按 OpenAI Chat / OpenAI
Responses / Anthropic Messages / Gemini 接收并互转；供应商注册只给 URL 或
兼容协议；模态是模型/请求元数据，不是协议维度；自定义端点也须兼容上述协议。

目标：协议 = 线缆家族；`model_type` = 能力；同一 `openai_compat` 供应商下
混合模态模型无需逐模型配协议。

## 0F：CogVideoX 视频协议（2026-12-09 单镜头验证）

问题：用户 2026-12-09 新增智谱 CogVideoX-Flash key（provider 13）。原配置
`api_protocol=openai_compat`、`base_url` 为完整端点
`https://open.bigmodel.cn/api/paas/v4/videos/generations`；但智谱视频 API
不是 OpenAI Videos 兼容形态：JSON 创建 `POST {base}/videos/generations`，
轮询 `GET {base}/async-result/{id}`，成功结果在 `video_result[0].url`
（签名 mp4），与 `OpenAIVideosAdapter` 的 multipart `/videos` +
`/videos/{id}` + `/content` 完全不同。

真实探测（2026-12-09，provider 13 真实 key）得到契约：

- 创建返回 `{id, request_id, task_status:"PROCESSING"}`；轮询状态
  `PROCESSING` → `SUCCESS` / `FAIL`；成功含 `video_result[{url,
  cover_image_url}]`；`url` 是签名 mp4 地址（下载不带上游 Authorization）。
- `image_url` 支持公网 URL 或 Base64；实测商汤 OSS 24h 预签名 URL 上游拉不到
  （创建 200、任务 FAIL `1210`），纯 Base64（无前缀）与
  `data:image/jpeg;base64,` 均可成功；本项目远端资产须先转 Base64（一次性
  脚本按 720x1260 JPEG 编码，base64 约 70KB）。
- 输出跟随首帧竖图比例：1024x1792，5.11s，37fps，无音轨；右下角有
  「AI生成」水印（免费档）。
- `duration` 支持 5/10 秒（10s 任务约 67s）；`size` 支持 `1080x1920`
  （t2v 实测 SUCCESS）；`fps` / `quality` / `with_audio` 未验证，本期不发送。
- 并发约 3 个任务，第 4 个创建 429（`1302`）；管线串行调用不受影响。
- 单镜 i2v 约 50–60s；适配器整链 55.5s，CostRecord 0，`video_seconds=5`。

方案：新增 `custom` 家族单能力实现 `cogvideox`（VIDEO），适配器
`CogVideoXVideoAdapter`；provider 13 改为 `api_protocol=cogvideox`、
`base_url=https://open.bigmodel.cn/api/paas/v4`；新增模型 40
`cogvideox-flash`（VIDEO）。创建 body 只从白名单构造：`model` / `prompt` /
`image_url` / `duration` / `size`；`duration` 映射到 5/10（≤5→5、
>5→10），映射记 `param_invalid`；`last_frame_image` 不支持（记
`param_unsupported`，链式实验该模型无尾帧过渡）；`aspect_ratio`
9:16/16:9/1:1 → `size`；其余不发送。轮询 id 取 `id` / `request_id` 并校验；
`SUCCESS` 从 `video_result[0].url` 下载（不带 Authorization，避免把平台 Key
发给签名存储域）；`duration_seconds` 取本次有效时长；`wait=False` 只提交。

对 3.4c 的影响：CogVideoX 无尾帧能力，5 条链式镜（9→10、10→11、13→14、
20→21、24→25）退化为普通 i2v；免费档成片带右下角水印，评分时计入画面观感。
远端竖图 URL 须转 Base64 传入（一次性跑片脚本处理），不能直接把预签名
URL 交给上游。

## 方案

- **注册表**：`PROTOCOLS` 五族，每族声明 `family`、`label`、`types`、
  `path_uses_model`；`PROTOCOL_FAMILIES` 五族展示名。`custom` 族下保留既有
  厂商实现（comfyui_workflow / bfl_async / azure_speech / cosyvoice_http /
  edge_speech / minimax_t2a / kling_async / hailuo_async），各自单能力。
- **别名**：旧按能力协议名（openai_chat / openai_images / openai_audio_speech /
  openai_videos / custom_openai 等）仅作写入别名，`normalize_protocol` 归一为
  `openai_compat`；读侧 `to_representation` 回显归一值；不迁移 DB。
- **分派**：`build_adapter` 先 `protocol_matches_type` 校验，不匹配抛
  `protocol_capability_mismatch`（fail-closed，不发上游请求）；`openai_compat`
  再按能力取 chat/images/audio/videos 适配器（`_OPENAI_COMPAT_BY_CAPABILITY`）。
- **端点**：`GET /api/ai-gateway/adapters/` 新增 `families` 五族视图；保留旧
  `protocols` 能力分组兼容视图（值归一）。
- **路径覆盖**：仅 `openai_compat` 允许 `protocol_config`（防止给非 OpenAI
  家族误导路径）。
- **探测/目录**：`probe.py` 推荐值归一到五族；`model_catalog.py` 静态目录与
  OpenRouter TTS 实时发现输出 `openai_compat`。

## 影响与取舍

- DB 存量协议值不改写；旧客户端写入旧按能力协议名（不含家族键 `custom`）仍可用（别名），读侧看到归一值。
- 旧 `protocols` 分组保留一期，前端迁移（MVP tasks 0A.6，跨仓）完成后再议删除。
- 未采用「按能力协议名 + 供应商协议」双维度：会把同一 OpenAI 兼容供应商
  拆成多个协议项，正是用户指出的问题。

## 覆盖矩阵（fail-closed）

| 契约项 | Scenario | 测试 |
|---|---|---|
| 五族注册表、自定义实现单能力 | 家族键/单能力 | `test_protocol_adapters.py::ProtocolRegistryTests::test_protocols_and_aliases` + `test_custom_implementations_reject_other_capabilities`（运行时 dispatch + 零上游） |
| `openai_compat` × 四能力（provider 级、模型协议为空） | S1 | `test_protocol_adapters.py::test_provider_openai_compat_serves_mixed_models_without_model_protocol` |
| 协议能力不匹配拒绝且零上游 | S3 | `test_protocol_adapters.py::test_capability_mismatch_rejected`（mock `safe_post` 零调用） |
| 旧名写别名/未知拒绝（provider/model/import） | S2 | `ProviderProtocolWriteTests::test_old_capability_protocol_names_normalized_on_write` / `test_family_key_is_not_writable_protocol` / `test_unknown_protocol_rejected_400`；`ModelProtocolWriteTests::test_model_old_capability_protocol_names_normalized_on_write` / `test_model_family_key_and_unknown_protocol_rejected`；`test_model_discovery.py::test_import_family_key_and_unknown_protocol_400` |
| 存量旧值读侧归一（provider/model/discovery） | S2 | `test_provider_model_capability.py::ModelProtocolWriteTests::test_legacy_protocol_values_normalized_on_read` |
| `protocol_config` 状态不变量（切协议先清空；存量别名可用） | 路径覆盖情景 | `ProviderProtocolWriteTests::test_switch_protocol_requires_clearing_path_config` / `test_legacy_adapter_type_provider_can_use_path_config` / `test_protocol_config_requires_openai_compat` |
| `/adapters/` families 五族 + 负向断言 + 旧分组 | S4 | `test_provider_model_capability.py::SupportedAdaptersEndpointTests::test_admin_sees_protocol_groups` |
| 并发租约原子性（双实现、acquire/release、降级） | 并发申请/交错/降级 | `test_redis_store.py` mixin `test_concurrent_acquire_respects_limit` / `test_concurrent_acquire_release_no_error`；`RedisStoreContractTests::test_connection_error_degrades_atomic_acquire` |
| `agnes_video` 注册/写侧/families 展示 | 能力错配与写侧 | `ProtocolRegistryTests::test_protocols_and_aliases`（含 AgnesVideoAdapter 分派）；`ProviderProtocolWriteTests::test_agnes_video_provider_write_video_200` / `test_agnes_video_provider_write_rejects_non_video_400`；`ModelProtocolWriteTests::test_agnes_video_model_write_video_200` / `test_agnes_video_model_write_rejects_non_video_400`；`SupportedAdaptersEndpointTests`（custom 列表含 `agnes_video`） |
| Agnes JSON 创建白名单（含 text / last_frame；不含 size/quality） | 图生视频/纯文生视频/带尾帧 | `AgnesVideoAdapterTests::test_submit_json_keyframe_whitelist` / `test_text_mode_without_image` / `test_last_frame_mapping` |
| 轮询状态、`/content`、`seconds`、metadata 诊断 | 图生视频取回/queued 与 failed/失败与未知状态 | `AgnesVideoAdapterTests::test_poll_queued_in_progress_completed_downloads_bytes` / `test_poll_failed_stops_before_content` / `test_poll_cancelled_expired_unknown` / `test_missing_invalid_seconds_zero` / `test_seconds_poll_fallback` / `test_metadata_url_not_fetched` |
| 空 prompt 默认与 `duration` 裁剪/缺失 | 空 prompt 与时长裁剪/参数边界 | `AgnesVideoAdapterTests::test_empty_prompt_default_and_duration_clamp` / `test_duration_missing_or_non_numeric` |
| image_url 与任务 id 边界 | 参数与任务标识边界 | `AgnesVideoAdapterTests::test_invalid_image_url_rejected_before_upstream` / `test_task_id_fallback_and_unsafe_id` |
| 失败、429、超时、wait=False | 失败与未知状态/wait=False 仅提交 | `AgnesVideoAdapterTests::test_create_http_error_no_retry` / `test_create_429_no_retry` / `test_poll_429_no_resubmit` / `test_poll_timeout` / `test_wait_false_submit_only` |
| `cogvideox` 注册/写侧/families 展示 | CogVideoX 写侧与能力错配 | `ProtocolRegistryTests::test_protocols_and_aliases`（注册表包含）；`test_cogvideox_protocol_dispatches_custom_video_adapter`（分派）；`ProviderProtocolWriteTests::test_cogvideox_provider_write_video_200` / `test_cogvideox_provider_write_rejects_non_video_400`；`ModelProtocolWriteTests::test_cogvideox_model_write_video_200` / `test_cogvideox_model_write_rejects_non_video_400`；`SupportedAdaptersEndpointTests`（custom 列表含 `cogvideox`）；`test_custom_implementations_reject_other_capabilities`（运行时零上游） |
| CogVideoX JSON 创建白名单（model/prompt/image_url/duration/size；禁止 fps/quality/with_audio/尾帧） | 图生视频创建、轮询与下载/Base64 与纯文生视频/时长与尺寸映射/尾帧不支持/空 prompt 默认文案 | `CogVideoXVideoAdapterTests::test_submit_poll_download_json_contract` / `test_text_mode_without_image` / `test_base64_passthrough` / `test_empty_prompt_default` / `test_last_frame_unsupported_warning` / `test_duration_mapping` / `test_size_mapping` |
| CogVideoX 轮询/下载/失败/超时/限流/任务标识边界 | 失败、超时与限流/下载失败脱敏/wait=False 与任务标识边界/图片输入边界 | `CogVideoXVideoAdapterTests::test_poll_fail_stops_before_download` / `test_download_failure_sanitized` / `test_poll_timeout` / `test_unknown_status_keeps_polling` / `test_lowercase_processing_and_duration_seconds_zero` / `test_create_429_no_retry` / `test_wait_false_submit_only` / `test_invalid_image_rejected_before_upstream` / `test_task_id_fallback_and_unsafe_id` / `test_request_id_used_for_poll` / `test_completed_without_result_url_raises` / `test_video_result_dict_with_url_accepted` |
| 按镜头选择器语义（缺省/null/空数组/子集/他集/重复/非法） | 选中/缺省/空数组/重复/他集/非法选择 | `test_video_shot_selection.py::VideoShotSelectionTests`（解析、类型与归属校验、`test_duplicate_ids_deduped`、他集忽略） |
| 选择器接线：仅命中镜头调用 i2v，未命中与预览不调用 | 选中/预览/缺省 | `ComposeSelectionTests::test_selected_shots_only_call_i2v` / `test_preview_never_calls_i2v` / `test_empty_selection_no_i2v`（patch `_video_segment` 断言调用镜头集合与次数） |
| `i2v_shots` 元数据：顺序、成功计入、降级排除、预览为空、无 video_model 为空 | 选中/缺省/降级/预览 | `ComposeSelectionTests::test_i2v_shots_order_and_metadata` / `test_failed_i2v_not_in_metadata` / `test_no_video_model_i2v_shots_empty` / `test_preview_i2v_shots_empty` |
| 非法选择：零 VIDEO、无 VIDEO/PREVIEW 资产、Episode 字段不变（合成与预览） | 非法选择/非法选择在预览同样失败 | `ComposeSelectionTests::test_invalid_selection_no_asset_compose` / `test_invalid_selection_preview_failed`（`_video_segment` 零调用、错误含 `video_shot_ids` 与未知 ID；参考 `test_production.py` 失败断言） |
| 选择器不改变顺序/计划时长/配音字幕/降级 | 选择器不改变顺序、时长、配音字幕与降级 | `ComposeSelectionTests::test_selection_matches_baseline_timeline`（同一 fixture 缺省 vs 子集，`metadata.timeline`、段时长、配音字幕一致；选中镜失败降级同基线） |
| 真实上游 | — | OpenRouter `heygen-voice-1-turbo:free` 真实 TTS；ffprobe 9.0.2：wav/pcm_s16le/24kHz/mono/16bit（2026-12-07，见 ledger 35/36 行）；Agnes `agnes-video-2.5-flash` 真实 i2v（2026-12-08：keyframe 128s，720x720 5.18s，`/content` 949KB；2026-12-09 适配器路径整链 3 次成功——3.2c 镜头 9/13/24 的 `task_A3XA…` / `task_hENy…` / `task_M9u…`，各轮询约 250–300s，CostRecord 0；另有 `task_YaAF…` 默认 300s 上限超时后恢复 `_poll` 取回 844,448B/4.48s。上游产物 720x720 h264 24fps，合成裁 1080x1920）；CogVideoX-Flash 真实 i2v（2026-12-09：t2v 31s/1792x1024、Base64 i2v 50.5s/1024x1792、`duration=10` 67s、`size=1080x1920` SUCCESS；适配器整链 55.5s/1,504,351B，CostRecord #115 total 0；预签名 URL 上游拉不到 1210，须 Base64；免费档带「AI生成」水印） |

## 独立审查记录（fresh-eyes）

- 日期：2026-12-07
- 审查者：spec-reviewer（独立上下文，未继承作者推理）
- 首轮结论：BLOCK。Blocking：
  1. B1 `custom` 家族键可被写入并静默归一为 `openai_compat`（族名/实现键歧义）。
  2. B2 读侧归一承诺与 `existing_models` / probe 输出不一致。
  3. B3 `protocol_config` 状态不变量未覆盖 PATCH 切换协议与旧 `adapter_type` 回退（漏拒/误拒）。
  4. B4 关键 Scenario 缺精确测试证据（provider 级混合模态、零上游、endpoint 负向、custom 单能力、写侧未知）。
- 修复：写侧拒绝家族键（`unknown_protocol`）；`existing_models` 读侧归一、probe 诊断标签写入任务说明；`protocol_config` 用 `resolve_provider_protocol_from_values` 统一判定并补 PATCH 不变量；补上述测试与 Scenario；并发租约原子化（0B，R8）。
- 第二轮结论：BLOCK。残余 B1 显式旧名写入缺测试、B2 custom 运行时 dispatch 未走 `build_adapter`、B3 PATCH 家族键缺证据、B4 限流降级路径未显式模拟异常、B5 MemoryStore `zrem` 与 `acquire_slot` 未共用锁（acquire/release 交错可抛 dict 变更异常）。
- 修复（第二轮）：补 provider/model 旧名 POST/PATCH 测试；遍历 custom 实现做 mismatch + 零上游；补 provider/model PATCH 家族键；限流 delta 增「Redis 异常降级」Scenario + `ConnectionError` 显式测试；MemoryStore ZSET 变更共用 RLock + acquire/release 混合压力测试。
- 第三轮结论：PASS（2026-12-07）。B1–B5 均闭合，无残余 Blocking；遗留为非阻塞记录同步与测试增强项。
- 终审：PASS；0A/0B 契约与实现一致，可按 R3 门禁另行验证归档。

### 0C 模型发现（2026-12-07）

- 首轮结论：BLOCK。B1 TTS 特例 200 但响应形状不可识别被当作 live 空列表（违反「解析失败回退静态」）；B2 VIDEO 失败用例未证明尝试过 live；B3 custom 用例未断言零 `/models` 请求；B4 unknown adapter 用例在新逻辑下会打真实外网；B5 TTS 两目录均失败分支无用例、fallback 未证明特例先被请求。
- 修复：特例形状不可识别返回 `None`、通用目录形状收紧（非 list 抛错→static）；补 paths 序列/零请求断言；unknown adapter 改用 MockTransport；补两目录均失败、特例非法形状、`models_path` 覆盖、未配置 TTS 特例、端点级 fail-safe 用例；`models_path` 仅 openai_compat 生效（openai_responses 历史配置防御）；`_static_models` 未配置协议按 openai_compat 兜底。
- 第二轮结论：PASS（2026-12-07），无残余 Blocking；防御纵深/语义一致性/文档同步等非阻塞建议已按上述收口。

### 0D Agnes 视频（2026-12-08）

- 首轮结论：BLOCK。B1 请求分支/禁止字段未入 Scenario；B2 轮询 id/`seconds`/`/content` 与 `metadata.url` 越权（SSRF）；B3 状态映射未对齐 `pending/processing/completed/failed` 且缺 queued/failed；B4 `last_frame_image`→`last_frame` 跨层键未定义；B5 prompt 默认仅在设计未入 spec；B6 无实施/测试任务与覆盖矩阵行；B7 注册/写侧/families 展示未成 SHALL。
- 修复：spec 明确注册与写侧、JSON 白名单、`text`/`keyframe`/尾帧映射、`seconds` 4–12 裁剪、prompt 默认、id 回退与 URL-safe、状态枚举与未知状态、`/content` 取字节、`metadata.url` 仅诊断、`wait=False`；design 补真实探测数据（429/区间/字段拒绝）与覆盖矩阵行；tasks 增 3.1a/3.1b（实现 + 测试 + 真实单镜头）。
- 第二轮结论：BLOCK（2026-12-09）。B1–B5 闭合；残余：B6 新增 SHALL（image_url 绝对性、id 回退/非法、canceled/expired/未知、seconds 缺失、metadata 不抓取、wait=False、超时/非 2xx）无 Scenario/测试锚点，429 未定义；B7 provider 级“仅模型级”与“写侧接受”矛盾、provider 写侧无测试；B8 设计误称 429 由网关退避（VIDEO 非幂等，网关不重试）。
- 修复（第二轮）：spec 增 参数与任务标识边界 / 失败、超时与未知状态 / wait=False 仅提交 三个 Scenario，S1 显式轮询 URL，S6 增 VIDEO 写侧 200 与 provider 写侧；duration 缺失/非数值语义；非 2xx/429/超时不重试不请求 content；provider 级改为“允许但推荐模型级”；design 修正 429 表述并补覆盖矩阵测试名；tasks 3.1a 测试清单与 3.2 前置同步。
- 复审：第三轮结论 PASS（2026-12-09）；B6–B8 闭合，剩余为非阻塞测试增强（seconds 轮询回退、canceled/cancelled 拼写、轮询 429、0/负数裁剪、wait=False 断言）。

### 0E 按镜头选择（2026-12-09）

- 首轮结论：BLOCK。B1 delta 用 ADDED 追加，主 spec「图像动态化」仍无条件要求 video_model 非空即每镜 i2v，归档后矛盾；B2 重复 ID 去重 SHALL 无 Scenario；B3 非法选择「不创建资产 / Episode 字段不变」与预览失败无 Scenario/测试锚点；B4 「不改变音效/BGM/转场」无对比测试且既有 ComposeSmokeTests 未设置选择器。
- 修复：delta 改为 `## MODIFIED Requirements` 的完整「图像动态化」替换（旧 Scenario 同步加选择器条件）；补重复 ID、非法选择无资产/Episode 不变、预览同样失败、baseline-vs-selection 时间轴等 Scenario 与测试锚点；要求收窄为镜头顺序/计划时长/配音字幕对齐/失败降级（音效/BGM/转场明确不在比较范围）；`i2v_shots` 顺序、作用域（compose_video/render_preview）、校验先于 no-shots/missing 检查、docs 不进入 effective 一并明确。
- 第二轮结论：PASS（2026-12-09），无残余 Blocking；5 条非阻塞（首句字面张力、Ken Burns Scenario 选择器条件、重复场景措辞、docs 布尔/去重、video_model 为 null 或全失败时 i2v_shots 空）已按建议收口。

### 0F CogVideoX 视频协议（2026-12-09）

- 首轮结论：BLOCK。B1 覆盖矩阵/tasks 无 CogVideoX 行；B2 写侧 SHALL 无 Scenario/测试锚点；B3 FAIL 不下载断言无效（未证明未请求结果 URL）；B4 空 prompt 默认无 Scenario/测试。
- 修复：design 覆盖矩阵补 3 行 + 真实上游行；tasks 补已勾选 3.1c；spec 补「CogVideoX 写侧与能力错配」「空 prompt 默认文案」「下载失败脱敏」Scenario；补 provider/model cogvideox 200/400、FAIL 带结果 URL 不下载、空 prompt 断言固定文案、纯 Base64/短 data URI、0/负数 duration、1:1/未知 aspect、小写状态、`duration_seconds=0`、任务 id 白名单（含 `.`/`..`）、`request_id` wait=True 轮询、`video_result` 形状、下载 500 脱敏、Content-Type 断言等用例；evidence 补 i2v 37fps 与产物；docs/API.md 补 CogVideoX；0D 网关表述改为「同一节点不重试，跨节点降级仍可能提交新任务」。
- 第二轮结论：PASS（2026-12-09）。B1–B4 闭合；非阻塞项已按建议收口（纯 Base64 >100 字符下限已写入 spec、data URI 不受限；下载失败脱敏有专门用例；任务 id 拒绝 `.`/`..`；空 prompt 断言固定默认文案；`request_id` 轮询用 wait=True 断言；矩阵测试名与 Content-Type/video_result 形状补全），无残余阻塞。

## 已知非阻塞问题（本次审查记录，未在本 change 展开）

- N3 模型写侧仅对**显式** `api_protocol` 做能力校验；继承协议错配在运行期 fail-closed（批量导入写入前预检），docs/API.md 已按此表述。
- N4 provider 的 `adapter_type` 读侧仍回显原值（兼容字段），model 的 `adapter_type` 回显解析后的协议；docs 已按字段说明。
- N5（已在 0C 修复）`model_catalog` 的 OpenAI 目录发现已接 `protocol_config.models_path`（仅 openai_compat 生效）；openai_responses 即使存在历史路径配置也走默认目录。
- 0C-N1 显式 `import_provider_models` 仍无条件调用一次 `fetch_provider_models`，IMAGE/VIDEO/TTS 导入可能多一次 live 请求（fail-safe，最长 15s）；另立 change 优化或复用已取目录。
- 0C-N2 `openspec/specs/ai-gateway/` 尚无 `model-discovery` 主 spec 基线；本 delta 归档后该 capability 只有一条 Requirement，建议另立 change 补基线。
- N6 `models.py` help_text 仍列旧协议名（改动会触发迁移，暂不动）；序列化器写侧错误已统一 `unknown_protocol:` 前缀。`ProtocolContractError.default_code` 固定为 `protocol_capability_mismatch`，HTTP 以 detail 前缀为准，内部按 code 取值的调用方需注意。
- probe `probes[].protocol` 保留线格式诊断标签（`openai_chat` 等），与 `families` 契约不冲突，已在 docs/API.md 与 tasks 0A.3 注明。
- 复审测试增强建议（非阻塞，实现已由锁/事务保证）：① acquire/release 压力测试可进一步记录任意时刻最大 `current_concurrent` 并断言 ≤ 上限；② Redis `WatchError` 冲突重试可加「首次 execute 抛错、第二次成功」的强制触发测试；③ 旧 `test_redis_outage_degrades_to_memory` 仍走 MagicMock 偶然降级路径，显式 `ConnectionError` 用例已另行覆盖，后续可清理。
