# Assistant 工具选择 Eval

> 目的：在改工具描述、工具面或提示词前后，用同一组真实任务对比“模型会不会选对工具”。
> 代码：`apps/creation/assistant/tool_eval.py`；命令：`apps/creation/management/commands/eval_assistant_tools.py`。
> 这不是工具执行测试；执行结果由 `apps/creation/tests/test_assistant_toolset.py` 等覆盖。

## 1. 任务集

当前起始集 24 条中文创作任务，覆盖：

- 只读查询：剧集概览、大纲、剧本、镜头、角色、任务状态、流水线、成本、素材库、小说原文与章节。
- 内容提案：大纲/剧本/镜头/场景/角色编辑与新增、多提案。
- 生成、审查、记忆检索。

每条任务包含 `id`、`prompt`、`expected_tools`、`forbidden_tools`、`profile`。
新增工具或用户场景时，在 `TOOL_EVAL_TASKS` 追加任务；保持约 20–30 条，避免变成不可维护的大全。

## 2. 使用

```bash
# 导出任务集（JSON）
python manage.py eval_assistant_tools --list > tool_eval_tasks.json

# 将模型的工具选择写成 {task_id: [tool_name, ...]} 后评分
python manage.py eval_assistant_tools --responses tool_eval_result.json

# CI/批量对比：低于阈值 exit 1
python manage.py eval_assistant_tools --responses tool_eval_result.json --min-exact 0.8
```

## 3. 指标

| 指标 | 含义 |
|---|---|
| `exact_match` / `exact_rate` | 选中工具集合与期望完全一致的任务数/比例 |
| `average_coverage` | 期望工具被选中的平均覆盖率（宽松指标） |
| `forbidden_violations` | 选中禁止工具的次数（安全/成本优先看这个） |

建议：改动 `tools.py`、`tool_manifest.py`、工具描述、profile 或模型供应商时都跑一次；先记录基线，再比较差异。阈值先作为观察，不直接接入归档门禁，稳定后再考虑纳入 `quality_gate.py`。

## 4. 维护

- 期望工具必须存在于 `tool_manifest` 与内置 `tools._TOOLS`；`validate_eval_set()` 会检查。
- `test_assistant_tool_eval.py` 同时检查内置工具描述非空、`input_schema.type == object`，作为最小工具审计。
- 任务 prompt 必须是用户会说的话，不要写成工具说明书。
- 只把“真实用户场景 + 明确正确工具”的任务加入；不要为每个内部实现细节造一条。
