> **版本治理补充（2026-12-14）**：本文记录既有 Schema 2.0 候选实现及其历史兼容行为，不再作为新正式 Requirement Analysis 1.0 的业务定义。新 1.0 的业务职责以 [Requirement Analysis 1.0 业务流程与领域规格](./Requirement-Analysis-1.0-业务流程与领域规格.md) 为准。不得将本文中的 `2.0` 直接全局替换为 `1.0`；实施前必须区分历史旧 `1.0`、历史 `2.0` 与新正式 `1.0`，并为 Executor、ResultWriter、API、前端及历史快照制定无歧义的契约识别和兼容方案。本文所述既有实现事实继续保留，除非后续实施记录明确更新。

# 需求分析 Prompt V1 → V2 字段迁移与 Schema 契约

- 文档状态：V2 契约实施稿（Schema 版本冻结候选）
- Schema 版本：`2.0`
- JSON Schema：Draft 2020-12
- 适用仓库：`pengfei-site/GameTest-AI`
- 基线分支：`refactor/v2.0.0-architecture`
- 实施分支：`feature/requirement-analysis-v2-contract`
- 架构决策：[ADR-022：需求分析 Prompt V1 → V2 契约、兼容与启用策略](../decisions/ADR-022-需求分析Prompt-V1到V2契约兼容与启用策略.md)
- V1 依据：`legacy-v1/core/requirement_analyzer.py`、`legacy-v1/core/schemas.py`

## 文档职责

本文是需求分析领域规格，负责字段映射、对象结构、枚举、校验和历史数据处理细节。V1/V2 的架构决策、兼容策略、跨层数据保真要求及启用门禁以 [ADR-022](../decisions/ADR-022-需求分析Prompt-V1到V2契约兼容与启用策略.md) 为准；本文件不重复定义架构决策。

## 1. 目标与边界

V1 的核心原则继续有效：原始需求是业务事实来源；禁止把经验推测写成已确认规则；明确规则标记 `confirmed`；歧义或缺失信息标记 `needs_confirmation`；保留原文证据；数值约束不得擅自改写。

V2 将需求分析结果升级为可追溯、可校验、可供测试设计消费的结构化契约。本次实施交付：
1. V1 → V2 字段迁移规范；
2. Pydantic V2 数据模型与跨字段校验；
3. Draft 2020-12 JSON Schema；
4. 证据片段校验器；
5. V2 System Prompt / User Prompt 与变量合同；
6. Executor / ResultWriter 版本分流与二次校验；
7. Question 元数据迁移、持久化、API 和前端只读展示；
8. 自动化契约测试、真实 PostgreSQL 迁移验收及业务链路集成测试。

V1 既有行为保持兼容；V2 仅作为显式指定版本的候选执行路径，尚未注册为默认 Prompt Version 或启用。

## 2. 与现有 V2 后端执行契约的对齐

当前 `RequirementAnalysisTaskExecutor` 的模型响应外层结构为：
- `analysis_result`：结构化分析对象，写入 `requirement_analyses.analysis_result`；
- `questions`：独立问题数组，写入 `requirement_questions`。

因此 V2 沿用这一外层 envelope，而不是把问题全部塞入 `analysis_result`。这保持 PR-04 的分析快照与问题实体边界。

`analysis_schema_version` 已存在于分析记录中；V2 使用值 `2.0`。Executor 按该版本选择 V2 System Prompt、User Prompt 和严格解析器；完整 System Prompt 正文及版本号与 User Prompt、变量 Schema、输出 Schema 一并冻结到 AITask execution_snapshot，Worker 只使用任务快照。ResultWriter 在持久化前再次执行 V2 Schema 与原文证据校验。Question 元数据通过 0017 migration、ORM、Service、API 和前端只读展示完整保真，不能静默丢弃 `question_type`、`related_rule_ids`、`impact`、`suggested_resolution`。

## 3. V1 → V2 顶层字段迁移表

| V1 字段 | V1 类型 | V2 位置 | V2 类型 | 策略 |
|---|---|---|---|---|
| `module` | string | `analysis_result.module` | string | 保留 |
| `summary` | string | `analysis_result.summary` | string | 保留 |
| `business_rules` | object[] | `analysis_result.business_rules` | object[] | 保留并维持证据/状态 |
| `preconditions` | string[] | `analysis_result.preconditions` | object[] | 结构化 |
| `states` | string[] | `analysis_result.states` | object[] | 结构化 |
| `numeric_constraints` | object[] | `analysis_result.numeric_constraints` | object[] | 增加编号、运算符和范围 |
| `exception_cases` | string[] | `analysis_result.exception_cases` | object[] | 结构化 |
| `open_questions` | string[] | `questions` | object[] | 映射至现有独立问题集合 |
| 不存在 | — | `analysis_result.non_functional_requirements` | object[] | 新增 |
| 不存在 | — | `analysis_result.analysis_warnings` | object[] | 新增 |
| 不存在 | — | `analysis_result.design_intents` | object[] | 新增策划设计意图 |
| 不存在 | — | `analysis_result.design_risks` | object[] | 新增策划设计风险 |
| 不存在 | — | 顶层 `questions` | object[] | V2 问题对象 |

## 4. 对象字段迁移表

### 4.1 BusinessRule

| 字段 | 类型 | 规则 |
|---|---|---|
| `rule_id` | string | `R001` 起，单次分析内唯一 |
| `rule_text` | string | 非空规则描述 |
| `source_text` | string | 必须来自原始需求 |
| `status` | enum | `confirmed` / `needs_confirmation` |

V1 字段全部保留；编号格式规范化为至少三位数字。

### 4.2 Precondition

| 字段 | 类型 | 规则 |
|---|---|---|
| `condition_id` | string | `PC001` 起 |
| `description` | string | 非空前置条件 |
| `source_text` | string | 原始需求证据 |
| `status` | enum | 统一确认状态 |

### 4.3 State

| 字段 | 类型 | 规则 |
|---|---|---|
| `state_id` | string | `S001` 起 |
| `state_name` | string | 非空状态名称 |
| `description` | string | 状态含义 |
| `source_text` | string | 原始需求证据 |
| `status` | enum | 统一确认状态 |

### 4.4 NumericConstraint

| 字段 | 类型 | 规则 |
|---|---|---|
| `constraint_id` | string | `NC001` 起 |
| `name` | string | 约束名称 |
| `value` | string / number / range object | 保留原始表达；范围使用对象 |
| `unit` | string | 无单位使用空字符串 |
| `operator` | enum | 比较关系；无法判断时为 `unknown` |
| `description` | string | 说明 |
| `source_text` | string | 原始需求证据 |

运算符：`equal`、`not_equal`、`greater_than`、`greater_than_or_equal`、`less_than`、`less_than_or_equal`、`range`、`unknown`。

当 operator 为 `range` 时，value 必须为：
```json
{
  "min": 10,
  "max": 20,
  "min_inclusive": true,
  "max_inclusive": false
}
```
范围上下界必须为数字，且 min 不得大于 max。非 range 运算符不得使用范围对象。边界是否包含必须显式表达。

### 4.5 ExceptionCase

| 字段 | 类型 | 规则 |
|---|---|---|
| `exception_id` | string | `E001` 起 |
| `description` | string | 非空异常描述 |
| `trigger_condition` | string | 触发条件；未明确时可为空 |
| `expected_behavior` | string | 预期行为；未明确时可为空 |
| `source_text` | string | 原始需求证据 |
| `status` | enum | 统一确认状态 |

若 status 为 `confirmed`，trigger_condition 与 expected_behavior 都必须非空。未明确的异常处理不能被补写成已确认行为。

### 4.6 Question（独立问题集合）

| 字段 | 类型 | 规则 |
|---|---|---|
| `question_id` | string | `Q001` 起 |
| `question_text` | string | 非空问题 |
| `question_type` | enum | ambiguity / missing_information / conflict / unverifiable / dependency |
| `related_rule_ids` | string[] | 只能引用本次分析中存在的 R 编号 |
| `source_text` | string | 引发疑问的原文；没有直接原文时为空字符串 |
| `impact` | enum | high / medium / low / unknown |
| `suggested_resolution` | string | 建议确认方向；没有建议时为空字符串 |

问题继续由现有 `requirement_questions` 独立持久化。迁移 0017 已增加 question_type、related_rule_ids、impact、suggested_resolution；question_id 映射为 question_key，source_text 沿用原字段。

### 4.7 NonFunctionalRequirement

| 字段 | 类型 | 规则 |
|---|---|---|
| `requirement_id` | string | `NFR001` 起 |
| `category` | enum | performance / security / stability / compatibility / usability / scalability / data_consistency / other |
| `description` | string | 非空描述 |
| `acceptance_criteria` | string | 原文明确给出时填写；缺失时为空字符串 |
| `source_text` | string | 原始需求证据 |
| `status` | enum | 统一确认状态 |

不得因为某类非功能需求常见，就自动补充性能、安全或兼容性要求。

### 4.8 DesignIntent

| 字段 | 类型 | 规则 |
|---|---|---|
| `intent_id` | string | `DI001` 起，单次分析内唯一 |
| `description` | string | 非空，描述策划设计意图 |
| `target_player_segments` | string[] | 目标玩家群体；没有明确依据时返回空数组 |
| `intended_outcome` | string | 非空，描述希望实现的效果 |
| `source_text` | string | 必须来自原始需求 |
| `status` | enum | confirmed / needs_confirmation |

设计意图用于表达需求背后的目标和预期，不是测试点，也不能把分析者的行业经验写成策划意图。

### 4.9 DesignRisk

| 字段 | 类型 | 规则 |
|---|---|---|
| `risk_id` | string | `DR001` 起，单次分析内唯一 |
| `category` | enum | progression_value_gap / player_segment_imbalance / numerical_configuration / experience_deviation / rule_interaction / other |
| `description` | string | 非空，描述潜在设计偏差 |
| `trigger_condition` | string | 非空，说明风险触发条件 |
| `affected_player_segments` | string[] | 受影响玩家群体；无依据时为空数组 |
| `potential_impact` | string | 非空，描述潜在影响 |
| `related_intent_ids` | string[] | 只能引用本次分析中存在的 DI 编号 |
| `related_source_ids` | string[] | 只能引用本次分析中存在的业务规则、前置条件、状态、数值约束、异常或非功能需求编号 |
| `source_text` | string | 必须来自原始需求，作为风险分析依据 |
| `status` | enum | confirmed / needs_confirmation |

设计风险是对设计目标、规则、数值配置和玩家体验之间潜在偏差的分析。除非原文明确描述该风险，否则必须标记 `needs_confirmation`。AI 不得在缺少玩家分层、配置或收益数据时虚构群体差异或收益计算。

### 4.10 AnalysisWarning

| 字段 | 类型 | 规则 |
|---|---|---|
| `warning_id` | string | `W001` 起 |
| `category` | enum | contradiction / insufficient_evidence / unsupported_assumption / incomplete_rule / other |
| `description` | string | 非空风险说明 |
| `related_ids` | string[] | 引用本次输出中存在的对象编号 |
| `source_text` | string | 相关原文；没有直接原文时为空字符串 |
| `severity` | enum | high / medium / low |

`questions` 用于向需求责任人提问；`analysis_warnings` 仅用于标记分析过程或分析产物的质量风险；`design_risks` 用于记录策划设计层面的潜在风险。三者不可混用。

## 5. 通用数据规则

1. 所有模型禁止额外字段（`extra=forbid`），并启用严格类型校验。
2. 所有集合字段必须显式出现；没有数据时返回空数组，不省略字段或返回 null。
3. 同类对象编号在单次分析中唯一。
4. 所有业务事实对象、设计意图和设计风险都必须带非空 source_text。
5. 问题和警告的 source_text 可以为空字符串，但不得伪造引用。
6. confirmed 表示原始需求明确支持；逻辑推导、经验推测、缺少依据的内容只能 needs_confirmation 或形成 question/warning。
7. `related_rule_ids` 必须指向本次输出中真实存在的业务规则；design_risks 的 related_intent_ids / related_source_ids 必须指向本次输出中存在的对象；warning.related_ids 必须指向本次输出中存在的对象。
8. 数值范围上下界由 Pydantic 校验顺序；JSON Schema 负责描述结构和 operator/value 组合。
9. 原始需求文本作为证据校验输入，不进入模型输出 JSON。

## 6. 证据校验

`validate_requirement_analysis_v2_evidence(payload, requirement_text)` 对所有事实对象、设计意图和设计风险的 source_text 执行原文包含校验。比较前仅将连续空白折叠为一个空格，以容忍换行和缩进差异；不改写证据内容、不做语义相似度匹配。

因此：
- 引用不存在于原始需求中的句子会失败；
- 不能通过 Pydantic 字段类型校验来证明业务事实真实；
- 证据校验不能替代人工确认，也不能证明 AI 没有遗漏需求。

## 7. V1 历史数据迁移

| 历史数据情况 | 处理策略 |
|---|---|
| V1 结果 + 原始需求文本仍在 | 使用 V2 Prompt 对原文重新分析；V1 仅作为对照 |
| 仅有 V1 结构化结果，无原文 | 保留 V1 Schema 和版本标识，不伪造 source_text |
| V1 字符串数组有原文可追溯 | 可以作为迁移参考，但正式 V2 结果仍应通过 V2 分析及证据校验 |
| V1 结果缺少依据 | 不得自动提升为 confirmed |
| 历史 V1 分析需要展示 | 按 analysis_schema_version 选择对应版本解析 |

禁止对所有历史 JSON 执行无差别字段改写。数据库已有 `analysis_schema_version`，用于区分不同契约版本。

## 8. 版本与兼容性

- 当前 V1 执行链路保持不变。
- V2 契约版本为 `2.0`，记录在 RequirementAnalysis.analysis_schema_version。
- V2 不修改 PR-04 文档版本、澄清 revision、追加式事件和问题隔离语义。
- V2 的 Executor 响应解析、ResultWriter、问题元数据持久化和前端/API 读取已完成 G3 集成验收；V2 默认激活仍须等待真实样本与模型质量验收及明确发布确认。
- V2 Schema 与 Pydantic 模型必须通过测试保证字段集合、必需字段及关键条件一致；测试不做完整文本字节比较，以避免 Pydantic 锁定版本变化带来无关元数据差异。JSON Schema 由模型生成并添加跨字段条件约束。

## 9. Prompt V2 文本与变量契约

System Prompt、User Prompt、变量 Schema 和启用前置条件见 [需求分析 Prompt V2 正式文本与变量契约](./需求分析Prompt-V2文本与变量契约.md)。该 Prompt 当前仅作为版本化候选资产，不替换现有数据库 Prompt。

## 10. 验收标准

- [x] V2 payload 严格通过 Pydantic 校验。
- [x] 顶层和嵌套对象均拒绝额外字段。
- [x] 必需集合字段缺失时失败；空数组合法。
- [x] 编号格式、集合内唯一性和引用完整性通过测试。
- [x] range 运算符与范围对象一致，min <= max。
- [x] confirmed 异常必须有触发条件和预期行为。
- [x] 设计意图、设计风险具有独立编号和严格字段结构。
- [x] 设计风险只能引用真实存在的设计意图和需求事实来源。
- [x] 设计意图与设计风险均执行原文证据校验。
- [x] 原文证据校验拒绝虚构 source_text。
- [x] 提交的 JSON Schema 与 Pydantic 导出结果一致。
- [x] 现有 V1 执行、PR-04 API 和数据库行为不受影响。
- [x] V2 Executor / ResultWriter / Question 元数据 / API / 前端集成链路通过 G3 验收。

## 11. 后续实施顺序

1. 契约、Pydantic、JSON Schema 和 Prompt 资产（已完成）。
2. Executor / ResultWriter / Question 元数据 / API / 前端集成（G3 已通过）。
3. 0017 PostgreSQL 升级、历史数据兼容、降级及再次升级（G2 已通过）。
4. 取得真实游戏策划需求原文及对应 V1 输出，验证 V2 结构可表达性并完成同样本对比（待 G4）。
5. 使用经批准的真实模型配置完成 V2 调用、证据和输出质量验收（待 G4）。
6. 根据 G4 结果评估是否提出 Prompt Version 注册/启用方案；必须另行获得明确发布确认。

## Executor / ResultWriter 阶段补充约束

V2 运行链路已按 analysis_schema_version 分流并通过 G3 集成验收：

- 1.0 继续执行现有 V1 解析和持久化兼容逻辑。
- 2.0 必须通过 V2 Pydantic 严格模型和原文证据校验；未知版本直接拒绝。
- V2 问题的 question_id 在当前关系模型中映射为 question_key；其余问题字段均保真持久化/读取：question_text、question_type、related_rule_ids、source_text、impact、suggested_resolution。
- 创建 V2 AITask 时，完整 System Prompt 正文和 system_prompt_version 与 User Prompt、变量 Schema、输出 Schema 一并冻结在 execution_snapshot；Worker 只使用快照，不回退读取当前代码常量。
- 数据库迁移 0017_requirement_question_v2 为旧记录保留兼容默认值，不批量重写历史分析 JSON。
- 创建 V2 异步任务时，Prompt Version 的用户模板、变量 Schema 和输出 JSON Schema 必须与 V2 契约一致；否则返回契约不匹配错误。
- ResultWriter 是第二道校验边界，不能只依赖 Executor 的模型响应校验。

本阶段仍不是 V2 发布启用：V1 仍为默认版本；尚未注册/激活 V2 Prompt Version。G1 静态审查、G2 真实 PostgreSQL 迁移验收和 G3 合同/业务链路集成验收均已通过；Backend CI、Frontend CI、PostgreSQL Role Isolation、Staging Compose 和 Shell Script Line Endings 均已成功。真实样本对比、真实模型验收及发布确认仍是后续门禁；澄清事件编辑交互不属于本次只读展示交付。详细决策以 ADR-022（../decisions/ADR-022-需求分析Prompt-V1到V2契约兼容与启用策略.md）为准。
