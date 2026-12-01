# Design: 工具注册表与沙箱执行

## Context

助手工具现状：`tools.py` 模块级 `@tool` 装饰器注册（27 个），`runner._loop` 每轮 `tool_specs()` 读取发给模型，`run_tool()` → schema 校验 → savepoint → handler；resilience 层在外包错误分类/重试/降级/硬终止。skills 已有"用户目录 + builtin、同名覆盖"的动态加载先例，但其 `tools.py` 是进程内 `exec_module`，无隔离。`agent-maturity-upgrade/tasks.md` 3.1 定义了 ToolRegistry（tool_name, tool_type, category, handler_code, author, rating）。

相关既有资产：`dvadmin/system/tests/test_config.py::FeatureFlagWiringTests` 静态扫描开关定义/残留（removed 列表含 `ENABLE_TOOL_ECOSYSTEM`/`ENABLE_TOOL_MARKETPLACE`，不可复用这两个名字）；`apps/ai_gateway/security.py` 的 SSRF 教训（本设计 v1 无网络，从根上回避）。生产环境为 Windows（无 RLIMIT_*）。

## Goals / Non-Goals

**Goals**

- 数据库工具定义：创建即静态检查（编译 + 契约），运行期坏条目容错（不拖垮轮次）。
- 沙箱边界：handler 是纯函数 `run(args: dict) -> dict`，子进程 `python -I` 执行，import 白名单、builtins 裁剪、墙钟超时、输出上限。
- 可见性最小化：只有作者自己的 CUSTOM 工具与 verified OFFICIAL 工具对模型可见。
- 链式调用成本有界、防递归。
- 开关默认关闭；关闭时零暴露零回退，行为与现状一致。

**Non-Goals**

- 不做工具市场/安装/评分/评论/审核流/官方工具预填充（企业扩展期，见 proposal 映射）。
- 沙箱 v1 无网络、无文件系统、无 DB 访问（外部集成 3.1.9 另立项）。
- 不引入 RestrictedPython/microvm/容器；不承诺 Windows 下的内存/CPU 配额（只做墙钟超时与输出上限，文档诚实记录）。
- 不改动内置工具与 skills 机制；不提供 Play 级工具（v1 仅 GLOBAL 与作者）。
- 不迁移现有 27 个内置工具入注册表。

## Decisions

### D1. 注册表模型与重名防御

`ToolRegistry`（`shortplay_tool_registry`）：

| 字段 | 说明 |
|---|---|
| `tool_name` | 全局唯一（`uniq_tool_name`），slug 格式 `^[a-z][a-z0-9_]{2,49}$` |
| `tool_type` | `OFFICIAL` / `CUSTOM`（TextChoices） |
| `category` | 短分类名（≤50，展示用） |
| `description` | ≤300 字，会发给模型（注入面，见 D4） |
| `input_schema` | JSON，复用 `tools.validate` 的子集校验器做创建时结构检查 |
| `handler_code` | 源码，≤16KB，契约见 D3 |
| `author` | FK User（自定义工具创建者；OFFICIAL 由管理员创建） |
| `is_verified` | bool，默认 False；仅平台管理员可置 True |
| `is_active` | bool，默认 False（创建即停用，避免未试运行的代码直接暴露给模型） |
| `version` | int，每次更新 +1（乐观并发：更新须带 `expected_version`，不符 409） |
| 时间戳 | `created_at` / `updated_at` |

- 保留 `rating` 字段吗？**不建**（评分系统属 3.1.10 延后项，提前建列只会是死字段）。
- **重名防御**：创建/重命名时既查 `ToolRegistry` 也查内置 `_TOOLS`，重名返回 400"与内置工具重名"。加载时若仍撞名（竞态），注册表条目让位内置并记日志——内置工具语义不可被覆盖，与 skills 的"用户覆盖 builtin"方向相反，理由：工具直接触达数据与预算，覆盖内置工具等于静默改写既有契约。
- 更新时的静态检查同创建（编译 + 契约 + schema 结构），失败整体拒绝（savepoint 回滚，不留半更新）。

**备选**：handler 存文件系统（media/tools/）——导出/备份难、并发写危险、且 skills 已踩过裸 import 的坑，不采用。

### D2. 动态加载：每轮快照，坏条目容错

- `registry.visible_tools(user)`：`is_active=True` 且（`tool_type=OFFICIAL` 且 `is_verified=True`，或 `author=user`）。返回轻量视图（name/description/input_schema/version），不编译源码。
- `runner._loop` 现有 `tools = tool_specs()` 改为 `tool_specs() + registry_specs(user)`；同理 `multi_agent.py` 的 `tool_specs()` 调用点。单条读取失败（编译/契约/源码超长）→ 跳过该条并 `logger.exception`，不抛出（对齐 skills 容错 Requirement）。开关关闭时 `registry_specs` 返回 `[]`。
- `run_tool` 内置未命中 → `registry.get_tool(name)`：命中且对当前用户可见 → 沙箱执行（D3）；不可见/停用 → 返回"未知工具"错误（不泄露存在性）。缓存按 `(name, version)` 进程内 TTL 短缓存（60s，避免每工具调用都读库+编译）；`is_active` 翻转靠 TTL 过期生效，接受 ≤60s 延迟（已是"无需重启"的降级兑现；文档写明停用生效延迟）。
- **执行仍走既有预算**：注册表工具调用计入 `max_tool_calls` / `max_total_tool_attempts`，错误分类进 resilience（沙箱超时/崩坏视为 PERMANENT，不重试——确定性失败）。注册表工具无 fallback。

### D3. 沙箱：子进程 + `python -I` + import 钩子 + builtins 裁剪

handler 契约（创建时静态检查强制）：

```python
def run(args: dict) -> dict:
    ...  # 纯函数：只依赖入参与白名单 import；返回 JSON 可序列化 dict
```

- **静态检查**（创建/更新时，全部在父进程，零执行风险）：`compile()` 语法检查；AST 遍历拒绝 `import`/`from ... import` 中不在白名单的模块（白名单：`json`、`math`、`re`、`random`、`statistics`、`itertools`、`collections`、`datetime`、`unicodedata`、`textwrap`）；AST 拒绝 `__import__`、`eval`、`exec`、`compile`、`open`、`globals`、`locals`、`getattr`/`setattr` 带动态名的调用不拦（误伤太高，交给运行期 builtins 裁剪）；顶层必须有名为 `run` 的 `FunctionDef` 且参数表为单个普通参数。
- **运行期执行**：`subprocess.run([sys.executable, "-I", bootstrap_path, "-"], input=stdin_json, timeout, capture_output)`。bootstrap 自包含（仅 stdlib），stdin 收 `{handler_code, args}`；进程内先装 import 白名单钩子（`sys.modules` 预注入哨兵 + `builtins.__import__` 替换为白名单版）再 `exec` handler（运行期这层 exec 是必要的：代码来自 DB，非磁盘可信文件，且外层已有静态 AST 检查；与 skills 的裸 import 不同点在于隔离边界）。
- **builtins 裁剪**：exec 的 globals 只提供白名单 builtins（`abs/all/any/bool/chr/divmod/enum/enumerate/filter/float/format/hash/hex/int/isinstance/issubclass/iter/len/list/map/max/min/oct/ord/pow/range/repr/reversed/round/set/slice/sorted/str/sum/tuple/zip/True/False/None` + 裁剪版 `__import__` + `__build_class__`）。stdout 只收末尾单行 JSON 结果。
- **资源边界**：`SANDBOX_TIMEOUT_S`（默认 5s）墙钟超时 → `subprocess.TimeoutExpired` → `PERMANENT` 错误返回模型；stdout 上限 `SANDBOX_OUTPUT_LIMIT`（默认 64KB）截断。Windows 无 RLIMIT，**不声称内存/CPU 隔离**（文档与 spec 诚实记录；真正的强隔离留企业期容器方案）。环境变量：子进程 `env={"PYTHONHASHSEED": "0"}`（清空其余；`-I` 忽略 PYTHON* 但显式清空更稳）。cwd 设为空临时目录。
- **递归防御**：bootstrap 的 builtins 白名单不含 subprocess/socket/http——注册表工具无法再起进程或联网，从能力上根除递归执行与 SSRF，而非仅靠参数标记。
- **试运行端点**：`POST /api/assistant/tools/{id}/try/`（body：样例 `args`），仅作者/管理员，走同一沙箱（超时/上限减半），返回结果或错误，不产生提案、不接触会话。

**备选**：线程 + 资源限制（GIL 下纯函数可行，但 import 钩子是进程级的，会污染宿主解释器，否决）；RestrictedPython（新依赖 + 表达力受限，本地单人场景收益不匹配）；容器（Windows 本地部署成本过高，企业期再做）。

### D4. 可见性与注入面

- 对模型可见的注册表工具 = 用户自己的 + verified OFFICIAL；**他人未验证工具不可见**。description 会进 system prompt/工具列表，是注入面：接受"作者自伤"（自己写的描述骗自己的 agent），但 verified 流程（企业期完整化）是人工审查的闸。v1 不做 description 的机器审查，spec 记录该边界。
- 工具执行不接触 `ToolContext`（无 session/play/DB）——注册表工具是纯函数，需要业务数据的工具继续走内置工具。这条边界让"沙箱无 DB 访问"成立，也让 session spec 的工具隔离要求天然满足（没有数据可越权）。

### D5. 链式调用 chain_tools

- 实现为**内置工具**（注册进 `tools.py`，非注册表条目——它需要读注册表与预算上下文，恰是沙箱拿不到的）：入参 `chain: [{tool, args}]`（≤5 步，仅注册表工具名，禁止出现 `chain_tools` 自身——静态拒绝，递归防御），`stop_on_error`（默认 true）。
- 执行：逐步串行，第 i 步的 `args` 深合并 `{"prev": 上一步结果}`（浅合并一層，`prev` 键冲突时拒绝该步定义，400 风格错误返回模型）；每步走 `run_tool` 的注册表路径 → 自动计预算。失败时返回 `{completed: [...], failed_at: i, error}`。
- chain 本身计 1 次工具调用 + 各步各计 1 次（防用 chain 绕过 `max_tool_calls`）。

### D6. API 与权限

`/api/assistant/tools/`（ViewSet）：

- `GET /`：列表——管理员见全部；普通用户见自己的 + verified OFFICIAL（未 verified 的 OFFICIAL 对非管理员不可见）。
- `POST /`：创建（tool_type 固定 CUSTOM，非管理员请求 OFFICIAL → 403）；`PATCH /{id}/`：仅作者/管理员；`DELETE`：仅作者/管理员（软删不引入，直接删，version 语义足够）。
- `POST /{id}/activate/` / `deactivate/`：仅作者/管理员。
- `POST /{id}/verify/`：仅平台管理员（置 `is_verified=True`；OFFICIAL 建议流程是管理员创建后自 verify）。
- `POST /{id}/try/`：D3 试运行。
- 限流：创建/试运行按用户节流（复用 review 的 `_throttle` 手法，防止把沙箱当免费算力）。
- 序列化：写侧白名单（tool_name/category/description/input_schema/handler_code/expected_version），读侧回显全部展示字段 + `mine` 布尔；handler_code 读侧仅作者/管理员可见（他人 verified 工具不回源码，只回元数据——降低抄源码批量注入面）。

### D7. 开关与配置

- `ENABLE_TOOL_REGISTRY`（默认 False）。`tool_specs()`/`run_tool` 回退、API ViewSet（关闭时 list 返回 `{"tools": [], "enabled": False}` 对齐 skills 形状，其余动作 404）、`chain_tools` 工具注册（关闭时不注册）三条路径都吃这一个开关。
- 新增开关必须进 settings + `conf/env.example.py` 模板 + 文档注释（`FeatureFlagWiringTests` 会扫）；不复用已删除的 `ENABLE_TOOL_ECOSYSTEM`。
- 阈值：`SANDBOX_TIMEOUT_S=5`、`SANDBOX_TRY_TIMEOUT_S=2`、`SANDBOX_OUTPUT_LIMIT=65536`、`CHAIN_MAX_STEPS=5`、`REGISTRY_CACHE_TTL=60`，全部 settings 可配。

### D8. 测试策略

- 单元：模型约束（重名/slug/编译失败/契约缺失/schema 结构）、静态检查各拒绝分支（危险 import、缺 run、多参数）、白名单 import 通过、builtins 裁剪（open/eval/subprocess 均不可用）、超时（sleep 死循环）、输出截断、TTL 缓存失效、可见性矩阵（作者/他人/管理员 × OFFICIAL/CUSTOM × verified/active）、乐观并发 409、API 权限（403 路径）、chain（正常/中间失败/递归拒绝/prev 合并/计预算）、开关关闭零暴露、坏条目不拖垮 `tool_specs` 合并。
- 集成：FakeChatGateway 轮次内模型调用注册表工具（mock 沙箱 subprocess，断言 stdin 契约与结果回填）；runner 回归（既有 56 个 test_assistant 不动）。
- 静态：`FeatureFlagWiringTests` 自动覆盖新开关定义；不触碰 removed 列表。
- 沙箱 subprocess 在 CI/单测真实跑（不 mock 的那条用极小 handler + 1s 超时，保持套件速度）。

## Risks / Trade-offs

- **子进程启动开销**（Windows ~50-100ms/次）：接受——工具调用频率远低于 LLM 调用；预算计数不变，模型侧无感知。
- **`-I` 与 `-` stdin**：`python -I -` 从 stdin 读脚本在 CPython 3.11 可用（已在仓库 Python 版本验证范围内，实施时以测试实证）。
- **import 白名单维护成本**：新增模块需求出现时按需放行（每个都是一次安全评审，spec 记录当前清单）。
- **停用生效延迟 ≤TTL 60s**：紧急下线走 `is_active=False` + 等 TTL，或重启；文档写明。
- **描述注入（作者自伤）**：v1 接受，verified 审查是企业期闸门。
