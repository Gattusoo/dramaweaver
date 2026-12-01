# Tasks

> Phase 3.5.3 轨道 2（范围见 proposal 覆盖映射：3.5.3.1/3.5.3.2；Checkpoint/恢复已由工作台 C1/C2 覆盖，资产侧优化另行立项）。主计划任务不因本变更勾选或删除。无前端消费项。

## 1. pipeline_status 工具

- [x] 1.1 实现只读 `pipeline_status`：play.status + 中文标签、各分集状态与 READY 素材就绪度（annotate 消 N+1）、暂停态标记与待审核资产计数、进行中任务按类型计数、RECOVERY_REQUIRED 单列恢复提示；验证：暂停态/进行态/终态/含恢复任务四组用例 + 只读断言（调用前后无字段变化）+ 按剧隔离。

## 2. pipeline_next_steps 工具

- [x] 2.1 实现只读 `pipeline_next_steps`：play_status → 建议规则表（与 TRANSITIONS 一致）；暂停态附待审核计数、恢复任务附人工提示；未知状态兜底无建议；验证：全状态覆盖用例 + 不自动执行断言 + 计入工具预算（FakeChatGateway 轮内调用 E2E）。

## 3. 回归与验收

- [x] 3.1 回归与验收：新增套件 12 用例全绿 + 既有 assistant+toolset 77/77、harness+pipeline 56/56 分批全绿 + `python manage.py check` 通过 + `openspec validate --strict` 通过；docs/API.md 工具表补两工具（工具总数 23→25，分层记忆 2 个按开关过滤不计入默认面）。
