"""导出/评分 assistant 工具选择 eval。

示例：
  python manage.py eval_assistant_tools --list
  python manage.py eval_assistant_tools --responses eval_result.json
  python manage.py eval_assistant_tools --responses - --min-exact 0.8 --json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.creation.assistant import tool_eval


class Command(BaseCommand):
    help = "导出或评分 assistant 工具选择 eval（20+ 条真实任务）"

    def add_arguments(self, parser):
        parser.add_argument("--list", action="store_true", help="导出任务集 JSON")
        parser.add_argument("--responses", help="JSON 文件路径（task_id -> [tool...]）；- 表示 stdin")
        parser.add_argument("--min-exact", type=float, default=0.0, help="最低 exact rate，低于则 exit 1")
        parser.add_argument("--json", action="store_true", help="以 JSON 输出评分结果")

    def handle(self, *args, **options):
        problems = tool_eval.validate_eval_set()
        if problems:
            raise CommandError("工具 eval 任务集自身有问题：\n" + "\n".join(problems))

        if options["list"]:
            tasks = [
                {
                    "id": t.id,
                    "prompt": t.prompt,
                    "expected_tools": list(t.expected_tools),
                    "forbidden_tools": list(t.forbidden_tools),
                    "profile": t.profile,
                    "note": t.note,
                }
                for t in tool_eval.TOOL_EVAL_TASKS
            ]
            self.stdout.write(json.dumps(tasks, ensure_ascii=False, indent=2))
            return

        if not options["responses"]:
            raise CommandError("需要 --list 或 --responses")
        raw = sys.stdin.read() if options["responses"] == "-" else Path(options["responses"]).read_text(
            encoding="utf-8", errors="ignore")
        try:
            responses = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise CommandError(f"responses JSON 解析失败：{exc}") from exc
        if not isinstance(responses, dict):
            raise CommandError("responses 必须是 {task_id: [tool_name, ...]} 的 JSON 对象")

        result = tool_eval.score_selection(responses)
        if options["json"]:
            self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            self.stdout.write(
                f"exact_match: {result['exact_match']}/{result['total']} "
                f"({result['exact_rate']:.0%})\n"
                f"average_coverage: {result['average_coverage']:.0%}\n"
                f"forbidden_violations: {result['forbidden_violations']}"
            )
            for item in result["details"]:
                if item["exact"] and not item["forbidden"]:
                    continue
                self.stdout.write(
                    f"- {item['id']}: selected={item['selected']} expected={item['expected']} "
                    f"coverage={item['coverage']:.0%} forbidden={item['forbidden']}"
                )
        if result["exact_rate"] < options["min_exact"]:
            raise CommandError(
                f"exact_rate {result['exact_rate']:.3f} 低于阈值 {options['min_exact']:.3f}"
            )
