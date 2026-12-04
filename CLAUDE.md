# CLAUDE.md — 项目工作规则（DramaWeaver / ShortPlayGenerating 后端）

> 每次会话自动加载。只放“每次都需要”的事实：命令、约定、布局、always-do 规则。
> 多步流程与条件清单在 `.claude/skills/backend-change-quality-gate/references/` 与 `docs/`；本文件不重复。
> 维护方式见 §5。行为与代码冲突时以 OpenSpec 主 spec 为准。

## 0. 仓库边界

- 本仓库是**后端**。前端在 `shortplayweb` 仓库；不跨端编码、不静默删除对方任务。跨端需求写到对方 OpenSpec。
- `openspec/` 是规划事实源；`openspec/changes/<name>/` 的 proposal/design/specs/tasks 是实施契约。
- 更新状态类文件用 Edit 局部替换，禁止 Write 整文件重写；全仓 LF（`.gitattributes`/`.editorconfig` 锁定）。

## 1. 核心规则

> 规则可增删，但需证据（见 §5）。条件检查清单在 skill 的 `references/`，本文件只留规则本身。

### R1 先读契约，再写代码

行为改动先读 change 的 `proposal.md`、`design.md`、`specs/**/spec.md`、`tasks.md`；没有 change 先立项，不用代码“顺便定义”契约。
spec/design 定稿前须经 fresh-eyes 独立审查（作者自审不计），用 fail-closed 覆盖矩阵核对契约字段/错误码/端点；`quality_gate.py` SPEC-005 检查。

### R2 一个 change 一个 commit（或按任务组多个）

message 含 change 名（例：`harness P1-1: 工具策略审批（2026-11-29-backend-harness-policy-approvals）`）；归档前不 squash；不混主题；单 commit >20 文件或 >1000 行先拆分。

### R3 归档门禁（Definition of Done）

```bash
python scripts/quality_gate.py --change <change-name> --runtime  # 含 check / makemigrations / openspec validate
python manage.py test apps                                       # 全量单进程；至少一次 exit 0
```

未跑全量：在 tasks/回复写明“未跑原因 + 已跑分批 + 风险”，不得称“全绿”。

### R4 权限校验顺序固定

**认证 → 对象权限 → 序列化器 → 业务状态（运行中/冻结/额度）**。写端点必须有 owner / viewer / removed / other-user / anonymous 负向用例，至少覆盖 403/404；对象级拒绝 403，不可见 404，不降级成 400/500。新端点优先 `PlayScopedViewSet` / `require_play_write()`。
清单：`references/permission-matrix.md`。

### R5 新增状态必须穷尽接线

新枚举成员必须归入终止/等待/活跃分类（`_TERMINAL`、`is_terminal`、`active_task`、`waiting_task`），接入 `_finish` / `resume_run` / 过期清扫 / views / 前端契约，并补枚举矩阵测试；等待态不得当成成功或可重派。只加枚举不接生命周期 = 未完成。
清单：`references/status-lifecycle.md`。

### R6 开关与字段必须端到端接线

新增 `ENABLE_*` 或序列化字段：settings 定义 + 消费方 + API 读写 + 文档；开/关两条激活测试 + API 到运行时的契约测试；flag 名与 settings 逐字一致，禁止 `SMART_CACHE_ENABLED` vs `ENABLE_SMART_CACHE` 漂移。
清单：`references/wiring-checklist.md`。

### R7 测试走生产写入路径

禁止手工构造“当前代码形状”的 fixture；断言以 spec Scenario 为准；测试可独立运行，模块级可变状态要清理或注入；新子系统/Phase 先做纵向切片 smoke（API → 权限 → 状态 → 任务 → 计费 → 事件 → 前端契约）。
结构性迁移清单：`references/structural-migration.md`。

### R8 Flaky 即缺陷

复跑定位、修根因、补回归；不允许“重跑就过”或 skip。并发/原子写/租约/ID 排序优先怀疑共享临时名、非原子 check-then-act、字符串排序。

### R9 修一个，扫描一类

修复后回答“同类的下一个在哪里”（同类端点/字段/状态），扫描结果写进 tasks，至少补一条类级回归。
配方：`references/scan-recipes.md`。

### R10 未真实验证不得声称已验证

Redis / Celery / Edge TTS / 真实模型 / worker kill / Windows 本地模式等，只经 fakeredis/mock 验证的必须登记 `docs/harness/verification-ledger.md`（owner/环境/截止）；回复只用“已验证 / 未验证 / 模拟验证”三态。

## 2. 常用命令

```bash
# 门禁与测试（R3）
python scripts/quality_gate.py --change <change-name> [--runtime]
python manage.py test apps.creation.tests.test_xxx
python manage.py test apps

# OpenSpec
openspec list
openspec validate --all --strict
openspec archive <change-name> -y

# Django
python manage.py check
python manage.py makemigrations --check --dry-run
```

## 3. 代码地图（高频接缝）

| 关注点 | 入口 |
|---|---|
| 会话/提案/审批/运行日志 | `apps/creation/assistant/views.py`、`runner.py`、`run_journal.py`、`policy.py`、`approvals.py` |
| 配方/预算序列化 | `apps/creation/serializers/agent.py`（历史返工高发区） |
| 派发/计费闸 | `apps/creation/pipeline/dispatcher.py`、`apps/billing/services/gate.py` |
| 权限 | `apps/creation/permissions.py`、`apps/creation/views/base.py` |
| 状态枚举 | 完整清单见 `docs/engineering/repo-index.md` §6（分散在多个模型模块） |
| 规格 | `openspec/specs/<domain>/<capability>/spec.md` |

> 完整索引：`docs/engineering/repo-index.md`；机械清单：`python scripts/repo_index.py --write`。
> 找代码先查索引，不靠 glob 猜路径；结构性改动后刷新清单。

## 4. 相关文档

> 文档地图与按需读取协议：`docs/README.md`（先查这个，不要整读大文件）。

- `docs/README.md` — 任务 → 文档 → 章节；大文件读取协议
- `docs/engineering/repo-index.md` — 仓库语义索引（机械清单由 `scripts/repo_index.py --write` 生成）
- `.claude/skills/backend-change-quality-gate/SKILL.md` — 归档前逐项 gate
- `docs/harness/decision-log.md` — 架构决策（规则冲突裁决）
- `docs/API.md` — 端点契约（顶部有阅读索引）

## 5. 维护约定（防止只增不减）

- 本文件目标 ≤150 行，只保留每次会话都需要的事实；多步流程、条件清单、局部规则放 skill `references/` 或 `docs/`。
- 新规则需证据：同类问题在 ≥2 个 change 出现，或一次真实事故；一次性观察留在 tasks/复盘，不上升为规则。
- 与 skill / `openspec/config.yaml` 重复的内容删本处、留链接；规则冲突以 `docs/harness/decision-log.md` 最新决策为准。
- 定期审计：`/doctor prompt-audit`；删除过时、失效、与代码不符的条目；规则变更记入 decision-log（D-xxx）。
