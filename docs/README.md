# 文档地图（按需读取）

> 目的：先定位，再读取。不要整读大文件；本页给出“任务 → 文档 → 读哪一节”。
> GitHub 仓库入口（项目概览/快速开始）是根目录 `README.md`；本页只做仓库内部文档导航。
> 精确行号见 `docs/engineering/repo-index.inventory.md` 的“文档章节索引”（由
> `python scripts/repo_index.py --write` 生成，随仓库刷新）。
> 新增文档必须在此登记；文档结构调整时同步本页。

## 1. 加载方式

| 类型 | 文件 | 何时进入上下文 |
|---|---|---|
| 每次会话自动 | `CLAUDE.md`、`MEMORY.md`（auto memory，前 200 行/25KB） | 会话开始 |
| 按需（skill） | `.claude/skills/backend-change-quality-gate/SKILL.md` + `references/*.md` | 触发 skill / 执行到对应条件时 |
| 按需（路径规则） | `.claude/rules/*.md`（如 `ai-gateway.md`、`billing.md`） | 处理匹配文件时自动加载 |
| 按需（代码索引） | `docs/engineering/repo-index.md` + `repo-index.inventory.md` | 找代码入口时 |
| 按需（契约） | `openspec/specs/<domain>/<capability>/spec.md`、`openspec/changes/<change>/` | 改动前读对应 change/capability |
| 按需（参考） | `docs/API.md`、`docs/harness/*`、`docs/research/*`、复盘 | 问题落在该主题时 |

## 2. 任务 → 文档

| 你要做什么 | 读什么 | 怎么读 |
|---|---|---|
| 初次接手 / 项目概览 | `README.md` | 整读（小）；栈、启动、目录与文档入口 |
| 找某功能代码入口 | `docs/engineering/repo-index.md` §4/§5 | 先读语义层；文件级细节再查 inventory |
| 改 API 契约 | `docs/API.md` | 先读顶部“阅读索引”，只读相关端点章节 |
| 归档前 gate | skill `SKILL.md` | 按工作流；条件检查只读对应 reference |
| Spec 定稿前独立审查 | `docs/engineering/spec-review-process.md`、`.claude/agents/spec-reviewer.md` | 流程与覆盖矩阵；审查用只读子代理 |
| Harness 指标记录/复盘 | `docs/engineering/harness-metrics.md`、`scripts/harness_metrics.py` | 记录 gate/测试/返工，月度复盘 |
| Assistant 工具选择 eval | `docs/engineering/assistant-tool-eval.md`、`apps/creation/assistant/tool_eval.py` | `python manage.py eval_assistant_tools --list/--responses` |
| 查历史决策 | `docs/harness/decision-log.md` | 先读 D-xxx 索引，按 ID 定位 |
| 查 harness 经验 | `docs/harness/README.md` §6 + `experience-cards.md` | 先读 README 卡片索引，再按 HX 定位 |
| 查返工根因 | `docs/engineering/rework-retrospective-2026-11.md` | 先读“阅读指引”与 §0 一页结论 |
| 查实施坑（写代码/测试前） | `docs/engineering/implementation-pitfalls.md` | 整读（小）；实施中发现新坑回写 |
| 了解 harness 最佳实践 / 改进路线 | `docs/engineering/harness-engineering-review-2026-12.md` | 先读 §0 结论、§3 对照矩阵、§4 路线图与 §4.1 落地清单 |
| 查真实环境验证状态 | `docs/harness/verification-ledger.md` | 按 change 分节；整读很小 |
| 查外部调研 | `docs/research/*.md` | 先读各文“结论摘要”，再按节 |
| 部署/配置 | `docs/DEPLOY.md`、`conf/env.example.py` | 按节 |
| 端点契约总览 | `docs/API.md` | 顶部阅读索引 |
| 会话开始 / 交接 | `python scripts/harness_bootstrap.py --check` | 分支、active changes、待验证项、快速检查 |
| 指令 / 文档卫生 | `python scripts/harness_audit.py` | 行数预算、链接、索引一致性 |

## 3. 大文件读取协议

1. 先读本页或文件顶部索引，确定章节。
2. 用 `grep -n "^## <章节>" <file>` 或 inventory 的“文档章节索引”定位行号。
3. 用 Read 的 `offset`/`limit` 只读该节（通常 <200 行）。
4. 只有跨章节任务才整读。整读 `docs/API.md`（约 1,300 行）会消耗数万 tokens。

## 4. 文档清单与量级（量级防衰减；精确行数现查 `wc -l` 或见 inventory）

> 手抄精确数字必然衰减（2026-12-06 实测：当天触碰的行数引用 100% 漂移，见 D-024）。
> 本表只标量级（小 ≤100 / 中 ≤500 / 大 >500），由 `harness_audit.py` DOC-011 机械核对。
> 文件级精确清单唯一权威源：`repo-index.inventory.md`（`python scripts/repo_index.py --write` 生成）。

| 文档 | 量级 | 角色 | 读取方式 |
|---|---|---|---|
| `README.md` | 小 | GitHub 仓库入口：项目概览/快速开始/目录导航 | 整读（小） |
| `CLAUDE.md` | 小 | 每次会话规则（技术栈/命令/硬约束 + 入口地图） | 自动 |
| `docs/engineering/repo-index.md` | 中 | 仓库语义索引 | 整读（小） |
| `docs/engineering/repo-index.inventory.md` | 大（生成） | 机械清单 + 文档章节索引 | 按 app/节 grep |
| `docs/API.md` | 大 | 端点契约 | 按节 |
| `docs/DEPLOY.md` | 中 | 部署 | 按节 |
| `docs/harness/README.md` | 中 | harness 库说明 + 卡片索引 | 整读 |
| `docs/harness/experience-cards.md` | 中 | 经验卡片 | 按 HX 定位 |
| `docs/harness/decision-log.md` | 中 | 决策记录 | 按 D 定位 |
| `docs/harness/verification-ledger.md` | 小 | 真实环境验证台账 | 整读（小） |
| `docs/engineering/rework-retrospective-2026-11.md` | 大 | 返工复盘 | 按节 |
| `docs/engineering/implementation-pitfalls.md` | 小 | 实施坑速查（跨变更复用） | 整读（小） |
| `docs/engineering/harness-engineering-review-2026-12.md` | 中 | harness 最佳实践对照与路线图 | 先读 §0/§3/§4 |
| `docs/engineering/spec-review-process.md` | 小 | spec 独立审查流程与覆盖矩阵 | 整读（小） |
| `docs/engineering/harness-metrics.md` | 小 | harness 指标记录与月度复盘 | 整读（小） |
| `docs/engineering/assistant-tool-eval.md` | 小 | assistant 工具选择 eval 说明 | 整读（小） |
| `docs/research/*.md` | 大 | 外部调研快照 | 先读结论摘要 |
| `docs/evaluation.md` | 小 | 评估说明 | 整读（小） |
