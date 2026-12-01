# Tasks

## 1. 数据隔离与轮次幂等（A 组）

- [x] 1.1 **评估聚合租户收敛**：`aggregate_metrics` 接受可访问短剧集合，未指定短剧时按集合过滤（管理员为全量）；视图传入用户可见范围，指定短剧仍先校验权限
  - 验证：新增用例——两个用户各有短剧指标，A 不带 `?play` 请求只看到自己的数据；A 指定 B 的短剧得 404；管理员不带 `?play` 看到两者 ✓（`test_evaluation_scoped_to_accessible_plays` / `test_evaluation_other_users_play_404` / `test_evaluation_admin_sees_all`；另顺手修 `period` 溢出 500 → `test_evaluation_period_overflow_falls_back`；24 tests OK）
- [x] 1.2 **轮次投递幂等**：把「抢占成功」与「记录已是终态」统一为「本执行者是否拥有该轮次」；不拥有时跳过 `_loop`、`_finish`、eval 与 trace 写入
  - 验证：新增用例——对 SUCCESS 与 FAILED 记录各重投一次，断言状态、`completed_at`、`output_summary` 不变，且 `EvaluationMetric` 与 trace 无新增行 ✓（`test_redelivery_of_terminal_record_is_idempotent`，含网关不再被调用断言）
- [x] 1.3 **turn_end 评估顺序**：终态写入后先写 `output_summary`，再刷新 record 并跑 evals，最后 `recorder.finish` 回填 trace
  - 验证：新增端到端用例——走真实 `_finish` 路径（不预置 `output_summary`），成功轮次 `task_completion=1.0`、失败轮次 `=0.0`；既有 `test_eval_hooks` 仍绿 ✓（`test_turn_end_eval_reads_final_outcome` / `test_turn_end_eval_reads_failed_outcome`；assistant+harness+toolset 98 tests OK）
  - 验证：新增端到端用例——走真实 `_finish` 路径（不预置 `output_summary`），成功轮次 `task_completion=1.0`、失败轮次 `=0.0`；既有 `test_eval_hooks` 仍绿

## 2. 记忆正确性（B 组）

- [x] 2.1 **首次保存自愈**：`save_memory` 用 `get_or_create` 取行，未存在时按空内容与空版本号创建后再比较 revision
  - 验证：新增用例——新建短剧直接 PUT 记忆（空 revision）返回 2xx 且内容落库；`memory_save` 工具在同一场景不报错 ✓（`test_save_without_prior_load_creates_row` / `test_save_api_first_time_no_500`）
- [x] 2.2 **超长拒绝不截断**：`memory_save.content` 不再被参数自动修复截断，超长直接返回校验错误；`save_memory` 的 `MemoryTooLarge` 能真正触发
  - 验证：新增用例——25,000 字内容提交后返回 4xx，库中内容与 revision 不变；对照用例确认其它工具的字符串截断行为不变 ✓（`test_oversized_content_rejected_not_truncated` / `test_auto_repair_does_not_truncate_full_keep` / `test_memory_save_tool_schema_marks_full_keep`；harness+toolset 53 tests OK 确认其它工具截断行为不变）
- [x] 2.3 **注入安全与可用性**：注入区改用正文无法构造的定界符并转义围栏字符；工具名改为实际注册的 `memory_save`；展示完整版本号
  - 验证：新增用例——正文含 ``` 时注入结果仍被识别为数据（定界符未被提前闭合）；用注入中给出的版本号调用 `memory_save` 成功 ✓（`test_injection_fence_cannot_be_closed_by_content` / `test_prompt_section_shows_full_revision_and_real_tool`；实现为随机定界符 + 围栏零宽转义双保险，模板页脚工具名/版本号同步修正）
- [x] 2.4 **spec 对齐**：`openspec/specs/assistant/memory/spec.md` 按 delta 更新为「可注入 + 安全约束」
  - 验证：`openspec validate --all` 通过；主 spec 与 delta 语义一致 ✓（已直接更新主 spec，与 delta 逐字一致；见 7.3 全量验证）

## 3. 规划生命周期（C 组）

- [x] 3.1 **修订不回退进行中步骤**：`_revise_steps` 保留 `IN_PROGRESS`，只重置 `FAILED`
  - 验证：新增用例——只读工具置 IN_PROGRESS 后触发修订，步骤仍为 IN_PROGRESS；随后的写工具能把它推进为 COMPLETED ✓（`test_revise_keeps_in_progress` / `test_half_done_revision_keeps_in_progress` / `test_plan_can_reach_completed`；另加 mark_step 终态防倒退：`test_duplicate_id_no_status_regression`）
- [x] 3.2 **修订节流**：修订结果与当前步骤无差异时不创建 `PlanRevision`，并短路后续重复触发
  - 验证：新增用例——完成过半后连续 10 次无状态变化工具调用，`PlanRevision` 计数不增加；计划最终可到达 COMPLETED ✓（`test_revision_throttled_when_no_change`——`update_plan` 对无变化不建 revision 的既有守卫在 3.1 修复后自然成立）
- [x] 3.3 **步骤规整健壮性**：`depends_on` 非列表按无依赖处理、非法依赖项逐项丢弃、`id` 非数字补齐、重复 ID 去重
  - 验证：新增用例——`depends_on=2`、`id="step-1"`、重复 `id` 三种输入均创建成功；重复 ID 下推进某步不使另一步倒退 ✓（`test_normalize_depends_on_single_value` / `test_normalize_string_id` / `test_normalize_duplicate_ids` / `test_llm_malformed_steps_do_not_crash_create`；test_planning 76 tests OK）
- [x] 3.4 **活跃计划兜底**：`maybe_plan` 对「长期无进度的活跃计划」允许新建或放弃旧计划，并 emit 事件
  - 验证：新增用例——构造超阈值无进度的活跃计划后，新目标能创建计划；事件流出现对应事件 ✓（`test_stalled_active_plan_abandoned_and_new_plan_created` + 对照 `test_fresh_active_plan_blocks_new_plan`；阈值默认 50 分钟可经 `AGENT_PLAN_STALL_TURNS` 配置；mark_step/update_plan 现同步刷新 `updated_at` 供停滞判定）

## 4. 上下文与会话树（D 组）

- [x] 4.1 **压缩切割按配对分组**：`find_cutoff_point` 改为在「工具调用配对组」边界上取切割点，reflection 等辅助条目并入其所在组
  - 验证：新增用例——构造 `tool_use → reflection → tool_result`，压缩后无孤儿 `tool_result`；`_pair_tool_results` 不再需要修补 ✓（`PairingGroupTests`：组不可分割断言 + 端到端压缩无孤儿；实现为 `_tool_call_groups` 按 tool_use_id 归组、无 id 脏数据保守并前组；test_compaction 34 tests OK）
- [x] 4.2 **超大单条结果可压**：切割点语义改为「合法边界」而非「条目长度哨兵」，最新组自身超阈值时仍可压缩其之前历史
  - 验证：新增用例——单条结果估算 ≥ `keep_recent_tokens` 时压缩成功、上下文体积下降；未超触发阈值时不压缩 ✓（`OversizedEntryCompactionTests.test_single_oversized_group_still_compacts_earlier` / `test_all_fit_returns_zero`；溢出组在中间时旧语义不变——`test_cutoff_keeps_recent` 既有用例仍绿）
- [x] 4.3 **导航改变模型上下文**：`_history_for_llm` 在无 compaction 条目时，若发生过导航则按活动分支构建历史
  - 验证：新增用例——导航回第 1 轮后构造模型历史，断言不含第 2 轮被放弃内容；从未导航时历史与全量消息一致 ✓（`test_navigated_model_history_excludes_abandoned` / `test_unnavigated_history_unchanged`；本轮消息经 `_merge_current_turn` 补入分支历史——flag-off 不入树时模型仍能看到当前请求；既有 branch-summary 注入用例仍绿）
- [x] 4.4 **flag 关闭时树快照跟随数据库**：`GET /tree/` 落盘前比较消息数与快照条目数，落后则重建（确定性 ID 不变）
  - 验证：新增用例——取过一次 `/tree/` 后新增 3 条消息，再次请求条目数增加，且用最新 `entry_id` 导航成功 ✓（`TreeSnapshotFollowsDbTests.test_tree_grows_with_new_messages`；test_session_tree 49 tests OK，含既有重建 ID 稳定用例回归）

## 5. 配置与开关（E 组）

- [x] 5.1 **配置模板回退可用**：`conf/__init__.py` 按文件名加载模板，不再依赖模块名一致
  - 验证：新增用例——在只含 `conf/__init__.py` 与 `conf/env.example.py` 的隔离副本中 `import conf` 成功；`manage.py check` 通过 ✓（`test_template_fallback_without_local_config`：临时目录建隔离副本 + 子进程 `import conf`；dvadmin.system.tests.test_config 3 tests OK，`manage.py check` 无问题）
- [x] 5.2 **开关与阈值接线**：反思改由 `ENABLE_REFLEXION` 控制；补 `ENABLE_PLANNING_TOT`/`TOT_NUM_CANDIDATES` 到配置层并被读取；三个 `AGENT_*` 阈值改读配置；删除未接线的五个开关并注释说明
  - 验证：新增用例——`ENABLE_PLANNING=true, ENABLE_REFLEXION=false` 时连续失败不产生反思调用；`ENABLE_PLANNING_TOT=true` 时 ToT 可被触发且候选数受配置约束 ✓（`test_no_reflection_when_reflexion_off` / `test_reflection_when_reflexion_on_alone` / `test_threshold_from_settings_suppresses_reflection` / `test_thresholds_follow_settings` / `test_tot_candidate_cap_uses_config` / `test_tot_candidate_cap_never_exceeds_hard_limit`；runner 反思阈值改走 `reflect_fail_threshold()`；删除 14 个未接线开关并补 `ENABLE_PLANNING_TOT`/`TOT_NUM_CANDIDATES`/`AGENT_PLAN_STALL_TURNS`。**反向修正**：`ENABLE_VISION_UNDERSTANDING`（vision.py/tasks.py 有消费方）误在删除清单中——已恢复定义；`ENABLE_SESSION_TREE`（runner.py 有消费方）此前从未定义——已补。新增静态一致性用例 `test_every_flag_read_by_code_is_defined_in_settings` / `test_removed_flags_not_read_by_code` 防复发；`conf/env.example.py` 补齐全部开关与阈值模板；test_planning 82 / test_config 5 tests OK）
- [x] 5.3 **竞争模式受开关约束**：`ENABLE_AGENT_COMPETITION=false` 时请求体要求竞争模式返回 400 或降级
  - 验证：新增用例——开关关闭时 `mode=collaborate` + `competitive=true` 返回 400；开关开启时正常进入竞争模式 ✓（`test_competitive_rejected_when_competition_flag_off` / `test_competitive_allowed_when_competition_flag_on` / `test_non_competitive_unaffected_by_competition_flag` / `test_competitive_downgraded_when_competition_flag_off`——视图 400 拒绝 + runner 投递后兜底降级；test_multi_agent 32 tests OK）

## 6. 依赖锁与进度记录（F 组）

- [x] 6.1 **重新生成锁文件**：以 `pyproject.toml` 为唯一事实来源执行 `uv lock`，使锁文件不再声明 `numpy`/`pgvector`/`sentence-transformers` 及其传递依赖
  - 验证：`uv lock --check` 通过；`grep -c 'name = "numpy"' uv.lock` 为 0；锁文件包数由 49 降至约 32 ✓（实际：包条目 113 → 49、唯一包 109 → 48；`numpy`/`pgvector`/`sentence-transformers`/`torch`/`transformers` 计数均为 0；`uv lock --check` → "Resolved 49 packages"）
- [x] 6.2 **本地环境同步**：执行 `uv sync`，确认 `.venv` 卸载旧依赖树后项目仍可运行
  - 验证：`.venv/Lib/site-packages` 下不再有 `torch`/`transformers`/`numpy`/`pgvector`/`sentence_transformers`；`manage.py check` 通过；受影响测试套件全绿 ✓（`uv sync` 卸载 20+ 包；site-packages 无匹配目录；`manage.py check` 无问题；关键包 django/drf/celery/httpx/redis/PIL/edge_tts/fakeredis 导入正常；测试见 7.1）
- [x] 6.3 **修正历史进度记录**：`2026-11-11-agent-maturity-upgrade/tasks.md` 的 0.1 措辞改为记录「添加 → 2026-11-12 随 embedding 脚手架移除」的真实历史，保持勾选状态
  - 验证：该行内容与实际 `pyproject.toml` 一致；`openspec validate --all` 仍通过 ✓（0.1 追加「后续：2026-11-12 随 embedding 脚手架一并移除」，勾选保留；该 change 内无其它残留引用）

## 7. 集成验证

- [x] 7.1 受影响套件全绿：`test_assistant` / `test_planning` / `test_compaction` / `test_session_tree` / `test_project_memory` / `test_eval_hooks`
  - 验证：逐套件运行并记录通过数（分批跑，避免单次全量被环境中断）✓（test_assistant 45 / test_planning 82 / test_compaction+test_session_tree 83 / test_project_memory+test_evaluation 49 / test_assistant_harness（含 EvalHookTests）+test_assistant_toolset 53 / test_multi_agent 32 / test_config 3 —— 全部 OK，且是在 `uv sync` 卸载旧依赖树后运行）
- [x] 7.2 开关关闭回归：全部新增开关保持默认关闭，既有行为与修复前一致
  - 验证：不设任何 `ENABLE_*` 环境变量跑上述套件全绿；抽查 flag-off 路径无额外模型调用 ✓（默认配置下 18 个开关中仅 `ENABLE_BRANCH_SUMMARY` / `ENABLE_SESSION_TREE` 为真——两者设计即默认开；其余 16 个默认关闭。上述全部套件在该基线下运行通过；`test_flag_off_returns_none` / `test_no_reflection_when_reflexion_off` / `test_competitive_rejected_when_competition_flag_off` 覆盖 flag-off 无额外调用）
- [x] 7.3 `openspec validate --all` 通过
  - 验证：命令输出全部通过，无 warning ✓（Totals: 48 passed, 0 failed；本 change `✓ change/2026-11-14-phase0-max-review-remediation`，4/4 artifacts complete。输出中的 ℹ 为既有主 spec 的「requirement 文本过长」提示，非本次引入）
