# 真实环境验证台账

> 规则（CLAUDE.md R10）：Redis / Celery / Edge TTS / 真实模型 / worker kill / Windows 本地模式等，
> 凡只经 fakeredis / mock / fake adapter 验证的，必须在此登记为“未验证”或“模拟验证”，
> 记录 owner、环境、截止日期。交付回复只使用三态：**已验证 / 未验证 / 模拟验证**。

状态说明：

- **已验证**：在真实环境执行，附命令/日志路径/日期/结果。
- **模拟验证**：在测试中以 fake adapter、mock、`call_command` 等方式验证链路，不代表真实供应商/进程/媒体可用。
- **未验证**：尚未执行。

## 2026-12-01 creator-mvp-flow（创作者五步向导）

| 验证项 | 状态 | 证据 | 环境 | owner | 截止日期 |
|---|---|---|---|---|---|
| API→local worker→素材→字幕→合成全链（fake adapters） | 模拟验证 | `apps/creation/tests/test_creator_flow_smoke.py`（创意/导入两条纵向 smoke，2026-12-02 随 116 个 creator-flow 相关用例复跑通过）；`test_creator_flow.py`、`test_auto_advance_gate.py` | 本机 SQLite + `CREATION_TASK_BACKEND=local`，`call_command("run_local_worker")` | 仓库属主 | — |
| TTS 可选路径（`tts_enabled=false` 静音合成；缺声线/缺 TTS 模型跳过） | 模拟验证 | `test_creator_flow.py`/`test_creator_flow_smoke.py`（静音合成不消费历史 AUDIO 且合成后不 stale、只配音有声线镜头、缺 TTS 模型继续、失败重试后关闭恢复）+ legacy 守卫回归 `test_generation_spec.py`/`test_asset_generation_optimization.py`/`test_preview_redo.py`/`test_cost_estimator.py`/`test_preview.py`/`test_assistant_toolset.py`；全量 `manage.py test apps` 2083 OK exit 0（2026-12-02）；fake gateway | 本机 SQLite + fake adapters | 仓库属主 | — |
| 真实 LLM / 图像 / TTS 供应商调用（含凭证、用量与计费） | 未验证 | 仅 fake gateway；真实密钥/配额/返回格式未验证 | shared/local 真实供应商凭证 | 仓库属主 | 2026-12-15 |
| Windows `run_local_worker` 独立进程（非测试内 call_command）、worker 中断与恢复 | 未验证 | 本地测试直接调用 management command 函数，未跑独立进程/杀进程场景 | Windows 10 + local 模式 | 仓库属主 | 2026-12-15 |
| FFmpeg/ffprobe 真实编码、字幕烧录、配音裁剪、成片时长校验 | 已验证（基础合成） | `apps/creation/tests/test_ffmpeg_quality.py::ComposeSmokeTests` 4 tests OK（2026-12-02，真实 ffmpeg/ffprobe；合成素材为生成 fixtures，非真实供应商媒体；creator flow smoke 仍用 fake ffmpeg） | 本机 FFmpeg | 仓库属主 | — |
| BGM 素材库真实文件（mood 匹配、授权元数据） | 未验证 | 测试仅断言无 BGM 时告警；未导入真实 BGM | 本机素材库 | 仓库属主 | 2026-12-15 |
| 前端五步向导契约（步骤条、flow 轮询、错误 reason/blockers、手动补角色/选声线） | 未验证 | 前端已在 `shortplayweb` 立项 `frontend-creator-mvp-flow-consumption`（现 63/71：原 63/63 基于旧 TTS 契约，2026-12-02 追加第 12 节 8 项 TTS 可选化消费待实施；UI 已实现未提交）；本仓未写前端代码；待前端实现后真实联调 | shortplayweb | 仓库属主 | 2026-12-15 |

## 2026-12-03 provider-model-capability（协议优先适配器 / 参数契约 / 协议探测）

| 验证项 | 状态 | 证据 | 环境 | owner | 截止日期 |
|---|---|---|---|---|---|
| 真实上游 OpenAI Responses 协议（`/responses` 生成/工具调用） | 未验证 | 仅 fake `httpx.MockTransport`（`test_protocol_adapters.py`）；真实 OpenAI/兼容端点未调用 | shared 真实供应商凭证 | 仓库属主 | 2026-12-20 |
| 真实上游 OpenAI Videos（multipart 创建、轮询、`/content` 下载） | 未验证 | 仅 fake multipart/poll（`test_protocol_adapters.py`）；真实 OpenAI Videos 兼容端点未调用 | shared 真实供应商凭证 | 仓库属主 | 2026-12-20 |
| 真实上游 Gemini generateContent（含工具 schema 清洗后调用） | 未验证 | 仅 fake 端点（`test_protocol_adapters.py`）；真实 Gemini API 未调用 | shared 真实供应商凭证 | 仓库属主 | 2026-12-20 |
| 协议探测真实上游（OpenAI/Anthropic/Gemini：无效 key 400 形态、OpenRouter 402、目录分页） | 未验证 | 仅 fake 端点（`test_protocol_probe.py` 28 tests）；未对真实上游探测 | shared + 真实 key（OpenAI/Anthropic/Gemini/OpenRouter） | 仓库属主 | 2026-12-20 |
| OpenRouter TTS `/audio/speech/models` 实时发现（voice→voice_id、response_format） | 已验证 | 2026-12-07 真实调用：`GET https://openrouter.ai/api/v1/audio/speech/models` → 200，44 个 TTS 模型，`heygen/heygen-voice-1-turbo` voice 枚举 24 值、`response_format=pcm` 映射正确；导入 + 真实合成（`:free` 变体，输出 RIFF WAV 81,774 字节） | local + 真实 OpenRouter 凭证（provider #5） | 仓库属主 | — |
| PCM→WAV 封装经真实 ffprobe 校验 | 已验证 | 2026-12-07 ffprobe 9.0.2：`openai_compat` → OpenRouter `heygen-voice-1-turbo:free` 真实合成，输出 `RIFF`，`format=wav`、`pcm_s16le`、24000 Hz、mono、16 bit、6.729s、323,036 字节；适配器自估 duration=3.75s（低于实际，计费用量重估另案） | 本机 ffprobe + 真实 OpenRouter 凭证（provider #5） | 仓库属主 | — |
| 并发限流租约原子性（Redis WATCH/MULTI） | 模拟验证 | 2026-12-07 `test_redis_store.py`：fakeredis 20 线程 × `max_concurrent=3` → 恰好 3 成功；MemoryStore 进程内锁同契约；未对真实 Redis 多进程并发验证 | fakeredis + 本机线程 | 仓库属主 | 2026-12-20 |
