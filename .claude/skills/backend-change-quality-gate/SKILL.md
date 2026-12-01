---
name: backend-change-quality-gate
description: 后端变更完成/归档前的返工预防门禁。Use when marking an OpenSpec change done, before `openspec archive`, or when the user says "归档前检查/quality gate/验收". Covers permission matrix, status lifecycle, field/flag wiring, test fidelity, same-class scan, structural migration, commit discipline, and real-environment verification ledger.
---

# 后端变更质量门禁（返工预防）

本 skill 把 2026-11 返工复盘（`docs/engineering/rework-retrospective-2026-11.md`）中的高频失败模式变成归档前必跑清单。
它不是通用代码审查；它只回答一个问题：**这次变更会不会在归档后以同样的方式返工？**

## 何时使用

- 即将把 `tasks.md` 全部勾选、准备 `openspec archive`；
- 用户说“验收/归档前检查/quality gate/看看还有没有漏”；
- 变更涉及以下任一高风险接缝：
  - 新写端点或改权限；
  - 新状态（`TaskStatus` / `PlayStatus` / `ProposalStatus` / `MemberStatus`）；
  - 新序列化字段 / 新 `ENABLE_*` 开关；
  - 计费、派发、恢复、审批、运行日志；
  - 跨端契约（前端消费字段/错误码）。

## 输入

- change 名（必需）。若未提供，运行 `openspec list` 让用户选择。
- 变更涉及的端点/模型/开关清单（可从 proposal 的 Impact 与 `git diff --name-only` 得到）。

## 步骤

### 0. 读契约

读 `openspec/changes/<change>/proposal.md`、`design.md`、`specs/**/spec.md`、`tasks.md`。
把 spec 的 `#### Scenario` 逐条映射到测试；没有 Scenario 的需求视为不可验收。

### 1. 跑自动门禁

```bash
python scripts/quality_gate.py --change <change> --runtime
```

要求：

- **0 error**；
- warning 逐条确认：要么修复，要么在回复中写明“接受原因”。

同时跑不变量测试：

```bash
python manage.py test apps.core.system.tests.test_engineering_invariants
```

### 2. 跑测试

```bash
# 受影响套件（按模块选择）
python manage.py test apps.creation.tests.test_xxx

# 归档前至少一次全量单进程
python manage.py test apps
```

- 全量必须 `OK` / `exit 0`。
- 未跑全量时，回复必须写“未跑原因 + 已跑分批 + 风险”，不得说“全绿”。
- 任何 flaky 都按缺陷处理：复跑定位、修根因、补回归；不允许 skip/重跑就过。

### 3. 权限矩阵（RC-2）

对每个新增/修改的写端点，逐项确认：

| 角色 | 期望 |
|---|---|
| owner / 有写权限成员 | 成功（或业务允许的 4xx） |
| viewer / 只读成员 | 403（不是 400/404/500） |
| removed / 非成员 | 403 或 404（与既有约定一致，不能泄露存在性） |
| other-user / 其他租户 | 404（对象不可见） |
| anonymous | 401/403 |

并确认校验顺序：**认证 → 对象权限 → 序列化器 → 业务状态（运行中/冻结/额度）**。
典型反例：serializer 的 `UniqueTogetherValidator` 先抛 400，把 403 抢掉；`active_task` 先于 `can_write_play`，权限被收回时返回 409 而不是 403。

### 4. 状态机矩阵（RC-3）

若新增/修改状态：

- 在终止/等待/活跃分类中各归一类，且只归一类；
- 接入 `_finish` / `is_terminal` / `active_task` / `waiting_task` / `resume_run` / views / 过期清扫；
- 等待态不得被当成成功或可重派；
- 补枚举矩阵测试：遍历所有成员，断言分类与生命周期行为。

### 5. 接线核对（RC-1）

对每个新增字段/开关/错误码，逐项确认：

- [ ] settings / 模型 / 迁移 / 序列化器（读+写）/ 运行时消费 / API 文档 / 前端契约，七处齐全；
- [ ] 开关开：副作用确实发生；开关关：零行为变化；
- [ ] 端到端测试从 API 入口提交，运行时能读到；
- [ ] flag 名与 settings 定义逐字一致（禁止 `SMART_CACHE_ENABLED` vs `ENABLE_SMART_CACHE`）；
- [ ] 错误码在渲染器/信封/文档/测试四处一致（如 402→4001、4029）。

### 6. 同类扫描（RC-5）

修一个缺陷后，回答“同类的下一个在哪里”：

```bash
# 示例：权限
grep -rn "_own(\|can_write_play\|PermissionDenied" apps/creation/assistant/views.py
# 示例：序列化器白名单
grep -rn "validate_assistant_\|fields = \[" apps/creation/serializers/agent.py
# 示例：开关读取
grep -rn "getattr(settings, \"ENABLE_" apps --include="*.py"
```

把扫描结果写进 tasks；至少补一条类级回归，不只修被报的实例。

### 7. 跨端契约（RC-7）

若变更影响前端消费：

- 后端先跑一条“真实 HTTP + 真实 DB + 真实权限”的契约 smoke；
- 检查序列化字段、错误码、分页信封、403/404 语义；
- 前端验收不是后端的第一条端到端测试。

### 8. 真实环境台账（RC-7）

凡只经 fakeredis/mock/模拟验证的路径（Redis、Celery、Edge TTS、真实模型、worker kill、Windows 本地模式），登记：

| 项 | 环境 | owner | 截止日期 | 状态 |
|---|---|---|---|---|

回复中使用“已验证 / 未验证 / 模拟验证”三态。

### 9. 提交与归档纪律（RC-8）

- 一个 change 一个 commit（或按任务组多个），message 含 change 名；
- 归档前不 squash；
- 归档后打 tag；
- 确认 `openspec/` 与 `.agents/` 是否应进版本库（当前被 `.gitignore` 排除，是已知风险）。

### 10. 结构性迁移（RC-9 / RC-10）

仅当变更涉及目录重排、包改名、应用拆分/合并、模块移动时执行：

- [ ] 迁移前记录测试收集数；迁移后再次收集，差异必须逐条解释；
- [ ] 每个含 `.py` 的包目录有 `__init__.py`（缺失会导致 `unittest discover` 静默漏测）；
- [ ] `grep` 旧模块路径清零（Celery 任务名、`db_table`、项目名等有意保留项除外）；
- [ ] 入口文档（`docs/API.md` 等）表头、示例、路径同步更新；
- [ ] 一次性迁移脚本/备份/日志在迁移完成后删除或归档，不入版本库；
- [ ] 至少一条“从新路径导入并执行”的 smoke 测试，证明不是只改了 import 文本。

反例：2026-11-02 `shortplay` → `dvadmin/` + `apps/` 迁移，缺 `dvadmin/system/__init__.py`，`unittest discover` 静默漏掉 9 个 system 测试；`_migrate/` 一次性脚本反而被 initial commit 收入版本库。

### 11. 输出 Gate 报告

```markdown
## Quality Gate: <change>

**自动门禁**：PASS / FAIL（error n, warning n）
**不变量测试**：PASS / FAIL
**受影响测试**：n OK
**全量测试**：n OK / 未跑（原因）
**权限矩阵**：覆盖端点 n / 缺失 m
**状态机**：新增状态 n / 已接线 m
**接线核对**：字段 n / 开关 n / 错误码 n
**同类扫描**：发现 n 处 / 已修 m
**结构性迁移**：迁移前 n / 迁移后 n；包发现缺失 0；旧路径残留 0（不适用则写 N/A）
**未验证项**：n（见台账）
**结论**：可归档 / 不可归档（阻塞项）
```

## Guardrails

- 有 error 不得标记完成/归档；warning 必须逐条确认。
- 不得用“测试全绿”替代契约核对；不得用“开关默认关闭”替代接线测试。
- 不得把权限错误降级成 400/500；不得让 serializer 校验抢在对象权限前。
- 不得手工构造生产不会写入的测试形状。
- 新子系统/新 Phase 不得用“每层单测都绿”替代一条纵向切片 smoke（API → 权限 → 状态 → 任务 → 计费 → 事件 → 前端契约）。
- 结构性迁移不得用“分批跑过”替代测试收集数核对；缺 `__init__.py` 的静默漏测按缺陷处理。
- 不得忽略 flaky；不得把未验证写成已验证。
- 不得在一个 commit 里混多个 change；不得在归档前 squash 掉回滚边界。
- 发现 spec 与实现冲突时，先停下来更新 proposal/spec，再改代码；不要用代码“顺便定义”契约。
