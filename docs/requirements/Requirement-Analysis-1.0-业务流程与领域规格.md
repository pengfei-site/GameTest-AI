# Requirement Analysis 1.0 业务流程与领域规格

- 文档状态：业务流程与 Schema 设计基线（字段细节仍有待补齐）
- 目标业务契约：Requirement Analysis 1.0
- 适用范围：需求导入、需求分析、人工修订保存，以及向测试点分析提供输入
- 上位依据：[GameTest-AI 用例生产业务流程与环节定义](../architecture/GameTest-AI用例生产业务流程与环节定义.md)
- 相关架构决策：[ADR-019](../decisions/ADR-019-PR04需求分析与澄清并发模型.md)、[ADR-022](../decisions/ADR-022-需求分析业务契约版本治理与历史兼容策略.md)
- 说明：本文冻结业务职责和领域语义。数据库可空字段、API DTO、Service 创建路径、任务快照及 Executor / ResultWriter 身份门禁已完成第一轮接入；新正式契约仍处于 fail-closed 状态，专属 Schema / Validator / Prompt 与完整端到端验收未完成；本文不授权启用 Prompt。

## 1. 目标与定位

Requirement Analysis 是用例生产链路中的第一个核心 AI 分析环节。它把本次需求原文、允许使用的项目背景和已确认的澄清信息，整理为一份结构化、可追溯、可人工修订的需求分析结果，供后续测试点分析使用。

第一版核心 AI 链路：

`需求输入 → 需求分析 → 测试点分析 → 测试用例生成`

Requirement Analysis 1.0 不包含独立策划目的/意图分析，也不分析目标玩家收益。仅保留有需求证据支持的设计风险识别。

Requirement Analysis 1.0 是第一次正式定义的完整业务契约。版本号描述业务输出契约，不表示历史上代码曾使用过相同数字的结构就是本契约。

## 2. 业务流程

```mermaid
flowchart TD
    A[需求原文与允许使用的项目背景] --> B[需求理解与事实提取]
    B --> C[业务规则、状态、数值与异常分析]
    C --> D[证据、不确定性、问题与警告整理]
    D --> E[基于证据的设计风险识别]
    E --> F[统一需求分析结果]
    F --> G[人工查看与按需修订]
    G --> H[保存并持久化]
    H --> I[测试点分析]
```

以上均属于同一个需求分析任务。策划目的分析、玩家群体分层分析和玩家收益比较不属于 Requirement Analysis 1.0 的职责。

## 3. 输入边界

### 3.1 必要输入

- 本次需求原文及其文档版本。
- 需求附件、原文引用资料及其来源信息。
- 本次任务允许使用的项目背景、术语和已发布项目策略投影。
- 已确认的需求补充说明和澄清答复。

### 3.2 设计风险分析边界

设计风险仅在需求文本或本次分析允许使用的项目资料提供依据时识别。可使用规则交互、数值约束、状态转换、异常行为等证据说明潜在风险。

不要求提供玩家分层、玩家配置或收益比较数据；不得自行创造此类分析维度或据此推导风险。证据不足时可提出问题或警告；风险等级无法判断时使用 `undetermined`，并说明缺失信息。

## 4. 内部分析职责

### 4.1 需求理解
提取需求目标、功能对象、参与角色、触发条件、业务流程、范围和排除项；不将行业惯例提升为需求事实。

### 4.2 业务规则与边界分析
提取业务规则、前置条件、状态、状态转换、数值约束、异常情况和明确的非功能要求。

### 4.3 证据与确认状态分析
区分需求原文、项目背景、分析推断和缺失证据。业务对象使用 `confirmed` 或 `needs_confirmation`；证据不足或推断不得伪装为已确认事实。

### 4.4 问题与分析警告
将需要责任人回答的事项放入独立 `questions`；将证据不足、歧义、冲突或不完整等分析质量提示放入 `analysis_warnings`。二者不互相替代。

### 4.5 设计风险识别
仅识别有证据支持的规则漏洞、数值约束问题、状态/规则交互风险、异常收益或边界遗漏等风险。不得进行策划目的分析、目标玩家分层或玩家收益比较。风险等级必须有 Evidence 支持；无法判断时使用 `undetermined`。

### 4.6 人工查看、修订与保存
用户可查看、修改、补充或删除分析内容。保存成功即持久化并可供测试点分析使用；不增加独立审批节点。

## 5. 设计风险边界

AI 只识别并解释有依据的潜在风险，不替策划决定设计是否错误，也不负责策划目的或玩家收益评估。

每项风险应在可获得证据范围内说明风险描述、触发条件、潜在影响、风险等级和 Evidence。风险等级限定为 `low`、`medium`、`high`、`critical`、`undetermined`。每个等级都必须有 Evidence 支持；`undetermined` 必须说明缺失信息及无法判断的原因。

风险可以是待确认的分析判断；不得把风险自动等同于已确认需求事实、缺陷或必须修复事项。测试点分析依据来源、确认状态和测试范围决定是否转化为验证目标。

## 6. Requirement Analysis 1.0 顶层 Schema 与对象范围

模型输出顶层结构固定为：

```json
{
  "schema_version": "1.0",
  "analysis_result": {
    "module": "...",
    "summary": "...",
    "business_rules": [],
    "preconditions": [],
    "states": [],
    "state_transitions": [],
    "numeric_constraints": [],
    "exception_cases": [],
    "non_functional_requirements": [],
    "design_risks": [],
    "analysis_warnings": []
  },
  "questions": []
}
```

顶层字段为 `schema_version`、`analysis_result`、`questions`。`analysis_result` 包含 `module`、`summary` 和九类业务对象数组。所有顶层数组必须出现，允许为空数组，不允许为 null。

本契约明确不包含 `design_intents`、`target_players`、`player_value_analysis`，也不承担策划目的分析或玩家收益比较。上述字段仍可能存在于历史 V2 契约中，不得因此修改历史 V2 数据或代码。

九类业务对象采用公共字段设计：对象 ID、`status`、`evidence`、`related_refs)，再加各自专属字段。Question 使用 `question_id`、`question_text`、`question_type`、`related_refs`、`impact`、`suggested_resolution`、`evidence`；Warning 使用 `warning_id`、`category`、`description`、`related_refs`、`severity`。专属字段细节仍以本规格后续冻结内容和最终 Schema 评审为准。

### 6.1 八类业务对象 ID 规则

Requirement Analysis 1.0 独立定义八类业务对象的 ID 字段名与格式，不继承历史 V2 或其他旧契约中的字段名、前缀或编号规则。

| 业务对象数组 | ID 字段名 | 格式示例 | 正则规则 |
|---|---|---|---|
| `business_rules` | `business_rule_id` | `BR001`、`BR002` | `^BR[0-9]{3,}# Requirement Analysis 1.0 业务流程与领域规格

- 文档状态：业务流程与 Schema 设计基线（字段细节仍有待补齐）
- 目标业务契约：Requirement Analysis 1.0
- 适用范围：需求导入、需求分析、人工修订保存，以及向测试点分析提供输入
- 上位依据：[GameTest-AI 用例生产业务流程与环节定义](../architecture/GameTest-AI用例生产业务流程与环节定义.md)
- 相关架构决策：[ADR-019](../decisions/ADR-019-PR04需求分析与澄清并发模型.md)、[ADR-022](../decisions/ADR-022-需求分析业务契约版本治理与历史兼容策略.md)
- 说明：本文冻结业务职责和领域语义。数据库可空字段、API DTO、Service 创建路径、任务快照及 Executor / ResultWriter 身份门禁已完成第一轮接入；新正式契约仍处于 fail-closed 状态，专属 Schema / Validator / Prompt 与完整端到端验收未完成；本文不授权启用 Prompt。

## 1. 目标与定位

Requirement Analysis 是用例生产链路中的第一个核心 AI 分析环节。它把本次需求原文、允许使用的项目背景和已确认的澄清信息，整理为一份结构化、可追溯、可人工修订的需求分析结果，供后续测试点分析使用。

第一版核心 AI 链路：

`需求输入 → 需求分析 → 测试点分析 → 测试用例生成`

Requirement Analysis 1.0 不包含独立策划目的/意图分析，也不分析目标玩家收益。仅保留有需求证据支持的设计风险识别。

Requirement Analysis 1.0 是第一次正式定义的完整业务契约。版本号描述业务输出契约，不表示历史上代码曾使用过相同数字的结构就是本契约。

## 2. 业务流程

```mermaid
flowchart TD
    A[需求原文与允许使用的项目背景] --> B[需求理解与事实提取]
    B --> C[业务规则、状态、数值与异常分析]
    C --> D[证据、不确定性、问题与警告整理]
    D --> E[基于证据的设计风险识别]
    E --> F[统一需求分析结果]
    F --> G[人工查看与按需修订]
    G --> H[保存并持久化]
    H --> I[测试点分析]
```

以上均属于同一个需求分析任务。策划目的分析、玩家群体分层分析和玩家收益比较不属于 Requirement Analysis 1.0 的职责。

## 3. 输入边界

### 3.1 必要输入

- 本次需求原文及其文档版本。
- 需求附件、原文引用资料及其来源信息。
- 本次任务允许使用的项目背景、术语和已发布项目策略投影。
- 已确认的需求补充说明和澄清答复。

### 3.2 设计风险分析边界

设计风险仅在需求文本或本次分析允许使用的项目资料提供依据时识别。可使用规则交互、数值约束、状态转换、异常行为等证据说明潜在风险。

不要求提供玩家分层、玩家配置或收益比较数据；不得自行创造此类分析维度或据此推导风险。证据不足时可提出问题或警告；风险等级无法判断时使用 `undetermined`，并说明缺失信息。

## 4. 内部分析职责

### 4.1 需求理解
提取需求目标、功能对象、参与角色、触发条件、业务流程、范围和排除项；不将行业惯例提升为需求事实。

### 4.2 业务规则与边界分析
提取业务规则、前置条件、状态、状态转换、数值约束、异常情况和明确的非功能要求。

### 4.3 证据与确认状态分析
区分需求原文、项目背景、分析推断和缺失证据。业务对象使用 `confirmed` 或 `needs_confirmation`；证据不足或推断不得伪装为已确认事实。

### 4.4 问题与分析警告
将需要责任人回答的事项放入独立 `questions`；将证据不足、歧义、冲突或不完整等分析质量提示放入 `analysis_warnings`。二者不互相替代。

### 4.5 设计风险识别
仅识别有证据支持的规则漏洞、数值约束问题、状态/规则交互风险、异常收益或边界遗漏等风险。不得进行策划目的分析、目标玩家分层或玩家收益比较。风险等级必须有 Evidence 支持；无法判断时使用 `undetermined`。

### 4.6 人工查看、修订与保存
用户可查看、修改、补充或删除分析内容。保存成功即持久化并可供测试点分析使用；不增加独立审批节点。

## 5. 设计风险边界

AI 只识别并解释有依据的潜在风险，不替策划决定设计是否错误，也不负责策划目的或玩家收益评估。

每项风险应在可获得证据范围内说明风险描述、触发条件、潜在影响、风险等级和 Evidence。风险等级限定为 `low`、`medium`、`high`、`critical`、`undetermined`。每个等级都必须有 Evidence 支持；`undetermined` 必须说明缺失信息及无法判断的原因。

风险可以是待确认的分析判断；不得把风险自动等同于已确认需求事实、缺陷或必须修复事项。测试点分析依据来源、确认状态和测试范围决定是否转化为验证目标。

## 6. Requirement Analysis 1.0 顶层 Schema 与对象范围

模型输出顶层结构固定为：

```json
{
  "schema_version": "1.0",
  "analysis_result": {
    "module": "...",
    "summary": "...",
    "business_rules": [],
    "preconditions": [],
    "states": [],
    "state_transitions": [],
    "numeric_constraints": [],
    "exception_cases": [],
    "non_functional_requirements": [],
    "design_risks": [],
    "analysis_warnings": []
  },
  "questions": []
}
```

顶层字段为 `schema_version`、`analysis_result`、`questions`。`analysis_result` 包含 `module`、`summary` 和九类业务对象数组。所有顶层数组必须出现，允许为空数组，不允许为 null。

本契约明确不包含 `design_intents`、`target_players`、`player_value_analysis`，也不承担策划目的分析或玩家收益比较。上述字段仍可能存在于历史 V2 契约中，不得因此修改历史 V2 数据或代码。

九类业务对象采用公共字段设计：对象 ID、`status`、`evidence`、`related_refs)，再加各自专属字段。Question 使用 `question_id`、`question_text`、`question_type`、`related_refs`、`impact`、`suggested_resolution`、`evidence`；Warning 使用 `warning_id`、`category`、`description`、`related_refs`、`severity`。专属字段细节仍以本规格后续冻结内容和最终 Schema 评审为准。

 |
| `preconditions` | `precondition_id` | `PRE001`、`PRE002` | `^PRE[0-9]{3,}# Requirement Analysis 1.0 业务流程与领域规格

- 文档状态：业务流程与 Schema 设计基线（字段细节仍有待补齐）
- 目标业务契约：Requirement Analysis 1.0
- 适用范围：需求导入、需求分析、人工修订保存，以及向测试点分析提供输入
- 上位依据：[GameTest-AI 用例生产业务流程与环节定义](../architecture/GameTest-AI用例生产业务流程与环节定义.md)
- 相关架构决策：[ADR-019](../decisions/ADR-019-PR04需求分析与澄清并发模型.md)、[ADR-022](../decisions/ADR-022-需求分析业务契约版本治理与历史兼容策略.md)
- 说明：本文冻结业务职责和领域语义。数据库可空字段、API DTO、Service 创建路径、任务快照及 Executor / ResultWriter 身份门禁已完成第一轮接入；新正式契约仍处于 fail-closed 状态，专属 Schema / Validator / Prompt 与完整端到端验收未完成；本文不授权启用 Prompt。

## 1. 目标与定位

Requirement Analysis 是用例生产链路中的第一个核心 AI 分析环节。它把本次需求原文、允许使用的项目背景和已确认的澄清信息，整理为一份结构化、可追溯、可人工修订的需求分析结果，供后续测试点分析使用。

第一版核心 AI 链路：

`需求输入 → 需求分析 → 测试点分析 → 测试用例生成`

Requirement Analysis 1.0 不包含独立策划目的/意图分析，也不分析目标玩家收益。仅保留有需求证据支持的设计风险识别。

Requirement Analysis 1.0 是第一次正式定义的完整业务契约。版本号描述业务输出契约，不表示历史上代码曾使用过相同数字的结构就是本契约。

## 2. 业务流程

```mermaid
flowchart TD
    A[需求原文与允许使用的项目背景] --> B[需求理解与事实提取]
    B --> C[业务规则、状态、数值与异常分析]
    C --> D[证据、不确定性、问题与警告整理]
    D --> E[基于证据的设计风险识别]
    E --> F[统一需求分析结果]
    F --> G[人工查看与按需修订]
    G --> H[保存并持久化]
    H --> I[测试点分析]
```

以上均属于同一个需求分析任务。策划目的分析、玩家群体分层分析和玩家收益比较不属于 Requirement Analysis 1.0 的职责。

## 3. 输入边界

### 3.1 必要输入

- 本次需求原文及其文档版本。
- 需求附件、原文引用资料及其来源信息。
- 本次任务允许使用的项目背景、术语和已发布项目策略投影。
- 已确认的需求补充说明和澄清答复。

### 3.2 设计风险分析边界

设计风险仅在需求文本或本次分析允许使用的项目资料提供依据时识别。可使用规则交互、数值约束、状态转换、异常行为等证据说明潜在风险。

不要求提供玩家分层、玩家配置或收益比较数据；不得自行创造此类分析维度或据此推导风险。证据不足时可提出问题或警告；风险等级无法判断时使用 `undetermined`，并说明缺失信息。

## 4. 内部分析职责

### 4.1 需求理解
提取需求目标、功能对象、参与角色、触发条件、业务流程、范围和排除项；不将行业惯例提升为需求事实。

### 4.2 业务规则与边界分析
提取业务规则、前置条件、状态、状态转换、数值约束、异常情况和明确的非功能要求。

### 4.3 证据与确认状态分析
区分需求原文、项目背景、分析推断和缺失证据。业务对象使用 `confirmed` 或 `needs_confirmation`；证据不足或推断不得伪装为已确认事实。

### 4.4 问题与分析警告
将需要责任人回答的事项放入独立 `questions`；将证据不足、歧义、冲突或不完整等分析质量提示放入 `analysis_warnings`。二者不互相替代。

### 4.5 设计风险识别
仅识别有证据支持的规则漏洞、数值约束问题、状态/规则交互风险、异常收益或边界遗漏等风险。不得进行策划目的分析、目标玩家分层或玩家收益比较。风险等级必须有 Evidence 支持；无法判断时使用 `undetermined`。

### 4.6 人工查看、修订与保存
用户可查看、修改、补充或删除分析内容。保存成功即持久化并可供测试点分析使用；不增加独立审批节点。

## 5. 设计风险边界

AI 只识别并解释有依据的潜在风险，不替策划决定设计是否错误，也不负责策划目的或玩家收益评估。

每项风险应在可获得证据范围内说明风险描述、触发条件、潜在影响、风险等级和 Evidence。风险等级限定为 `low`、`medium`、`high`、`critical`、`undetermined`。每个等级都必须有 Evidence 支持；`undetermined` 必须说明缺失信息及无法判断的原因。

风险可以是待确认的分析判断；不得把风险自动等同于已确认需求事实、缺陷或必须修复事项。测试点分析依据来源、确认状态和测试范围决定是否转化为验证目标。

## 6. Requirement Analysis 1.0 顶层 Schema 与对象范围

模型输出顶层结构固定为：

```json
{
  "schema_version": "1.0",
  "analysis_result": {
    "module": "...",
    "summary": "...",
    "business_rules": [],
    "preconditions": [],
    "states": [],
    "state_transitions": [],
    "numeric_constraints": [],
    "exception_cases": [],
    "non_functional_requirements": [],
    "design_risks": [],
    "analysis_warnings": []
  },
  "questions": []
}
```

顶层字段为 `schema_version`、`analysis_result`、`questions`。`analysis_result` 包含 `module`、`summary` 和九类业务对象数组。所有顶层数组必须出现，允许为空数组，不允许为 null。

本契约明确不包含 `design_intents`、`target_players`、`player_value_analysis`，也不承担策划目的分析或玩家收益比较。上述字段仍可能存在于历史 V2 契约中，不得因此修改历史 V2 数据或代码。

九类业务对象采用公共字段设计：对象 ID、`status`、`evidence`、`related_refs)，再加各自专属字段。Question 使用 `question_id`、`question_text`、`question_type`、`related_refs`、`impact`、`suggested_resolution`、`evidence`；Warning 使用 `warning_id`、`category`、`description`、`related_refs`、`severity`。专属字段细节仍以本规格后续冻结内容和最终 Schema 评审为准。

 |
| `states` | `state_id` | `ST001`、`ST002` | `^ST[0-9]{3,}# Requirement Analysis 1.0 业务流程与领域规格

- 文档状态：业务流程与 Schema 设计基线（字段细节仍有待补齐）
- 目标业务契约：Requirement Analysis 1.0
- 适用范围：需求导入、需求分析、人工修订保存，以及向测试点分析提供输入
- 上位依据：[GameTest-AI 用例生产业务流程与环节定义](../architecture/GameTest-AI用例生产业务流程与环节定义.md)
- 相关架构决策：[ADR-019](../decisions/ADR-019-PR04需求分析与澄清并发模型.md)、[ADR-022](../decisions/ADR-022-需求分析业务契约版本治理与历史兼容策略.md)
- 说明：本文冻结业务职责和领域语义。数据库可空字段、API DTO、Service 创建路径、任务快照及 Executor / ResultWriter 身份门禁已完成第一轮接入；新正式契约仍处于 fail-closed 状态，专属 Schema / Validator / Prompt 与完整端到端验收未完成；本文不授权启用 Prompt。

## 1. 目标与定位

Requirement Analysis 是用例生产链路中的第一个核心 AI 分析环节。它把本次需求原文、允许使用的项目背景和已确认的澄清信息，整理为一份结构化、可追溯、可人工修订的需求分析结果，供后续测试点分析使用。

第一版核心 AI 链路：

`需求输入 → 需求分析 → 测试点分析 → 测试用例生成`

Requirement Analysis 1.0 不包含独立策划目的/意图分析，也不分析目标玩家收益。仅保留有需求证据支持的设计风险识别。

Requirement Analysis 1.0 是第一次正式定义的完整业务契约。版本号描述业务输出契约，不表示历史上代码曾使用过相同数字的结构就是本契约。

## 2. 业务流程

```mermaid
flowchart TD
    A[需求原文与允许使用的项目背景] --> B[需求理解与事实提取]
    B --> C[业务规则、状态、数值与异常分析]
    C --> D[证据、不确定性、问题与警告整理]
    D --> E[基于证据的设计风险识别]
    E --> F[统一需求分析结果]
    F --> G[人工查看与按需修订]
    G --> H[保存并持久化]
    H --> I[测试点分析]
```

以上均属于同一个需求分析任务。策划目的分析、玩家群体分层分析和玩家收益比较不属于 Requirement Analysis 1.0 的职责。

## 3. 输入边界

### 3.1 必要输入

- 本次需求原文及其文档版本。
- 需求附件、原文引用资料及其来源信息。
- 本次任务允许使用的项目背景、术语和已发布项目策略投影。
- 已确认的需求补充说明和澄清答复。

### 3.2 设计风险分析边界

设计风险仅在需求文本或本次分析允许使用的项目资料提供依据时识别。可使用规则交互、数值约束、状态转换、异常行为等证据说明潜在风险。

不要求提供玩家分层、玩家配置或收益比较数据；不得自行创造此类分析维度或据此推导风险。证据不足时可提出问题或警告；风险等级无法判断时使用 `undetermined`，并说明缺失信息。

## 4. 内部分析职责

### 4.1 需求理解
提取需求目标、功能对象、参与角色、触发条件、业务流程、范围和排除项；不将行业惯例提升为需求事实。

### 4.2 业务规则与边界分析
提取业务规则、前置条件、状态、状态转换、数值约束、异常情况和明确的非功能要求。

### 4.3 证据与确认状态分析
区分需求原文、项目背景、分析推断和缺失证据。业务对象使用 `confirmed` 或 `needs_confirmation`；证据不足或推断不得伪装为已确认事实。

### 4.4 问题与分析警告
将需要责任人回答的事项放入独立 `questions`；将证据不足、歧义、冲突或不完整等分析质量提示放入 `analysis_warnings`。二者不互相替代。

### 4.5 设计风险识别
仅识别有证据支持的规则漏洞、数值约束问题、状态/规则交互风险、异常收益或边界遗漏等风险。不得进行策划目的分析、目标玩家分层或玩家收益比较。风险等级必须有 Evidence 支持；无法判断时使用 `undetermined`。

### 4.6 人工查看、修订与保存
用户可查看、修改、补充或删除分析内容。保存成功即持久化并可供测试点分析使用；不增加独立审批节点。

## 5. 设计风险边界

AI 只识别并解释有依据的潜在风险，不替策划决定设计是否错误，也不负责策划目的或玩家收益评估。

每项风险应在可获得证据范围内说明风险描述、触发条件、潜在影响、风险等级和 Evidence。风险等级限定为 `low`、`medium`、`high`、`critical`、`undetermined`。每个等级都必须有 Evidence 支持；`undetermined` 必须说明缺失信息及无法判断的原因。

风险可以是待确认的分析判断；不得把风险自动等同于已确认需求事实、缺陷或必须修复事项。测试点分析依据来源、确认状态和测试范围决定是否转化为验证目标。

## 6. Requirement Analysis 1.0 顶层 Schema 与对象范围

模型输出顶层结构固定为：

```json
{
  "schema_version": "1.0",
  "analysis_result": {
    "module": "...",
    "summary": "...",
    "business_rules": [],
    "preconditions": [],
    "states": [],
    "state_transitions": [],
    "numeric_constraints": [],
    "exception_cases": [],
    "non_functional_requirements": [],
    "design_risks": [],
    "analysis_warnings": []
  },
  "questions": []
}
```

顶层字段为 `schema_version`、`analysis_result`、`questions`。`analysis_result` 包含 `module`、`summary` 和九类业务对象数组。所有顶层数组必须出现，允许为空数组，不允许为 null。

本契约明确不包含 `design_intents`、`target_players`、`player_value_analysis`，也不承担策划目的分析或玩家收益比较。上述字段仍可能存在于历史 V2 契约中，不得因此修改历史 V2 数据或代码。

九类业务对象采用公共字段设计：对象 ID、`status`、`evidence`、`related_refs)，再加各自专属字段。Question 使用 `question_id`、`question_text`、`question_type`、`related_refs`、`impact`、`suggested_resolution`、`evidence`；Warning 使用 `warning_id`、`category`、`description`、`related_refs`、`severity`。专属字段细节仍以本规格后续冻结内容和最终 Schema 评审为准。

 |
| `state_transitions` | `transition_id` | `TR001`、`TR002` | `^TR[0-9]{3,}# Requirement Analysis 1.0 业务流程与领域规格

- 文档状态：业务流程与 Schema 设计基线（字段细节仍有待补齐）
- 目标业务契约：Requirement Analysis 1.0
- 适用范围：需求导入、需求分析、人工修订保存，以及向测试点分析提供输入
- 上位依据：[GameTest-AI 用例生产业务流程与环节定义](../architecture/GameTest-AI用例生产业务流程与环节定义.md)
- 相关架构决策：[ADR-019](../decisions/ADR-019-PR04需求分析与澄清并发模型.md)、[ADR-022](../decisions/ADR-022-需求分析业务契约版本治理与历史兼容策略.md)
- 说明：本文冻结业务职责和领域语义。数据库可空字段、API DTO、Service 创建路径、任务快照及 Executor / ResultWriter 身份门禁已完成第一轮接入；新正式契约仍处于 fail-closed 状态，专属 Schema / Validator / Prompt 与完整端到端验收未完成；本文不授权启用 Prompt。

## 1. 目标与定位

Requirement Analysis 是用例生产链路中的第一个核心 AI 分析环节。它把本次需求原文、允许使用的项目背景和已确认的澄清信息，整理为一份结构化、可追溯、可人工修订的需求分析结果，供后续测试点分析使用。

第一版核心 AI 链路：

`需求输入 → 需求分析 → 测试点分析 → 测试用例生成`

Requirement Analysis 1.0 不包含独立策划目的/意图分析，也不分析目标玩家收益。仅保留有需求证据支持的设计风险识别。

Requirement Analysis 1.0 是第一次正式定义的完整业务契约。版本号描述业务输出契约，不表示历史上代码曾使用过相同数字的结构就是本契约。

## 2. 业务流程

```mermaid
flowchart TD
    A[需求原文与允许使用的项目背景] --> B[需求理解与事实提取]
    B --> C[业务规则、状态、数值与异常分析]
    C --> D[证据、不确定性、问题与警告整理]
    D --> E[基于证据的设计风险识别]
    E --> F[统一需求分析结果]
    F --> G[人工查看与按需修订]
    G --> H[保存并持久化]
    H --> I[测试点分析]
```

以上均属于同一个需求分析任务。策划目的分析、玩家群体分层分析和玩家收益比较不属于 Requirement Analysis 1.0 的职责。

## 3. 输入边界

### 3.1 必要输入

- 本次需求原文及其文档版本。
- 需求附件、原文引用资料及其来源信息。
- 本次任务允许使用的项目背景、术语和已发布项目策略投影。
- 已确认的需求补充说明和澄清答复。

### 3.2 设计风险分析边界

设计风险仅在需求文本或本次分析允许使用的项目资料提供依据时识别。可使用规则交互、数值约束、状态转换、异常行为等证据说明潜在风险。

不要求提供玩家分层、玩家配置或收益比较数据；不得自行创造此类分析维度或据此推导风险。证据不足时可提出问题或警告；风险等级无法判断时使用 `undetermined`，并说明缺失信息。

## 4. 内部分析职责

### 4.1 需求理解
提取需求目标、功能对象、参与角色、触发条件、业务流程、范围和排除项；不将行业惯例提升为需求事实。

### 4.2 业务规则与边界分析
提取业务规则、前置条件、状态、状态转换、数值约束、异常情况和明确的非功能要求。

### 4.3 证据与确认状态分析
区分需求原文、项目背景、分析推断和缺失证据。业务对象使用 `confirmed` 或 `needs_confirmation`；证据不足或推断不得伪装为已确认事实。

### 4.4 问题与分析警告
将需要责任人回答的事项放入独立 `questions`；将证据不足、歧义、冲突或不完整等分析质量提示放入 `analysis_warnings`。二者不互相替代。

### 4.5 设计风险识别
仅识别有证据支持的规则漏洞、数值约束问题、状态/规则交互风险、异常收益或边界遗漏等风险。不得进行策划目的分析、目标玩家分层或玩家收益比较。风险等级必须有 Evidence 支持；无法判断时使用 `undetermined`。

### 4.6 人工查看、修订与保存
用户可查看、修改、补充或删除分析内容。保存成功即持久化并可供测试点分析使用；不增加独立审批节点。

## 5. 设计风险边界

AI 只识别并解释有依据的潜在风险，不替策划决定设计是否错误，也不负责策划目的或玩家收益评估。

每项风险应在可获得证据范围内说明风险描述、触发条件、潜在影响、风险等级和 Evidence。风险等级限定为 `low`、`medium`、`high`、`critical`、`undetermined`。每个等级都必须有 Evidence 支持；`undetermined` 必须说明缺失信息及无法判断的原因。

风险可以是待确认的分析判断；不得把风险自动等同于已确认需求事实、缺陷或必须修复事项。测试点分析依据来源、确认状态和测试范围决定是否转化为验证目标。

## 6. Requirement Analysis 1.0 顶层 Schema 与对象范围

模型输出顶层结构固定为：

```json
{
  "schema_version": "1.0",
  "analysis_result": {
    "module": "...",
    "summary": "...",
    "business_rules": [],
    "preconditions": [],
    "states": [],
    "state_transitions": [],
    "numeric_constraints": [],
    "exception_cases": [],
    "non_functional_requirements": [],
    "design_risks": [],
    "analysis_warnings": []
  },
  "questions": []
}
```

顶层字段为 `schema_version`、`analysis_result`、`questions`。`analysis_result` 包含 `module`、`summary` 和九类业务对象数组。所有顶层数组必须出现，允许为空数组，不允许为 null。

本契约明确不包含 `design_intents`、`target_players`、`player_value_analysis`，也不承担策划目的分析或玩家收益比较。上述字段仍可能存在于历史 V2 契约中，不得因此修改历史 V2 数据或代码。

九类业务对象采用公共字段设计：对象 ID、`status`、`evidence`、`related_refs)，再加各自专属字段。Question 使用 `question_id`、`question_text`、`question_type`、`related_refs`、`impact`、`suggested_resolution`、`evidence`；Warning 使用 `warning_id`、`category`、`description`、`related_refs`、`severity`。专属字段细节仍以本规格后续冻结内容和最终 Schema 评审为准。

 |
| `numeric_constraints` | `numeric_constraint_id` | `NUM001`、`NUM002` | `^NUM[0-9]{3,}# Requirement Analysis 1.0 业务流程与领域规格

- 文档状态：业务流程与 Schema 设计基线（字段细节仍有待补齐）
- 目标业务契约：Requirement Analysis 1.0
- 适用范围：需求导入、需求分析、人工修订保存，以及向测试点分析提供输入
- 上位依据：[GameTest-AI 用例生产业务流程与环节定义](../architecture/GameTest-AI用例生产业务流程与环节定义.md)
- 相关架构决策：[ADR-019](../decisions/ADR-019-PR04需求分析与澄清并发模型.md)、[ADR-022](../decisions/ADR-022-需求分析业务契约版本治理与历史兼容策略.md)
- 说明：本文冻结业务职责和领域语义。数据库可空字段、API DTO、Service 创建路径、任务快照及 Executor / ResultWriter 身份门禁已完成第一轮接入；新正式契约仍处于 fail-closed 状态，专属 Schema / Validator / Prompt 与完整端到端验收未完成；本文不授权启用 Prompt。

## 1. 目标与定位

Requirement Analysis 是用例生产链路中的第一个核心 AI 分析环节。它把本次需求原文、允许使用的项目背景和已确认的澄清信息，整理为一份结构化、可追溯、可人工修订的需求分析结果，供后续测试点分析使用。

第一版核心 AI 链路：

`需求输入 → 需求分析 → 测试点分析 → 测试用例生成`

Requirement Analysis 1.0 不包含独立策划目的/意图分析，也不分析目标玩家收益。仅保留有需求证据支持的设计风险识别。

Requirement Analysis 1.0 是第一次正式定义的完整业务契约。版本号描述业务输出契约，不表示历史上代码曾使用过相同数字的结构就是本契约。

## 2. 业务流程

```mermaid
flowchart TD
    A[需求原文与允许使用的项目背景] --> B[需求理解与事实提取]
    B --> C[业务规则、状态、数值与异常分析]
    C --> D[证据、不确定性、问题与警告整理]
    D --> E[基于证据的设计风险识别]
    E --> F[统一需求分析结果]
    F --> G[人工查看与按需修订]
    G --> H[保存并持久化]
    H --> I[测试点分析]
```

以上均属于同一个需求分析任务。策划目的分析、玩家群体分层分析和玩家收益比较不属于 Requirement Analysis 1.0 的职责。

## 3. 输入边界

### 3.1 必要输入

- 本次需求原文及其文档版本。
- 需求附件、原文引用资料及其来源信息。
- 本次任务允许使用的项目背景、术语和已发布项目策略投影。
- 已确认的需求补充说明和澄清答复。

### 3.2 设计风险分析边界

设计风险仅在需求文本或本次分析允许使用的项目资料提供依据时识别。可使用规则交互、数值约束、状态转换、异常行为等证据说明潜在风险。

不要求提供玩家分层、玩家配置或收益比较数据；不得自行创造此类分析维度或据此推导风险。证据不足时可提出问题或警告；风险等级无法判断时使用 `undetermined`，并说明缺失信息。

## 4. 内部分析职责

### 4.1 需求理解
提取需求目标、功能对象、参与角色、触发条件、业务流程、范围和排除项；不将行业惯例提升为需求事实。

### 4.2 业务规则与边界分析
提取业务规则、前置条件、状态、状态转换、数值约束、异常情况和明确的非功能要求。

### 4.3 证据与确认状态分析
区分需求原文、项目背景、分析推断和缺失证据。业务对象使用 `confirmed` 或 `needs_confirmation`；证据不足或推断不得伪装为已确认事实。

### 4.4 问题与分析警告
将需要责任人回答的事项放入独立 `questions`；将证据不足、歧义、冲突或不完整等分析质量提示放入 `analysis_warnings`。二者不互相替代。

### 4.5 设计风险识别
仅识别有证据支持的规则漏洞、数值约束问题、状态/规则交互风险、异常收益或边界遗漏等风险。不得进行策划目的分析、目标玩家分层或玩家收益比较。风险等级必须有 Evidence 支持；无法判断时使用 `undetermined`。

### 4.6 人工查看、修订与保存
用户可查看、修改、补充或删除分析内容。保存成功即持久化并可供测试点分析使用；不增加独立审批节点。

## 5. 设计风险边界

AI 只识别并解释有依据的潜在风险，不替策划决定设计是否错误，也不负责策划目的或玩家收益评估。

每项风险应在可获得证据范围内说明风险描述、触发条件、潜在影响、风险等级和 Evidence。风险等级限定为 `low`、`medium`、`high`、`critical`、`undetermined`。每个等级都必须有 Evidence 支持；`undetermined` 必须说明缺失信息及无法判断的原因。

风险可以是待确认的分析判断；不得把风险自动等同于已确认需求事实、缺陷或必须修复事项。测试点分析依据来源、确认状态和测试范围决定是否转化为验证目标。

## 6. Requirement Analysis 1.0 顶层 Schema 与对象范围

模型输出顶层结构固定为：

```json
{
  "schema_version": "1.0",
  "analysis_result": {
    "module": "...",
    "summary": "...",
    "business_rules": [],
    "preconditions": [],
    "states": [],
    "state_transitions": [],
    "numeric_constraints": [],
    "exception_cases": [],
    "non_functional_requirements": [],
    "design_risks": [],
    "analysis_warnings": []
  },
  "questions": []
}
```

顶层字段为 `schema_version`、`analysis_result`、`questions`。`analysis_result` 包含 `module`、`summary` 和九类业务对象数组。所有顶层数组必须出现，允许为空数组，不允许为 null。

本契约明确不包含 `design_intents`、`target_players`、`player_value_analysis`，也不承担策划目的分析或玩家收益比较。上述字段仍可能存在于历史 V2 契约中，不得因此修改历史 V2 数据或代码。

九类业务对象采用公共字段设计：对象 ID、`status`、`evidence`、`related_refs)，再加各自专属字段。Question 使用 `question_id`、`question_text`、`question_type`、`related_refs`、`impact`、`suggested_resolution`、`evidence`；Warning 使用 `warning_id`、`category`、`description`、`related_refs`、`severity`。专属字段细节仍以本规格后续冻结内容和最终 Schema 评审为准。

 |
| `exception_cases` | `exception_case_id` | `EX001`、`EX002` | `^EX[0-9]{3,}# Requirement Analysis 1.0 业务流程与领域规格

- 文档状态：业务流程与 Schema 设计基线（字段细节仍有待补齐）
- 目标业务契约：Requirement Analysis 1.0
- 适用范围：需求导入、需求分析、人工修订保存，以及向测试点分析提供输入
- 上位依据：[GameTest-AI 用例生产业务流程与环节定义](../architecture/GameTest-AI用例生产业务流程与环节定义.md)
- 相关架构决策：[ADR-019](../decisions/ADR-019-PR04需求分析与澄清并发模型.md)、[ADR-022](../decisions/ADR-022-需求分析业务契约版本治理与历史兼容策略.md)
- 说明：本文冻结业务职责和领域语义。数据库可空字段、API DTO、Service 创建路径、任务快照及 Executor / ResultWriter 身份门禁已完成第一轮接入；新正式契约仍处于 fail-closed 状态，专属 Schema / Validator / Prompt 与完整端到端验收未完成；本文不授权启用 Prompt。

## 1. 目标与定位

Requirement Analysis 是用例生产链路中的第一个核心 AI 分析环节。它把本次需求原文、允许使用的项目背景和已确认的澄清信息，整理为一份结构化、可追溯、可人工修订的需求分析结果，供后续测试点分析使用。

第一版核心 AI 链路：

`需求输入 → 需求分析 → 测试点分析 → 测试用例生成`

Requirement Analysis 1.0 不包含独立策划目的/意图分析，也不分析目标玩家收益。仅保留有需求证据支持的设计风险识别。

Requirement Analysis 1.0 是第一次正式定义的完整业务契约。版本号描述业务输出契约，不表示历史上代码曾使用过相同数字的结构就是本契约。

## 2. 业务流程

```mermaid
flowchart TD
    A[需求原文与允许使用的项目背景] --> B[需求理解与事实提取]
    B --> C[业务规则、状态、数值与异常分析]
    C --> D[证据、不确定性、问题与警告整理]
    D --> E[基于证据的设计风险识别]
    E --> F[统一需求分析结果]
    F --> G[人工查看与按需修订]
    G --> H[保存并持久化]
    H --> I[测试点分析]
```

以上均属于同一个需求分析任务。策划目的分析、玩家群体分层分析和玩家收益比较不属于 Requirement Analysis 1.0 的职责。

## 3. 输入边界

### 3.1 必要输入

- 本次需求原文及其文档版本。
- 需求附件、原文引用资料及其来源信息。
- 本次任务允许使用的项目背景、术语和已发布项目策略投影。
- 已确认的需求补充说明和澄清答复。

### 3.2 设计风险分析边界

设计风险仅在需求文本或本次分析允许使用的项目资料提供依据时识别。可使用规则交互、数值约束、状态转换、异常行为等证据说明潜在风险。

不要求提供玩家分层、玩家配置或收益比较数据；不得自行创造此类分析维度或据此推导风险。证据不足时可提出问题或警告；风险等级无法判断时使用 `undetermined`，并说明缺失信息。

## 4. 内部分析职责

### 4.1 需求理解
提取需求目标、功能对象、参与角色、触发条件、业务流程、范围和排除项；不将行业惯例提升为需求事实。

### 4.2 业务规则与边界分析
提取业务规则、前置条件、状态、状态转换、数值约束、异常情况和明确的非功能要求。

### 4.3 证据与确认状态分析
区分需求原文、项目背景、分析推断和缺失证据。业务对象使用 `confirmed` 或 `needs_confirmation`；证据不足或推断不得伪装为已确认事实。

### 4.4 问题与分析警告
将需要责任人回答的事项放入独立 `questions`；将证据不足、歧义、冲突或不完整等分析质量提示放入 `analysis_warnings`。二者不互相替代。

### 4.5 设计风险识别
仅识别有证据支持的规则漏洞、数值约束问题、状态/规则交互风险、异常收益或边界遗漏等风险。不得进行策划目的分析、目标玩家分层或玩家收益比较。风险等级必须有 Evidence 支持；无法判断时使用 `undetermined`。

### 4.6 人工查看、修订与保存
用户可查看、修改、补充或删除分析内容。保存成功即持久化并可供测试点分析使用；不增加独立审批节点。

## 5. 设计风险边界

AI 只识别并解释有依据的潜在风险，不替策划决定设计是否错误，也不负责策划目的或玩家收益评估。

每项风险应在可获得证据范围内说明风险描述、触发条件、潜在影响、风险等级和 Evidence。风险等级限定为 `low`、`medium`、`high`、`critical`、`undetermined`。每个等级都必须有 Evidence 支持；`undetermined` 必须说明缺失信息及无法判断的原因。

风险可以是待确认的分析判断；不得把风险自动等同于已确认需求事实、缺陷或必须修复事项。测试点分析依据来源、确认状态和测试范围决定是否转化为验证目标。

## 6. Requirement Analysis 1.0 顶层 Schema 与对象范围

模型输出顶层结构固定为：

```json
{
  "schema_version": "1.0",
  "analysis_result": {
    "module": "...",
    "summary": "...",
    "business_rules": [],
    "preconditions": [],
    "states": [],
    "state_transitions": [],
    "numeric_constraints": [],
    "exception_cases": [],
    "non_functional_requirements": [],
    "design_risks": [],
    "analysis_warnings": []
  },
  "questions": []
}
```

顶层字段为 `schema_version`、`analysis_result`、`questions`。`analysis_result` 包含 `module`、`summary` 和九类业务对象数组。所有顶层数组必须出现，允许为空数组，不允许为 null。

本契约明确不包含 `design_intents`、`target_players`、`player_value_analysis`，也不承担策划目的分析或玩家收益比较。上述字段仍可能存在于历史 V2 契约中，不得因此修改历史 V2 数据或代码。

九类业务对象采用公共字段设计：对象 ID、`status`、`evidence`、`related_refs)，再加各自专属字段。Question 使用 `question_id`、`question_text`、`question_type`、`related_refs`、`impact`、`suggested_resolution`、`evidence`；Warning 使用 `warning_id`、`category`、`description`、`related_refs`、`severity`。专属字段细节仍以本规格后续冻结内容和最终 Schema 评审为准。

 |
| `non_functional_requirements` | `nfr_id` | `NFR001`、`NFR002` | `^NFR[0-9]{3,}# Requirement Analysis 1.0 业务流程与领域规格

- 文档状态：业务流程与 Schema 设计基线（字段细节仍有待补齐）
- 目标业务契约：Requirement Analysis 1.0
- 适用范围：需求导入、需求分析、人工修订保存，以及向测试点分析提供输入
- 上位依据：[GameTest-AI 用例生产业务流程与环节定义](../architecture/GameTest-AI用例生产业务流程与环节定义.md)
- 相关架构决策：[ADR-019](../decisions/ADR-019-PR04需求分析与澄清并发模型.md)、[ADR-022](../decisions/ADR-022-需求分析业务契约版本治理与历史兼容策略.md)
- 说明：本文冻结业务职责和领域语义。数据库可空字段、API DTO、Service 创建路径、任务快照及 Executor / ResultWriter 身份门禁已完成第一轮接入；新正式契约仍处于 fail-closed 状态，专属 Schema / Validator / Prompt 与完整端到端验收未完成；本文不授权启用 Prompt。

## 1. 目标与定位

Requirement Analysis 是用例生产链路中的第一个核心 AI 分析环节。它把本次需求原文、允许使用的项目背景和已确认的澄清信息，整理为一份结构化、可追溯、可人工修订的需求分析结果，供后续测试点分析使用。

第一版核心 AI 链路：

`需求输入 → 需求分析 → 测试点分析 → 测试用例生成`

Requirement Analysis 1.0 不包含独立策划目的/意图分析，也不分析目标玩家收益。仅保留有需求证据支持的设计风险识别。

Requirement Analysis 1.0 是第一次正式定义的完整业务契约。版本号描述业务输出契约，不表示历史上代码曾使用过相同数字的结构就是本契约。

## 2. 业务流程

```mermaid
flowchart TD
    A[需求原文与允许使用的项目背景] --> B[需求理解与事实提取]
    B --> C[业务规则、状态、数值与异常分析]
    C --> D[证据、不确定性、问题与警告整理]
    D --> E[基于证据的设计风险识别]
    E --> F[统一需求分析结果]
    F --> G[人工查看与按需修订]
    G --> H[保存并持久化]
    H --> I[测试点分析]
```

以上均属于同一个需求分析任务。策划目的分析、玩家群体分层分析和玩家收益比较不属于 Requirement Analysis 1.0 的职责。

## 3. 输入边界

### 3.1 必要输入

- 本次需求原文及其文档版本。
- 需求附件、原文引用资料及其来源信息。
- 本次任务允许使用的项目背景、术语和已发布项目策略投影。
- 已确认的需求补充说明和澄清答复。

### 3.2 设计风险分析边界

设计风险仅在需求文本或本次分析允许使用的项目资料提供依据时识别。可使用规则交互、数值约束、状态转换、异常行为等证据说明潜在风险。

不要求提供玩家分层、玩家配置或收益比较数据；不得自行创造此类分析维度或据此推导风险。证据不足时可提出问题或警告；风险等级无法判断时使用 `undetermined`，并说明缺失信息。

## 4. 内部分析职责

### 4.1 需求理解
提取需求目标、功能对象、参与角色、触发条件、业务流程、范围和排除项；不将行业惯例提升为需求事实。

### 4.2 业务规则与边界分析
提取业务规则、前置条件、状态、状态转换、数值约束、异常情况和明确的非功能要求。

### 4.3 证据与确认状态分析
区分需求原文、项目背景、分析推断和缺失证据。业务对象使用 `confirmed` 或 `needs_confirmation`；证据不足或推断不得伪装为已确认事实。

### 4.4 问题与分析警告
将需要责任人回答的事项放入独立 `questions`；将证据不足、歧义、冲突或不完整等分析质量提示放入 `analysis_warnings`。二者不互相替代。

### 4.5 设计风险识别
仅识别有证据支持的规则漏洞、数值约束问题、状态/规则交互风险、异常收益或边界遗漏等风险。不得进行策划目的分析、目标玩家分层或玩家收益比较。风险等级必须有 Evidence 支持；无法判断时使用 `undetermined`。

### 4.6 人工查看、修订与保存
用户可查看、修改、补充或删除分析内容。保存成功即持久化并可供测试点分析使用；不增加独立审批节点。

## 5. 设计风险边界

AI 只识别并解释有依据的潜在风险，不替策划决定设计是否错误，也不负责策划目的或玩家收益评估。

每项风险应在可获得证据范围内说明风险描述、触发条件、潜在影响、风险等级和 Evidence。风险等级限定为 `low`、`medium`、`high`、`critical`、`undetermined`。每个等级都必须有 Evidence 支持；`undetermined` 必须说明缺失信息及无法判断的原因。

风险可以是待确认的分析判断；不得把风险自动等同于已确认需求事实、缺陷或必须修复事项。测试点分析依据来源、确认状态和测试范围决定是否转化为验证目标。

## 6. Requirement Analysis 1.0 顶层 Schema 与对象范围

模型输出顶层结构固定为：

```json
{
  "schema_version": "1.0",
  "analysis_result": {
    "module": "...",
    "summary": "...",
    "business_rules": [],
    "preconditions": [],
    "states": [],
    "state_transitions": [],
    "numeric_constraints": [],
    "exception_cases": [],
    "non_functional_requirements": [],
    "design_risks": [],
    "analysis_warnings": []
  },
  "questions": []
}
```

顶层字段为 `schema_version`、`analysis_result`、`questions`。`analysis_result` 包含 `module`、`summary` 和九类业务对象数组。所有顶层数组必须出现，允许为空数组，不允许为 null。

本契约明确不包含 `design_intents`、`target_players`、`player_value_analysis`，也不承担策划目的分析或玩家收益比较。上述字段仍可能存在于历史 V2 契约中，不得因此修改历史 V2 数据或代码。

九类业务对象采用公共字段设计：对象 ID、`status`、`evidence`、`related_refs)，再加各自专属字段。Question 使用 `question_id`、`question_text`、`question_type`、`related_refs`、`impact`、`suggested_resolution`、`evidence`；Warning 使用 `warning_id`、`category`、`description`、`related_refs`、`severity`。专属字段细节仍以本规格后续冻结内容和最终 Schema 评审为准。

 |
| `design_risks` | `design_risk_id` | `RSK001`、`RSK002` | `^RSK[0-9]{3,}# Requirement Analysis 1.0 业务流程与领域规格

- 文档状态：业务流程与 Schema 设计基线（字段细节仍有待补齐）
- 目标业务契约：Requirement Analysis 1.0
- 适用范围：需求导入、需求分析、人工修订保存，以及向测试点分析提供输入
- 上位依据：[GameTest-AI 用例生产业务流程与环节定义](../architecture/GameTest-AI用例生产业务流程与环节定义.md)
- 相关架构决策：[ADR-019](../decisions/ADR-019-PR04需求分析与澄清并发模型.md)、[ADR-022](../decisions/ADR-022-需求分析业务契约版本治理与历史兼容策略.md)
- 说明：本文冻结业务职责和领域语义。数据库可空字段、API DTO、Service 创建路径、任务快照及 Executor / ResultWriter 身份门禁已完成第一轮接入；新正式契约仍处于 fail-closed 状态，专属 Schema / Validator / Prompt 与完整端到端验收未完成；本文不授权启用 Prompt。

## 1. 目标与定位

Requirement Analysis 是用例生产链路中的第一个核心 AI 分析环节。它把本次需求原文、允许使用的项目背景和已确认的澄清信息，整理为一份结构化、可追溯、可人工修订的需求分析结果，供后续测试点分析使用。

第一版核心 AI 链路：

`需求输入 → 需求分析 → 测试点分析 → 测试用例生成`

Requirement Analysis 1.0 不包含独立策划目的/意图分析，也不分析目标玩家收益。仅保留有需求证据支持的设计风险识别。

Requirement Analysis 1.0 是第一次正式定义的完整业务契约。版本号描述业务输出契约，不表示历史上代码曾使用过相同数字的结构就是本契约。

## 2. 业务流程

```mermaid
flowchart TD
    A[需求原文与允许使用的项目背景] --> B[需求理解与事实提取]
    B --> C[业务规则、状态、数值与异常分析]
    C --> D[证据、不确定性、问题与警告整理]
    D --> E[基于证据的设计风险识别]
    E --> F[统一需求分析结果]
    F --> G[人工查看与按需修订]
    G --> H[保存并持久化]
    H --> I[测试点分析]
```

以上均属于同一个需求分析任务。策划目的分析、玩家群体分层分析和玩家收益比较不属于 Requirement Analysis 1.0 的职责。

## 3. 输入边界

### 3.1 必要输入

- 本次需求原文及其文档版本。
- 需求附件、原文引用资料及其来源信息。
- 本次任务允许使用的项目背景、术语和已发布项目策略投影。
- 已确认的需求补充说明和澄清答复。

### 3.2 设计风险分析边界

设计风险仅在需求文本或本次分析允许使用的项目资料提供依据时识别。可使用规则交互、数值约束、状态转换、异常行为等证据说明潜在风险。

不要求提供玩家分层、玩家配置或收益比较数据；不得自行创造此类分析维度或据此推导风险。证据不足时可提出问题或警告；风险等级无法判断时使用 `undetermined`，并说明缺失信息。

## 4. 内部分析职责

### 4.1 需求理解
提取需求目标、功能对象、参与角色、触发条件、业务流程、范围和排除项；不将行业惯例提升为需求事实。

### 4.2 业务规则与边界分析
提取业务规则、前置条件、状态、状态转换、数值约束、异常情况和明确的非功能要求。

### 4.3 证据与确认状态分析
区分需求原文、项目背景、分析推断和缺失证据。业务对象使用 `confirmed` 或 `needs_confirmation`；证据不足或推断不得伪装为已确认事实。

### 4.4 问题与分析警告
将需要责任人回答的事项放入独立 `questions`；将证据不足、歧义、冲突或不完整等分析质量提示放入 `analysis_warnings`。二者不互相替代。

### 4.5 设计风险识别
仅识别有证据支持的规则漏洞、数值约束问题、状态/规则交互风险、异常收益或边界遗漏等风险。不得进行策划目的分析、目标玩家分层或玩家收益比较。风险等级必须有 Evidence 支持；无法判断时使用 `undetermined`。

### 4.6 人工查看、修订与保存
用户可查看、修改、补充或删除分析内容。保存成功即持久化并可供测试点分析使用；不增加独立审批节点。

## 5. 设计风险边界

AI 只识别并解释有依据的潜在风险，不替策划决定设计是否错误，也不负责策划目的或玩家收益评估。

每项风险应在可获得证据范围内说明风险描述、触发条件、潜在影响、风险等级和 Evidence。风险等级限定为 `low`、`medium`、`high`、`critical`、`undetermined`。每个等级都必须有 Evidence 支持；`undetermined` 必须说明缺失信息及无法判断的原因。

风险可以是待确认的分析判断；不得把风险自动等同于已确认需求事实、缺陷或必须修复事项。测试点分析依据来源、确认状态和测试范围决定是否转化为验证目标。

## 6. Requirement Analysis 1.0 顶层 Schema 与对象范围

模型输出顶层结构固定为：

```json
{
  "schema_version": "1.0",
  "analysis_result": {
    "module": "...",
    "summary": "...",
    "business_rules": [],
    "preconditions": [],
    "states": [],
    "state_transitions": [],
    "numeric_constraints": [],
    "exception_cases": [],
    "non_functional_requirements": [],
    "design_risks": [],
    "analysis_warnings": []
  },
  "questions": []
}
```

顶层字段为 `schema_version`、`analysis_result`、`questions`。`analysis_result` 包含 `module`、`summary` 和九类业务对象数组。所有顶层数组必须出现，允许为空数组，不允许为 null。

本契约明确不包含 `design_intents`、`target_players`、`player_value_analysis`，也不承担策划目的分析或玩家收益比较。上述字段仍可能存在于历史 V2 契约中，不得因此修改历史 V2 数据或代码。

九类业务对象采用公共字段设计：对象 ID、`status`、`evidence`、`related_refs)，再加各自专属字段。Question 使用 `question_id`、`question_text`、`question_type`、`related_refs`、`impact`、`suggested_resolution`、`evidence`；Warning 使用 `warning_id`、`category`、`description`、`related_refs`、`severity`。专属字段细节仍以本规格后续冻结内容和最终 Schema 评审为准。

 |

规则：

1. 每个对象必须包含其所属数组对应的 ID 字段，值必须匹配表中正则。
2. 每类对象在同一份 Requirement Analysis 对应数组内 ID 唯一；不得缺失、重复或使用其他类别的 ID 字段代替。
3. 编号至少为三位十进制数字，从 `001` 起；允许后续扩展为四位或更多位，不限制最大编号。
4. ID 是本次 Requirement Analysis 结果内的对象标识，不要求跨不同 Requirement Analysis 全局唯一。
5. `related_refs`、`source_references` 等引用必须使用目标对象所属类别定义的 ID 字段值；消费者必须按对象类型显式映射 ID 字段，不得依赖旧 V2 字段名或仅凭前缀猜测对象类型。
6. Question、Evidence 和 Analysis Warning 不属于上述八类业务对象，不适用本表 ID 规则；它们各自的 ID 规则由对应对象结构另行定义。

### 6.1 Numeric Constraints

- `subject`、`attribute`、`scope`、`unit` 必填；`unit` 为非空字符串。无量纲数值也要明确单位标识，例如 `count`、`ratio`。
- `operator` 与 `value` 必须同时出现或同时省略；`operator` 仅允许 `eq`、`neq`、`gt`、`gte`、`lt`、`lte`。
- `value` 只允许 JSON 数字，不允许字符串、布尔值或数组。
- `range` 可选；存在时必须包含数字 `min`、`max` 和布尔值 `min_inclusive`、`max_inclusive`。要求 min 不大于 max；两端相等时必须都包含。
- `operator+value` 或 `range` 至少一组有效表达；两者同时存在时必须表达一致约束。
- 概率、比例和百分比必须明确单位；缺少单位或边界依据时不得自行补全，应标记待确认。

### 6.2 Conditions

通用条件对象必须包含 `logic` 和 `items`；logic 仅允许 `all`、`any`。每个 item 必须包含 `condition_type`、`operator`、`description`。

- `eq`、`neq`、`gt`、`gte`、`lt`、`lte`：必须提供 value。
- `in`、`not_in`：必须提供非空数组 value。
- `contains`、`not_contains`：必须提供 value。
- `exists`、`not_exists`：不得提供 value。
- `any` 模式 items 不得为空；`all` 模式允许空数组，空数组表示无附加条件。
- 无条件时统一使用 `{"logic":"all","items":[]}`。
- 不支持嵌套条件组；非空 items 不允许完全相同条件重复；`custom_condition` 必须有明确 description。

### 6.3 Questions 与 Analysis Warnings

Question 的 `question_type` 限定为：`requirement_clarification`、`business_rule_confirmation`、`numeric_rule_confirmation`、`state_transition_confirmation`、`exception_handling_confirmation`、`design_confirmation`、`player_value_confirmation`、`scope_confirmation`、`dependency_confirmation`、`non_functional_confirmation`、`data_confirmation`。此枚举为既有已确认清单；即使不再进行玩家收益分析，也不在本次审查中擅自删除枚举值。

Warning category 限定为：`insufficient_evidence`、`ambiguous_requirement`、`conflicting_requirement`、`missing_dependency`、`unverifiable_rule`、`incomplete_numeric_definition`、`unsupported_inference`、`scope_gap`。severity 为 `low`、`medium`、`high`、`critical`。

## 7. Evidence 与确认状态规则

统一 Evidence 结构包含 `evidence_id`、`source_type`、`source_ref`、`excerpt`、`reasoning`、`missing_information`、`impact`。source_type 为 `requirement_text`、`project_context`、`analysis_inference`、`missing_evidence`。

- `evidence_id` 在本次响应内全局唯一；每个业务对象至少包含一条 Evidence。
- `requirement_text` 与 `project_context` 必须有来源定位和真实摘录；不得虚构来源或版本。
- `analysis_inference` 的 `source_ref` 四字段 `source_id`、`source_name`、`source_version`、`location` 全部必填，`reasoning` 必填，并指向本次实际提供的资料。不得以模型内部推理或未提供资料伪装来源；没有可追溯来源时使用 `missing_evidence`。
- `missing_evidence` 的 `source_ref` 必须为 null，`excerpt` 必须为空字符串，`reasoning` 必填，`missing_information` 至少一项，`impact` 必填。
- `requirement_text` 与 `project_context` 的 `missing_information` 必须为空数组；excerpt 必须能在对应原始来源中定位。
- 结构校验与来源真实性校验分开。Evidence 格式有效不代表结论真实。
- 九类业务对象使用 `confirmed` / `needs_confirmation`。confirmed 至少需要一条直接支持结论的有效 requirement_text 或 project_context Evidence；仅 inference 或 missing_evidence 不得 confirmed。无法验证来源时不得 confirmed。
- Question 的 evidence 可以为空；Warning 按已确认公共结构保留 Evidence 规则的适用性，具体字段要求在对象 Schema 冻结时落实。

## 8. 与测试点分析的边界

需求分析回答需求明确规定了什么、规则和边界如何表达、哪些事项尚待确认，以及有哪些有证据支持的设计风险。

测试点分析回答哪些内容需要验证、在什么条件和数据下验证，以及每个测试点依据哪条业务规则、状态转换、数值约束、异常或设计风险。

需求分析不生成详细测试步骤或完整测试用例。测试点分析不得把未确认推断升级为已确认需求事实；引用待确认风险时必须保留其状态。

## 9. 第一版明确不做

- 不进行策划目的/意图分析。
- 不建立目标玩家分层模型，不比较玩家群体配置或收益。
- 不新增独立策划设计分析任务、产物或人工审批节点。
- 不由 AI 代替策划作设计决策。
- 不凭行业经验补充需求规则、数值、单位、异常行为或非功能指标。
- 不在需求分析阶段生成测试点、详细测试步骤或测试用例。
- 不因新契约上线而批量重写历史 JSON 或改变历史任务快照。

## 10. 版本与历史兼容原则

### 10.1 版本身份分层

需求分析必须分别管理以下版本身份，任何一个都不能替代另一个：

| 标识 | 含义 | 管理位置 |
|---|---|---|
| analysis_contract_version | 业务语义契约身份 | RequirementAnalysis 持久化字段；AI 任务快照同步冻结 |
| analysis_schema_version | 模型输出结构版本 | Analysis 记录与 AI 任务快照 |
| PromptVersion.version_no | Prompt 模板内容修订序号 | PromptVersion |
| Prompt 名称/代码 | Prompt 模板的可读名称和业务标识 | PromptTemplate |

新正式业务契约固定标识为 requirement-analysis-1.0，输出 Schema 版本为 1.0。业务契约标识由系统在创建任务时确定和冻结，不要求模型自行输出；模型响应仍保持 analysis_result 与 questions 两个顶层业务入口。

### 10.2 历史兼容身份矩阵

| analysis_contract_version | analysis_schema_version | 解释与处理 |
|---|---|---|
| NULL | 1.0 | 历史/Legacy 宽松结构，继续旧校验路径 |
| NULL | 2.0 | 历史 V2 Schema 结构，继续历史 V2 校验路径 |
| requirement-analysis-1.0 | 1.0 | 新正式业务契约，使用专属 Schema、Validator 和 Prompt |
| 其他组合 | 任意 | 拒绝创建或执行，不得静默降级 |

NULL 表示历史记录未标注独立业务契约身份，不代表一个可以供新任务选择的业务契约。不得仅凭 analysis_schema_version=1.0、Prompt 名称、字段形状或当前默认配置，将历史记录识别为新正式 Requirement Analysis 1.0。

### 10.3 持久化与任务快照

- RequirementAnalysis 增加可空的 analysis_contract_version 字段，以覆盖直接提交结果和 AI 异步任务两种创建路径。**数据库列与 ORM 已由迁移 0020_analysis_contract_version 实现**：VARCHAR(80)、允许 NULL、无默认值；迁移不回填历史行。
- AI 异步任务的 AITask.execution_snapshot 同时冻结 analysis_contract_version 与 analysis_schema_version；两者必须与 RequirementAnalysis 持久化值一致。
- 直接提交结果没有 AITask，契约身份必须直接保存在 RequirementAnalysis，不能只存于任务快照。
- 新正式契约必须由创建请求显式选择；不传契约身份的既有请求继续走历史/Legacy 兼容路径，不自动升级。
- 数据库迁移不得设置会将历史行自动变成正式 1.0 的默认值，不批量回填历史记录。

### 10.4 创建、幂等与写回约束

- AI 任务创建的幂等请求哈希必须包含 analysis_contract_version。相同幂等键对应不同业务契约时必须发生幂等冲突，不能复用另一契约任务。
- ResultWriter 必须核对 Analysis 与 AITask 的业务关联、快照 analysis_id、业务契约版本、Schema 版本，以及 Analysis 保存的 PromptVersion ID 与快照 PromptVersion ID。
- PromptTemplate ID 必须与快照 PromptVersion 的实际归属一致。
- 任一身份不一致或遇到未知非空契约版本时，拒绝写回；不得回退到 Legacy。
- 历史 Analysis 的 NULL 值、历史 JSONB 和历史 AITask 快照保持不变。

### 10.5 实施门禁

实施顺序为：可空数据库字段与 ORM（**已完成：迁移 0020_analysis_contract_version，Backend CI 与 PostgreSQL 迁移验收通过**）→ 两个 API/Service 创建路径、快照与执行身份门禁（**代码已接入，Backend CI、Staging Compose Validation、PostgreSQL E2E Role Isolation Drill 与 Shell Script Line Endings 均已通过**）→ 专属 Schema / Validator / Prompt → Legacy / V2 / 正式 1.0 隔离测试 → API / OpenAPI / 前端兼容验证。新正式契约的专属 Schema、Validator 和 Prompt 必须先具备完整可测试合同，才能开放该契约创建。

当前 API 的业务契约字段默认 NULL，既有 Schema 默认值保持 1.0；新正式身份 `requirement-analysis-1.0` + Schema `1.0` 已加入识别矩阵，但因专属 Schema / Validator / Prompt 尚未完成，两个创建路径均 fail closed 并返回 422。Executor 和 ResultWriter 同样拒绝未启用的非空契约。历史 Legacy 1.0、历史 Schema 2.0 与新正式 Requirement Analysis 1.0 必须保持无歧义隔离。

在完整契约实现和独立验收完成前，不得切换默认版本、启用新正式 Prompt 或调用真实模型。

## 11. 验收标准

- [ ] 顶层结构严格为 `schema_version`、`analysis_result`、`questions`。
- [ ] `analysis_result` 包含九类已确认业务对象数组，均必填且允许为空。
- [ ] 不包含 `design_intents`、`target_players`、`player_value_analysis`。
- [ ] 业务对象公共字段、Evidence 和状态规则一致。
- [ ] Numeric Constraints 的数值类型、单位、operator、range 规则一致。
- [ ] Conditions 运算符、value 存在性及 all/any 空数组语义一致。
- [ ] ID 唯一性、related_refs、禁止自引用和允许循环引用得到校验。
- [ ] Question 与 Warning 使用各自独立结构和枚举。
- [ ] Legacy 1.0、历史 V2 2.0 与新正式 1.0 保持隔离。
- [ ] 保存即持久化，不增加独立确认或审批步骤。




