# Tasks

> Phase 3 可本地落地项收尾（proposal 覆盖映射：3.2.7 / 3.2.8 / 3.5.1 全部 / 3.5.2 全部）。纯指标型与企业生态项继续留企业扩展期。前端反馈表单/灵感库 UI 归 `shortplayweb/openspec`，本仓库只做后端与 API 契约登记。

## 1. 模型与迁移

- [x] 1.1 `AgentFeedback`（session FK CASCADE / user FK / turn FK TaskRecord SET_NULL / rating 1-5 / comment ≤500 / unique (turn, user)）；`Inspiration`（play FK 可空=GLOBAL / user FK / category TextChoices / content ≤2000 / source manual|agent / rating 1-5 默认 3 / used_count / 时间戳 / 索引 (play, category)）；`ReviewFeedback`（episode FK CASCADE / review_log FK 可空 SET_NULL / user FK / rating 1-5 / issues_feedback JSON / unique (episode, user, review_log)）；迁移 `0021` 前滚/回滚 + `makemigrations --check` 干净；验证：三模型可建可查、rating 越界拒绝、unique 约束生效。

## 2. 决策解释（3.2.7）

- [x] 2.1 `CoordinatorAgent.coordinate` 竞争分支生成 `decision` dict（selected/style/score/comparison/reason 模板文案；全候选无分时兜底文案），落 COORDINATION 事件（扩既有 selected_candidate 事件）+ 返回值携带 `decision`；非竞争 `decision=None`；验证：竞争模式 decision 结构/无分兜底/非竞争 None 三组用例。
- [x] 2.2 director 任务文本追加"交付开头两句话说明方案选择理由"指令（仅竞争择优时）；runner 落 `output_summary["decision"]`；验证：director 任务文本含指令断言 + 既有 multi_agent 回归绿。

## 3. 反馈收集（3.2.8）

- [x] 3.1 `POST /api/assistant/sessions/{id}/feedback/`：body `{turn?, rating, comment?}`；turn 缺省取最近协作轮（无 → 404）；仅会话属主（非属主 404——按属主隔离，与既有会话端点一致）；upsert (turn, user)；验证：提交/覆盖/非属主 404/无协作轮 404 四组用例。
- [x] 3.2 `runner.system_prompt` 注入反馈段：本会话最近 N 条 rating ≤2 或有 comment 的反馈（`FEEDBACK_PROMPT_RECENT` 默认 3），"用户对近期协作的反馈：{rating}星 {comment}"；无反馈空段（与现状逐字节一致）；验证：注入/空段两组用例 + 既有 runner 回归绿。
- [x] 3.3 反馈不进 `project.json` 导出（工作台 D3 边界）：`build_manifest` 字段白名单确认无新模型泄漏；验证：导出快照断言不含 agent_feedback 键。

## 4. 灵感库（3.5.1）

- [x] 4.1 `Inspiration` 服务层 `apps/creation/assistant/inspiration.py`（新）：`save_inspiration(play, user, category, content, rating, source)`（长度/分类校验）、`search_inspirations(user, play, keywords, category, limit)`（GLOBAL+本剧合并、命中数×10+rating 加权排序）、`recommend_inspirations(play, text, mark_used)`（2-4 字符关键词提取、命中数排序、mark_used 计数递增）；验证：加权排序/命中过滤/计数递增单测。
- [x] 4.2 助手工具三件 `inspiration_save` / `inspiration_search` / `inspiration_recommend`（`tool_specs()` 受 `ENABLE_INSPIRATION_LIBRARY` 过滤默认关；save 无 play 400 语义 ToolError）；验证：三工具 schema 校验、开关关闭零暴露、runner E2E（FakeChatGateway 轮内调用）。
- [x] 4.3 REST `/api/inspirations/`（ModelViewSet：list `?play=&category=&q=` / create / update / destroy；GLOBAL 全员读、PLAY 本剧成员读；写删限本人或本剧写权限，GLOBAL 限创建者+平台管理员）；验证：权限矩阵（GLOBAL/PLAY × 读/写/删）+ 过滤参数用例。
- [x] 4.4 配置接线：`ENABLE_INSPIRATION_LIBRARY`（默认 false）/`INSPIRATION_SEARCH_LIMIT=20`/`INSPIRATION_RECOMMEND_LIMIT=5` 进 settings + env.example；`FeatureFlagWiringTests` 绿；验证：配置模板齐全。

## 5. 协作审查（3.5.2）

- [x] 5.1 `POST /api/assistant/review/feedback/`：body `{episode, rating, issues_feedback?, review_log?}`；本剧成员（can_view_play）；upsert (episode, user, review_log)；`ENABLE_AGENT_REVIEW` 关闭时 404；验证：提交/覆盖/非成员 403/开关 404 四组用例。
- [x] 5.2 权重统计注入：`review_report` 前查本剧近 `REVIEW_FEEDBACK_WINDOW_DAYS`（30）天反馈，按 issue_key 前缀聚合 agree/disagree，disagree ≥ agree 的维度注入 `REVIEW_PROMPT` 的 `{feedback_hint}` 占位（无反馈空串——prompt 与现状逐字节一致）；验证：注入/空串一致/窗口过滤三组用例。
- [x] 5.3 `GET /api/assistant/review/feedback/trends/?play_id=`：按维度聚合全剧 agree/disagree + 最近 10 条反馈；本剧成员可读；`review_report` 尾部附同口径 `feedback_trends` 段；验证：聚合形状/权限/报告附带三组用例。

## 6. 文档、回归与验收

- [x] 6.1 docs/API.md：feedback 端点（协作决策反馈契约）、inspirations CRUD、review/feedback 与 trends 端点（权限矩阵、开关行为、注入语义说明）；工具表 26→29（inspiration 三件，注明开关）；前端消费清单登记。
- [x] 6.2 回归：multi_agent / agent_review / runner / assistant 既有套件分批全绿；`FeatureFlagWiringTests` 绿；开关关闭零暴露（灵感工具/审查反馈端点）验证。
- [x] 6.3 验收：`openspec validate --strict` 通过；`validate --all` 全绿；Django check + makemigrations --check 干净；新增用例计数与回归基线记录；主计划规划表追加本变更行（双轨决议不变）。
