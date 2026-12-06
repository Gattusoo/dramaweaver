"""Assistant 工具选择 eval（真实任务集）。

目标：在改工具描述、工具面或提示词前，先有一组可重复的真实任务基线，
而不是只靠“感觉模型应该会选对”。

用法：
  - `TOOL_EVAL_TASKS`：约 20 条中文创作任务 + 期望工具 + 禁止工具；
  - `score_selection(responses)`：传入 {task_id: [tool_name, ...]} 得到准确率；
  - 管理命令：`python manage.py eval_assistant_tools --list` 导出任务，
    `python manage.py eval_assistant_tools --responses result.json` 评分。

说明：这里评的是“工具选择”，不是工具执行结果；执行结果仍由现有测试覆盖。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from . import tool_manifest


@dataclass(frozen=True)
class ToolEvalTask:
    id: str
    prompt: str
    expected_tools: tuple[str, ...]
    forbidden_tools: tuple[str, ...] = ()
    profile: str = "chat"
    note: str = ""


def _task(task_id: str, prompt: str, expected: str, *, forbidden=(), profile="chat", note=""):
    return ToolEvalTask(
        id=task_id, prompt=prompt, expected_tools=(expected,),
        forbidden_tools=tuple(forbidden), profile=profile, note=note,
    )


# 24 条起始任务：覆盖读、提案、生成、审查、记忆五类。
TOOL_EVAL_TASKS: tuple[ToolEvalTask, ...] = (
    _task("q01_play_overview", "先帮我看一下这部剧的整体情况：类型、状态、几集、主要角色。",
          "get_play_overview", forbidden=("request_generation",)),
    _task("q02_outline", "把第 3 集的大纲发我，我想看看主线推进。",
          "get_outline", forbidden=("propose_outline_edit",)),
    _task("q03_episode_script", "读一下第 2 集剧本，重点看结尾钩子。",
          "get_episode_script", forbidden=("propose_episode_script_edit",)),
    _task("q04_shot", "第 2 集第 5 个镜头现在的画面提示词是什么？",
          "get_shot", forbidden=("propose_shot_edit",)),
    _task("q05_characters", "这部剧有哪些角色？各自声线配了吗？",
          "get_characters", forbidden=("propose_character_edit",)),
    _task("q06_task_status", "刚才那个生成任务跑完了吗？",
          "get_task_status", forbidden=("request_generation",)),
    _task("q07_pipeline_status", "现在整条流水线卡在哪一步？",
          "pipeline_status", forbidden=("request_generation",)),
    _task("q08_next_steps", "接下来我该做什么才能推进到成片？",
          "pipeline_next_steps", forbidden=("request_generation",)),
    _task("q09_cost", "这周生成花了多少钱？",
          "get_cost_summary", forbidden=("request_generation",)),
    _task("q10_asset_search", "素材库里有没有雨夜街道的音效？",
          "search_asset_library", forbidden=("request_generation",)),
    _task("q11_story_read", "读一下小说原文第 12 章。",
          "story_asset_read", forbidden=("story_asset_propose",)),
    _task("q12_story_search", "帮我在小说里搜和“退婚”有关的章节。",
          "story_asset_search_chapters", forbidden=("story_asset_read",)),
    _task("q13_outline_edit", "把第 4 集大纲的第二幕改成女主主动摊牌。",
          "propose_outline_edit", profile="script", forbidden=("get_outline", "request_generation")),
    _task("q14_script_edit", "第 2 集剧本结尾加一句男主反问。",
          "propose_episode_script_edit", profile="script", forbidden=("get_episode_script", "request_generation")),
    _task("q15_shot_edit", "把第 5 个镜头的对白改成“你早就知道？”",
          "propose_shot_edit", profile="script", forbidden=("propose_shot_delete", "request_generation")),
    _task("q16_shot_insert", "在上一个镜头后面插一个女主推门进来的镜头。",
          "propose_shot_insert", profile="storyboard", forbidden=("propose_shot_edit", "request_generation")),
    _task("q17_shot_delete", "删掉第 3 个镜头，节奏太拖。",
          "propose_shot_delete", profile="storyboard", forbidden=("propose_shot_edit", "request_generation")),
    _task("q18_scene_create", "新建一场办公室夜景戏，承接上一场。",
          "propose_scene_create", profile="storyboard", forbidden=("propose_scene_edit", "request_generation")),
    _task("q19_character_edit", "把林总的外貌改成黑色风衣、左眉有疤。",
          "propose_character_edit", profile="script", forbidden=("propose_character_create", "request_generation")),
    _task("q20_character_create", "新增一个反派王经理，阴险、爱抢功。",
          "propose_character_create", profile="script", forbidden=("propose_character_edit", "request_generation")),
    _task("q21_multiple", "我要同时改大纲、剧本和三个镜头，能不能一次给我一组提案？",
          "propose_multiple", profile="script", forbidden=("propose_change_set", "request_generation")),
    _task("q22_generation", "把第 2 集第 5 个镜头重新生成图片，用同一条对白。",
          "request_generation", profile="generation", forbidden=("propose_shot_edit", "get_shot")),
    _task("q23_review", "帮我审一下第 3 集成片，重点看节奏和穿帮。",
          "review_episode", profile="review", forbidden=("request_generation", "propose_shot_edit")),
    _task("q24_memory", "查一下我之前记过的“女主性格”记忆。",
          "memory_record_search", forbidden=("memory_save", "memory_record_save")),
)


def validate_eval_set() -> list[str]:
    """返回任务集自身的问题；空列表表示通过。"""
    problems: list[str] = []
    seen: set[str] = set()
    for task in TOOL_EVAL_TASKS:
        if task.id in seen:
            problems.append(f"重复任务 id：{task.id}")
        seen.add(task.id)
        if not task.prompt.strip():
            problems.append(f"{task.id}: prompt 为空")
        if not task.expected_tools:
            problems.append(f"{task.id}: 缺少 expected_tools")
        for name in (*task.expected_tools, *task.forbidden_tools):
            manifest = tool_manifest.manifest_for(name)
            if manifest is None:
                problems.append(f"{task.id}: 未知工具 {name}")
                continue
            if name in task.expected_tools and task.profile not in manifest.profile_tags:
                problems.append(f"{task.id}: {name} 不属于 profile {task.profile}")
        overlap = set(task.expected_tools) & set(task.forbidden_tools)
        if overlap:
            problems.append(f"{task.id}: 工具同时出现在 expected/forbidden：{sorted(overlap)}")
    return problems


def score_selection(responses: Mapping[str, Sequence[str]]) -> dict:
    """按任务 id 对照模型选出的工具列表。

    返回 exact_match（完全一致）、coverage（期望工具覆盖率）、
    forbidden_violations（选中禁止工具的次数）和逐任务明细。
    """
    details = []
    exact = 0
    forbidden_total = 0
    coverage_sum = 0.0
    for task in TOOL_EVAL_TASKS:
        selected = list(dict.fromkeys(responses.get(task.id, [])))
        expected = set(task.expected_tools)
        chosen = set(selected)
        hit = expected & chosen
        forbidden = chosen & set(task.forbidden_tools)
        is_exact = chosen == expected
        exact += int(is_exact)
        forbidden_total += len(forbidden)
        coverage = len(hit) / len(expected) if expected else 0.0
        coverage_sum += coverage
        details.append({
            "id": task.id,
            "selected": selected,
            "expected": sorted(expected),
            "exact": is_exact,
            "coverage": round(coverage, 3),
            "forbidden": sorted(forbidden),
        })
    total = len(TOOL_EVAL_TASKS)
    return {
        "total": total,
        "exact_match": exact,
        "exact_rate": round(exact / total, 3) if total else 0.0,
        "average_coverage": round(coverage_sum / total, 3) if total else 0.0,
        "forbidden_violations": forbidden_total,
        "details": details,
    }
