# 仓库索引（语义层）

> 目的：任何会话或改动先读本索引，按路径直达，不靠 glob/grep 猜结构，避免 token 浪费。
> 本文件是**人工维护的语义层**；文件清单/行数/测试/迁移/路由/开关等机械事实见
> [`repo-index.inventory.md`](repo-index.inventory.md)（自动生成，勿手改）。
> 刷新机械清单：`python scripts/repo_index.py --write`
> 过期判据：inventory 头部 `git HEAD` 与当前 `git rev-parse --short HEAD` 不一致 → 重跑。
> 索引不替代契约与规则：契约在 `openspec/`，工程规则在 `CLAUDE.md`。

## 1. 先读哪份

| 要找什么 | 读哪里 |
|---|---|
| 某功能的入口文件 | 本文件 §4 关键接缝、§5 改动配方 |
| 全部文件、行数、测试模块、迁移、路由、开关 | `repo-index.inventory.md` |
| 行为契约 / Scenario | `openspec/specs/<domain>/<capability>/spec.md`；实施中看 `openspec/changes/<change>/` |
| 工程规则 / 门禁 / 归档条件 | `CLAUDE.md`（R0–R10） |
| **实施坑（写代码/测试前查）** | [`docs/engineering/implementation-pitfalls.md`](implementation-pitfalls.md)（跨变更"复用必读"，实施中发现新坑回写） |
| 文档怎么读（任务 → 文档 → 章节） | `docs/README.md` |
| API 端点契约 | `docs/API.md` + 对应 serializer（先读顶部阅读索引） |

## 2. 顶层布局

| 路径 | 内容 |
|---|---|
| `application/` | Django 入口：`settings.py`（配置与开关）、`urls.py`（全部路由）、`asgi.py`（WebSocket）、`celery.py`、`wsgi.py` |
| `apps/` | 6 个业务 app（见 §3） |
| `conf/` | 配置默认值：`env.py`（本地，不入库）/ `env.example.py`（模板） |
| `openspec/` | 规划事实源：`specs/` 主规格、`changes/` 实施中、`changes/archive/` 已归档 |
| `scripts/` | `quality_gate.py`（归档门禁）、`repo_index.py`（本索引生成） |
| `docs/` | `README.md`（文档地图与按需读取协议）、`engineering/`（复盘、本索引）、`harness/`（决策日志、经验卡）、`API.md` |
| `_migrate/` `backup/` `media/` `templates/` | 辅助脚本、备份、本地媒体、模板 |

## 3. App 职责

> 规模列只标量级（小/中/大）防衰减；精确文件/行数/测试数唯一权威源是
> `repo-index.inventory.md`（`python scripts/repo_index.py --write` 生成，随仓库刷新）。

| App | 量级 | 职责 | 主入口 |
|---|---|---|---|
| `ai_gateway` | 中 | 多供应商 AI 网关：协议优先适配器、路由与故障转移、限流、熔断、缓存、成本、凭证、SSRF 防护 | `adapters.py`、`gateway.py`、`router.py`、`views.py` |
| `billing` | 小 | 钱包、额度、计费闸、告警、过期 hold | `services/gate.py`、`services/wallet.py`、`services/quotas.py` |
| `core` | 中 | JWT 认证、系统权限、通用工具（媒体/加密/分页/异常/URL 安全） | `system/views/auth.py`、`utils/` |
| `creation` | 大 | 核心域：短剧结构、资产、小说工作区、画布/导演台/多轨剪辑、生成流水线、assistant harness | `views/`、`models/`、`pipeline/`、`assistant/` |
| `distribution` | 小 | 字幕、发布渠道、发布流程、格式适配、成本分析 | `views.py`、`publication.py`、`subtitles.py` |
| `public_api` | 小 | 匿名只读公开区（不鉴权） | `views.py`、`urls.py` |

## 4. 关键接缝（高频改动入口）

| 关注点 | 入口 | 说明 |
|---|---|---|
| 路由总表 | `application/urls.py` | auth / ai-gateway 函数端点 / analytics / 资源 router / 管理通道 / WS 配置 |
| 认证与用户 | `apps/core/system/views/auth.py`、`apps/core/system/models.py`（`CustomUser`） | 注册/登录/刷新/登出/me；`UserRole` |
| 权限基础 | `apps/core/system/permissions.py`、`apps/creation/permissions.py`、`apps/creation/views/base.py` | 对象权限、`require_play_write`、`PlayScopedViewSet` |
| 成员与邀请 | `apps/creation/models/membership.py` | `PlayMember` / `PlayInvitation` / `AuditLog`；`MemberStatus` |
| 状态枚举 | `apps/creation/models/operations.py`、`models/play.py`、`assistant/models.py`、`models/asset.py`、`models/membership.py` | 新增枚举必须按 R5 穷尽接线 |
| 任务派发 | `apps/creation/pipeline/dispatcher.py`、`state_machine.py`、`checkpoints.py` | 任务状态机、检查点、重派 |
| 本地 worker | `apps/creation/pipeline/local_backend.py`、`management/commands/run_local_worker.py` | local 模式单 worker / SQLite 队列 |
| 计费闸 | `apps/billing/services/gate.py`、`wallet.py`、`quotas.py`、`alarms.py` | 派发前额度检查、hold/扣费、告警 |
| AI 网关 | `apps/ai_gateway/adapters.py`、`gateway.py`、`router.py`、`security.py`、`http.py`、`protocols.py`、`model_catalog.py`、`credentials.py` | 协议适配、调用编排、路由/故障转移、SSRF/密钥、共享 HTTP、协议注册表/URL 归一、静态目录、凭证 |
| 助手循环 | `apps/creation/assistant/runner.py`、`tools.py`、`registry.py`、`policy.py`、`approvals.py` | 轮次执行、工具、工具注册、策略审批、审批流 |
| 运行日志/回放 | `apps/creation/assistant/run_journal.py`、`events.py`、`trace.py`；模型 `AssistantRunEvent` | 事件事实源、回放、追踪 |
| 会话树/压缩 | `apps/creation/assistant/session_tree.py`、`compaction.py`、`memory_layers.py`、`project_memory.py` | 分支会话、上下文压缩、分层记忆 |
| 提案/变更集 | `apps/creation/assistant/proposals.py`、`proposal_ops.py`、`change_sets.py`、`variants.py` | 内容提案、树版本、变更集 |
| 计划/多智能体 | `apps/creation/assistant/planning.py`、`multi_agent.py`、`agent_review.py` | 计划 IR、多 agent、评审 |
| 配方/预算序列化 | `apps/creation/serializers/agent.py` | 历史返工高发区，改动前读 change spec |
| 创作流水线 | `apps/creation/pipeline/creator_flow.py`、`script_draft.py`、`timeline.py`、`novel_adaptation.py` | 端到端生成流程、剧本、时间线、小说改编 |
| 工作区导入导出 | `apps/creation/workspace/` | manifest、import/export、下载、清理 |
| 实时通道 | `application/asgi.py`、`assistant/consumers.py`、`assistant/events.py` | WS 消费者；受 `ENABLE_REALTIME_EVENTS` 控制 |
| 配置开关 | `application/settings.py`、`conf/env.example.py` | 开关清单见 inventory §配置开关 |
| 分发/发布 | `apps/distribution/views.py`、`publication.py`、`subtitles.py`、`rendition.py` | 字幕、渠道、发布、格式适配 |
| 公开区 | `apps/public_api/` | 匿名只读，独立 urls |

## 5. 常见改动配方（改 X 先看 Y）

**1) 新增/修改写端点**
`views/`（优先 `PlayScopedViewSet` / `require_play_write`）→ `serializers/` → `application/urls.py` 注册 → 5 类权限负向用例（owner / viewer / removed / other-user / anonymous）→ `python scripts/quality_gate.py` 权限审计（PERM-*）。

**2) 新增状态枚举（R5）**
`models/operations.py` / `models/play.py` / `assistant/models.py` → 终止/等待/活跃分类（`_TERMINAL`、`is_terminal`、`active_task`、`waiting_task`）→ `_finish` / `resume_run` / 过期清扫 / views / 前端契约 → 枚举矩阵测试。

**3) 新增开关或序列化字段（R6）**
`application/settings.py` 定义 → 消费方读取 → API 读写 → `conf/env.example.py` → 文档 → 开/关两条激活测试 + 端到端契约测试 → `quality_gate.py` FLAG-*。

**4) 改 AI 协议 / 供应商**
`ai_gateway/adapters.py`（协议）→ `router.py`（路由/故障转移）→ `protocols.py`（协议注册表/URL 归一）→ `model_catalog.py`（目录）→ `serializers.py` → `views.py`（探测/发现/导入）→ 契约 `openspec/specs/ai-gateway/{adapters,provider-management,...}`。

**5) 改派发 / 计费**
`pipeline/dispatcher.py` → `billing/services/gate.py` → `apps/creation/tests/test_billing_wiring.py` 类回归 → `openspec/specs/pipeline/task-dispatcher`、`billing/*`。

**6) 改助手运行 / 工具 / 审批**
`assistant/runner.py`、`tools.py`、`policy.py`、`approvals.py`、`run_journal.py` → 契约 `openspec/specs/assistant/*`；注意开关默认值与 `quality_gate.py`。

**7) 改前端契约**
`docs/API.md` + serializer + 对应 change 的 spec delta。跨端需求写到 `shortplayweb` 仓库的 OpenSpec，**不在本仓库改前端**。

## 6. 数据模型位置

| 域 | 文件 | 主要模型 |
|---|---|---|
| 短剧结构 | `apps/creation/models/play.py` | `Play`、`Episode`、`Scene`、`Shot`、`Character`、`VoiceProfile` |
| 资产 | `apps/creation/models/asset.py` | `Asset`、`AssetDependency`、`AssetLibrary` |
| 运营/任务 | `apps/creation/models/operations.py` | `TaskRecord`、`ReviewLog`、`LocalTaskExecution` |
| 成员/审计 | `apps/creation/models/membership.py` | `PlayMember`、`PlayInvitation`、`AuditLog` |
| 小说/画布/导演台/剪辑 | `apps/creation/models/novel.py` | 小说工作区、`CanvasNode`、`DirectorElement`、`Track`/`Clip` 等 |
| 助手域 | `apps/creation/assistant/models.py` | `AssistantSession`、`AssistantMessage`、`AssistantRun`、`AssistantRunEvent`、`AssistantApproval`、`AssistantChangeSet`、`AssistantProposal`、`ScriptVersion`、`Plan`、`SkillLibrary`、`ToolRegistry` 等 |
| AI 网关 | `apps/ai_gateway/models.py` | `AIProvider`、`AIModel`、`CostRecord`、`UserProviderCredential`、`SmartCache` |
| 计费 | `apps/billing/models/wallet.py` | `Wallet`、`WalletEntry`、`UserQuotaOverride` |
| 分发 | `apps/distribution/models.py` | `SubtitleTrack`、`DistributionChannel`、`Publication` |
| 系统 | `apps/core/system/models.py` | `CustomUser` |

## 7. 测试地图

| 位置 | 规模 | 说明 |
|---|---|---|
| `apps/creation/tests/` | 70 模块 | 核心域主题测试（文件名即主题） |
| `apps/ai_gateway/tests/` | 10 | 适配器、路由、限流、缓存、凭证等 |
| `apps/billing/tests/` | 5 | 钱包、额度、计费闸、接线 |
| `apps/core/system/tests/` | 4 | 认证、权限、配置、工程不变量 |
| `apps/distribution/tests/` | 1 | 分发 |
| `apps/public_api/tests.py` | 1 | 公开区 |

- 工程不变量：`apps/core/system/tests/test_engineering_invariants.py`（含包发现）。
- 门禁：`python scripts/quality_gate.py --change <name> [--runtime]`。
- 全量：`python manage.py test apps`（单进程，归档前至少 exit 0 一次）。

## 8. OpenSpec 域 → 代码映射

| 域（能力数） | 代码落点 |
|---|---|
| `ai-gateway`（11） | `apps/ai_gateway/` |
| `assistant`（25） | `apps/creation/assistant/` |
| `auth`（4） | `apps/core/system/`（auth/权限）+ `apps/creation/permissions.py` |
| `billing`（2） | `apps/billing/` |
| `creation`（4） | `apps/creation/`（models/views/serializers/workspace） |
| `data-model`（4） | `apps/creation/models/` |
| `distribution`（4） | `apps/distribution/` |
| `pipeline`（5） | `apps/creation/pipeline/` |
| `platform`（3） | `application/settings.py`、`conf/`、local runtime |
| `production`（13） | `apps/creation/pipeline/`、`models/novel.py`（画布/导演台/剪辑）、`workspace/`、`apps/distribution/` |
| `public-api`（1） | `apps/public_api/` |

## 9. 维护约定

- **结构性改动后必须刷新机械清单**：新增 app/包/入口文件、状态枚举、开关、迁移后运行
  `python scripts/repo_index.py --write`。
- 本文件 §3–§8 由改动者手动更新；`quality_gate.py` 不校验本文件（advisory）。
- 索引是导航，不是契约：行为以 `openspec/specs/` 为准，规则以 `CLAUDE.md` 为准。
