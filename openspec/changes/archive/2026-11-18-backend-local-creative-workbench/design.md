# Design: 本地优先的 AI 创作工作台

## Context

现有 Django 应用已经有 `Asset` 版本/依赖/current 指针、`TaskRecord`、SHOT/SCENE/EPISODE 重做、剧本/角色版本和低清整集 PREVIEW。它们足以支撑创作工作台，无需引入另一套 DAG 或项目系统。

当前任务传输是 `dispatcher.send_task()` → Celery 名称 → 现有 `@shared_task` 包装函数；任务生命周期由 `_run()` 统一处理。AI 图片任务目前只传 `shot.visual_prompt`，未传 `Play.gen_params`；FFmpeg `_canvas()` 已支持比例，Play 与配方配置尚未统一合并。成片 URL 可返回，但没有资产级鉴权 MP4 下载端点；字幕已有 SRT/VTT 导出。

既有 shared 模式、多用户权限、AI 网关凭证加密和 Celery 行为必须保留。`phase1` 修复会修改助手提案/工具，`billing` 仍预留派发闸接线，本变更应避免在 dispatcher/tasks 内重复实现另一套规则。

## Goals / Non-Goals

**Goals:**

- 同一套创作业务在 local/shared 两种传输与存储适配层上运行。
- 本地默认无需 Redis；生成状态可恢复，付费调用崩溃不盲目重放。
- 资产有可复现生成规格、输入指纹和精确影响预检。
- 项目可导出/导入，成片可鉴权下载；预览与正式产物保持区分。
- 参数生效与版本复用可由端到端测试验证，而不只验证字段存储。

**Non-Goals:**

- 不重写 Django/DRF、FFmpeg 合成、AI Gateway 或 Agent Harness。
- 不实现插件市场、WebSocket 协作、OTIO/Remotion、真实发布、钱包扣费。
- 不在此变更删除 billing/distribution/public_api 或已完成的多人能力。
- 不承诺任意旧版本项目的无损覆盖恢复；默认导入为新项目。
- 不将 SQLite 本地队列包装成通用分布式 Celery 替代品。

## Decisions

### D1. 双模式仅替换运行适配层，不替换创作内核

`DEPLOYMENT_MODE` 缺省 `shared`。增加 `CREATION_TASK_BACKEND=celery|local`（缺省按模式选择）与 `LOCAL_DATA_DIR`。

- shared：现有 Celery 名称、参数、重试、去重与 `TaskRecord.celery_task_id` 保持。
- local：`send_task()` 根据名称查受控注册表，将 record_id/kwargs 持久化为执行记录，由 `run_local_worker` 管理命令领取并调用现有任务函数。
- local worker 为**单逻辑 worker**，不是每任务一个裸线程。AI I/O 可在 worker 内使用有界线程池，FFmpeg 使用独立并发上限；任务领取和状态迁移在数据库串行。
- 用户/认证：local 使用显式初始化的本机管理员作为当前身份，开发登录可保留；绑定仅允许 `127.0.0.1`/`::1`。shared 不读取此快捷身份，不修改 JWT/PlayMember 权限。
- 健康检查含 worker 心跳、SQLite/媒体目录、FFmpeg/FFprobe；仅返回布尔/计数/脱敏版本，不回显路径和密钥。

**备选**：始终 Celery + Redis（本地启动成本较高）； Dramatiq/RabbitMQ（更换基础设施且仍非 SQLite）；FastAPI 重写（无创作收益）。均不采用。

### D2. 本地执行记录与租约，崩溃不盲放付费任务

新增 `LocalTaskExecution`（one-to-one TaskRecord）：UUID、`task_name`、payload、claim 状态、租约 worker_id/expires_at、attempt、next_attempt_at、last_checkpoint、`recovery_token_hash`、时间戳。沿用现有 `TaskRecord` 的业务状态，扩展 `RECOVERY_REQUIRED`；本地执行记录不重复存完整业务输出。

- API 事务提交后写入执行记录；`send_task` 返回带真实 UUID 的轻量结果，保持 dispatcher 的兼容形状。
- worker 用事务条件更新领取 PENDING/RETRYING 且到期任务，续租约；同库单活跃 worker 通过租约记录防止重复领取。
- 任务函数保持现有同步签名。现有 Celery `self.retry()` 的自动重试仅在 shared 使用；local 在受控任务描述中映射瞬时重试策略，付费 IMAGE/VIDEO/TTS 不自动重放，与现有 `_TASK_RETRY_PAID` 一致。
- 在调用供应商前将 checkpoint 标为 `paid_request_started`。若此后租约丢失，进入 `RECOVERY_REQUIRED`，不自动重试；返回一次性随机恢复令牌（仅存 hash）供用户确认创建关联重试。新执行不复用原 TaskRecord，防止审计被覆盖。
- 纯 FFmpeg/字幕处理可按任务边界重试；API 重启未执行的 PENDING 任务无需人工确认。
- **ASSISTANT_TURN 恢复分类**：受控注册表为每个任务名声明恢复类别（确定性可重领 / 付费需确认）。`ASSISTANT_TURN` 单轮混杂多次付费 LLM 调用与确定性工具调用（多 Agent 协作可达 7+ 次模型调用），归入付费类：checkpoint 未置位（尚未调用任何供应商）时崩溃可安全重领；`paid_request_started` 置位后整轮进入 `RECOVERY_REQUIRED`，不自动重放。确认重试沿用既有规则创建新执行、不复用原 TaskRecord；被中断轮次已写入的会话消息/树条目保留为审计痕迹，恢复响应向用户披露该轮已部分产出。
- 心跳/租约超时不是“已重复执行”的证明；恢复策略宁可暂停付费任务，也不猜测供应商是否已受理。

**取舍**：多一张执行表和一次恢复确认，换取零 broker 与可审计恢复；不尝试跨供应商“查询是否已扣费”的统一抽象。

### D3. 稳定 UUID + 版本化项目清单，数据库为索引而非交换格式

新增 `Play.uuid`、`Asset.uuid`（已有对象 UUID 可复用则不重复加）和 `Asset.storage_key`、`content_sha256`。`storage_key` 为受控相对键；`artifact_url` 暂保留用于旧前端和远程供应商结果。

目录：

```text
LOCAL_DATA_DIR/projects/<play_uuid>/
  project.json
  assets/sha256/<ab>/<digest>.<ext>
  exports/
  cache/                 # 可整体删除
  logs/
```

- `project.json` 使用 `schema_version=1`，保存 Play/Episode/Scene/Shot/Character 稳定 UUID、字段、配置、当前资产、历史剧本/角色版本、生成规格和依赖边。
- 数据库存当前在线状态；在显式保存、资产 READY/任务终态后的延迟刷新、导出时写清单，采用临时文件 + fsync + `os.replace`。不同 Play 可异步刷新，同 Play 串行。
- 导出时以数据库当前状态生成快照，不依赖可能延迟的磁盘清单；ZIP 仅含清单及声明的本地资产、SHA-256 清单，不含凭证/cache/log。
- **Agent 会话侧状态不进清单与导出（v1 明示排除）**：assistant 会话树（`media/sessions/`）、提案历史、PLAY 作用域技能库、评估指标与 AgentCommunication 不写入 `project.json`，也不进导出 ZIP。本变更的“项目”指创作产物（结构/剧本/资产/版本）；会话与学习状态是否随项目迁移（含按导入者重映射属主）登记为后续独立任务，不在本变更实施。该排除在导出 API 响应与 docs/API.md 中明示，不静默发生。
- 导入先上传临时区，限制包数/总解压大小/单文件大小/压缩比；纯 Python 流式校验，不直接解压到项目目录。校验通过后默认新建 Play，所有 FK 按 UUID 映射；DB 事务提交后写新资源，失败清理新目录。相同 UUID 已存在时返回冲突，不默认覆盖。
- 远程 URL 资产第一期导出保存其受控元数据；若需完全离线包，必须由用户选择“下载外部资产”后走现有安全下载与白名单/权限路径，不能任意拉 URL。

**备选**：SQLite 文件直接备份（仅同机恢复快照，不便跨版本交换）；纯 JSONL 项目存储（破坏现有查询/权限）；实时双写文件和 DB（一致性复杂）。均不采用。

### D4. 生成规格 + 规范化 SHA-256，不重新发明 DAG

新增 `Asset.generation_spec` JSON 与 `input_fingerprint`（64 字符，索引）。指纹由 `schema_version`、目标类型、直接内容、模型稳定标识/模型名、模板版本、有效参数、`GENERATOR_VERSION`、上游资产 UUID+指纹/内容摘要规范化 JSON 后 SHA-256 得出。

- 解析层统一接收 `Play.gen_params`、配方 `style_params` 和任务覆盖；优先级 `task > Play > AgentConfig > system`。`aspect_ratio` 传入图像适配器参数并进入 `_canvas`；`style` 先支持映射现有 `style_params.grade`，不支持时返回明确 `unsupported_params`。
- `create_type/duration/count` 为保留字段，返回支持状态，不猜测影响分集数量/时长。
- 模型与参数在派发前生成不可变任务快照，存入 `TaskRecord.input_summary["generation"]`；worker 用快照计算规格，避免排队期间配置漂移。
- 普通自动依赖生成可复用相同指纹的 READY 资产；用户显式 redo/force/新 seed 必创建新版本，不复制旧版本。
- 文件复用需校验本地对象存在、SHA-256 匹配；远程历史资产无摘要则保守重建。
- 初始接入 IMAGE、AUDIO、VIDEO；OUTLINE/EPISODE_SCRIPT/STORYBOARD 记录规格但自动缓存复用后续评估，避免文本生成意外复用阻塞创作。

### D5. 影响图以内容变化为起点，显式 redo 保留旧默认

提供 `preview_redo(play, granularity, target_id, asset_types=None, changes=None)` 纯函数式服务与只读端点。

- 显式 redo 不带 asset_types 时维持旧行为：SHOT/SCENE 同时重做 IMAGE+AUDIO；选择 AUDIO 时只失效 AUDIO 及其下游。
- 对白变化只失效 AUDIO→VIDEO；视觉 prompt、角色参考、画面参数变化失效 IMAGE→VIDEO。
- 依赖边不全的旧资产返回 `conservative=true` 与原因；不能返回“零任务”。
- 将 storyboard/character_ref 的必要依赖边补齐：生成 IMAGE 时记录上游 STORYBOARD 和 CHARACTER_REF；AUDIO 依赖对应文本/分镜资产；VIDEO 保持现有素材依赖。
- 预检只读，不创建任务；执行时带上预检版本/指纹，若目标已变化返回 409 要求重新确认。
- 本变更不全面改写 `generate_storyboard` 的结构差异逻辑；第一期通过 `changes` 和显式类型选择交付精确重做，文本生成后的差异级自动优化另立后续变更。

### D6. 项目保存复用剧本版本，成片下载走受控存储

- 手动保存/导出时对每集调用现有 `snapshot_episode`/`create_version`，以规范化内容摘要判重，不每次制造新版本；角色继续复用现有 `record_character_version`。
- 资产恢复现有历史版本的能力本变更只提供导出/导入与生成历史，不新增复杂三方合并。
- `GET /api/assets/{id}/download/` 仅 VIDEO/PREVIEW；VIDEO 允许当前或指定历史版本。沿用 PlayScopedViewSet 的读权限，缺失返回 404/410 的明确契约。
- 本地资源从 `storage_key` 解析并验证在项目资源目录内，使用 `FileResponse`；shared 私有 S3 用受控 SDK/短期签名 URL，不能根据客户端 URL 任意请求。REMOTE 无受控对象时返回不可下载而非 SSRF。
- PREVIEW 可以下载但 `X-Artifact-Kind: preview`；无正式 VIDEO 不静默替换。

### D7. 与既有变更的边界

- 本变更不勾选/归档 `phase1`、`phase2 budget`、`harness wiring`。
- dispatcher 保持 `send_task(task_name,args,kwargs)` 与 TaskRecord 返回形状，billing 后续可在统一提交前插入配额，不依赖 Celery 细节。
- local 不调用 billing；shared 的 `ENABLE_BILLING_HOLD` 暂不被本变更改写或宣称为已接线。
- 现有 phase1 的工具韧性修复在应用层继续进行；本地执行器复用 `_run` 与任务注册表，不自行吞掉工具错误。
- 前端只登记消费：模式/健康状态、影响预检、选择性重做、项目导入导出、成片/预览下载、未支持参数提示；不编辑前端仓库。

## Risks / Trade-offs

- [SQLite 并发写锁/多 worker 重复领取] → 本地只允许一个逻辑 worker；事务条件领取、心跳、AI/FFmpeg 有界并发；shared 继续使用 Celery。
- [付费请求已受理但 worker 崩溃] → `RECOVERY_REQUIRED` + 一次性确认令牌，禁止自动重放。
- [旧资产缺依赖/指纹导致漏失效] → 缺信息时保守重建；先补新任务的规格和依赖，再开启自动复用。
- [资产版本 `save()` 自动 supersede 与只改类型重做冲突] → 新版本先 PENDING/GENERATING，READY 后才替换 current；按 scope+type 失效，测试旧版本可回查。
- [ZIP 炸弹/路径穿越/密钥泄漏] → 临时区、流式限额、纯相对路径、SHA-256 校验、字段白名单、导入默认新建。
- [清单与 DB 短暂不一致] → DB 为在线事实，清单为延迟快照；导出即时生成，导入不读旧清单恢复数据库。
- [任务快照与当前配置不一致] → 派发时不可变快照；预检后变化返回 409。
- [队列实现范围膨胀] → 仅支持现有受控任务注册表、有限重试/租约，不做通用 broker/工作流 DSL。
- [本地回环绕过身份被滥用] → 非回环绑定拒绝；shared 不启用快捷身份；CSRF/Host/初始化令牌保留。

## Migration Plan

1. **Stage A（先交付创作正确性）**：UUID/生成规格/存储键迁移，参数解析、依赖补全、影响预检与选择性重做；shared 路径回归。
2. **Stage B**：手动保存快照、项目清单、ZIP 导出/导入预检与新项目恢复；历史资产标记 legacy，不批量重写或删文件。
3. **Stage C**：本地执行记录、worker、健康检查、恢复确认；在测试与示例项目启用 local，shared 默认保持不变。
4. **Stage D**：成片鉴权下载、启动文档、本地真实 FFmpeg/模型/TTS 冒烟、前端消费清单。
5. 回滚按阶段关闭 `LOCAL_WORKSPACE`、`LOCAL_INCREMENTAL_GENERATION`、`CREATION_TASK_BACKEND=local`、`LOCAL_PROJECT_EXPORT`；不删除已生成版本/项目文件。local 未消费的 PENDING 执行记录保留，切回 shared 前需明确重派/取消，不伪造 Celery 消息。
6. 新字段均 nullable/default；`makemigrations --check` 与历史数据打开/下载回归通过后，才启用新复用逻辑。

## Testing

- 单元：配置优先级、指纹规范化/版本、影响预检、清单白名单/原子写、ZIP 安全、路径与下载鉴权。
- 集成：只改对白不调用图片模型；强制重做保留历史；缺指纹保守重建；项目导入创建新 UUID/FK；未支持参数明示。
- 故障：worker 崩溃、重复 worker、租约过期、恢复令牌重放、API 提交/磁盘失败、清单原子写失败。
- 双模式：同一 FakeGateway 下 local/shared 生成相同资产契约；shared 的 Celery mock/重试/冻结/去重测试保持通过。
- 真实环境：本机 FFmpeg 出片与 MP4 解码、SRT/VTT 下载、ZIP 换目录恢复、真实模型与 Edge TTS 由用户最终确认。
