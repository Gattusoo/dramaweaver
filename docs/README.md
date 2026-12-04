# 文档地图（按需读取）

> 目的：先定位，再读取。不要整读大文件；本页给出“任务 → 文档 → 读哪一节”。
> 精确行号见 `docs/engineering/repo-index.inventory.md` 的“文档章节索引”（由
> `python scripts/repo_index.py --write` 生成，随仓库刷新）。
> 新增文档必须在此登记；文档结构调整时同步本页。

## 1. 加载方式

| 类型 | 文件 | 何时进入上下文 |
|---|---|---|
| 每次会话自动 | `CLAUDE.md`、`MEMORY.md`（auto memory，前 200 行/25KB） | 会话开始 |
| 按需（skill） | `.claude/skills/backend-change-quality-gate/SKILL.md` + `references/*.md` | 触发 skill / 执行到对应条件时 |
| 按需（代码索引） | `docs/engineering/repo-index.md` + `repo-index.inventory.md` | 找代码入口时 |
| 按需（契约） | `openspec/specs/<domain>/<capability>/spec.md`、`openspec/changes/<change>/` | 改动前读对应 change/capability |
| 按需（参考） | `docs/API.md`、`docs/harness/*`、`docs/research/*`、复盘 | 问题落在该主题时 |

## 2. 任务 → 文档

| 你要做什么 | 读什么 | 怎么读 |
|---|---|---|
| 找某功能代码入口 | `docs/engineering/repo-index.md` §4/§5 | 先读语义层；文件级细节再查 inventory |
| 改 API 契约 | `docs/API.md` | 先读顶部“阅读索引”，只读相关端点章节 |
| 归档前 gate | skill `SKILL.md` | 按工作流；条件检查只读对应 reference |
| 查历史决策 | `docs/harness/decision-log.md` | 先读 D-xxx 索引，按 ID 定位 |
| 查 harness 经验 | `docs/harness/README.md` §6 + `experience-cards.md` | 先读 README 卡片索引，再按 HX 定位 |
| 查返工根因 | `docs/engineering/rework-retrospective-2026-11.md` | 先读“阅读指引”与 §0 一页结论 |
| 查真实环境验证状态 | `docs/harness/verification-ledger.md` | 按 change 分节；整读很小 |
| 查外部调研 | `docs/research/*.md` | 先读各文“结论摘要”，再按节 |
| 部署/配置 | `docs/DEPLOY.md`、`conf/env.example.py` | 按节 |
| 端点契约总览 | `docs/API.md` | 顶部阅读索引 |

## 3. 大文件读取协议

1. 先读本页或文件顶部索引，确定章节。
2. 用 `grep -n "^## <章节>" <file>` 或 inventory 的“文档章节索引”定位行号。
3. 用 Read 的 `offset`/`limit` 只读该节（通常 <200 行）。
4. 只有跨章节任务才整读。整读 `docs/API.md`（约 1,300 行）会消耗数万 tokens。

## 4. 文档清单与规模（2026-12-04 快照）

| 文档 | 行数（约） | 角色 | 读取方式 |
|---|---:|---|---|
| `CLAUDE.md` | 115 | 每次会话规则 | 自动 |
| `docs/engineering/repo-index.md` | 144 | 仓库语义索引 | 整读（小） |
| `docs/engineering/repo-index.inventory.md` | 932（生成） | 机械清单 + 文档章节索引 | 按 app/节 grep |
| `docs/API.md` | 1,343 | 端点契约 | 按节 |
| `docs/DEPLOY.md` | 176 | 部署 | 按节 |
| `docs/harness/README.md` | 212 | harness 库说明 + 卡片索引 | 整读 |
| `docs/harness/experience-cards.md` | 375 | 经验卡片 | 按 HX 定位 |
| `docs/harness/decision-log.md` | 224 | 决策记录 | 按 D 定位 |
| `docs/harness/verification-ledger.md` | 23 | 真实环境验证台账 | 整读（小） |
| `docs/engineering/rework-retrospective-2026-11.md` | 553 | 返工复盘 | 按节 |
| `docs/research/*.md` | 318–821 | 外部调研快照 | 先读结论摘要 |
| `docs/evaluation.md` | 44 | 评估说明 | 整读（小） |
