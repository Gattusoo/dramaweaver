---
name: backend-change-quality-gate
description: 后端变更完成/归档前的返工预防门禁。Use when marking an OpenSpec change done, before `openspec archive`, or when the user says "归档前检查/quality gate/验收". Covers permission matrix, status lifecycle, field/flag wiring, test fidelity, same-class scan, structural migration, commit discipline, and real-environment verification ledger.
---

# 后端变更质量门禁（返工预防）

只回答一个问题：**这次变更会不会在归档后以同样的方式返工？**
R1–R10、门禁命令、归档 Definition of Done 以 `CLAUDE.md` 为准；本 skill 只负责执行顺序与条件检查表，不重复规则正文。

## 何时使用

- 即将把 `tasks.md` 全部勾选、准备 `openspec archive`；
- 用户说“验收 / 归档前检查 / quality gate / 看看还有没有漏”；
- 变更涉及任一高风险接缝：写端点/权限、新状态、新字段/开关、计费/派发/恢复/审批/运行日志、跨端契约。

## 输入

- change 名（必需）。未提供时先运行 `openspec list` 让用户选择。
- 受影响的端点/模型/开关清单（proposal 的 Impact + `git diff --name-only`）。

## 工作流（按顺序，不可跳步）

### 1. 读契约

读 `openspec/changes/<change>/proposal.md`、`design.md`、`specs/**/spec.md`、`tasks.md`。
把每个 `#### Scenario` 映射到测试；没有 Scenario 的需求视为不可验收。
spec/design 定稿前须有 fresh-eyes 独立审查记录（作者自审不计）；缺记录先补审查，再进后续步骤。

### 2. 跑自动门禁

```bash
python scripts/quality_gate.py --change <change> --runtime --require-complete
python manage.py test apps.core.system.tests.test_engineering_invariants
```

要求 0 error；warning 逐条修复，或在回复中写明“接受原因”。

### 3. 跑测试

```bash
# 受影响套件
python manage.py test apps.<affected>

# 归档前至少一次全量单进程
python manage.py test apps
```

全量必须 `OK` / `exit 0`；未跑时回复写“未跑原因 + 已跑分批 + 风险”，不得称“全绿”。任何 flaky 按缺陷处理（R8）。

### 4. 条件检查（只加载相关 reference）

按变更类型打开对应文件，逐项执行：

| 变更涉及 | 读 | 内容 |
|---|---|---|
| 写端点 / 权限 | [references/permission-matrix.md](references/permission-matrix.md) | 5 类角色负向、403/404 语义、校验顺序反例 |
| 新增 / 修改状态 | [references/status-lifecycle.md](references/status-lifecycle.md) | 终止/等待/活跃分类、生命周期接线、矩阵测试 |
| 新字段 / 开关 / 错误码 | [references/wiring-checklist.md](references/wiring-checklist.md) | 七处接线、开/关激活、命名逐字一致 |
| 修复缺陷 | [references/scan-recipes.md](references/scan-recipes.md) | 同类扫描 grep 配方、类级回归 |
| 目录 / 包重排 | [references/structural-migration.md](references/structural-migration.md) | 收集数对比、`__init__.py`、旧路径清零 |

### 5. 跨端与真实环境

- 影响前端消费时：后端先跑“真实 HTTP + 真实 DB + 真实权限”的契约 smoke；检查序列化字段、错误码、分页信封、403/404 语义。
- 只经 fakeredis/mock/模拟验证的路径（Redis、Celery、Edge TTS、真实模型、worker kill、Windows 本地模式）登记台账：项 / 环境 / owner / 截止日期 / 状态；回复用“已验证 / 未验证 / 模拟验证”三态。
- 实施中踩到的"代码里看不出来"的坑（fixture 形状、模块级状态、渲染器信封、并发时序等）回写 `docs/engineering/implementation-pitfalls.md`——隐性约定不落盘，下个会话无从遵守。

### 6. 提交与归档

一个 change 一个 commit（或按任务组多个），message 含 change 名；归档前不 squash；归档后打 tag。详见 `CLAUDE.md` R2/R3。

### 7. 输出 Gate 报告

```markdown
## Quality Gate: <change>

**自动门禁**：PASS / FAIL（error n, warning n）
**不变量测试**：PASS / FAIL
**受影响测试**：n OK
**全量测试**：n OK / 未跑（原因）
**条件检查**：权限 n / 状态 n / 接线 n / 同类扫描 n / 迁移 N/A
**未验证项**：n（见台账）
**结论**：可归档 / 不可归档（阻塞项）
```

归档完成后补一条 evidence 记录：`python scripts/harness_metrics.py record --change <change>`；归档时建议 `--run-tests`（全量结果落 harness-metrics.jsonl——层 3 完成证据外部化，不只留在回复里；不含密钥/隐私）。

## Guardrails

- 有 error 不得标记完成/归档；warning 必须逐条确认。
- 不得用“测试全绿”替代契约核对；不得用“开关默认关闭”替代接线测试。
- 不得把权限错误降级成 400/500；不得让 serializer 校验抢在对象权限前。
- 不得手工构造生产不会写入的测试形状。
- 新子系统/新 Phase 不得用“每层单测都绿”替代一条纵向切片 smoke（API → 权限 → 状态 → 任务 → 计费 → 事件 → 前端契约）。
- 结构性迁移不得用“分批跑过”替代收集数核对；缺 `__init__.py` 的静默漏测按缺陷处理。
- 不得忽略 flaky；不得把未验证写成已验证。
- 上下文接近上限时不得匆忙收尾：跳过验证、降级方案、"看起来没问题"都按未完成处理；把状态写到 tasks.md 交接（CLAUDE.md R8.5）。
- 发现 spec 与实现冲突时，先更新 proposal/spec，再改代码。
- 审查/复盘中发现的重复错误模式不只回写 pitfalls：「装错时静默通过」型坑升格为机械检查（invariant/gate，D-028）——harness 随每次审查变强。

## 维护（防止再次膨胀）

- 本文件只放**流程 + 导航**，目标 ≤120 行；不追加长清单。
- 新的失败模式先归入现有 reference 的对应章节；只有流程本身变化才改本文件。
- 单个 reference 目标 ≤80 行；与 `CLAUDE.md` 重复的内容删除本处、保留链接。
