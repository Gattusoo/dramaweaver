# production/script-generation Specification

## Purpose
定义生产链路前 4 步——大纲生成、分集剧本生成、角色定妆照生成、分镜拆解，均通过 AI Gateway 调用 LLM/ImageAdapter，产出写入 Asset。

## Requirements

### Requirement: 大纲生成

系统 SHALL 实现 generate_outline Celery task，从 AgentConfig.prompt_templates 读取 outline_system 模板，拼接用户输入的主题/集数/风格作为 prompt，通过 AI Gateway 调用 LLMAdapter.generate。产出写入 OUTLINE Asset（Play 级，episode/scene/shot 为 null），version=1，status=READY。大纲完成后 Play status 更新为 SCRIPTING。

#### Scenario: 生成大纲

- **WHEN** Dispatcher 派发 outline 任务（Play status=OUTLINING）
- **THEN** task 读取 prompt 模板 + 用户输入，调用 LLM，产出写入 OUTLINE Asset status=READY，Play status 变为 SCRIPTING

### Requirement: 分集剧本并行生成

系统 SHALL 实现 generate_episode_script Celery task，读取大纲 + 角色设定 + 前几集上下文作为 prompt，通过 AI Gateway 调用 LLMAdapter。产出写入 EPISODE_SCRIPT Asset（Episode 级）。系统 SHALL 使用 Celery group 并行生成所有集。LLM 输出 SHALL 被解析为场景列表，自动创建 Scene 记录。

#### Scenario: 并行生成 10 集剧本

- **WHEN** 大纲 Asset READY 且审核通过，Dispatcher 派发 10 个 episode_script 任务
- **THEN** 10 个 Celery task 并行执行，每个产出 EPISODE_SCRIPT Asset，并自动创建该集的 Scene 记录

### Requirement: 角色定妆照生成

系统 SHALL 实现 generate_character_ref Celery task，读取 Character.appearance_prompt，通过 AI Gateway 调用 ImageAdapter.generate（不带参考图，因为是定妆照本身）。产出写入 CHARACTER_REF Asset（Character 级），并更新 Character.reference_image FK 指向该 Asset。

#### Scenario: 生成角色定妆照

- **WHEN** 剧本完成后，Dispatcher 为每个 Character 派发 character_ref 任务
- **THEN** task 调用 ImageAdapter 生成定妆照，产出 CHARACTER_REF Asset，Character.reference_image 更新

### Requirement: 分镜拆解

系统 SHALL 实现 generate_storyboard Celery task，读取场景描述 + 对白作为 prompt，通过 AI Gateway 调用 LLMAdapter（要求 JSON 结构化输出）。LLM 输出 SHALL 被解析为 Shot 列表，自动创建 Shot 记录。每个 Shot 的 STORYBOARD Asset 也被创建。

#### Scenario: 拆解场景为分镜

- **WHEN** Scene 1 的剧本就绪，Dispatcher 派发 storyboard 任务
- **THEN** LLM 输出 JSON [{shot_number: 1, shot_type: "CLOSE_UP", visual_prompt: "...", dialogue: "..."}]，系统创建 Shot 记录和 STORYBOARD Asset
