# 工具权限与命令审批调研：成熟 Agent Harness 的做法

> 调研日期：2026-11-30
> 目的：为 P1-1（`2026-11-29-backend-harness-policy-approvals`）的规则优先级、审批范围与边界提供 E1/E2 依据。
> 分层：本文只讨论 **harness 层**（策略、审批、沙箱、恢复），不讨论队列/进程拓扑；后者按 `docs/harness/README.md` 的分层原则参考 ComfyUI/SillyTavern/InvokeAI/Flamenco。
> 证据等级：E1=源码/协议定义；E2=官方文档；E3=概览/第三方；E4=推断。本文没有把 E3/E4 作为实施依据。

---

## 1. 结论摘要

成熟产品的共同做法不是“给每个工具弹一次确认”，而是把风险控制拆成四层：

```text
策略 decision（allow / ask / deny）
  → 沙箱 capability（文件/网络/进程边界）
  → 审批 approval（暂停、绑定精确参数、恢复）
  → 自动审查 classifier（可选的“安全则自动放行”）
```

七个可复用的结论：

1. **三值决策 + deny 优先 + 未知 fail-closed**：Claude Code、Gemini CLI、Devin/Windsurf 都是 `deny > ask > allow`；未知/未覆盖的动作默认询问或拒绝。
2. **审批绑定“这一次调用”的精确参数**：命令用 token/prefix，文件用 path/glob，URL 用 domain/pattern，工具用 tool name + 参数；不是只绑工具名。
3. **审批作用域分级**：一次 / 本会话 / 本项目 / 永久；永久授权必须能落成规则，且 critical/付费动作通常不允许“永久放行”。
4. **沙箱与审批分离**：沙箱决定“最多能做什么”，审批决定“现在要不要问”；不能用审批替代沙箱，也不能用沙箱替代审批。
5. **暂停/恢复是一等状态**：进入等待要释放 worker，恢复要携带审批标识，且不能重放已完成的副作用；LangGraph/OpenAI Agents SDK 都明确要求幂等键/原子消费。
6. **拒绝要回流给模型**：拒绝不是静默失败；模型应收到 `approval_rejected`/denied 结果并调整方案。
7. **审批状态必须服务端持有**：客户端只拿不透明 id；审批人要认证、授权到 run；并发/重放要用原子状态迁移防双恢复。

对本项目的直接含义（详见第 6 节）：

- P1-1 的规则表需要先解决一个冲突：**类别默认 allow 与 `requires_confirmation`/高风险 ask 谁优先**。建议采用“未知 deny → 提案 allow（apply 另管）→ 付费/高风险/需确认 ask → 其余按类别”的顺序。
- `request_generation` 当前已生成 GENERATION 提案，apply 才是确认点；P1-1 若再对工具执行 ask，会形成**双重确认**。单用户 BYO 场景建议保留提案作为唯一确认，P1-1 不重复拦截生成。
- BYO 下**审批权应绑定付款方/会话用户**，不能只按 `can_manage_play`；否则协作者可以批准花别人的 API Key。
- 现阶段没有 shell 工具；“命令审批”应落到注册表/`chain_tools`/未来 MCP 的**工具级 allowlist + 精确参数绑定**，不要先造 shell 解析器。
- 分类器自动放行（Cursor Auto-review、Devin Smart、Claude Code auto）可以作为以后降低审批疲劳的选项，但**不能当安全边界**；当前不建议做。

四个开源 harness 的补充验证（Pi / Hermes / OpenClaw / DSH，详见 4.12）：

- **Pi 没有内置逐工具审批**；它的 project trust 只决定“启动时加载哪些项目资源”，不限制工具能碰什么。要审批就得用 extension 的 `beforeTool` 显式实现为“可恢复的等待”。
- **Hermes / OpenClaw 把“不可绕过的下限”放在审批之前**：hardline blocklist、用户 deny 规则、工具 allow/deny 先于 yolo/审批；审批绑定发起人、精确命令/计划、一次性消费，超时或无人值守默认拒绝。
- **DSH 把机制和策略拆开**：审批服务只产出封闭结果（只有 `allowed-once` 是放行），`never` 在 answerer 之前生效，缺失/异常/取消一律 fail-closed；`approval/asked`/`decided` 是仅日志事件，模型只看到派生出的工具结果。

---

## 2. 调研范围与方法

| 类别 | 对象 | 为什么选 |
|---|---|---|
| 编码 Agent CLI | Claude Code、OpenAI Codex CLI、Gemini CLI | 权限模式、命令规则、沙箱最成熟 |
| IDE Agent | Cursor、Windsurf/Devin Desktop、Cline、Roo Code | 审批疲劳、allowlist、会话授权、分类器 |
| 通用 Agent 运行时 | OpenHands | confirmation policy + security analyzer 的显式分层 |
| 协议 | MCP（2026-07-28） | 工具注解、elicitation、授权 |
| Agent 框架 | LangGraph、Vercel AI SDK、OpenAI Agents SDK | 暂停/恢复、审批状态、幂等与安全边界 |
| 环境级对照 | GitHub Copilot coding agent | “不逐命令审批，靠环境隔离 + PR 审核”的另一条路 |

方法：

- 优先读官方文档与源码；Codex 直接读了 `codex-rs/protocol/src/protocol.rs`、`approval-presets`、`execpolicy/README.md` 等 E1 证据。
- 对闭源产品读官方文档（E2），并标注访问日期。
- 对“某产品更好”这类判断不做；只记录机制和边界。
- 未能稳定访问的页面不用于关键结论；已在来源表标注。

---

## 3. 横向对比

### 3.1 总表

| 产品 | 决策模型 | 审批/规则单位 | 自动批准 | 沙箱 | 授权作用域 | 暂停/恢复 | 拒绝回流 |
|---|---|---|---|---|---|---|---|
| **Claude Code** | `default`/`acceptEdits`/`plan`/`auto`/`dontAsk`/`bypassPermissions` + allow/ask/deny 规则 | 工具名 + specifier；Bash 整个命令文本/通配符；文件 path；URL domain | allow 规则、只读命令、`acceptEdits`、auto 分类器 | 有（sandbox，文件/网络） | “不再问”按仓库+命令/域名永久，文件编辑到会话结束 | 权限弹窗/钩子；会话内继续 | 拒绝原因可带注释；模型继续 |
| **Codex CLI** | `AskForApproval`: `untrusted`/`on-request`/`granular`/`never` + `SandboxMode` | 命令 token/prefix；补丁、stdin、网络 host、MCP 调用 | execpolicy `allow`、预设、沙箱内命令、`never` | 有（read-only/workspace-write/danger-full-access） | execpolicy 规则；审批预设 | 批准后继续；`Never` 不回退询问 | 拒绝/失败返回模型 |
| **Gemini CLI** | `default`/`auto_edit`/`yolo`/`plan` + policy engine | 工具名、参数正则、`commandPrefix`/`commandRegex`、MCP 名 | policy `allow`、auto_edit、yolo | 有（Seatbelt/Docker/Podman 等） | 用户/管理员策略优先级；trusted folder | 确认后执行；非交互 `ask_user` 视为 deny | deny/ask 结果返回模型 |
| **Cursor** | Run Modes: `Auto-review`/`Allowlist`/`Run Everything` | 终端命令、MCP 连接/工具、Fetch、read 范围 | allowlist；Auto-review 分类器；沙箱内命令 | 有（文件/网络限制） | 会话/项目/团队规则 | 审批卡；分类器拦截后可改方案或弹审批 | 分类器/用户拒绝后模型可换方案 |
| **Devin/Windsurf** | Deny/Ask/Allow + Normal/Accept Edits/Smart/Bypass/Autonomous | `Read(glob)`/`Write(glob)`/`Exec(prefix)`/`Fetch(pattern)`/MCP | 规则 allow；Smart 快模型；Autonomous 沙箱 | 有（OS 级沙箱） | 一次/会话/项目/永久；团队规则覆盖 | 审批卡；会话授权对子代理生效 | 拒绝后可调整；可先编辑命令再批准 |
| **Cline** | Auto Approve 分类别 + YOLO | 读/写/执行/浏览器/MCP；命令由模型标 `requires_approval` | 分类别开关；YOLO 全放行 | 无强制（靠工作区/用户自控） | 全局设置 | 弹窗批准 | 拒绝后模型继续 |
| **Roo Code** | Auto-Approve 权限块 | 读/写/执行/MCP/模式切换；命令前缀 allow/deny | 权限块 + 命令 allowlist | 无强制 | 全局 + 工作区外扩权 | 弹窗批准 | 拒绝后模型继续 |
| **OpenHands** | `AlwaysConfirm`/`NeverConfirm`/`ConfirmRisky` | 动作（action） | Never；ConfirmRisky 由 security analyzer 判风险 | 有（Docker sandbox） | 每个 conversation 设置策略 | `WAITING_FOR_CONFIRMATION` + 恢复 | `reject_pending_actions(reason)` 回流 |
| **MCP** | 协议不规定 UI；建议客户端提示 | tool + annotations + elicitation | 客户端自行决定 | 由客户端/服务器各自实现 | OAuth scope / 用户同意 | 协议层 elicitation/input required | 客户端拒绝/取消 |
| **LangGraph** | `interrupt()` + checkpointer | 任意 JSON payload（通常 tool call） | 无内置；由应用决定 | 不负责 | thread/checkpoint | 暂停无限期，`Command(resume=...)` 恢复 | resume 值/拒绝值回流 |
| **Vercel AI SDK** | `toolApproval` 返回 `not-applicable`/`approved`/`denied`/`user-approval` | tool call / 参数 / 全部工具函数 | `approved`；动态工具可默认要求审批 | 不负责 | 每次请求可配置 | 两次调用：请求审批 → 提交 response | denied 输出回流模型 |
| **OpenAI Agents SDK** | `needs_approval` + interruption | tool call + call ID；可 sticky | 已存决策/`on_approval` 回调 | 不负责 | 单次调用 / 工具身份 / 运行 | 暂停→approve/reject→resume | 标准或自定义拒绝文本 |
| **GitHub Copilot coding agent** | 环境级隔离 + PR 审核 | 仓库/分支/PR | 环境内自主执行 | 有（cloud sandbox/Actions + firewall） | 仓库权限/PR | 不是逐动作暂停 | 通过 PR review 反馈 |

### 3.2 四层关系

| 层 | 回答的问题 | 典型实现 | 不能替代什么 |
|---|---|---|---|
| Policy | 这个动作应该 allow / ask / deny？ | allow/deny/ask 规则、风险等级、租户策略 | 不能保证执行环境安全 |
| Sandbox | 即使允许，它最多能碰什么？ | 文件根、网络 allowlist、进程/uid 隔离 | 不能决定“现在要不要问” |
| Approval | 现在要不要停下来等人？ | pending 状态、精确参数绑定、单次消费 | 不能替代沙箱的强制边界 |
| Classifier | 没人看时，能否自动判断安全？ | Cursor Auto-review、Devin Smart、Claude auto | 不能当安全边界（厂商自己都这么写） |

一个常见误区是“有了分类器就不用规则/沙箱”。Cursor 明确写 Auto-review “is not a security boundary”；Claude Code 的 auto 模式也仍需 deny/ask 规则和沙箱。对本项目：**分类器可以以后再评估，P1-1 先把确定性规则与审批做对。**

---

## 4. 产品逐个

### 4.1 Claude Code / Claude Agent SDK

**模式（E2）**：`default`（界面叫 Manual）、`acceptEdits`、`plan`、`auto`、`dontAsk`、`bypassPermissions`。`bypassPermissions` 仍保留“任何模式都不自动放行”的动作；可被 managed settings 禁用。

**规则优先级（E2）**：`deny → ask → allow`，第一个匹配决定结果，规则具体程度不改变顺序。一个宽泛 deny（如 `Bash(aws *)`）不能被更窄 allow 挖洞；ask 同理。裸工具名 deny 会把工具从模型上下文移除。

**规则语法（E2）**：

- `Tool` 或 `Tool(specifier)`；`Bash(npm run *)`、`Bash(git commit *)`、`Read(./secrets/**)`、`WebFetch(domain:github.com)`。
- Bash 规则匹配拆分后的子命令；`&&`、`||`、`;`、`|`、换行等分隔符都会拆；每个子命令都要被 allow/只读覆盖，复合命令才不弹窗。
- 会剥离 `timeout`、`time`、`nice`、`nohup`、`stdbuf`、`command`、`builtin` 等 wrapper；deny/ask 会穿透变量赋值。
- 明确承认规则不是安全边界：`Bash(curl *)` 不匹配 `/usr/bin/curl` 或 `sh -c 'curl ...'`；需要沙箱网络 allowlist 或 PreToolUse hook。

**审批记忆（E2）**：Bash 的 “don't ask again” 按仓库+命令永久；文件编辑到会话结束；WebFetch 按仓库+域名永久。审批弹窗可以附加注释；`PreToolUse` hook 可以 allow/deny/ask。

**对本项目**：直接可借的是“deny 优先 + 精确 specifier + 复合动作逐段校验 + 规则不是安全边界”的四条；不建议照搬 Bash 文本匹配器。

### 4.2 OpenAI Codex CLI

**审批策略（E1，源码）**：

```rust
pub enum AskForApproval {
    UnlessTrusted,   // "untrusted"：命令默认要审批，除非 execpolicy 明确 allow
    OnRequest,       // 默认：模型决定何时问
    Granular(GranularApprovalConfig), // sandbox_approval/rules/skill_approval/request_permissions/mcp_elicitations
    Never,           // 从不问；失败直接返回模型
}
```

**沙箱模式（E1）**：`read-only`（默认）、`workspace-write`、`danger-full-access`。UI 预设把审批策略和权限 profile 配对：

- Read Only：`OnRequest` + `read_only`
- Default：`OnRequest` + `workspace_write`
- Full Access：`Never` + 无沙箱

**执行策略（E1/E2）**：`codex-execpolicy` 用 Starlark 风格 `prefix_rule(pattern=[...], decision="allow"|"prompt"|"forbidden", justification=..., match=..., not_match=...)`；多个匹配取最严（`forbidden > prompt > allow`）。`host_executable(name, paths)` 约束 basename 回退，避免 `/usr/bin/git` 与同名脚本混淆。这比单纯字符串前缀更接近“可审计的命令策略”。

**审批对象（E1）**：不只命令，还包括 `write_stdin`、`apply_patch`、网络访问（host/protocol/port）、MCP 工具调用、`request_permissions`。`ExecApprovalKind::HumanCommand` 明确要求“必须新的人工决定”，自动/可复用审批无效。

**对本项目**：借“审批策略 × 沙箱 profile 预设”与“最严规则胜出”；`HumanCommand` 对应我们的“付费/不可逆动作不得自动批准”。

### 4.3 Gemini CLI

**模式（E2）**：`default`、`auto_edit`、`yolo`、`plan`；`yolo` 只能命令行开启；`auto_edit` 只自动批准编辑工具；`plan` 只读。

**策略引擎（E2）**：

- 规则字段：`toolName`、`argsPattern`（稳定 JSON 上的 RE2）、`commandPrefix`、`commandRegex`、`mcpName`、`decision`、`priority`。
- 决策：`allow`、`deny`、`ask_user`；非交互模式下 `ask_user` 视为 `deny`。
- 优先级分层：Default < Extension < Workspace（当前禁用）< User < Admin；同层 `priority` 高者胜。全局 deny 会把工具从模型上下文移除。
- Shell 限制：`tools.core`/`tools.exclude`（已弃用，建议 policy）；自动拆分 `&&`/`||`/`;` 并逐段校验；前缀匹配；blocklist 优先。
- Trusted Folders：默认关闭；未信任工作区会忽略项目 settings、`.env`、扩展、MCP、自动接受，并强制每个工具都询问。

**对本项目**：Gemini 的“workspace 层当前禁用”是一个很好的警示：**多层策略在没有真实多租户需求时容易变成维护负担**。当前项目单用户，先做用户/系统两层即可，别提前做企业策略矩阵。

### 4.4 Cursor

**Run Modes（E2）**：

- **Auto-review**：allowlist 命中直接跑；其他 shell 命令尽量进沙箱；不能进沙箱的交给分类器；分类器拦截后模型可换方案，仍不行再弹审批。
- **Allowlist**：只有 allowlist 内的动作直接跑；沙箱可选；无分类器。
- **Run Everything**：所有工具调用自动执行。

**沙箱（E2）**：工作区读写；保护 `.git/config`、`.git/hooks`、`.vscode`、`.cursorignore` 等路径；网络默认阻断，再由 network mode + `sandbox.json` 打开；临时目录受控。

**审批粒度（E2）**：MCP 连接需要批准；连接后每个工具调用仍需逐次批准，可在 allowlist 预批准；终端命令默认需要批准；配置文件修改需要批准；读取文件/搜索代码默认不需要。

**审批配置（E2）**：`permissions.json` 支持 `allow_instructions`/`block_instructions` 的自然语言句子；`sandbox.json` 管沙箱可触达范围。两者分工明确。

**对本项目**：Cursor 的“沙箱 + 分类器 + allowlist”是三层，不是一层；我们的 registry 已经类似沙箱，缺的是 policy allowlist 与审批状态。MCP 的“连接审批 + 每工具审批”可以直接借鉴到 P2-1。

### 4.5 Windsurf / Devin Desktop

> 2026-11 的 Windsurf 文档已并入 Devin Desktop 文档体系；以下按 Devin Desktop/Devin CLI 的官方文档记录。

**规则（E2）**：`Deny` > `Ask` > `Allow`；无规则时按 session mode。`Deny` 永远最高，allow 不能覆盖 deny。

**模式（E2）**：`Normal`（读自动、写/命令询问）、`Accept Edits`（工作区编辑自动）、`Smart`（快模型判断，高风险类别永不自动）、`Bypass`（全自动）、`Autonomous`（OS 沙箱内自动）。Smart 明确列出永不自动放行的类别：包安装、变更型 git、`rm`/`sudo`、破坏性云 CLI、dotenv/key/git config/agent 自身配置。

**规则语法（E2）**：`Read(glob)`、`Write(glob)`、`Exec(prefix)`、`Fetch(URL pattern)`、MCP tool-based；`Exec(git)` 匹配 `git status`，不匹配 `gitk`/`github-cli`。审批卡支持“一次/本会话/本项目/永久”，会话授权对子代理生效；可先编辑命令再批准；团队规则覆盖成员规则。

**对本项目**：Devin 的 `Exec(prefix)` 与“高风险类别永远不自动”很适合映射到我们的 `chain_tools`/注册表工具；MCP 的会话授权 + 永久授权可以以后做。

### 4.6 Cline

**Auto Approve（E2）**：按工具调用逐次评估；分类别：读项目文件/读所有文件/编辑项目/编辑所有/执行安全命令/执行所有命令/浏览器/MCP。`Execute all commands` 依赖基础开关；YOLO 模式全放行。

**关键差异（E2）**：Cline 明确说“不使用固定 allowlist；模型给每个命令标 `requires_approval`”。这适合低风险个人场景，但**不适合作为付费/高风险动作的唯一防线**：模型自标可以被提示注入或误判。

**对本项目**：不要用“模型自报风险”替代 manifest；manifest 是确定性元数据，模型只提供参数。

### 4.7 Roo Code

**Auto-Approve（E2）**：权限块（读、写、执行、MCP、模式切换、子任务）；执行有 “Allowed Commands”/“Denied Commands” 前缀列表；高危命令默认 deny；即使前缀允许，包含危险参数/进程替换的命令也不会自动放行；MCP 需要“全局允许 + 单工具 Always allow”双开关；写操作有延迟和 Problems 面板检查。

**对本项目**：双开关（全局能力 + 单工具授权）可以借给 MCP；命令前缀 allow/deny 可以借给 `chain_tools`；危险替换 guard 是 shell 特有，不用照搬。

### 4.8 OpenHands

**Confirmation Policy（E2）**：`AlwaysConfirm`、`NeverConfirm`、`ConfirmRisky`（需要 security analyzer）；`ConfirmRisky` 由分析器给动作风险分级。等待状态是 `WAITING_FOR_CONFIRMATION`；拒绝用 `reject_pending_actions(reason)` 把原因回流给模型；确认策略是 conversation 级设置。

**对本项目**：这与 P1-1 的 `WAITING_APPROVAL` 最接近；可直接借“策略对象 + 等待状态 + 拒绝原因回流”三件事。

### 4.9 MCP（2026-07-28）

**工具注解（E1）**：`ToolAnnotations` 全部是 **hints**；`readOnlyHint` 默认 false，`destructiveHint` 默认 true，`idempotentHint` 默认 false，`openWorldHint` 默认 true。客户端 **不得** 基于不可信服务器的注解做工具使用决策；规范建议客户端对敏感操作提示用户确认。

**Elicitation（E2）**：form mode 不得收集密码/API key/token/支付凭证；敏感交互必须走 URL mode；客户端要展示请求方 server、允许拒绝/取消、展示目标域名并取得同意。

**Authorization（E2）**：OAuth 2.1 + Protected Resource Metadata + scope；授权是传输层可选能力。

**对本项目**：P2-1 接入 MCP 时，不能把 MCP annotations 当作我们的 `ToolManifest` 可信来源；必须由我们自己的 manifest/allowlist 覆盖，未知默认 deny。审批绑定仍按我们的 `args_hash`，不依赖 MCP 注解。

### 4.10 Agent 框架

**LangGraph（E2）**：`interrupt()` 在节点内暂停，checkpointer 持久化状态；恢复用 `Command(resume=...)`；恢复时节点从头重跑，所以 `interrupt()` 之前的副作用必须幂等；多个 interrupt 按顺序匹配；外部审批系统场景要把“恢复”当作操作员回来，而不是审批本身，并在恢复后重新读取外部状态。

**Vercel AI SDK（E2）**：`ToolLoopAgent.toolApproval` 返回 `not-applicable`/`approved`/`denied`/`user-approval`；可按工具映射，也可用全局函数；手动审批是两次调用：第一次返回 `tool-approval-request`，应用提交 `tool-approval-response` 后再跑；拒绝会把 denied 结果回流给模型；动态工具可以默认要求审批。

**OpenAI Agents SDK（E2）**：`needs_approval` 可设 always 或 callable；callable 在参数缺失/空/非 JSON/非对象时 **fail closed**，直接要求人工；审批按 call ID 绑定，可 sticky 到工具身份；暂停结果在 `RunResultStreaming.interruptions`；拒绝文本可定制；文档明确警告：审批状态是服务端资产，客户端提交的快照不可信；恢复前要认证审批人、授权到 run、原子消费 pending request；审批不等于 exactly-once，副作用工具要幂等键。

**对本项目**：这三家把 P1-1 最容易漏掉的点讲透了：**服务端持有审批状态、按 exact call 绑定、恢复要防重放、副作用要幂等**。我们的 `run_id + tool_name + args_hash + policy_version` 方向正确，但还需要加“付款方/审批人”和“原子消费/幂等键”。

### 4.11 GitHub Copilot coding agent（环境级对照）

**模式（E2）**：Copilot 在 cloud sandbox 或 GitHub Actions 环境中执行，仓库/组织 firewall allowlist 限制网络；改动通过分支/PR 交给人 review，而不是逐条命令弹审批。它的核心安全边界是环境隔离 + PR 审核，不是逐动作确认。

**对本项目**：短剧生成不是“改代码”，不能照搬 PR 审核；但这个模式提醒我们：**不是所有风险都要用逐动作审批解决**。低风险内容修改可以靠提案/版本回滚；高风险/付费动作才需要逐次审批。

### 4.12 开源 Agent Harness：Pi / Hermes / OpenClaw / DSH

> 证据：Pi 的 `packages/coding-agent/docs/security.md` 与 `packages/durable/test/examples/44-approval-gate.ts`（E1/E2）；Hermes 的 `tools/approval.py`、`tools/approval_floors.py`、`website/docs/user-guide/security.md`（E1/E2）；OpenClaw 的 `docs/gateway/permission-modes.md`、`docs/gateway/sandbox-vs-tool-policy-vs-elevated.md`、`docs/tools/exec-approvals.md`（E2）；DSH 的 `docs/subsystems/approval.md`、`permission-presets.md`、`sandbox.md` 及 `.agents/notes/implemented/feature/2026-07-06-approval-seam.md`（E1/E2）。
> 说明：这四家都是 coding/personal-agent harness，默认存在“模型可生成 shell/代码”的威胁；本项目没有 shell 工具，因此**只借机制，不照搬威胁模型**。

#### 总表

| 项目 | 决策模型 | 审批/绑定单位 | 自动批准 | 沙箱/能力边界 | 作用域 | 暂停/恢复 | 拒绝回流 |
|---|---|---|---|---|---|---|---|
| **Pi** | 无内置逐工具策略；extension 的 `tool_call`/`beforeTool` 可 block | extension 自定义；示例绑 args digest | extension 自己决定 | 无内置沙箱；project trust 只控启动资源 | extension 自定义 | 示例：`sleep` 等 signal，deadline 首次固定，唤醒后重跑 gate | block reason 返回模型 |
| **Hermes** | `approvals.mode: manual/smart/off` + hardline floor + 用户 deny globs | 命令/规则键；发起人绑定；`once/session/always/deny` | smart 辅助 LLM；permanent allowlist | 容器后端可把容器当边界；否则靠模式/审批，非 OS 沙箱 | 一次/会话/永久 | 网关队列 + request_id；超时 300s 默认拒绝 | 拒绝/超时/阻断文本回流 |
| **OpenClaw** | 工具 policy（profile/allow/deny）+ 会话模式 `read-only/guarded/workspace/full` + exec 模式 `deny/allowlist/ask/auto/full` | prepared plan（command/cwd/env hash/可执行文件哈希）；approval id | allowlist、reviewer、full/elevated | 沙箱决定“在哪跑”；tool policy 决定“有哪些工具”；elevated 是 exec 逃生口 | allow-once / allow-always（精确 argv+cwd）/ 会话/代理 | 审批卡/`/approve`；待批在权限变更时作废；启动前最终 policy check | 拒绝原因回流；三次 reviewer 拒绝升级人工 |
| **DSH** | 审批 seam `ask/never` + permission preset（sandbox+approval 组合） | 审批请求绑 agent/tool/`callId`，不复制参数；仅 `allowed-once` | Auto review 可放行；reviewer 拒绝可转人工 | sandbox mode 只管文件效果；preset 把 sandbox 与 approval 绑定 | 仅一次；`allow_always` 明确延后 | 审批 ask 在 open turn 内；Web pending registry 跨刷新恢复；`never` 在 answerer 前拒绝 | 四种封闭结果，三种拒绝原因可区分 |

#### Pi：审批是扩展，不是内核

- `security.md` 明确：Pi **不会在每次工具调用前请求批准**；project trust 只决定是否加载 `.pi/settings.json`、`.pi/mcp.json`、extensions/skills 等资源，**不限制工具调用能访问什么**。这是最容易被误读的一点：trust ≠ permission。
- `permission-gate.ts` 是扩展示例：监听 `tool_call`，命中危险模式时 `block: true`；非交互模式直接 block（没有 UI 就不放行）。
- `44-approval-gate.ts` 展示了更完整的审批形状：`beforeTool` 对高风险 `bash` 调用计算 **args digest**，用 `api.readSignal` 查批准；没有批准就 `sleep` 到 signal，deadline 用 `api.memo` 在第一次固定；被唤醒后整个 call phase 重跑，第二个 gate 会再次被问；拒绝/超时都转成 block。
- **可借**：P1-1 的 `WAITING_APPROVAL` 应被理解为“可恢复的等待”，不是占住 worker；审批只绑定“这一次调用”的 args digest；deadline 在首次 ask 时固定，恢复后重跑 gate 时要幂等；无 UI/非交互必须 fail-closed。

#### Hermes：下限、作用域、发起人绑定

- **三层顺序**（`tools/approval_floors.py`）：无条件 floor（hardline、`sudo -S`、用户 `approvals.deny`）→ yolo/`mode: off` 旁路判断 → permanent allowlist。hardline 和用户 deny **先于 yolo**，即使 `--yolo`、`/yolo`、`approvals.mode: off` 也不能绕过；这解决了“YOLO 之后没有下限”的问题。
- **模式**：`manual` 总是问；`smart` 用辅助 LLM 判风险（低风险只放行该次，危险自动拒绝，不确定升级人工；`osascript` 等一类永远人工）；`off` 等于 yolo。
- **作用域四档**：`once` / `session` / `always`（写 `command_allowlist`）/ `deny`；审批别名（`approve`/`allow`）一律规范化为最窄的 `once`，避免一个 Approve 按钮意外变成永久授权。
- **超时与无人值守**：默认 300s，超时即拒绝且过期卡不能复活；cron、`-q` 单次、webhook/API 等无人值守上下文默认 `deny`，不是等满超时。
- **发起人绑定**：审批属于“发起该轮消息的用户”；共享聊天里 `approvers` 可收窄到 requester/指定 id/管理员，`approvers_only` 可做独立审批；任何被接纳成员都可以 deny。不同 requester 的相同命令各出一张卡，一张卡不能替另一张做决定。
- **可借**：P1-1 应有一个“不可绕过”的 deny 层（系统 hardline + 用户显式 deny），但它不是 shell 正则，而是**工具名/工具类别/明确策略**；BYO 下审批人绑定付款方/发起人；只提供 `once`，不要一上来做 session/always；超时和无交互通道默认拒绝。

#### OpenClaw：三个独立控制 + 精确计划绑定

- **三个控制不要混**：sandbox 决定“工具在哪跑”；tool policy 决定“哪些工具存在/可调用”；elevated 是 exec-only 的 host 逃生口。对本项目：不需要 sandbox，但 **tool policy（profile/allow/deny）+ approval 两层必须分开**；不要用审批去代替工具面裁剪。
- **tool policy 规则**：`deny` 永远赢；`allow` 非空时其余全 blocked；`/exec` 不能绕过 denied tool；tool policy 只按名字过滤，不检查 `exec` 内部副作用。
- **审批绑定 prepared plan**：exec 审批记录 command/cwd/session 上下文，审批后转发复用存储的 plan；审批请求创建后对 command/cwd/agentId/sessionKey 的编辑被丢弃，env 变更直接 mismatch 拒绝；可执行文件在审查前绑定 real-path，可写文件还绑 content hash；启动前重新检查当前 policy。**批准的是一个具体计划，不是一句“可以”**。
- **一次性与持久授权**：Allow Once 一次性，关闭的 run/过期 handoff/复用的 once 都拒绝；Allow Always 绑定 exact argv + 工作目录，换目录就是 miss。
- **权限变更会作废 pending**：切换会话模式时待批审批取消而不是顺势批准；“free-text yes” 永远不构成授权；审批人必须是授权 profile。
- **可借**：P1-1 批准后执行前要重新检查策略/付款方/额度；审批记录要保存“当时要执行的具体参数”，恢复时不能信任后来被改过的参数；权限或提案变化要 cancel pending；审批 API 不能用自然语言“同意”当授权。

#### DSH：机制/策略分离，封闭结果，日志审计

- **一个包只做机制**：`ctx.approval` 负责请求/结果词汇、`approval/request` waterfall、audit pair、per-session `ask/never`；谁回答、什么时候问，由 channel-owning plugin 和 policy producer（`tools/pre-execute`、hook、sandbox escalation）决定。
- **封闭结果**：`allowed-once | rejected | cancelled | unavailable`；只有 `allowed-once` 放行，其余全部拒绝。缺失、非归属、抛异常、返回非法值的 answerer 都归一为 `unavailable`；未知 option 也映射为 `rejected`。
- **`never` 不可绕过**：在 service 内部、answerer 之前把每个 ask 解成 `rejected`；后注册的 `prepend` answerer 也绕不过。子代理（in-process delegated child）审批策略固定为 `never`，避免出现“没人看的等待”。
- **审计与模型可见性**：`approval/asked` / `approval/decided` 是 durable log-only 事件，不进模型 transcript；模型只看到 asker 派生的 tool result，三种拒绝原因可区分。请求本身不复制工具参数，只带 `callId`，避免“审批里显示的参数”和“真正执行的参数”漂移。
- **permission preset**：把 sandbox mode 和 approval policy 打成一个命名 preset（默认 `workspace-write+ask`、`danger-full-access+never`），切换写 session log；`custom` 是派生值，不能作为切换目标。
- **Auto review**：reviewer 拒绝在 `ask` 策略下会转成人工审批，而不是终局；reviewer 失败则拒绝并带结构化错误（不把技术失败伪装成策略拒绝）。
- **Web 审批**：pending registry 活在 host，审批帧跨刷新重放；回答按稳定 rpcId 路由；ask 的 abort 以 `cancelled` 撤回；权限切换在 idle 时缓冲到下一个 open turn。
- **可借**：P1-1 应把 `PolicyEngine`（决策）与 `AssistantApproval`（等待/恢复）分开；审批实体绑具体 call id；审批事件只进 journal 不进模型上下文；`unavailable`（没有可回答的通道/answerer）要作为独立拒绝原因；本地/后台运行用 `never` 或立即 deny，不要制造无人能答的 pending。

#### 四家交叉验证后的新增结论

1. **“审批”不是“弹窗”**：成熟实现都把审批建模为“一个可恢复的等待 + 一个一次性授权”，并明确 deadline、取消、过期、无人值守行为。
2. **审批之前要有 floor**：Hermes 的 hardline/deny、OpenClaw 的 tool policy、DSH 的 `never` 都说明：审批是第二道门，不是唯一一道门；没有 floor 的审批系统会被“批准一次”或“自动放行”掏空。
3. **审批之后要有 re-check**：OpenClaw 在启动前重查 policy/plan；DSH 在 open turn 内提交 audit pair；批准不是一张可以事后复用的通行证。
4. **拒绝要有语义**：`rejected` / `cancelled` / `unavailable` / `expired` 对模型和用户是不同信息；全部塞成“失败”会让模型重试或让用户误判。

---

## 5. 模式提炼

### 5.1 决策优先级

成熟产品的优先级几乎一致：

```text
deny（显式禁止） > ask（显式询问/未覆盖默认） > allow（显式允许）
```

差异在于“未覆盖”默认是什么：

- Claude Code：默认模式对写/命令/网络询问；`dontAsk` 把未覆盖的询问变成 deny。
- Codex：`untrusted` 默认询问；`on-request` 让模型决定；`never` 不问。
- Gemini：无规则时按 approval mode；`ask_user` 在非交互模式变 deny。
- Devin：无规则时按 mode；Normal 写/命令询问。
- Cursor：无 allowlist 时终端命令询问；Run Everything 全放行。

**对本项目**：未知工具必须 deny（P0-1 已 fail-closed）；未覆盖的已知工具按 manifest 的 `requires_confirmation`/`risk`/`effect` 决定，不要按“类别 allow”一刀切。

### 5.2 审批单位

| 动作类型 | 成熟做法 | 对我们的映射 |
|---|---|---|
| Shell 命令 | 整个命令文本 + 拆分后的子命令；前缀/token 规则；deny 优先 | 当前无 shell；未来 shell/MCP 用 prefix + allowlist |
| 文件读写 | path/glob；读写分开；工作区外单独授权 | 注册表工具/记忆/灵感写入用 target id/路径 + 参数 hash |
| 网络 | domain/URL pattern；网络默认阻断；host/protocol 审批 | `web_fetch`/未来 MCP 用 domain allowlist + ask |
| 生成/付费 | 金额/任务数 + 目标；付款方确认；不可逆/高成本不自动 | `request_generation` 用 GENERATION 提案 + 成本预估 |
| MCP 工具 | 连接审批 + 每工具审批；可预批准具体工具 | P2-1：连接 + 工具两级；manifest 覆盖注解 |
| 多工具链 | 每个子调用逐段校验；最严决定胜出 | `chain_tools` 对每个嵌套工具走同一 policy |

### 5.3 审批作用域

- **一次**：默认；绑定 `run_id + tool_name + args_hash + policy_version`。
- **会话**：在一次会话内复用；Devin 的会话授权对子代理生效；Claude Code 的文件编辑“不再问”到会话结束。
- **项目/仓库**：Claude Code Bash 按仓库+命令永久；Cursor/MCP 可写项目级 allowlist。
- **永久/全局**：必须落成显式规则；通常只对低风险、精确匹配开放；critical/付费不提供“永久”。
- **管理员层**：Gemini/Devin 都有 admin 规则覆盖用户规则；当前项目单用户，不需要。

### 5.4 暂停与恢复

共同要求：

1. 暂停状态必须持久化（checkpoint/DB 状态），不能只存在内存。
2. 恢复只能针对被批准的那一次调用；不能重放已完成调用。
3. 副作用必须有幂等键；审批状态消费要与执行原子化，或至少可对账。
4. 长时间等待后，恢复前要重新校验价格/库存/权限/策略版本。
5. 客户端提交的审批结果不可信；服务端要认证审批人、授权到 run、防重放。

### 5.5 审批疲劳

成熟产品靠组合拳，而不是“多弹窗”：

- 只读/安全命令自动放行；
- allowlist/prefix 规则；
- 分类器自动判断（但不当安全边界）；
- 一次/会话/项目/永久授权；
- 拒绝后模型可换方案；
- 允许先编辑命令再批准；
- 批量/多 interrupt 一次恢复。

### 5.6 反模式

| 反模式 | 为什么不行 | 谁明确避免 |
|---|---|---|
| 只绑工具名，不绑参数 | 参数替换/跨轮复用 | Claude Code、Codex、Devin、MCP |
| 审批状态放客户端 | 可篡改/重放 | OpenAI Agents SDK 文档明确警告 |
| 审批后重跑整轮 | 重复副作用 | LangGraph/OpenAI Agents SDK 要求幂等/原子消费 |
| 用分类器替代规则/沙箱 | 分类器会错 | Cursor 明确“不是安全边界” |
| 用模型自报风险替代 manifest | 提示注入/误判 | Cline 自己说明是“examples, not guarantees” |
| 永久授权 critical/付费 | 一次误点永久放行 | Devin Smart 永不自动高风险类别 |
| 无过期/无清扫 | 任务悬挂、旧审批复活 | P1-1 设计已考虑，但 local 需惰性清扫 |
| 多层策略矩阵过早建设 | 维护成本 > 收益 | Gemini workspace 层当前禁用是现成警示 |

---

## 6. 对本项目的映射与建议

### 6.1 当前事实（代码）

- 40 个内置工具的 manifest 已有 `category/risk/effect/requires_confirmation/idempotent/reversible/cost_hint`（`apps/creation/assistant/tool_manifest.py`）。
- 内容写入走 `AssistantProposal`；`request_generation` 先创建 `ProposalKind.GENERATION` 提案（`apps/creation/assistant/tools.py:673-688`），apply 才派发付费任务。
- `ToolExecutor.run` 目前只做重试/修复/降级（`apps/creation/assistant/resilience.py:199-211`），没有策略入口。
- `TaskStatus` 没有 `WAITING_APPROVAL`（`apps/creation/models/operations.py:27-36`）。
- `should_auto_approve` 只排除 `SHOT_DELETE`（`apps/creation/assistant/trust.py:106-115`）；`GENERATION` 若带 confidence 理论上可被自动 apply（当前 `request_generation` 不写 confidence，属于“碰巧安全”）。
- `_TERMINAL` 只含 SUCCESS/FAILED/CANCELLED（`apps/creation/assistant/views.py:37`）；新增等待状态会改变“会话是否忙”和 15 分钟 stale 回收逻辑。
- 付款方三处不一致：billing gate 用 `play.created_by`，AI Gateway 凭证用 `agent_config.created_by`，会话属主是 `session.user`。
- `ENABLE_BILLING_HOLD=false` 或 local 模式时，`dispatch_gate` 直接返回，**并发槽位/日限额也一起失效**。

### 6.2 必须先解决的规则冲突

P1-1 proposal 的策略表写：

- `memory` / `inspiration` 类别默认 allow；
- `proposal` 类别 allow；
- `generate` 默认 ask；
- `meta` / 其他 risk high/critical → ask；
- 未知 deny。

但 manifest 里：

- `memory_save`：high / write / `requires_confirmation=true`
- `memory_record_save`：medium / write / `requires_confirmation=true`
- `inspiration_save`：medium / write / `requires_confirmation=true`
- `inspiration_recommend`：write / 无 confirmation
- `propose_shot_delete`：critical（proposal 类别）
- `chain_tools`：high / external / `requires_confirmation=true`
- `web_fetch`：medium / external

如果按“类别默认”执行，`memory_save`/`inspiration_save` 会被 allow，和 spec 的“高风险 SHALL ask”冲突；`propose_shot_delete` 是 critical 但属于 proposal，应该由提案 apply 管，不应产生执行审批。

**建议优先级（确定性、可测试）**：

```text
1. 未登记工具 → deny（不创建审批）
2. category == proposal → allow（内容 apply 走 AssistantProposal/trust）
3. effect == cost 或 cost_hint == billing 或 requires_confirmation
   或 risk in (high, critical) → ask
4. effect == external 且未在 domain/tool allowlist → ask
5. 其余 → allow
```

这样：

- `request_generation` → ask（但见 6.4 的双重确认问题）
- `memory_save` / `memory_record_save` / `inspiration_save` → ask
- `chain_tools` / `web_fetch` → ask（web_fetch 也可 allowlist 放行）
- `propose_shot_delete` → allow at execution；apply 仍由 proposal/trust 管
- 只读/审查/技能/交互 → allow

### 6.3 审批实体与恢复

建议在 P1-1 现有设计上补四个点：

1. **付款方/审批人**：`AssistantApproval` 增加 `payer_id`（或 `approver_id` 绑定付款方）。只有付款方（BYO 下通常是 `session.user`）能 approve/reject；`can_manage_play` 可查看/评论，不能批准花别人 API Key 的动作；管理员只读审计。
2. **精确绑定**：`run_id + tool_name + args_hash + policy_version + payer_id`；规范化 JSON（排序键、去空白、固定类型）后 SHA-256；参数变化/跨 run/策略版本变化/付款方变化都失效。
3. **单次消费与幂等**：批准后只执行被批准的这一次调用；`CONSUMED` 与执行要么同一事务，要么用 `approval_id` 作为工具执行的幂等键；不要“恢复后重跑整轮”。
4. **过期与清扫**：shared 用 Celery beat；local 无 beat，需在读取待审批/恢复入口/active_task 时惰性判定过期；`WAITING_APPROVAL` 不应被 15 分钟 `STALE_RUNNING` 误回收。

事件建议：`approval_required`、`approval_decided`、`approval_consumed`，与 P1-2 的 journal 对接；P1-2 目前这四个事件类型还没有生产者，正好由 P1-1 补上。

### 6.4 `request_generation`：提案确认 vs 执行审批

当前代码是：

```text
模型调用 request_generation
  → 创建 GENERATION 提案（含 action/target/estimated_tasks）
  → 用户 apply 提案
  → 派发付费任务
```

如果 P1-1 在执行 `request_generation` 前再 ask：

```text
模型调用 → P1-1 审批 → 创建 GENERATION 提案 → 用户 apply → 派发
```

这就是两次确认。对单用户 BYO，第二次 apply 已经包含成本预估、目标、stale/impacted 信息，P1-1 的审批没有新增信息，只增加等待。

**建议**：把 `request_generation` 在执行层设为 `allow`，确认继续由 GENERATION 提案承担；如果以后要“审批即执行”，必须让审批携带 proposal 的 apply 决策并跳过第二次确认，不能两套都保留。

### 6.5 P1-1 缩小版范围

如果现在实施 P1-1，建议只做“策略 + 直接执行/扩展工具审批”，不做生成审批、不做计划审批：

| 模块 | 做 | 不做 |
|---|---|---|
| PolicyEngine | allow/ask/deny、manifest 优先级、未知 deny、profile 入参 | 分类器、学习型策略 |
| AssistantApproval | 实体、状态机、精确绑定、过期、单次消费 | 永久授权、批量审批、角色矩阵 |
| 执行链接线 | `ToolExecutor.run` 前决策；ask 暂停；deny 返回；approve 恢复单次调用 | 生成工具审批（交给提案） |
| 审批 API | list/approve/reject/run history | 审批编辑参数（后续） |
| 付款方 | 审批人绑定 payer；`can_manage_play` 不越权 | 企业多租户 |
| 沙箱/扩展 | 注册表已有沙箱；MCP 以后两级审批 | shell 解析器、MCP 市场 |
| 观测 | approval wait/deny/expire 指标；journal 事件 | 回放 UI |

如果目标只是当前单用户 BYO 跑通，**更小的范围**是：先修付款方、`should_auto_approve` 排除 cost/GENERATION、给 registry/chain_tools 加 allowlist，把完整 P1-1 留到 P2-1 MCP 出现时再做。这不影响后续，因为 P1-2 journal 已经能承载审批事件。

### 6.6 命令审批怎么落

当前没有 shell 工具，因此“命令审批”在本项目应映射为：

- `chain_tools`：嵌套工具调用；每个子调用走同一 PolicyEngine，最严结果胜出；对注册表工具名/参数做 allowlist。
- 注册表动态工具：manifest 目前没有覆盖（P0-1 明确未知）；接入时先 deny，补 manifest 后再 allow/ask。
- 未来 MCP：连接审批 + 每工具审批 + 工具级 allowlist；不要信任 MCP annotations；审批按我们的 args_hash。
- 未来 shell（如果引入）：再用 Codex/Gemini/Devin 的 prefix/token 规则；不要用正则单独兜底。

### 6.7 无 OS 沙箱时的设计：逻辑能力边界

“项目用不上沙箱”需要拆成两个问题：

1. **要不要 OS 级沙箱**（容器、受限用户、bwrap/Seatbelt、网络 namespace）？当前不需要。模型没有 shell/Bash 工具，内置工具是服务端封闭函数；模型不能生成任意命令让主机执行。
2. **要不要能力边界**？必须要。没有 OS 沙箱不等于没有边界；边界由“工具面裁剪 + 参数/schema 校验 + 服务端权限 + 审批 + 出站白名单 + 子进程隔离 + journal/幂等”共同构成。可以把它叫作**逻辑沙箱**。

#### 当前项目的真实可执行面

| 执行面 | 谁能影响代码/参数 | 当前边界（代码事实） | 残存风险 |
|---|---|---|---|
| 40 个内置工具 | 模型选工具/传参 | 服务端函数、JSON schema、manifest 的 `risk/effect/requires_confirmation`；未知工具 deny | 缺策略/审批接线；`should_auto_approve` 只排除 `SHOT_DELETE` |
| 工具注册表 `ToolRegistry` | 作者写 handler，模型选工具/传参 | 静态检查（AST import 白名单、禁 `eval/exec/open` 等、`run(args)` 契约）+ `python -I` 子进程 + 清空 env + 临时 cwd + 5s 超时 + 64KB 输出 + 白名单内无 `socket/http/subprocess` | Python 层隔离**不是对抗恶意作者的 OS 边界**；自定义工具仅作者可见，官方工具需审核 |
| Skill 的 `tools.py` | 运维/作者写文件，进程内 `exec_module` | 无写 API，`media/skills` 由文件系统管理；`ENABLE_SKILLS` 默认关 | 这是**受信插件代码**；多用户部署必须把 skills 目录写权限锁到管理员，否则等于任意代码执行 |
| `web_fetch` | 模型传 URL | scheme 限 http/https + 精确 host allowlist + 内网/保留/metadata 拒绝 + DNS rebinding peer check + 每跳重定向重校验 + 超时/字节上限；空白名单=禁用 | 外部内容是**不可信输入**，不能让它获得授权或改变策略 |
| `chain_tools` | 模型给工具名/参数 | 只链注册表工具，最多 5 步，禁自引用/重复步骤，每步独立子进程 | 子调用仍需同一 PolicyEngine 判定 |
| `request_generation` | 模型选 action/target | 只创建 `ProposalKind.GENERATION` 提案；apply 才派发付费任务 | `should_auto_approve` 若未来给 GENERATION 写 confidence，会绕过用户确认 |

**结论**：当前不是“没有沙箱”，而是“没有 OS 沙箱，但已经有工具面封闭 + 子进程隔离 + 出站 allowlist + 提案/变更集”。真正缺的是**策略/审批/付款方绑定**，不是再套一个容器。

#### 信任域要先写清楚

| 主体 | 信任级别 | 处理方式 |
|---|---|---|
| 模型输出 | 不可信 | 只能通过封闭工具面表达意图；参数做 schema 校验；不能把模型文本当授权 |
| 内置工具代码 | 受信（服务端代码） | 正常代码评审/测试 |
| 注册表工具作者 | 半受信 | 静态检查 + 子进程；官方工具走审核；自定义工具不跨用户可见；共享部署若要开放跨用户，需 OS 隔离 |
| Skill/插件代码 | 受信（运维代码） | 进程内加载；写权限仅管理员；不要做成模型可调用的“安装并执行” |
| 外部网页/未来 MCP | 不可信 | 域名/工具 allowlist；内容不授予权限；敏感动作仍需审批 |
| 多用户 | 各自身份 | 审批人绑定付款方/会话属主；自定义工具按作者隔离 |

如果没有这张表，“不用沙箱”就会变成“所有代码都受信”的含糊状态；一旦出现跨用户市场或模型可安装插件，边界会立刻失效。

#### P1-1 在无沙箱前提下的最小正确集合

| 要做 | 不要做 |
|---|---|
| manifest → 确定性策略优先级（未知 deny；提案 allow；付费/外部/高风险/`requires_confirmation` ask；其余按类别） | 不要造 shell 解析器/命令正则；没有 shell 工具，这个复杂度不成立 |
| 审批绑定**具体 tool call**：`run_id + call_id（或 run 内单调 call index）+ tool_name + args_hash + policy_version + payer_id` | 不要只绑 `run_id + tool_name + args_hash`；同一 run 两次同参调用会撞 |
| 只提供 `once`；审批后只执行被批准的这一次调用 | 不要一开始做 session/always；永久授权需要存储、作用域、撤销三件套 |
| 超时/无 UI/后台 run 一律 fail-closed（`expired`/`unavailable`/`denied`） | 不要让 `ask` 在 Celery/后台任务里等 15 分钟，制造无人能答的 pending |
| 执行前重新检查 policy/付款方/额度/幂等键；权限或提案变更取消 pending | 不要批准后无条件信任“当时”的参数 |
| 审批事件 `approval_required/decided/consumed` 只进 journal，模型只看到派生 tool result | 不要把审批对话塞进模型 transcript，或让模型“转述用户同意” |
| `request_generation` 执行层 allow，确认由 GENERATION 提案 apply 承担 | 不要给生成加第二道确认；两次确认只增加等待，不增加信息 |
| `should_auto_approve` 明确排除 GENERATION/`cost`/`external`/`critical`，不再依赖“没写 confidence”的偶然安全 | 不要把“低风险内容提案”的自动 apply 扩大到付费/外部动作 |
| 审批人 = 付款方/会话发起人；`can_manage_play` 不能批准花别人的 API Key；管理员只读审计 | 不要用 `play.created_by` 或任意协作者代替付款方 |

#### 什么时候必须把 OS 沙箱补回来

不是“永远不用”，而是“只给需要的那条执行路径加”：

- 引入 shell/任意 Python/JS 执行工具；
- 允许用户上传并在服务端运行 Skill/插件/注册表工具，且作者不再受信；
- 接入本地 MCP server 或浏览器自动化（可读写主机文件/网络）；
- 多租户共享同一进程/主机，租户之间需要强隔离；
- 需要限制资源（CPU/内存/磁盘/网络）以防 DoS。

到那时，优先做**执行级隔离**（每次工具调用一个受限子进程/容器，限定挂载、网络、uid、资源），而不是把整个 Agent 关进容器。因为审批、journal、提案、支付都在服务端；把整个 Agent 容器化不会自动解决越权扣费/重复执行。

**一句话**：当前项目不需要 OS 沙箱，但必须把“无 OS 沙箱”写成“有逻辑能力边界”；这个边界的核心不是 classifier，而是**封闭工具面 + 精确审批绑定 + 一次性消费 + 付款方/发起人授权 + fail-closed + 幂等**。

---

## 7. 待确认的产品问题

1. **付款方**：BYO 下是否确认按 `session.user` 解析 Key 和扣费？（这决定审批人绑定。）
2. **生成确认**：GENERATION 提案是否作为唯一确认点，P1-1 不再拦截 `request_generation`？
3. **P1-1 时机**：现在就做缩小版，还是等 P2-1 MCP/扩展中心一起做？
4. **外部网络**：`web_fetch` 默认 ask 还是 domain allowlist 后 allow？
5. **授权记忆**：是否需要“本会话允许”/“永久允许”？建议只对低风险精确匹配开放，付费/critical 不开放。

---

## 8. 来源

| 产品/主题 | 来源 | 证据 | 备注 |
|---|---|---|---|
| Claude Code 权限 | https://code.claude.com/docs/en/permissions | E2 | 模式、规则优先级、Bash 拆分、审批记忆 |
| Claude Agent SDK 权限 | https://docs.claude.com/en/api/agent-sdk/permissions | E2 | `canUseTool`、权限模式、hooks |
| Codex 审批协议 | https://github.com/openai/codex/blob/main/codex-rs/protocol/src/protocol.rs | E1 | `AskForApproval`、`GranularApprovalConfig` |
| Codex 沙箱模式 | https://github.com/openai/codex/blob/main/codex-rs/protocol/src/config_types.rs | E1 | `SandboxMode` |
| Codex 审批预设 | https://github.com/openai/codex/blob/main/codex-rs/utils/approval-presets/src/lib.rs | E1 | read-only/default/full-access |
| Codex execpolicy | https://github.com/openai/codex/blob/main/codex-rs/execpolicy/README.md | E1/E2 | prefix_rule、最严胜出、host_executable |
| Gemini CLI 配置 | https://github.com/google-gemini/gemini-cli/blob/main/docs/reference/configuration.md | E2 | approval modes、CLI flags |
| Gemini CLI 策略引擎 | https://github.com/google-gemini/gemini-cli/blob/main/docs/reference/policy-engine.md | E2 | allow/deny/ask_user、priority tiers |
| Gemini CLI Shell | https://github.com/google-gemini/gemini-cli/blob/main/docs/tools/shell.md | E2 | 命令拆分、前缀、blocklist |
| Gemini CLI 信任目录 | https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/trusted-folders.md | E2 | untrusted safe mode |
| Gemini CLI 沙箱 | https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/sandbox.md | E2 | Seatbelt/Docker |
| Cursor Run Modes | https://cursor.com/docs/agent/security/run-modes | E2 | Auto-review/Allowlist/Run Everything |
| Cursor 终端 | https://cursor.com/docs/agent/terminal | E2 | 终端命令/沙箱 |
| Cursor 安全 | https://cursor.com/docs/agent/security | E2 | MCP 逐工具审批、默认终端审批 |
| Devin Desktop 终端 | https://docs.devin.ai/desktop/terminal.md | E2 | Deny/Ask/Allow、Code/Smart/Bypass |
| Devin Local 权限 | https://docs.devin.ai/desktop/devin-local/permissions.md | E2 | 文件/命令/HTTP/MCP 作用域 |
| Devin CLI 权限语法 | https://docs.devin.ai/cli/reference/permissions.md | E2 | `Read/Write/Exec/Fetch`、优先级、Smart 永不自动类别 |
| Cline Auto Approve | https://github.com/cline/cline/blob/main/docs/features/auto-approve.mdx | E2 | 分类别、模型 `requires_approval` |
| Cline YOLO | https://github.com/cline/cline/blob/main/docs/enterprise-solutions/configuration/infrastructure-configuration/control-other-cline-features/yolo-mode.mdx | E2 | 企业开关 |
| Roo Auto-Approve | https://docs.roocode.com/features/auto-approving-actions | E2 | allow/deny 前缀、MCP 双开关 |
| OpenHands 安全 | https://docs.openhands.dev/sdk/guides/security.md | E2 | AlwaysConfirm/NeverConfirm/ConfirmRisky |
| OpenHands 命令白名单 | https://docs.openhands.dev/cookbook/command-whitelist.md | E2 | PreToolUse hook 白名单 |
| MCP 工具规范 | https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/specification/2026-07-28/server/tools.mdx | E1/E2 | 注解是 hint、客户端确认敏感操作 |
| MCP Schema | https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/schema/2026-07-28/schema.ts | E1 | `ToolAnnotations` 默认值 |
| MCP Elicitation | https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/specification/2026-07-28/client/elicitation.mdx | E1/E2 | form vs URL、敏感信息 |
| MCP Authorization | https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/specification/2026-07-28/basic/authorization/index.mdx | E1/E2 | OAuth 2.1、scope |
| LangGraph Interrupts | https://docs.langchain.com/oss/python/langgraph/interrupts | E2 | checkpointer、resume、幂等 |
| Vercel AI SDK Tool Approvals | https://ai-sdk.dev/docs/agents/tool-approvals | E2 | 四种状态、两次调用、approvalId |
| OpenAI Agents SDK HITL | https://openai.github.io/openai-agents-python/human_in_the_loop/ | E2 | needs_approval、call ID、服务端状态、幂等 |
| GitHub Copilot coding agent | https://docs.github.com/en/copilot/concepts/agents/coding-agent/about-coding-agent | E2 | cloud sandbox/Actions、PR 审核、firewall |
| Pi 安全/信任 | https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/security.md | E2 | 无内置逐工具审批；project trust 只控启动资源 |
| Pi 审批扩展示例 | https://github.com/earendil-works/pi/blob/main/packages/durable/test/examples/44-approval-gate.ts | E1 | signal + args digest + deadline + 唤醒重跑 gate |
| Pi 权限门示例 | https://github.com/earendil-works/pi/blob/main/packages/coding-agent/examples/extensions/permission-gate.ts | E1 | `tool_call` block；非交互 fail-closed |
| Hermes 审批核心 | https://github.com/NousResearch/hermes-agent/blob/main/tools/approval.py | E1 | 模式、队列、once/session/always/deny、超时 |
| Hermes floor | https://github.com/NousResearch/hermes-agent/blob/main/tools/approval_floors.py | E1 | hardline/deny 先于 yolo；allowlist |
| Hermes 安全文档 | https://github.com/NousResearch/hermes-agent/blob/main/website/docs/user-guide/security.md | E2 | smart/manual/off、发起人绑定、无人值守 deny |
| OpenClaw 会话权限模式 | https://github.com/openclaw/openclaw/blob/main/docs/gateway/permission-modes.md | E2 | read-only/guarded/workspace/full；reviewer 拒绝升级 |
| OpenClaw 三层控制 | https://github.com/openclaw/openclaw/blob/main/docs/gateway/sandbox-vs-tool-policy-vs-elevated.md | E2 | sandbox/tool policy/elevated 分离；deny 优先 |
| OpenClaw exec 审批 | https://github.com/openclaw/openclaw/blob/main/docs/tools/exec-approvals.md | E2 | prepared plan、exact argv+cwd、一次性、启动前重查 |
| DSH 审批 seam | https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/subsystems/approval.md | E1/E2 | closed outcome、`allowed-once`、`ask/never`、audit pair |
| DSH 权限 preset | https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/subsystems/permission-presets.md | E1/E2 | sandbox+approval 组合、session log 切换 |
| DSH sandbox | https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/subsystems/sandbox.md | E1/E2 | 文件效果模式与 per-call policy |
| DSH 审批设计记录 | https://github.com/deepseek-ai/deepseek-harness/blob/master/.agents/notes/implemented/feature/2026-07-06-approval-seam.md | E1/E2 | 机制/策略分离、fail-closed、模型可见性 |
| DSH Auto review 回退 | https://github.com/deepseek-ai/deepseek-harness/blob/master/.agents/notes/implemented/feature/2026-09-24-auto-review-user-approval-fallback.md | E1/E2 | reviewer 拒绝转人工；失败则拒绝 |
| DSH 子代理审批 | https://github.com/deepseek-ai/deepseek-harness/blob/master/.agents/notes/archived/feature/2026-08-10-subagent-approval-pinned-never.md | E1/E2 | 子代理固定 `never`，避免无人可答 |

> 说明：部分产品文档在 2026-11-30 访问时存在重定向/合并（Windsurf → Devin Desktop），本文以实际可访问的官方页面为准；Codex 的官方 developers.openai.com 页面在本次网络环境下访问受限，因此关键结论使用其公开源码（E1）与仓库文档（E2）。未使用第三方总结作为实施依据。
