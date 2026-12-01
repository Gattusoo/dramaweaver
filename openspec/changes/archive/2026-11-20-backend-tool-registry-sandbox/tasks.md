# Tasks

> Phase 3.1 轨道 2 首项（范围见 proposal 覆盖映射：3.1.1/3.1.2/3.1.5/3.1.6/3.1.8；市场/评分/审核流/预填充/外部集成/文档生成留企业扩展期）。主计划 `agent-maturity-upgrade/tasks.md` 的 Phase 3 任务不因本变更勾选或删除。前端工具管理 UI 归 `shortplayweb/openspec`，本仓库只做后端与 API 契约。

## 1. 模型与静态检查

- [x] 1.1 新增 `ToolRegistry` 模型（tool_name 唯一/slug 校验、OFFICIAL|CUSTOM、category、description、input_schema、handler_code、author FK、is_verified、is_active 默认 False、version 默认 1、时间戳；迁移 `0017_toolregistry`）；验证：迁移可前滚/回滚、`makemigrations --check` 干净、重名与 slug 违规在 full_clean/model 层被拒。
- [x] 1.2 实现静态检查器：`compile()` 语法、AST import 白名单（json/math/re/random/statistics/itertools/collections/datetime/unicodedata/textwrap）、拒绝 `__import__`/`eval`/`exec`/`compile`/`open` 调用、顶层单参数 `run` FunctionDef、input_schema 结构（复用 tools.validate 子集）；验证：各拒绝分支单测（危险 import、缺 run、多参数、坏 schema、语法错误）与合法样例通过。
- [x] 1.3 创建/更新服务：重名防御（查 ToolRegistry + 内置 `_TOOLS`）、expected_version 乐观并发（不符 409）、检查失败整体拒绝不留半更新；验证：并发更新冲突、与内置工具重名 400、更新失败后记录保持原值。

## 2. 沙箱执行

- [x] 2.1 编写自包含 bootstrap（`sandbox/bootstrap.py`，仅 stdlib）：stdin 读 `{handler_code, args}`、装 import 白名单钩子、裁剪 builtins、exec handler、stdout 末行输出 JSON；验证：纯计算样例往返正确（真实子进程跑，≤1s 超时用例保持套件速度）。
- [x] 2.2 实现沙箱调用器：`subprocess.run([sys.executable, "-I", bootstrap, "-"], timeout, env 清空, cwd 临时目录)`、输出上限截断、结果可序列化校验；验证：open/eval/subprocess/socket 在沙箱内不可用、死循环超时终止、超限输出截断、崩溃返回确定性错误。
- [x] 2.3 试运行端点复用沙箱（超时/上限减半）；验证：样例入参正常返回、失败返回错误详情、无提案/会话副作用。

## 3. 动态加载与执行回退

- [x] 3.1 实现 `registry_specs(user)` 可见性查询（is_active 且（OFFICIAL+verified 或 author=user）），单条编译失败跳过记日志；验证：可见性矩阵（作者/他人/管理员 × 类型 × verified/active）、坏条目不拖垮合并结果。
- [x] 3.2 `run_tool` 回退路径：内置未命中 → 注册表查找（校验可见性，不可见返回未知工具不泄露存在性）→ 沙箱执行 → 结果回填；(name, version) TTL 缓存；验证：mock 沙箱断言 stdin 契约、缓存失效、停用后 TTL 过期不可调用、调用计入 max_tool_calls/max_total_tool_attempts。
- [x] 3.3 runner/multi_agent 工具列表合并（`tool_specs() + registry_specs(user)`），开关关闭时 `registry_specs` 返回 `[]`；验证：FakeChatGateway 轮次内模型调用注册表工具端到端成功、既有 test_assistant/test_multi_agent 回归不回归。
- [x] 3.4 沙箱错误接入 resilience 分类（超时/崩坏/超限 → PERMANENT 不重试、无 fallback）；验证：resilience 单测覆盖注册表路径分类，TRANSIENT 语义不受影响。

## 4. chain_tools 与 API

- [x] 4.1 内置工具 `chain_tools`：步骤 ≤5、仅注册表工具、静态拒绝自身引用、`prev` 合并（键冲突拒绝该步）、stop_on_error、部分结果返回、链计 1 次 + 各步各计预算；验证：正常链/中间失败/递归拒绝/prev 冲突/预算耗尽终止五组用例。
- [x] 4.2 `AssistantToolViewSet`：列表（管理员全部；普通用户自己的 + verified OFFICIAL）、创建（非管理员强制 CUSTOM）、PATCH/DELETE（作者/管理员）、activate/deactivate、verify（仅平台管理员）、try（作者/管理员 + `_throttle` 节流）；写侧白名单、读侧 handler_code 仅作者/管理员可见；注册路由；验证：403/404/409/400 各分支与限流用例。
- [x] 4.3 序列化契约：写白名单（tool_name/category/description/input_schema/handler_code/expected_version）+ 读回显（含 `mine` 布尔，非作者不含 handler_code）；验证：越权读不回源码、字段错配无（对齐 data-model/ai-config 的"无写读错配"标准）。

## 5. 配置、文档与验证

- [x] 5.1 settings 与 `conf/env.example.py`：`ENABLE_TOOL_REGISTRY`（默认 False）+ `SANDBOX_TIMEOUT_S=5`/`SANDBOX_TRY_TIMEOUT_S=2`/`SANDBOX_OUTPUT_LIMIT=65536`/`CHAIN_MAX_STEPS=5`/`REGISTRY_CACHE_TTL=60`；验证：`FeatureFlagWiringTests` 两项静态测试通过（定义存在、不触碰 removed 列表）。
- [x] 5.2 开关关闭零暴露验证：工具列表/执行回退/chain_tools 注册/API 写路径四条路径全关；验证：关闭时行为与现状逐项一致（含存在激活条目时）。
- [x] 5.3 docs/API.md：工具 CRUD/试运行/验证/启停契约、沙箱边界与超时说明（诚实记录无内存/CPU 配额）、停用生效延迟 ≤TTL、链式语义、注入面边界（作者自伤 + verified 为企业期闸门）；验证：文档与实现一致，前端消费清单登记。
- [x] 5.4 回归与验收：新增 81 用例（test_tool_registry 78 + test_tool_registry_runner 3，含真实子进程沙箱/超时/拒绝路径与 runner E2E）全绿；既有回归分批全绿 （assistant+harness+toolset 118 / prereqs+multi_agent+skills 77 / learning+vision+evaluation+planning 191 / compaction+tree+memory+review_backlog 163 / preview+cost+review+proposal+pipeline 154 / gen_params+generation_spec+local_worker+e2e_dual_mode 77 / registry+media+rbac+membership 135 / conventions+integration+review_fixes 78 / ai_gateway+distribution 51 / config 5）；Django check 与 makemigrations --check 干净；strict 通过、validate --all 60/60。
