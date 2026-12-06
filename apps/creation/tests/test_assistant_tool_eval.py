"""Assistant 工具选择 eval 集的自身校验与评分逻辑。"""

import json
from io import StringIO

from django.core.management import call_command
from django.test import SimpleTestCase

from apps.creation.assistant import tool_eval, tools


class ToolEvalSetTests(SimpleTestCase):
    def test_eval_set_is_valid_and_has_enough_tasks(self):
        self.assertEqual(tool_eval.validate_eval_set(), [])
        self.assertGreaterEqual(len(tool_eval.TOOL_EVAL_TASKS), 20)

    def test_every_expected_tool_is_builtin(self):
        missing = sorted(
            {name for task in tool_eval.TOOL_EVAL_TASKS for name in task.expected_tools}
            - set(tools._TOOLS)
        )
        self.assertEqual(missing, [], f"eval 引用了不存在的内置工具：{missing}")

    def test_builtin_tools_have_description_and_object_schema(self):
        problems = []
        for name, spec in tools._TOOLS.items():
            if not str(spec.get("description", "")).strip():
                problems.append(f"{name}: 缺少 description")
            if (spec.get("input_schema") or {}).get("type") != "object":
                problems.append(f"{name}: input_schema.type 不是 object")
        self.assertEqual(problems, [], "\n".join(problems))

    def test_perfect_selection_scores_full(self):
        responses = {task.id: list(task.expected_tools) for task in tool_eval.TOOL_EVAL_TASKS}
        result = tool_eval.score_selection(responses)
        self.assertEqual(result["exact_match"], result["total"])
        self.assertEqual(result["exact_rate"], 1.0)
        self.assertEqual(result["average_coverage"], 1.0)
        self.assertEqual(result["forbidden_violations"], 0)

    def test_forbidden_tool_is_reported(self):
        task = next(t for t in tool_eval.TOOL_EVAL_TASKS if t.forbidden_tools)
        responses = {item.id: list(item.expected_tools) for item in tool_eval.TOOL_EVAL_TASKS}
        responses[task.id] = [task.forbidden_tools[0]]
        result = tool_eval.score_selection(responses)
        self.assertLess(result["exact_rate"], 1.0)
        self.assertGreater(result["forbidden_violations"], 0)

    def test_management_command_lists_tasks_as_json(self):
        out = StringIO()
        call_command("eval_assistant_tools", "--list", stdout=out)
        tasks = json.loads(out.getvalue())
        self.assertEqual(len(tasks), len(tool_eval.TOOL_EVAL_TASKS))
        self.assertIn("expected_tools", tasks[0])
