# Spec 独立审查流程（fresh-eyes）

> 适用：OpenSpec change 的 `proposal.md` / `design.md` / `specs/**/spec.md` / `tasks.md` 定稿前，
> 以及 `openspec archive` 前。作者自审不计入独立审查。
> 关联规则：`CLAUDE.md` R1；门禁：`python scripts/quality_gate.py --change <name>` 的 SPEC-005；
> 只读审查代理：`.claude/agents/spec-reviewer.md`。

## 1. 目的

把“审查后总能发现问题”变成可重复的覆盖检查，而不是依赖审查者的经验或心情：

- 规格必须能被实现、测试和验收，不能只描述意图。
- 用 **fail-closed 覆盖矩阵**：没有证据覆盖的项默认视为“未覆盖”，直到给出文件/测试/端点证据。
- 审查者使用 fresh context，不继承作者的实现推理，避免“看起来合理”被当成“已经覆盖”。

## 2. 角色与边界

| 角色 | 职责 | 禁止 |
|---|---|---|
| 作者 | 完成 change 四件套；按审查意见修改；在 `design.md` 记录审查结论 | 不能给自己出 PASS |
| 审查者 | 只读 `proposal/design/specs/tasks`，按 §4 建矩阵，输出 blocking 清单 | 不修改文件、不替作者补设计 |
| 决策者（通常是用户/负责人） | 决定 blocking 是否修复、是否允许带风险冻结 | 不能把“未覆盖”口头解释为“已覆盖” |

审查者优先使用 `.claude/agents/spec-reviewer.md` 的只读子代理；也可以由另一个未参与该 change 的会话执行。
审查记录写进 `design.md` 的固定小节，例如 `## 独立审查记录（fresh-eyes）`，并给出日期、审查者、结论与 blocking 列表。

## 3. 流程

1. **作者自检**：`python scripts/quality_gate.py --change <name>`，先清 error；确认 SPEC-001..005 的 warning 逐条处理。
2. **准备审查包**：change 的 `proposal.md`、`design.md`、全部 `specs/**/spec.md`、`tasks.md`；不要只给 spec 不看 design。
3. **独立审查**：审查者按 §4 建 fail-closed 覆盖矩阵，按 §5 输出结论。
4. **修复与复检**：作者只修 blocking；修复后审查者复检变化区域，不重读未变部分。
5. **冻结/归档**：`design.md` 留审查记录（含“fresh-eyes”或“独立审查”字样，供 SPEC-005 识别）；
   归档前再跑 `python scripts/quality_gate.py --change <name> --runtime` 与全量测试。

## 4. fail-closed 覆盖矩阵

每个规格要求、错误码、端点、字段和 Scenario 一行；没有证据就填“未覆盖”，不要用推断填“已覆盖”。

| 检查维度 | 必须回答的问题 | 证据形式 |
|---|---|---|
| 范围与结果 | proposal 的目标、非目标、用户结果是否和 spec Scenario 一一对应？ | proposal 段落编号 → spec Scenario 编号 |
| 字段与契约 | 新增/修改字段是否有类型、默认值、可空性、读写端点和序列化位置？ | 字段表 + serializer/API 路径 |
| 错误契约 | 每个失败分支是否有错误码、HTTP 状态和用户可见信息？ | spec 错误表 + view/exception 路径 |
| 权限顺序 | 认证 → 对象权限 → 序列化器 → 业务状态，是否有负向用例（owner/viewer/removed/other-user/anonymous）？ | 测试文件与用例名 |
| 状态生命周期 | 新枚举是否归入终止/等待/活跃，接入 `_finish` / `resume_run` / 清扫 / views？ | 枚举矩阵测试 |
| 开关/字段接线 | settings、消费方、API、文档、开/关测试是否齐全？ | `quality_gate.py` FLAG-* + 测试 |
| 迁移/兼容 | 数据迁移、旧数据回填、回滚或兼容读取是否有说明？ | migration + design 兼容段 |
| 安全边界 | SSRF、路径注入、密钥/凭证泄露、越权读取是否有具体防护与测试？ | security 测试/代码路径 |
| 跨端 | 前端契约是否写到 `shortplayweb` 的 OpenSpec，而不是后端代改？ | 对方 change 名称/链接 |
| 测试保真 | 测试是否走生产写入路径，而不是手工构造当前代码形状的 fixture？ | 测试 setUp/请求路径 |

**判定规则**：任一 blocking 项没有证据 → `BLOCK`；只有 non-blocking 改进 → `PASS WITH FIXES`；
全部有证据且无未决项 → `PASS`。

## 5. 审查输出格式

```text
结论：PASS | PASS WITH FIXES | BLOCK
审查者：<name/session>    日期：YYYY-MM-DD

Blocking（必须修复，未修复不得冻结）：
- [ ] <file>:<line> — <要求编号/Scenario> — <问题> — <需要补什么证据>

Non-blocking（可记录后处理）：
- [ ] <file>:<line> — <问题> — <建议>

覆盖矩阵摘要：
- 已覆盖：N 项
- 未覆盖：N 项（默认 blocking）
- 不适用：N 项（需写明理由）
```

## 6. 已实施 change 的追溯原则

不要对所有历史 change 无差别返工。按风险分级：

| 级别 | 处理 |
|---|---|
| A. 门禁已拦 | 补跑当前 `quality_gate.py`；已被拦下的问题按新门禁修复 |
| B. 安全/权限/数据风险 | 优先补测试或修复，列入当前 change 的 tasks |
| C. 活文档漂移 | 更新 `openspec/specs/` 主规格与 `docs/`，不修改归档快照 |
| D. 三处复述 | 合并为单一权威源，其他位置改为链接 |
| E. 真实环境未验证 | 登记 `docs/harness/verification-ledger.md`，写 owner/环境/截止 |

## 7. 维护

- 本文件随审查实践更新；新增检查维度先加到 §4 矩阵，再考虑写进 skill/reference。
- 审查记录是证据，不是形式：没有具体 `file:line` 与 Scenario 对应关系的“已审查”不算。
- `quality_gate.py` 的 SPEC-005 只检查 `design.md` 是否有 fresh-eyes 记录；真实审查质量仍由本流程保证。
