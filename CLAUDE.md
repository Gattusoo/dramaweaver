# CLAUDE.md — DramaWeaver / ShortPlayGenerating（后端）

> 每次会话自动加载。只放**每次都需要**且**无法从代码推断**的事实：技术栈与架构约定、验证命令、仓库边界、硬约束、入口地图。
> 行为规则的**执行清单**在 `.claude/skills/backend-change-quality-gate/references/`（按需加载）；子系统专属规则在 `.claude/rules/`（按路径加载）；本文件不重复。
> 维护方式见 §6。行为与代码冲突时以 OpenSpec 主 spec 为准。

## 1. 技术栈与架构

- **后端**：Python ≥3.11 / Django ≥5.2 / DRF；鉴权 `djangorestframework-simplejwt`；异步 `channels` + `daphne`；任务队列 `celery`（broker `redis`）；HTTP 客户端 `httpx`；加密 `cryptography`；媒体 `pillow` / `ffmpeg-python` / `edge-tts==7.3.1`；PDF `fpdf2`。
- **包管理**：`uv`（依赖见 `pyproject.toml`，锁定 `uv.lock`；无 `requirements.txt`）。
- **配置**：单一 `application/settings.py`（无 per-env 模块）；环境变量参考 `conf/env.example.py`；**禁止读取 `.env`**（hook 拦截）。
- **数据**：本地 SQLite（`db.sqlite3`）；切换 PostgreSQL 用 `psycopg2-binary`。
- **布局**：`apps/{ai_gateway,billing,core,creation,distribution,public_api}` + `application/`（settings/urls/asgi/celery）+ `openspec/` + `docs/` + `scripts/`。
- **架构/分层**：以 `docs/engineering/repo-index.md` §3「App 职责」与依赖方向为准；机械清单 `repo-index.inventory.md`（由 `scripts/repo_index.py --write` 生成）。

## 2. 验证命令（Definition of Done）

> 环境前提（会话开头跑 `python scripts/harness_bootstrap.py` 确认）：用 `.venv` 的 Python（工具 shell 未激活 venv 时裸 `python` 会 `ImportError`，用 `uv run python ...` 或 `.venv/Scripts/python.exe ...`）；本机 `conf/env.py` 为 local 模式时，跑测试/门禁须带 `DEPLOYMENT_MODE=shared`。

```bash
# 首次准备
uv sync                                                             # 安装依赖（含 dev；uv.lock 锁定）

# 归档前门禁（必跑）
python scripts/quality_gate.py --change <change-name> --runtime --require-complete   # 含 check / makemigrations / openspec validate；tasks 未全勾即 error（D-025）
python manage.py test apps                                        # 全量单进程；至少一次 exit 0
DEPLOYMENT_MODE=shared python manage.py test apps                # local 机器上的全量写法

# 常规
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test apps.creation.tests.test_xxx                # 单套件
openspec validate --all --strict
openspec list && openspec archive <change-name> -y

# Harness 自检
python scripts/harness_bootstrap.py --check    # 会话启动：分支 / active changes / 待验证项 / 快速检查
python scripts/harness_audit.py                # 指令与文档卫生：行数预算 / 链接 / 索引一致性（Stop hook 也会跑）
```

未跑全量：在 tasks/回复写明「未跑原因 + 已跑分批 + 风险」，不得称「全绿」。

## 3. 仓库边界与事实源

- 本仓库是**后端**；前端在 `shortplayweb` 仓库。不跨端编码、不静默删除对方任务；跨端需求写到对方 OpenSpec。
- `openspec/` 是规划事实源：`openspec/changes/<name>/` 的 `proposal/design/specs/tasks` 是实施契约；主 spec 在 `openspec/specs/<domain>/<capability>/spec.md`。
- 文档地图与按需读取协议：`docs/README.md`（先查这个，不整读大文件）。
- 更新状态类文件用 **Edit 局部替换**，禁止 Write 整文件重写；全仓 LF（`.gitattributes`/`.editorconfig` 锁定）。

## 4. 硬约束（always-do；详细流程见 skill）

> 溯源：R0→D-022、R1→D-021、R8.5→D-023、R2 WIP 语义→D-025；R2/R3/R8/R10 与 R4-R7/R9 源自 2026-12-01 返工复盘（`docs/engineering/rework-retrospective-2026-11.md` RC-1~10）。过期与取代记录见 decision-log。

- **R0 模糊需求先质询后立项**：需求含糊（对象/边界/错误形态/非目标未定）先用 `grilling` skill 问清，不默认用户的问题定义就是正确的——先分析底层需求；猜出来的契约是返工第一来源。质询结论回填 proposal 的 Why/What。
- **R1 先契约后代码**：行为改动先读 change 四件套；spec/design 定稿前须 fresh-eyes 独立审查（作者自审不计），`quality_gate.py` SPEC-005 检查。
- **R2 一 change 一 commit（或按任务组多个）+ WIP=1**：message 含 change 名；归档前不 squash；单 commit >20 文件或 >1000 行先拆分；同时**实施**的 change 只有一个（立项未启动不限，D-025）——上期未过 R3 不开新期实施；顺手重构/顺手修非本期问题先立 change 或记 tasks，不夹带（RC-9：多点铺开是返工根因）。
- **R3 归档门禁**：见 §2，未过不得归档。
- **R8 Flaky 即缺陷**：复跑定位、修根因、补回归；不允许「重跑就过」或 skip。
- **R8.5 上下文焦虑防护**：上下文接近上限时禁止"匆忙收尾"——不得跳过验证、不得降级成简单方案、不得把"看起来没问题"当完成。正确动作：把当前状态（已完成/未完成/下一步/验证状态）写到 tasks.md 或 memory，明说"未完成，因上下文"，交给下个会话继续；已知问题必须落任务挂点（所在 change 的 tasks 或 memory），不得只留在对话里；完成定义只认 R3 门禁，不认自我感觉。
- **R10 三态话术**：回复只用「已验证 / 未验证 / 模拟验证」；仅经 fakeredis/mock 的路径（Redis、Celery、Edge TTS、真实模型、worker kill、Windows 本地模式）登记 `docs/harness/verification-ledger.md`（owner/环境/截止）。
- **权限 / 状态 / 字段开关 / 测试路径 / 同类扫描**：执行清单不在此，归档前由 skill 按条件加载 `references/permission-matrix.md`、`status-lifecycle.md`、`wiring-checklist.md`、`structural-migration.md`、`scan-recipes.md`（见 §7）。

## 5. 代码地图（高频接缝）

| 关注点 | 入口 |
|---|---|
| 会话/提案/审批/运行日志 | `apps/creation/assistant/views.py`、`runner.py`、`run_journal.py`、`policy.py`、`approvals.py` |
| 配方/预算序列化 | `apps/creation/serializers/agent.py`（历史返工高发区） |
| 派发/计费闸 | `apps/creation/pipeline/dispatcher.py`、`apps/billing/services/gate.py` |
| 权限 | `apps/creation/permissions.py`、`apps/creation/views/base.py` |
| 状态枚举 | 完整清单见 `docs/engineering/repo-index.md` §6（分散在多个模型模块） |

> 完整索引：`docs/engineering/repo-index.md`；机械清单：`python scripts/repo_index.py --write`。
> 找代码先查索引，不靠 glob 猜路径；结构性改动后刷新清单。

## 6. 规则分层与维护（防止只增不减）

- **CLAUDE.md（本文件）**：每次会话加载；目标 ≤150 行（`harness_audit.py` 检查）。
- **`.claude/skills/backend-change-quality-gate/`**：归档门禁流程；SKILL.md ≤120 行，references 各 ≤80 行，按需加载。
- **`.claude/rules/*.md`**：子系统专属约束，按 `paths:` 命中加载（现有 `ai-gateway.md`、`billing.md`）。
- 新规则先过路由测试：**是否进专题文档/`.claude/rules/`/skill reference 更合适**（按需加载优先于常驻）？进 CLAUDE.md 需证据（同类问题 ≥2 个 change 或一次真实事故）且三要素齐备：来源（decision-log D-xxx）、适用条件（何时需要）、过期条件（决策被取代或证据模式消失即删）；与 skill / `openspec/config.yaml` 重复的内容删本处、留链接；规则冲突以 `docs/harness/decision-log.md` 最新决策为准；规则变更记入 decision-log（D-xxx）。

## 7. 相关文档（按需加载：一行描述 + 适用条件）

- `docs/README.md` — 任务 → 文档 → 章节地图；**找文档先查这个**
- `docs/engineering/repo-index.md` — 仓库语义索引；**找代码入口时**
- `docs/engineering/implementation-pitfalls.md` — 实施坑速查；**写代码/测试前查，发现新坑回写**
- `.claude/skills/backend-change-quality-gate/SKILL.md` — 归档门禁流程；**tasks 快全勾/归档前**
- `docs/engineering/spec-review-process.md` — fresh-eyes 流程、fail-closed 覆盖矩阵（审查用 `.claude/agents/spec-reviewer.md`）；**spec/design 定稿前**
- `docs/harness/decision-log.md` — 架构决策 D-001~（规则冲突以此为准）；**规则冲突/查规则来源与取代时**
- `docs/API.md` — 端点契约（顶部有阅读索引）；**改 API/前端对契时**
- `docs/harness/verification-ledger.md` — 真实环境验证台账；**声称已验证前**
