# CLAUDE.md — 项目工作规则（DramaWeaver / ShortPlayGenerating 后端）

> 本文件每次会话自动加载。规则来自 `docs/engineering/rework-retrospective-2026-11.md` 对 2026-11 返工的复盘。
> 目标：不重复支付同类返工成本。规则可执行、可验证；与代码冲突时以 OpenSpec 主 spec 为准。

## 0. 仓库边界

- 本仓库是**后端**。前端在 `shortplayweb` 仓库；不跨端编码、不静默删除对方任务。跨端需求写到对方 OpenSpec。
- `openspec/` 是规划事实源；`openspec/changes/<name>/` 的 proposal/design/specs/tasks 是实施契约。
- 更新状态类文件用 Edit 局部替换，禁止 Write 整文件重写；全仓 LF（`.gitattributes`/`.editorconfig` 锁定）。

## 1. 不可协商的 10 条规则

### R1 先读契约，再写代码

任何行为改动先读对应 change 的 `proposal.md`、`design.md`、`specs/**/spec.md`、`tasks.md`。
没有 OpenSpec change 的行为改动，先立项；不要用代码“顺便定义”契约。

### R2 一个 change 一个 commit（或按任务组多个）

- commit message 必须包含 change 名，例如 `harness P1-1: 工具策略审批（2026-11-29-backend-harness-policy-approvals）`。
- 归档前不 squash、不 amend 掉可回滚边界；归档时打 tag。
- 不把多个主题塞进一个 commit；单 commit > 20 文件或 > 1000 行时先拆分。

### R3 归档门禁（Definition of Done）

标记任务完成/归档前，必须全部满足：

```bash
python scripts/quality_gate.py --change <change-name> --runtime
python manage.py check
python manage.py makemigrations --check --dry-run
openspec validate --all --strict
python manage.py test apps   # 全量单进程；至少一次 exit 0
```

若全量未跑，必须在 tasks/回复中写明“未跑原因 + 已跑分批范围 + 风险”，不得声称“全绿”。

### R4 权限校验顺序固定

**认证 → 对象权限 → 序列化器校验 → 业务状态（运行中/冻结/额度）**。

- 每个写端点必须有 owner / viewer / removed / other-user / anonymous 的负向用例，至少覆盖 403/404。
- 新端点优先用 `PlayScopedViewSet` 或统一 `require_play_write()`；不要在 `@action` 内手写一套。
- 对象级权限拒绝返回 403；对象不存在/不可见返回 404；不要把权限错误降级成 400 或 500。
- 权限判定必须早于 `active_task`/额度/参数校验；只读成员即使轮次运行中也应 403。

### R5 新增状态必须穷尽接线

新增 `TaskStatus` / `PlayStatus` / `ProposalStatus` / `MemberStatus` 等枚举成员时，同时更新：

- 终止/等待/活跃分类（`_TERMINAL`、`is_terminal`、`active_task`、`waiting_task`）；
- `_finish` / `resume_run` / 过期清扫 / views / 前端契约；
- 一条枚举矩阵测试：每个成员在分类中恰好归一类，等待态不被当成成功或可重派。

只建表/只加枚举、不接生命周期 = 未完成。

### R6 开关与字段必须端到端接线

任何新增 `ENABLE_*` 开关或序列化字段，必须同时具备：

- settings 定义 + 消费方读取 + API 读写 + 文档；
- 一条“开关开：副作用发生 / 开关关：零行为变化”的激活测试；
- 一条端到端契约测试：从 API 入口提交字段，运行时能读到。

禁止 `getattr(settings, "SMART_CACHE_ENABLED", False)` 这类与 settings 命名不一致的读取；flag 名必须与定义逐字一致。运行 `python scripts/quality_gate.py` 检查。

### R7 测试走生产写入路径

- 禁止手工构造“当前代码形状”的 fixture；必须经真实写入路径产生数据（模型创建、序列化器、API、worker）。
- 测试断言以 spec 的 Scenario 为准，不以当前实现为准。
- 测试必须能独立运行；模块级可变状态（限流 MemoryStore、缓存、全局单例）要清理或注入。
- 新子系统/新 Phase 的第一个 change 必须先做一条纵向切片 smoke（API → 权限 → 状态 → 任务 → 计费 → 事件 → 前端契约），再横向铺开；不得用“每层单测都绿”替代。
- 结构性迁移（目录/包重排）必须对比迁移前后测试收集数；每个含 `.py` 的包目录有 `__init__.py`；旧路径 `grep` 清零。缺 `__init__.py` 导致的静默漏测按生产缺陷处理。

### R8 Flaky 即缺陷

任何偶发失败都按生产缺陷处理：复跑定位、修根因、补回归；不允许“重跑就过”或标记 skip。
并发/原子写/租约/ID 排序问题优先怀疑共享临时名、非原子 check-then-act、字符串排序。

### R9 修一个，扫描一类

修复缺陷后必须回答“同类的下一个在哪里”：

- 同类端点（会话写操作、成员操作、凭证/配方引用）；
- 同类字段（序列化器白名单、错误码、开关）；
- 同类状态（等待态、终态、重试态）。

把扫描结果写进 tasks，并至少补一条类级回归；不要只修被报的那一条。

### R10 未真实验证不得声称已验证

Redis / Celery / Edge TTS / 真实模型 / worker kill / Windows 本地模式等，凡只经 fakeredis/mock/模拟验证的，必须标记“待真实环境验证”，记录 owner、环境、截止日期。
回复中用“已验证 / 未验证 / 模拟验证”三态，不用模糊的“应该没问题”。

## 2. 常用命令

```bash
# 质量门禁（静态；--runtime 追加 Django/openspec 检查）
python scripts/quality_gate.py --change <change-name>
python scripts/quality_gate.py --change <change-name> --runtime

# OpenSpec
openspec list
openspec validate --all --strict
openspec archive <change-name> -y

# Django
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test apps.creation.tests.test_xxx
python manage.py test apps
```

## 3. 代码地图（高频接缝）

| 关注点 | 入口 |
|---|---|
| 会话/提案/审批/运行日志 | `apps/creation/assistant/views.py`、`runner.py`、`run_journal.py`、`policy.py`、`approvals.py` |
| 配方/预算序列化 | `apps/creation/serializers/agent.py`（历史返工高发区） |
| 派发/计费闸 | `apps/creation/pipeline/dispatcher.py`、`apps/billing/services/gate.py` |
| 权限 | `apps/creation/permissions.py`、各 ViewSet 的 `get_queryset`/`perform_*` |
| 状态枚举 | `apps/creation/models/operations.py`、`apps/creation/assistant/models.py` |
| 配置开关 | `application/settings.py`、`conf/env.example.py` |
| 规格 | `openspec/specs/<domain>/<capability>/spec.md` |

## 4. 交付前自检（30 秒版）

- [ ] change 四件套已读，tasks 全勾选或有明确未完成原因；
- [ ] 新增/修改的写端点有 5 类权限负向用例；
- [ ] 新增状态已接入分类与生命周期；
- [ ] 新增字段/开关有开/关两条激活测试；
- [ ] 测试经生产写入路径，非手工形状；
- [ ] 新子系统/Phase 有纵向切片 smoke，而非只有分层单测；
- [ ] 结构性迁移：测试收集数前后一致、包 `__init__.py` 齐全、旧路径清零；
- [ ] `quality_gate.py` 0 error，warning 已逐条确认；
- [ ] `openspec validate --all --strict` 通过；
- [ ] 全量测试 exit 0（或记录未跑原因）；
- [ ] commit 粒度正确，message 含 change 名；
- [ ] 未真实验证项已登记。

## 5. 相关文档

- `docs/engineering/rework-retrospective-2026-11.md` — 全周期复盘数据、10 个根因、指标
- `.claude/skills/backend-change-quality-gate/SKILL.md` — 归档前逐项 gate
- `docs/harness/decision-log.md` — 架构决策与拒绝项
- `docs/harness/experience-cards.md` — harness 经验卡片
- `docs/API.md` — 端点契约
