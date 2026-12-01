# Tasks

> 规划审查稿，尚未实施。默认 shared 行为保持兼容；只有显式选择 local 才启用本地运行。每个 Stage 可独立验证，前端任务仅登记、不在本仓库编码。

## 1. Stage A1：双模式配置与创作参数生效

- [x] 1.1 增加 `DEPLOYMENT_MODE`（默认 shared）、`LOCAL_DATA_DIR`、`CREATION_TASK_BACKEND` 与分阶段开关，补 settings/env 模板；验证 shared 缺省配置仍选择 Celery/现有认证，local 未配置 Redis 不要求 broker。
- [x] 1.2 增加 local 回环绑定、持久化 SECRET_KEY、数据目录与初始化本机用户校验；验证 `0.0.0.0` 配置启动检查失败、shared 不启用本机快捷身份、原认证/PlayMember 测试保持通过。
- [x] 1.3 实现统一创作参数解析与 `unsupported_params` 回显，优先级 task > Play.gen_params > AgentConfig.style_params > 默认；验证比例覆盖、已支持 style→grade 映射、create_type/duration/count 明示保留、空参数行为不变。
- [x] 1.4 将解析后的比例/风格传入图像适配器参数及 `_canvas`，记录任务有效参数；验证网关 spy 收到比例，16:9 合成画布正确，原图片/FFmpeg 测试无回归。
- [x] 1.5 在 docs/API.md 与 docs/DEPLOY.md 记录双模式和参数支持矩阵；验证模板配置可加载，新增参数单测与现有 creation-models/gen_params 套件通过。

## 2. Stage A2：生成规格、指纹与依赖补齐

- [x] 2.1 为 Play/Asset 增加 UUID，Asset 增加 generation_spec/input_fingerprint/storage_key/content_sha256 和必要索引；验证迁移可前滚/回滚、既有行 UUID 唯一回填、历史数据保持可读、`makemigrations --check` 干净。
- [x] 2.2 实现规范化生成规格和 SHA-256 指纹服务，纳入模型/模板/有效参数/生成器版本/上游指纹；验证键顺序、JSON 空白和语义等价格式稳定，模型、种子、依赖或生成器变化使指纹变化。
- [x] 2.3 派发时保存不可变生成快照，worker 从快照构建规格；验证排队后修改 Play/配方不会改变已派发请求，任务记录不含凭证。
- [x] 2.4 为 IMAGE 记录 STORYBOARD/CHARACTER_REF 依赖、AUDIO 记录文本/分镜依赖并补齐 Asset 规格；验证真实生成任务产生可遍历依赖边，原 VIDEO 依赖与级联失效测试保持通过。
- [x] 2.5 为 IMAGE/AUDIO/VIDEO 接入普通生成的指纹复用与文件摘要校验，显式 force/redo 跳过复用；验证相同输入不重复调用 FakeGateway，显式重做生成新版本且旧版本保留，legacy 无指纹资产保守重建。
- [x] 2.6 将新资产按项目 UUID + 内容寻址保存并保留旧 artifact_url 兼容；验证同项目同内容不互相覆盖、重名文件安全、旧 URL 仍可读取，相关生产/存储测试通过。

## 3. Stage A3：影响预检与选择性重做

- [x] 3.1 实现只读 `preview_redo` 服务和 API，返回失效/复用/重建集合、预计任务数、预览版本及保守重建原因；验证预检不写库、不调用模型、不派发任务，缺少依赖/指纹不报告零影响。
- [x] 3.2 扩展 redo 请求支持 SHOT/SCENE 的 `asset_types` 与预检版本校验；验证缺省 IMAGE+AUDIO 行为不变，AUDIO-only 不调用图像模型，预检后目标变化返回 409。
- [x] 3.3 接入对白与视觉内容变化的按类型失效、角色定妆引用影响集合；验证仅改对白保留 IMAGE、仅重建 AUDIO→VIDEO，修改角色参考图只影响引用镜头及成片。
- [x] 3.4 在 docs/API.md 记录预检/确认/选择性重做契约与前端消费清单；验证只读成员预检可读但重做 403，跨剧目标拒绝，redo/proposal/生产回归通过。

## 4. Stage B1：项目清单与保存快照

- [x] 4.1 定义 `project.json schema_version=1`、字段白名单和相对资源引用，提供确定性构建器；验证短剧层级、创作配置、当前资产、依赖、剧本/角色版本完整，绝不含凭证、token、绝对路径。
- [x] 4.2 实现同 Play 串行、临时文件+fsync+原子替换的清单写入及保存/任务终态延迟刷新；验证模拟中断保留旧清单、同一项目并发刷新不产出半文件、不同项目互不阻塞。
- [x] 4.3 提供手动保存端点，复用 snapshot_episode/create_version 与角色版本，内容摘要判重；验证连续保存不制造重复版本，修改后保存产生父链正确的新版本。
- [x] 4.4 建立项目原始资产/exports/cache/logs 目录约定及缓存清理接口；验证 cache 清理不影响原始资产、剧本与已导出成片，路径逃逸/越剧清理被拒绝。
- [x] 4.5 在 docs/API.md 记录保存、清单和缓存语义；验证 shared 权限与本地项目目录单测通过，既有剧本/角色版本测试保持通过。

## 5. Stage B2：项目导出、导入预检与恢复

- [x] 5.1 实现 ZIP 项目导出，使用数据库即时快照、SHA-256 资源清单和流式响应；验证包含选定原始资产、不含缓存/日志/密钥/他剧文件及 Agent 会话侧状态（会话树/提案历史/技能库/评估指标），导出响应明示该排除，导出不改变项目状态。
- [x] 5.2 实现导入预检与大小/文件数/压缩比限制，拒绝绝对路径、穿越、重复路径、不支持的大版本及摘要不匹配；验证所有恶意归档在 DB/项目目录写入前失败并返回原因。
- [x] 5.3 实现确认导入为**新项目**，按 UUID 重建 FK/current 指针/依赖和版本；验证换数据目录导入后结构/文件可读，已有同 UUID 项目冲突不覆盖，数据库失败只清理新建目录。
- [x] 5.4 外部远程资产仅保存受控元数据，离线下载须显式选择并走安全下载；验证不会任意请求归档中的 URL，缺外部资产时明确提示而非生成空文件。
- [x] 5.5 在 docs/API.md 和 docs/DEPLOY.md 记录导出/导入格式、限制、Agent 会话状态排除说明及前端消费清单；验证合法 ZIP 往返、错误版本、磁盘不足、重复导入和读/写权限用例通过。

## 6. Stage C1：本地持久化执行器与 shared 兼容

- [x] 6.1 新增 LocalTaskExecution、RECOVERY_REQUIRED、执行 UUID/租约/attempt/next_attempt_at/checkpoint/recovery_token_hash；验证迁移与 TaskRecord 序列化向后兼容，shared 的 celery_task_id 语义不变。
- [x] 6.2 实现受控任务注册表和 local `send_task` 适配，保留现有 dispatcher 形状、事务提交后入队与真实 UUID；注册表为每个任务名声明恢复分类，`ASSISTANT_TURN` 归付费类（单轮含多次模型调用）——checkpoint 未置位崩溃可安全重领，`paid_request_started` 置位后整轮 `RECOVERY_REQUIRED` 不自动重放，确认重试创建新执行并披露部分产物；验证未注册任务拒绝、发送失败状态可重派、shared Celery mock 和冻结/去重测试保持通过。
- [x] 6.3 实现 `run_local_worker` 单逻辑 worker、事务条件领取、租约续约和重复实例防护；验证 API 退出后 PENDING 可执行、两个 worker 不重复领取、SQLite 状态写串行。
- [x] 6.4 复用现有 `_run` 与任务函数，分离 AI 有界 I/O 并发和 FFmpeg 并发、有限重试/取消/超时；验证同一 FakeGateway 下 local/shared 资产与任务输出契约一致，付费任务不自动重试。
- [x] 6.5 在本地模式禁用 billing 调度路径而不删除模块，保持 shared 接线边界；验证 local 不产生预扣/钱包副作用，shared 配置与 billing 测试不回归。
- [x] 6.6 在 docs/DEPLOY.md 提供 Windows 本地 API+worker 启动/停止/数据目录备份说明；验证文档命令实际可启动，Redis 未安装时仅使用本地队列且任务确实完成。

## 7. Stage C2：崩溃恢复、健康检查与任务操作

- [x] 7.1 在供应商调用前记录 paid_request_started，租约丢失后按任务类型恢复：确定性任务可重试、付费任务进入 RECOVERY_REQUIRED；验证崩溃点测试不自动重放 IMAGE/TTS/VIDEO，PENDING 任务可正常恢复，ASSISTANT_TURN 首次模型调用前崩溃可重领完成、之后进入 RECOVERY_REQUIRED 且已写入的部分会话产物在恢复响应中披露。
- [x] 7.2 实现一次性恢复令牌与确认重试端点，创建关联新执行并保留原审计；验证令牌只回显一次、hash 存储、过期/重复/跨用户使用被拒绝。
- [x] 7.3 实现运行健康端点，报告模式、worker 心跳、排队/恢复任务数、数据库/媒体目录和 FFmpeg/FFprobe 可用性；验证不返回密钥或完整路径，worker 停止时排队任务不显示为生成中。
- [x] 7.4 验证本地任务列表、取消、失败重派和恢复操作与 shared 权限/状态一致；验证取消不复活、失败不阻塞后续任务、操作均留 TaskRecord 轨迹。
- [x] 7.5 在 docs/API.md 记录健康/恢复/任务操作和前端消费清单；验证 local/shared 配置矩阵与故障场景测试通过。

## 8. Stage D1：成片/预览鉴权下载与项目交付

- [x] 8.1 增加 `GET /api/assets/{id}/download/`，仅 VIDEO/PREVIEW，沿用短剧读权限和受控 storage_key 路径解析；验证 MP4 FileResponse、跨剧/匿名拒绝、路径穿越与缺失文件不泄露服务器路径。
- [x] 8.2 支持明确历史 VIDEO 与 PREVIEW 下载，返回 `X-Artifact-Kind`；验证 PREVIEW 不冒充正式 VIDEO，历史版本不自动跳转，无 VIDEO 返回未就绪。
- [x] 8.3 shared 私有 S3 使用受控 SDK/签名 URL，外部任意 URL 不被服务器拉取；验证签名权限、过期与本地兼容，原有字幕 SRT/VTT 导出保持纯文本且权限一致。
- [x] 8.4 在 docs/API.md 记录下载/字幕交付与前端入口清单；验证文件响应不包 JSON 信封，文件名安全，API conventions 与下载权限测试通过。

## 9. Stage D2：端到端验收、灰度与规划收尾

- [x] 9.1 分批运行 creation 的 production/pipeline/redo/workspace/runtime/export 与 assistant 受影响套件、ai_gateway/distribution/billing/system 回归；验证无新增失败，记录每批实际通过数，不能仅沿用历史全绿记录。
- [x] 9.2 执行双模式 FakeGateway 端到端：创建→剧本→分镜→素材→预览→母版→导出，重启 worker 后恢复；验证两种模式产物契约一致，付费崩溃点需确认，普通重复生成复用资产。
- [x] 9.3 执行本机真实 FFmpeg 冒烟与项目 ZIP 换目录恢复；验证 MP4 可解码/时长正确、SRT/VTT 可读、导入不覆盖原项目。真实模型与 Edge TTS 未由用户验证时明确保留待验收，不声称通过。
- [x] 9.4 验证四个灰度开关与回滚：新资产/项目文件不删除，shared 切回不伪造 Celery 消息，local 未消费任务有清晰处置；输出迁移/回滚检查记录。
- [x] 9.5 运行 `openspec validate 2026-11-18-backend-local-creative-workbench --strict`、`openspec validate --all`、`manage.py check`、`makemigrations --check`；验证全部通过。
- [x] 9.6 更新 agent-maturity 进度与持久记忆，登记本变更实际完成范围、真实环境待验收及前端消费事项；验证任务勾选与实现/测试证据一致，未实施的 Agent Harness/计费/发布仍保持原状态。
