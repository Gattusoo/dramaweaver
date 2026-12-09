# DramaWeaver

短剧 AI 创作与分发后端（仓库名 `dramaweaver`，Python 包名 `shortplaygenerating`）。把「创意 → 剧本 → 角色/声线 → 分镜 → 素材 → 成片 → 发行」做成可编排、可审计、可计费的管线，支持 **local 个人创作工作台** 与 **shared 多人部署** 两种模式。

前端在独立仓库 `shortplayweb`；本仓库是后端。

## 功能概览

- **创作者五步向导**：`script → cast → storyboard → assets → compose`，逐步执行、阻断项可定位（`blockers[].code`）、TTS/BGM 可选；产物就绪状态与 stale 级联由管线统一管理。
- **AI Gateway**：五类 API 协议家族（`openai_compat` / `openai_responses` / `anthropic_messages` / `gemini_generate` / `custom`）× 四类能力（LLM / IMAGE / TTS / VIDEO）；支持实时模型发现、协议探测、参数协商、限流与候选链降级。
- **任务编排**：shared 模式走 Celery + Redis；local 模式走数据库持久化队列 + 独立 `run_local_worker` 进程，无需 Redis。付费生成任务不自动重放，中断后进入恢复分类。
- **计费与治理**：凭证加密存储、权限矩阵、预算预扣与计费闸、用量记录；成本为 0 的免费模型同样落账。
- **发行能力**：字幕轨、渠道版本转码与校验、单项目导出/导入。

## 技术栈

Python ≥3.11 · Django 5.2 / DRF · SimpleJWT · Channels + Daphne · Celery + Redis · httpx · SQLite（开发）/ PostgreSQL · FFmpeg / ffprobe · edge-tts · fpdf2 · uv

## 快速开始

前置：Python ≥3.11、[uv](https://docs.astral.sh/uv/)、可用的 FFmpeg/ffprobe。

```bash
uv sync                                # 安装依赖（uv.lock 锁定）
cp conf/env.example.py conf/env.py     # 本地配置（不入库；不要提交 .env / conf/env.py）
# 按需编辑 conf/env.py：local 模式最小配置 DEBUG=True、DEPLOYMENT_MODE="local"、LOCAL_DATA_DIR=<数据目录>
uv run python manage.py migrate
uv run python manage.py check
```

启动（local 模式，两个终端）：

```bash
uv run python manage.py runserver         # 终端 1：API
uv run python manage.py run_local_worker  # 终端 2：本地任务 worker
```

shared 模式使用 Celery：`uv run celery -A application worker`；配置项与两种模式的差异见 `docs/DEPLOY.md`。

测试：

```bash
DEPLOYMENT_MODE=shared uv run python manage.py test apps   # bash；本机 conf/env.py 为 local 时必须显式 shared
# PowerShell: $env:DEPLOYMENT_MODE="shared"; uv run python manage.py test apps
```

## 仓库结构

```
application/          Django settings / urls / asgi / celery 入口
apps/
  ai_gateway/         协议适配、模型目录、协议探测、限流
  creation/           创作者流程、助手、管线、任务、媒体合成
  billing/            计费、预算与派发闸
  distribution/       发行、渠道版本、字幕
  core/               用户、权限、系统
  public_api/         对外 API
openspec/             规格与变更（行为契约事实源）
docs/                 工程/部署/研究/台账文档（先看 docs/README.md）
scripts/              质量门禁、仓库索引、harness 审计
```

## 文档与治理

- **文档地图（先查这个）**：`docs/README.md` —— 任务 → 文档 → 章节，按需读取。
- **仓库规则**：`CLAUDE.md`（技术栈、验证命令、硬约束、代码入口）。
- **规格事实源**：`openspec/specs/<domain>/<capability>/spec.md`；在途变更在 `openspec/changes/`。
- **API 契约**：`docs/API.md`；**部署与配置**：`docs/DEPLOY.md`。
- **架构决策**：`docs/harness/decision-log.md`；**真实环境验证状态**：`docs/harness/verification-ledger.md`。
- **代码索引**：`docs/engineering/repo-index.md`（机械清单由 `scripts/repo_index.py --write` 生成）。

## 项目状态

MVP 阶段：以 local 模式五步向导真实出片为主线推进；在途变更与进度用 `openspec list` 查看，未跑通/未验证项以 `docs/harness/verification-ledger.md` 的三态记录为准。
