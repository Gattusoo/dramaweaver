## MODIFIED Requirements

### Requirement: 三层路由决策

系统 SHALL 对每次 AI 调用执行三层路由决策：(1) 从 AgentConfig 读取主模型 FK -> 确定 AIModel -> 确定 AIProvider；(2) 检查该 provider 的熔断器状态，OPEN 则跳过；(3) 检查该 provider 的限流状态，超 RPM 或并发数则等待或降级。三层均通过后才调用适配器。

候选模型 SHALL 先通过能力匹配：请求能力（LLM/CHAT/IMAGE/TTS/VIDEO）必须与 `AIModel.model_type` 一致；`AIProvider.provider_type` SHALL NOT 作为候选模型的过滤条件。主模型或 failover 中的模型类型不匹配时，运行期 SHALL 跳过该候选并记录 `model_capability_rejected` 事件（含 provider、model、requested_type），SHALL NOT 调用该模型、SHALL NOT 写入 CostRecord。候选链为空时 SHALL 抛出 `no_model_for_capability`（带请求能力与可用模型摘要），SHALL NOT 以任意模型兜底。

助手聊天调用 SHALL 额外支持按任务复杂度的多级模型选择：配置了多档模型时，低复杂度任务用小档位、高复杂度任务用大档位；对应档位未配置 SHALL 回退默认助手模型（行为与单档配置一致）。摘要类辅助调用 SHALL 优先使用小档位模型。

#### Scenario: 正常路由

- **WHEN** 收到 IMAGE_GEN 调用请求，AgentConfig.image_model 指向 SD-XL
- **THEN** 路由层读 AIModel -> AIProvider(SD本地, priority=1)，熔断器 CLOSED，限流未超限，调用 SDImageAdapter

#### Scenario: 熔断跳过

- **WHEN** 主 provider 熔断器状态为 OPEN
- **THEN** 路由层跳过该 provider，进入降级链查找下一个可用 provider

#### Scenario: 简单任务用小模型

- **WHEN** 助手轮次复杂度低于下阈值且配置了小档位模型
- **THEN** 该轮次使用小档位模型发起调用

#### Scenario: 未配置档位回退

- **WHEN** 对应复杂度档位未配置模型
- **THEN** 回退默认助手模型，调用行为与单档配置一致

#### Scenario: 按能力过滤同 provider 的混合模型

- **WHEN** 一个聚合 provider 下同时存在 `model_type=LLM` 与 `model_type=IMAGE` 的 active 模型，收到 IMAGE 调用
- **THEN** 候选链只包含 `model_type=IMAGE` 的模型，LLM 模型不进入本次调用

#### Scenario: 无匹配能力不兜底

- **WHEN** 收到 VIDEO 调用，所有候选 provider 都没有 `model_type=VIDEO` 的 active 模型
- **THEN** 抛出 `no_model_for_capability`，不调用任何适配器，不创建 CostRecord

#### Scenario: 旧错标数据被跳过

- **WHEN** AgentConfig.llm_model 指向一条 `model_type=IMAGE` 的历史数据
- **THEN** 运行期跳过该候选并记录 `model_capability_rejected`，不把它当作 LLM 调用；若链中还有其他 LLM 模型则继续尝试

### Requirement: A+B 混合降级链

系统 SHALL 先检查 AgentConfig 的配方级 failover 字段（方案 A），有值时按数组顺序尝试备用模型。failover 字段为 null 或空时 fallback 到全局 AIProvider.priority 排序（方案 B）。降级时 SHALL 跳过已尝试的 provider 和熔断状态为 OPEN 的 provider。

方案 B 的全局候选 SHALL 只包含 `model_type` 与请求能力一致的 active 模型；provider 下没有匹配模型时 SHALL 跳过该 provider，SHALL NOT 回退到该 provider 的任意 active 模型。方案 A 中类型不匹配的模型 SHALL 在运行期跳过并记录 `model_capability_rejected`；新写入的配方 SHALL 由序列化器拒绝类型不匹配的 failover 项。

#### Scenario: 配方级降级生效

- **WHEN** AgentConfig.llm_failover=[GPT-4o_id, Qwen-Max_id]，主模型 deepseek-v3 重试耗尽后失败
- **THEN** 系统按 llm_failover 顺序尝试 GPT-4o（检查熔断+限流），成功则返回

#### Scenario: 空 failover fallback 全局

- **WHEN** AgentConfig.llm_failover=null，主模型失败
- **THEN** 系统遍历所有 active provider（不按 provider_type 过滤）并按 priority 排序，再按请求能力（`model_type`）过滤其模型；跳过已尝试和熔断中的，选下一个可用 provider

#### Scenario: 全局 fallback 只选同能力模型

- **WHEN** AgentConfig.llm_failover=null，主模型失败，某 active provider 下只有 `model_type=IMAGE` 的模型
- **THEN** 该 provider 被跳过，不选其任意模型；继续寻找有 `model_type=LLM` 模型的 provider

#### Scenario: 配方 failover 含错误类型

- **WHEN** 新写入 AgentConfig 时 `llm_failover` 包含一个 `model_type=IMAGE` 的模型
- **THEN** 返回 400 字段级错误，配方不保存；历史错误数据在运行期被跳过并记录事件
