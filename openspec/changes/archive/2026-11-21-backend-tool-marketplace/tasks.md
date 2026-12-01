# Tasks

> Phase 3.1 市场侧收尾（proposal 覆盖映射：3.1.3/3.1.4/3.1.7/3.1.9 web_fetch 地基/3.1.10/3.1.11/3.1.12 + 3.1.1 rating 聚合）。复用 `ENABLE_TOOL_REGISTRY` 单开关；沙箱零改动（L2/L3 硬化另立项）。前端市场/安装/评分 UI 归 `shortplayweb/openspec`，本仓库只做后端与 API 契约登记。

## 1. 模型与迁移

- [x] 1.1 `ToolReviewLog`（target FK CASCADE / actor FK / action SUBMIT|VERIFY|REJECT|REVOKE / note ≤500 / 时间戳；append-only）；`ToolRating`（tool FK / user FK / rating 1-5 / comment ≤200 / unique (tool,user) / 时间戳）；`ToolRegistry.installed_from`（self FK SET_NULL, null=True）；迁移 `0020` 前滚/回滚 + `makemigrations --check` 干净；验证：三新结构可建可查、rating 越界被拒、unique 约束生效。
- [x] 1.2 审核服务 `registry.review_action(tool, actor, action, note)`：VERIFY（note 可选）/REJECT（note 必填，仅未 verified 条目，停用+失效缓存）/REVOKE（note 必填，清 verified+停用+失效缓存）；动作落 `ToolReviewLog`；无效状态迁移（reject 已 verified）抛业务异常；验证：状态机矩阵（合法/非法迁移、缓存失效调用、note 必填分支）单测全过。

## 2. 市场列表与复制式安装（3.1.3 / 3.1.4）

- [x] 2.1 `GET /api/assistant/tools/marketplace/`：verified OFFICIAL 全列 + `category` 精确过滤 + `q` 关键词（tool_name/description icontains）；每条聚合 `avg_rating`（两位小数字符串，无评分为 None）/`rating_count`/`install_count`（installed_from 副本计数）/`has_docs`，不含 handler_code；开关关闭返回 `{"tools": [], "enabled": false}`；验证：过滤/搜索/聚合形状/开关关闭四组用例。
- [x] 2.2 安装服务 `registry.install_tool(source, user)` + `POST /marketplace/{id}/install/`：复制 category/description/input_schema/handler_code → CUSTOM 副本（is_active=False, version=1, installed_from=source）；**副本名 = 源名+`__u{用户id}`（tool_name 全局唯一，实施时发现的约束——spec/design 已同步该语义，装后可 PATCH 改名）**；同源重复装幂等返回既有副本（200 `{installed, id}`）；副本名被占用 409；源非 verified OFFICIAL 409；验证：幂等/冲突/非市场源安装 409/副本独立激活（源 revoke 后副本仍可用）五组用例。
- [x] 2.3 副本生命周期回归：副本走既有 activate/deactivate/PATCH/DELETE/try_run 全端点无特权路径；安装后 `_cache` 不含副本（未激活不可见）；验证：副本经既有 API 全生命周期 E2E 用例。

## 3. 审核流（3.1.7）

- [x] 3.1 `POST /{id}/submit/`（作者，note 可选）落 SUBMIT log；`GET /api/assistant/tools/reviews/`（仅平台管理员）：最新动作为 SUBMIT 且其后无 VERIFY/REJECT/REVOKE 的条目队列（附送审时间与送审附注）；验证：送审/队列过滤（已审不在列）/非管理员 403 三组用例。
- [x] 3.2 `verify` 端点扩展：接受可选 `note`，落 VERIFY log（既有行为不变）；`POST /{id}/reject/` + `POST /{id}/revoke/`（仅平台管理员，note 必填 400 缺失）接审核服务；序列化器读侧追加 `review_action`/`review_note`（仅作者/管理员回显，非作者不泄露）；验证：三端点权限/状态迁移/回显边界（非作者读不到 review_note）用例。
- [x] 3.3 审计完整性：全部审核动作 append-only 落库，重复动作各成独立记录（多次 submit/verify 可追溯）；reject 后作者修复再 submit 形成完整轨迹；验证：动作序列轨迹用例（submit→reject→submit→verify 四步后队列清空且日志有序）。

## 4. 评分评论（3.1.10 + 3.1.1 rating）

- [x] 4.1 `registry.rate_tool(tool, user, rating, comment)` upsert 服务（unique 冲突转 update，全量覆盖 rating+comment）+ `POST /{id}/rate/`：自评 400（author==user）；非可见工具 404（`visible_tools(user)` 校验）；`_throttle` 节流；验证：upsert 覆盖/自评拒绝/不可见 404/节流 429 四组用例。
- [x] 4.2 聚合与回显：市场列表 avg/count（2.1 已挂 annotate）；工具详情读侧 `my_rating`（自己评分，None 未评）；验证：多用户评分聚合、详情回显、撤评（comment 置空仅留分）用例。

## 5. web_fetch 官方网络工具（3.1.9 地基）

- [x] 5.1 `tools.py` 新增内置工具 `web_fetch`（`@tool` 注册）：入参 `{url, max_chars?}`；出站链实现（scheme 校验 → `WEB_FETCH_ALLOWED_HOSTS` 精确 host 匹配 → `check_url` → 请求+`check_peer` → 重定向逐跳全校验 ≤3 跳 → 字节上限截断 `truncated` 标记）；失败 raise ToolError（PERMANENT 语义）；`tool_specs()` 过滤：`ENABLE_TOOL_REGISTRY` 且白名单非空才注册（fail-closed）；验证：白名单外/内网/重定向出白名单/超限截断/超时/空白名单不注册六组用例（mock httpx，断言校验链顺序）。
- [x] 5.2 配置接线：`WEB_FETCH_ALLOWED_HOSTS`（逗号分隔）/`WEB_FETCH_TIMEOUT_S=8`/`WEB_FETCH_MAX_BYTES=65536` 进 settings + `conf/env.example.py`；`FeatureFlagWiringTests` 通过；验证：配置模板齐全、静态测试绿。
- [x] 5.3 集成：FakeChatGateway 轮次内模型调 web_fetch（mock httpx 响应）结果回填 E2E；沙箱回归：注册表工具 import socket/http 仍被静态拒绝（零网络不变）；验证：E2E（run_tool 通道结果回填 + chain_tools 串市场安装副本）+ 既有 81 注册表用例回归绿。

## 6. 文档自动生成（3.1.12）

- [x] 6.1 `registry.render_docs(record)` 确定性 Markdown 渲染：标题/元信息行（分类/类型/版本/验证）/description/参数表（name/type/required）/最小示例 args（string→文本 / number→0 / boolean→true / array→[] / object→{}）/沙箱边界说明段；不含 handler 源码；零 LLM；验证：全 schema 类型渲染形状、无源码断言、稳定输出（同输入两次一致）用例。
- [x] 6.2 `GET /{id}/docs/` 端点：作者/管理员任意自己条目；verified OFFICIAL 对全部登录用户；其余 404（不泄露存在性）；返回 `{"doc": ...}`；`has_docs` 进市场列表（input_schema 非空）；验证：三类读者权限矩阵（作者/管理员/普通用户 × OFFICIAL verified/CUSTOM 自己/他人未验证）用例。

## 7. 预填充官方工具（3.1.11）

- [x] 7.1 `seed_official_tools` 管理命令：10 个纯函数工具（text_keywords/text_stats/slug_convert/regex_extract/json_validate/text_diff_chars/char_count_classify/list_dedup_sort/date_calc/random_sample_seed），全部仅白名单 import（json/re/datetime/random/statistics/collections/unicodedata），OFFICIAL+verified+is_active=False；幂等（tool_name 存在跳过计数，不更新既有条目）；验证：空表执行产 10 条、二次执行 0 新建 10 跳过、每条 handler 过静态检查且真实沙箱试跑成功（**date_calc 实施坑：`datetime.strptime` 内部懒加载 `_strptime` 不在白名单，改纯字符串切片解析**）。
- [x] 7.2 种子工具可用性抽测：任选 3 个种子工具以样例入参走 `run_in_sandbox` 真实执行（不 mock），结果符合描述；激活其一后 `registry_specs` 对普通用户可见（verified OFFICIAL 语义回归）；验证：抽测用例 + 可见性用例。

## 8. 文档、回归与验收

- [x] 8.1 docs/API.md 增补：市场列表/安装/评分/文档/送审/审核队列/驳回/下架端点契约（含权限矩阵、开关关闭行为、副本独立语义说明、取新版=重装说明）；web_fetch 工具契约（白名单配置方法、fail-closed、截断语义）；文档表工具数 25→26；前端消费清单登记（市场/安装/评分/审核 UI 归 shortplayweb）。
- [x] 8.2 开关关闭零暴露回归：`ENABLE_TOOL_REGISTRY` 关闭时市场/安装/评分/文档/送审/审核队列全部不暴露（空目录/404 形状与既有 list 一致），web_fetch 不注册；既有注册表 81 用例 + assistant/multi_agent 回归分批全绿；`FeatureFlagWiringTests` 绿。
- [x] 8.3 验收：`openspec validate --strict` 本变更通过；`validate --all` 全绿（65/65）；Django check + makemigrations --check 干净；新增 45 用例（test_tool_marketplace：审核流 7 + 安装 5 + 评分 3 + 文档渲染 3 + web_fetch 8 + E2E 2 + API 14 + 种子 3）；回归基线：tool_registry+runner 81 / assistant+harness+multi_agent 138 / toolset+skills+prereqs 57 / learning+vision+evaluation+planning 191 / compaction+realtime+memory_layers+config 119 / gen_params+generation_spec+local_worker+billing_wiring 92 / pipeline+awareness+proposal_tree+preview 101 / agent_review+cost+project_memory+session_tree 153 / backlog+media+rbac+membership 87 / conventions+integration+review_fixes+llm_text 72 / ai_gateway 151 / distribution 15 全绿；主计划「当前规划与状态」表待归档时追加本变更行（双轨决议不变，不逐项勾选 Phase 3 明细）。
