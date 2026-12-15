# Requirement Analysis 1.0 Schema 与 Validator 契约

- 文档状态：正式冻结设计基线；Schema 与 Business Validator 实施中
- 业务契约：requirement-analysis-1.0
- Schema 版本：1.0
- JSON Schema 方言：Draft 2020-12
- 适用范围：Requirement Analysis 1.0 输出结构、结构校验、跨对象业务校验及证据审查边界
- 上位业务规格：[Requirement Analysis 1.0 业务流程与领域规格](./Requirement-Analysis-1.0-业务流程与领域规格.md)
- 下游契约：[TestPoint Generation 1.0 Schema 与来源追溯契约](../test-points/TestPoint-Generation-1.0-Schema与来源追溯契约.md)

> 本文归档已经确认并正式冻结的 Schema 和 Validator 规则，不新增业务对象、字段或规则。该基线授权进入 Schema 与 Business Validator 实施；不代表新契约已完成运行时接入，也不授权提前启用新 Prompt。

## 1. 契约顶层结构

输出严格采用以下结构：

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

- 顶层仅包含 schema_version、analysis_result、questions。
- schema_version 固定为字符串 "1.0"。
- analysis_result 必须包含 module、summary、八类业务对象数组及 analysis_warnings。
- 八类业务对象为 business_rules、preconditions、states、state_transitions、numeric_constraints、exception_cases、non_functional_requirements、design_risks。
- analysis_warnings 是独立警告数组，不是第九类业务对象。
- 所有顶层数组均必填，允许空数组，不允许 null；所有对象均拒绝未声明的额外字段。
- module、summary 必填且非空；module 必须有输入资料或明确项目上下文支持。summary 不得引入无证据的新需求，并须与八类业务对象及 Questions 的实际内容和范围保持一致。
- 不包含 design_intents、target_players、player_value_analysis。不得据此改写历史 V2 数据。

## 2. 八类业务对象公共结构

八类业务对象均必须包含：
- 本类别专属 ID 字段；
- status；
- evidence；
- related_refs；
- 本类别专属字段。

status 仅允许 confirmed、needs_confirmation。evidence 与 related_refs 必填数组，允许为空，不允许 null。不得增加公共字段或业务对象类别。

### 2.1 ID 规则

| 数组 | ID 字段 | 示例 | 正则 |
|---|---|---|---|
| business_rules | business_rule_id | BR001 | ^BR[0-9]{3,}$ |
| preconditions | precondition_id | PRE001 | ^PRE[0-9]{3,}$ |
| states | state_id | ST001 | ^ST[0-9]{3,}$ |
| state_transitions | transition_id | TR001 | ^TR[0-9]{3,}$ |
| numeric_constraints | numeric_constraint_id | NUM001 | ^NUM[0-9]{3,}$ |
| exception_cases | exception_case_id | EX001 | ^EX[0-9]{3,}$ |
| non_functional_requirements | nfr_id | NFR001 | ^NFR[0-9]{3,}$ |
| design_risks | design_risk_id | RSK001 | ^RSK[0-9]{3,}$ |

每类独立编号，至少三位十进制数字，从 001 起，可扩展位数且无最大位数。同一分析同类数组内唯一；不要求跨类别或跨分析全局唯一。按该类别首次出现顺序编号，允许不连续；删除后不回收。编号不表达优先级、重要性或执行顺序。消费者按对象类型显式映射 ID 字段，不得仅凭前缀推断类型。

### 2.2 专属字段

| 数组 | 必填专属字段 | 可选专属字段 |
|---|---|---|
| business_rules | rule_name: string；description: string；conditions: Conditions；expected_behavior: string | 无 |
| preconditions | precondition_name: string；description: string；conditions: Conditions；applicable_scope: string | 无 |
| states | state_name: string；description: string；state_conditions: Conditions；applicable_scope: string | 无 |
| state_transitions | transition_name: string；from_state_ref: string；to_state_ref: string；trigger_conditions: Conditions；expected_behavior: string | 无 |
| numeric_constraints | subject: string；attribute: string；scope: string；unit: string | operator、value、range |
| exception_cases | exception_name: string；description: string；trigger_conditions: Conditions；expected_behavior: string | recovery_behavior: string |
| non_functional_requirements | requirement_name: string；description: string；quality_attribute: string；applicable_scope: string | measurement_criteria: string |
| design_risks | risk_name: string；description: string；risk_conditions: Conditions；potential_impact: string | mitigation_suggestion: string |

表中 string 字段均为必填非空字符串。所有可选字段均遵循统一规则：无可靠信息时省略，不得以 null 代替；有明确资料支持时提供；不得为满足 Schema 而编造。

附加约束：
- state_transitions 的 from_state_ref、to_state_ref 必须指向本次分析存在的 states.state_id，且两者不得相同。
- design_risks 不包含风险等级、风险概率或优先级字段；使用公共 status 表达确认状态。
- exception_cases 的 recovery_behavior 仅在资料明确描述恢复行为时填写；省略不代表没有恢复能力。
- quality_attribute 枚举：performance、security、reliability、availability、usability、compatibility、scalability、maintainability、portability、other。使用 other 时，description 必须说明具体属性。
- measurement_criteria 有明确可量化标准时应填写；只有定性目标时可以省略，不得自行设定阈值、单位或环境。指标已明确但测量条件（如环境、样本范围或统计口径）缺失时，保留已知指标信息，并通过 needs_confirmation 对象及 Question 说明待确认条件，不得自行补齐。

## 3. Conditions 统一结构

以下六个字段完全复用同一 Conditions Schema 和 Validator：
- business_rules.conditions
- preconditions.conditions
- states.state_conditions
- state_transitions.trigger_conditions
- exception_cases.trigger_conditions
- design_risks.risk_conditions

结构必须包含 logic 和 items。logic 仅允许 all、any。每个 item 必须包含 condition_type、operator、description；condition_type 和 description 为非空字符串。condition_type 不使用固定枚举，表达业务类型或判断维度；description 表达具体条件；operator 表达判断关系。不得用 condition_type 替代完整条件描述。

### 3.1 运算符与 value

| operator | value 规则 |
|---|---|
| eq、neq | string、number、boolean |
| gt、gte、lt、lte | number |
| in、not_in | 非空数组；元素为 string、number、boolean |
| contains、not_contains | string 或非空数组；数组元素为 string、number、boolean |
| exists、not_exists | 不允许提供 value |

- exists、not_exists 不得出现 value；其他运算符必须出现 value。
- 禁止 null、嵌套 object、嵌套数组；数组不得包含重复值。
- 数值比较运算符不接受数字字符串。
- in、not_in、contains、not_contains 的数组不得为空。
- 非空 items 时，all 与 any 均允许一个或多个 item，不要求至少两个。
- all + 空 items 表示无附加条件；any + 空 items 非法。
- 无条件统一表示为 {"logic":"all","items":[]}。
- 不支持嵌套条件组；非空 items 不允许完全相同条件重复。
- custom_condition 必须具有明确 description。
- 不得使用没有明确业务含义的泛化 condition_type。

## 4. Numeric Constraints 规则

- subject 表示约束作用对象；attribute 表示对象的数值属性；scope 表示约束生效的业务范围。三者均为非空字符串，不使用固定枚举，不能相互替代。
- 不同 scope 可以对相同 subject / attribute 设置不同约束；没有明确范围时不得补造。
- unit 必填非空字符串，不使用固定枚举。推荐 count、ratio、percent、s、ms、min、h、m、km、kg、g、frame、times；其他语义明确单位允许使用。
- 概率、比例和百分比必须明确单位，不得自行推断。ratio 与 percent 不可未经换算直接混用。
- operator 仅允许 eq、neq、gt、gte、lt、lte；value 仅允许 JSON number。operator 与 value 必须同时出现或同时省略。
- range 若出现，必须且仅包含 min、max、min_inclusive、max_inclusive；前两者为 JSON number，后两者为 boolean。min 不得大于 max；相等时两端必须同时包含。
- operator+value 或 range 至少提供一组有效表达；两者同时存在时必须表达完全相同的数值集合。
- 不接受数字字符串、boolean、NaN、Infinity 或非标准 JSON 数值。
- 同一 Requirement Analysis 内不得存在语义完全相同的 Numeric Constraint。比较 subject、attribute、scope、unit 和数值表达；明确且可验证的单位换算后数值集合相同也视为重复。不同 scope 或不同约束语义允许并存。无法可靠判断时不得自动合并。
- Conditions 与 Numeric Constraints 可以表达同一业务事实，但语义必须一致；同一数值规则出现在两处时，Validator 检查可确定的冲突。无需强制每个 Conditions 数值条件都对应 Numeric Constraint。
- Conditions 数值单位必须能从 description 或对象上下文确定；不得自行推断。单位换算关系必须明确。无法确定是否一致时，不得判为一致，应待确认并提出 Question。

## 5. Evidence 结构与规则

Evidence 必须包含：
- evidence_id: string
- source_type: string
- source_ref: object 或 null
- excerpt: string
- reasoning: 非空 string
- missing_information: string array
- impact: 非空 string

source_type 仅允许 requirement_text、project_context、analysis_inference、missing_evidence。

### 5.1 source_ref

requirement_text、project_context、analysis_inference 的 source_ref 必须包含四个非空字符串字段：
- source_id
- source_name
- source_version
- location

missing_evidence 的 source_ref 固定为 null，excerpt 固定为空字符串。

source_version 必须对应实际来源版本；来源没有版本信息时使用 unspecified，不代表最新版本。不得编造版本。多个版本同时存在且无法确认适用版本时，保留版本差异并通过 Warning / Question 处理，不得自行选择。source_id 优先使用资料自身唯一标识；不存在时可在本次分析内分配稳定标识，不得伪装成系统 ID。source_name 使用正式或准确稳定名称，不得过于宽泛；不同来源即使名称相同，只要来源实体不同仍须区分。同一来源的 source_id、source_name 和版本标识在同次分析中保持一致。source_ref 四个字段必须共同指向同一个实际来源，不得混用来源信息。location 必须能定位原文，可使用页码、章节、段落、表格位置、代码路径及行号等，不强制统一格式。

### 5.2 excerpt、reasoning 与 missing_information

- requirement_text、project_context 的 excerpt 必须来自真实来源，可截取连续片段并作必要格式调整，但不得改变原意或删掉关键限定条件。
- analysis_inference 的 excerpt 必须包含实际资料中支持推理的内容，不能用模型结论冒充原文。
- missing_evidence 的 excerpt 必须为空字符串。
- reasoning 必须非空，不得只重复 excerpt，不得声称来源未提供的内容；应解释证据与对象/问题的关系。
- requirement_text：说明摘录如何直接支持对象或问题。
- project_context：说明项目背景如何支持对象或问题。
- analysis_inference：说明实际资料、推理过程和结论之间的关系，明确关键假设。
- missing_evidence：说明缺少什么依据及无法确认的原因，并与 missing_information、impact 一致。
- missing_information 类型为 string array，每项非空且不得重复。
- requirement_text、project_context 的 missing_information 必须为空数组。
- analysis_inference 可为空；存在关键缺口时应列出。
- missing_evidence 至少一项，明确具体缺失信息。
- excerpt 与 missing_information 不得对同一信息表达矛盾；来源已明确提供的信息不得列为缺失。来源冲突时保留双方证据，使用 conflicting_requirement Warning 和对应 Question。仅提供部分信息时，可以将尚未提供的部分列为缺失；无法判断来源信息是否完整时，不得直接认定信息完整。
- impact 描述证据对对应分析结论的影响；不得夸大或把未确认影响写成事实。Question.impact 则描述问题未解决对分析结果的影响，两者职责不同。

### 5.3 Evidence 身份、复用和确认状态

- evidence_id 在整份响应中全局唯一，格式为 EV001 起、正则 ^EV[0-9]{3,}$；Evidence 实例可被多个业务对象或 Question 复用。
- 复用必须保持 evidence_id 和全部 Evidence 字段完全相同；不得为同一证据重复创建不同 ID。
- 只有来源、位置、摘录和证据含义完全相同，才能复用同一 ID。同一摘录但 reasoning 不同、来源位置不同或适用性不同，应建立不同 Evidence 实例。
- Evidence 按响应中首次出现顺序编号为 EV001、EV002……；编号至少三位，可扩展，无最大位数；不要求连续，不回收；复用不重新编号。
- 业务对象的 evidence 必填，可为空数组。confirmed 对象至少需要一条 requirement_text 或 project_context 直接证据，且不存在未解决实质矛盾；analysis_inference 或 missing_evidence 不能单独支持 confirmed。
- needs_confirmation 对象可以有任意合法来源类型 Evidence，也允许空数组。
- Question 的 evidence 必填且至少一条，可以使用四种 source_type。
- 证据结构校验不能证明来源真实性；真实性需与实际输入资料核对。

## 6. related_refs 与跨对象引用

related_refs 每项结构：
    {
      "object_type": "states",
      "object_id": "ST001"
    }

- object_type 仅允许八类业务对象数组名称；object_id 必须符合目标类别正式 ID 并真实存在于当前分析。
- 不得引用 analysis_warnings、Questions 或不存在对象；不得跨分析引用。
- 同一 related_refs 数组不得重复相同 object_type + object_id。
- 允许空数组；不要求每个对象都建立关联。
- 不同类别允许出现相同编号，必须依赖 object_type 区分；消费者不得仅凭 ID 前缀判断类型。
- related_refs 是单向引用，不要求目标反向引用来源对象。
- 禁止直接自引用；允许不同对象之间循环引用，不强制引用图无环。
- 只有存在实际业务关联时才建立引用；引用应表达依赖、约束、触发、影响或其他明确关系。
- 每个对象必须独立表达自身核心含义；引用不能替代自身必填字段或描述。
- 跨类别可以表达同一事实的不同方面，但每个对象必须承担所属类别独有职责。仅字段名称不同、语义完全相同的对象属于重复；无法可靠判断时交由语义审查，不自动合并。
- state_transitions 的 from_state_ref / to_state_ref 也必须存在于当前 states；两者不得相同。

## 7. Questions

Question 必须包含：
- question_id
- question_text
- question_type
- related_refs
- impact
- suggested_resolution
- evidence

question_type 仅允许：
requirement_clarification、business_rule_confirmation、numeric_rule_confirmation、state_transition_confirmation、exception_handling_confirmation、design_confirmation、player_value_confirmation、scope_confirmation、dependency_confirmation、non_functional_confirmation、data_confirmation。

规则：
- 不增加 status。question_id 采用 Q001 起，正则 ^Q[0-9]{3,}$；至少三位数字、无最大位数；本次 questions 数组内唯一，不要求跨类型全局唯一，不要求编号连续。
- question_text、impact、suggested_resolution 为必填非空字符串；Question evidence 至少一条；related_refs 必填数组，可为空，只能引用当前分析存在的八类业务对象，不得重复。
- related_refs 为空合法，适用于尚未形成业务对象或暂时无法关联具体对象的事项；若已有对应对象必须引用，不得为规避校验而留空。
- 一个 Question 可引用多个对象；多个 Question 可引用同一对象。Question 可以复用对象 Evidence，也可以拥有独立 Evidence；不要求双方 Evidence 集合相同。Question Evidence 必须能说明提问必要性。
- 一个 Question 只选择最直接反映核心事项的 question_type；不扩展枚举，也不因某类暂时没有实例而删除。
- 仅对确需用户补充信息、确认事实或裁定冲突且会影响分析或后续使用的事项提问。已有充分证据的事项不得重复提问；不得将模型建议伪装成需求事实。
- 同一待确认事项不得重复提问；同一问题涉及多个对象时优先使用一个 Question；同一对象存在多个独立待确认事项时拆分。无法可靠判断重复时不自动合并。
- 问题必须具体、独立、可回答。涉及数值、状态转换、异常、范围或依赖时，应明确待确认的数值/单位/范围、状态及转换、异常及处理行为或依赖对象。
- suggested_resolution 必填，说明具体可执行或可回答的解决方式；信息缺失时明确要求补充何种信息，不得替用户作答。
- 可以提供候选选项，但必须来自实际资料或明确标为待选择方案；不得将推测选项描述成既有事实。选项尽量互斥并覆盖所需范围；无法做到时允许其他答案。无可靠候选时采用开放式问题。
- Question 可以引用 confirmed 对象，但不得要求用户重复确认已有充分证据支持且无实质矛盾的事项。若指向 confirmed 对象中未明确的独立细节，应判断是否拆分对象或调整状态；不得仅因被 Question 引用就自动改变对象状态。Question 不得与 confirmed 对象对同一事项表达矛盾结论。

## 8. Analysis Warnings

Warning 必须包含 warning_id、category、description、related_refs、severity；五个字段均必填。warning_id、category、description、severity 为非空字符串，related_refs 为数组。

category 仅允许：
insufficient_evidence、ambiguous_requirement、conflicting_requirement、missing_dependency、unverifiable_rule、incomplete_numeric_definition、unsupported_inference、scope_gap。

severity 仅允许 low、medium、high、critical：
- low：轻微问题，不明显影响分析结果理解或使用。
- medium：存在一定缺口或不确定性，可能影响部分分析内容。
- high：可能明显影响重要业务对象的准确性或完整性。
- critical：可能使关键分析结论不可靠，或导致后续流程无法安全使用。

warning_id 使用 W001 起，正则 ^W[0-9]{3,}$；至少三位数字、无最大位数；本次 warnings 数组内唯一，不要求连续、不回收。related_refs 必填数组，可空、不可重复，只能引用当前分析存在的八类业务对象；不引用 Question 或 Warning，不要求反向引用。

Warning 只提示分析质量或资料问题，不替代 Question，不自动改变业务对象 status。相同问题可以同时产生 Warning 和 Question；不要求每条 Warning 都有 Question。severity 依据实际影响判断，不按 Warning 数量决定；critical 不自动等于 needs_confirmation。只生成有实际分析价值的 Warning，不固定数量，不重复生成语义相同的问题；没有需要提示的质量问题时使用空数组。

## 9. 跨对象业务一致性与完整性

### 9.1 待确认对象与 Question 关联

每个 status 为 needs_confirmation 的业务对象，必须至少被一个 Question.related_refs 引用。一个 Question 可以引用多个待确认对象，一个对象也可以被多个 Question 引用。confirmed 对象不受此约束。Validator 检查每个待确认对象是否存在对应 Question。

### 9.2 状态与证据充分性

- confirmed 必须有直接证据支持且不存在未解决实质矛盾。
- 仅 analysis_inference 或 missing_evidence 不得支持 confirmed。
- 存在关键缺口、未解决冲突或关键假设时应为 needs_confirmation。
- 状态判断针对整个业务对象；不得只把关键字段写得模糊而保留 confirmed。
- 不得把推断风险描述为已经发生的事实。直接资料支持的风险可 confirmed；仅由分析推断形成的风险必须 needs_confirmation，并保留推理依据。重要推断风险应生成 Question。

### 9.3 状态转换与异常

- 不要求每个 State 出现在 State Transition；初始、终止、孤立状态允许存在。
- 明确描述的状态转换应尽可能记录；state_transitions 可为空，不得为覆盖所有 State 而虚构转换。
- 相同 from/to 状态不构成重复的充分条件。相同状态对、相同触发条件和相同业务含义不得重复；不同触发条件或业务含义可以并存。无法可靠判断时不自动合并。
- recovery_behavior 省略不代表无恢复能力；只有资料明确说明才填写。异常必须有 expected_behavior；处理方式不明确时 needs_confirmation 并提出 Question，不得编造重试、回滚、补偿或重置机制。

### 9.4 跨对象冲突、重复和覆盖

- 同一对象内部字段、不同对象之间、已确认对象与 Question 之间不得存在未经解释的逻辑冲突。
- 输入来源冲突时，不得仅凭时间新旧、篇幅或措辞自行决定优先级。只有资料明确规定来源优先级或替代关系时才能采用；否则保留双方证据，受影响对象 needs_confirmation 并提出 Question。
- 不同类别允许表达同一事实的不同维度；每个对象仍需承担类别职责。可确定的结构冲突由 Validator 检查；语义重复无法可靠自动判断时交由分析质量审查。
- 输入资料中有明确依据且属于分析范围的事项应纳入相应对象；不适用类别允许空数组。不得因难以归类而忽略，也不得为了覆盖率补造对象。
- 对象应表达边界清晰的核心事项；独立事项不应合并，同一事项必要组成部分不应过度拆分。拆分后用 related_refs 保留关系；无法确定时通过 Question 处理。
- related_refs 只在存在实际业务关联时建立，不要求每个对象都有引用。
- 仅将本次输入资料和明确允许的项目上下文作为需求事实来源。行业知识可辅助理解或发现潜在问题，但不得成为项目需求事实。推断必须关联实际资料并说明依据；不得将模型记忆或惯例包装成直接证据。

### 9.5 文本与语言

- 描述应清晰、完整、可独立理解，保留输入资料业务含义和重要限定条件。
- 不使用隐含缩写、内部推理标记或模糊代词；允许项目既有术语。相同概念尽量统一称呼。
- 默认使用输入资料主要语言；多语言输入时使用用户主要沟通语言。项目专有名词、代码标识和术语可保留原文。
- Evidence.excerpt 保留来源原文；必要解释放在 reasoning。
- 不要求固定句式、长度或向用户公开模型内部思维过程；只要求提供可审查的证据依据和结论说明。

## 10. 编号与数组排列

- 八类业务对象各自独立编号，按各类别对象在分析资料中的首次出现顺序分配；多来源时按本次实际采用的资料顺序及内容出现顺序。无法确定时可按业务逻辑组织，但不得暗示未经确认的优先级或执行顺序。
- Evidence 按整个响应首次出现顺序编号；复用原 ID。
- Question、Warning 分别按各自数组首次出现顺序编号。
- 各业务对象数组按资料首次出现顺序排列；Validator 不强制检查语义排列顺序，只检查结构、ID 唯一性和引用完整性。
- Evidence 数组按支持关系排列：直接证据优先，其次分析推断，最后缺失证据。复用内容在各处必须完全一致，但位置可不同。Validator 不强制检查语义排序。
- 所有编号均不表达可信度、重要程度或优先级；允许不连续，删除后不回收。

## 11. Validator 职责边界

### 11.1 JSON Schema 负责

- 顶层字段、必填字段、字段类型、枚举、数组/对象结构；所有对象禁止未声明的额外字段。
- ID 正则格式。
- Conditions 运算符与 value 的结构条件。
- Numeric Constraints 数字类型、可选字段组合及 range 字段结构。
- Evidence、Question、Warning 和八类对象的单对象结构。

### 11.2 Business Validator 负责

- 各类别 ID 唯一性及全局 Evidence ID 唯一性。
- related_refs、from_state_ref、to_state_ref 的目标类型、格式、存在性、自引用及重复引用检查。
- needs_confirmation 对象必须被 Question 引用。
- confirmed 对象必须含直接 Evidence。
- Question Evidence 最少一条。
- Conditions / Numeric Constraints 可确定的数值单位和表达冲突。
- Numeric Constraint 语义重复、范围与单值数值集合等价性。
- State Transition 语义重复的可确定部分。
- Evidence 复用内容一致性、source_ref 字段一致性；可确定的完整 Evidence 字段完全相同却使用不同 evidence_id 时，Business Validator 应识别并报告。
- Question、Warning 的引用和 ID 约束。
- 同一分析内可确定的结构性和跨对象业务冲突；仅凭字段值即可确定的完全重复 Evidence / Warning 可由 Business Validator 检查，不作语义推断。

### 11.3 来源与语义审查负责

JSON Schema 或 Business Validator 不能单独证明：
- excerpt 是否真实来自原始来源；
- source_id、source_name、source_version、location 是否真实准确；
- reasoning 是否忠实解释来源且未引入无依据结论；
- Evidence 在来源适用性或证据含义层面的重复判断；
- Warning 的语义重复、复杂跨类别语义重复、Question 语义重复及风险是否合理；
- 原始需求是否被完整覆盖。

这些内容必须通过与实际输入资料核对及分析质量审查处理。自动校验无法可靠判断时，不得擅自合并、补造或判定一致。

## 12. 已确认的 54 项规则索引

以下索引对应本项目已逐项确认的 54 项规则。具体约束已归档在本文对应章节；本索引用于追溯，不产生新规则。

| 编号 | 规则主题 | 本文位置 |
|---|---|---|
| 1 | needs_confirmation 对象必须关联 Question | 9.1 |
| 2 | Evidence 来源定位四字段统一 | 5.1 |
| 3 | Evidence 与对象状态一致性 | 5.3、9.2 |
| 4 | Evidence ID 全局唯一与复用 | 5.3 |
| 5 | Evidence.reasoning 语义 | 5.2 |
| 6 | Question Evidence 关联完整性 | 7 |
| 7 | Conditions 与 Numeric Constraints 职责边界 | 4 |
| 8 | condition_type 语义 | 3 |
| 9 | Conditions.value 类型 | 3.1 |
| 10 | Conditions.logic / items | 3.1 |
| 11 | Conditions 与 Numeric Constraints 单位一致性 | 4 |
| 12 | Numeric Constraints.subject / attribute / scope | 4 |
| 13 | Numeric Constraints 去重 | 4 |
| 14 | State / State Transition 完整性 | 9.3 |
| 15 | State Transition 去重 | 9.3 |
| 16 | Exception / Recovery | 9.3 |
| 17 | NFR measurement_criteria | 2.2 |
| 18 | Design Risks 状态 | 9.2 |
| 19 | Warning / Question / Status | 8 |
| 20 | Warning.severity 语义 | 8 |
| 21 | Warning 生成与去重 | 8 |
| 22 | 顶层 module / summary | 1 |
| 23 | Evidence.excerpt | 5.2 |
| 24 | Evidence.missing_information | 5.2 |
| 25 | Evidence.impact | 5.2 |
| 26 | excerpt 与 missing_information 一致性 | 5.2 |
| 27 | Question.related_refs 为空 | 7 |
| 28 | Question 与业务对象状态一致性 | 7 |
| 29 | Question 语义去重 | 7 |
| 30 | 业务对象 ID 编号分配 | 2.1、10 |
| 31 | 业务对象数组排列顺序 | 10 |
| 32 | Evidence ID 编号分配 | 5.3、10 |
| 33 | Evidence 数组排列顺序 | 10 |
| 34 | 跨类别业务对象重复 | 9.4 |
| 35 | 业务对象描述表达规范 | 9.5 |
| 36 | 分析输出语言一致性 | 9.5 |
| 37 | 分析信息边界 | 9.4 |
| 38 | 输入资料冲突处理 | 9.4 |
| 39 | Evidence.source_version | 5.1 |
| 40 | Evidence.source_id | 5.1 |
| 41 | Evidence.source_name | 5.1 |
| 42 | Evidence.source_ref.location | 5.1 |
| 43 | Evidence 来源信息一致性 | 5.1 |
| 44 | Evidence.reasoning 推理边界 | 5.2 |
| 45 | Evidence 复用边界 | 5.3 |
| 46 | 八类业务对象字段职责边界 | 2、9.4 |
| 47 | 业务对象独立完整性 | 6、9.4 |
| 48 | 业务对象状态与证据充分性 | 5.3、9.2 |
| 49 | 业务对象拆分与合并边界 | 9.4 |
| 50 | 跨对象引用业务必要性 | 6、9.4 |
| 51 | 业务对象与原始需求覆盖完整性 | 9.4 |
| 52 | Question 必要性与业务价值 | 7 |
| 53 | Question 回答可操作性 | 7 |
| 54 | Question 选项与建议答案边界 | 7 |

## 13. 实施与验收门禁

- 本文与业务流程规格已完成交叉核对并正式冻结，现授权实施专用 JSON Schema。
- JSON Schema 与 Pydantic / 其他结构模型必须保持字段、必填项、枚举和关键条件一致。
- Business Validator 实施跨对象引用、状态、证据和可确定业务一致性规则。
- 来源真实性和复杂语义判断不得伪装成纯结构校验。
- 必须为 JSON Schema、Business Validator 和来源审查边界分别建立测试。
- Legacy 1.0、历史 V2 2.0 与新正式 Requirement Analysis 1.0 保持隔离；不做静默降级，不批量改写历史数据。
- 在专属 Schema、Validator、Prompt 和隔离测试完成并通过独立验收前，保持新正式契约 fail-closed；不得切换默认版本、启用 Prompt 或调用真实模型。

## 14. 冻结记录

- 当前状态：已于 2026-12-15 经用户确认正式冻结，进入 Schema 与 Business Validator 实施阶段。
- 规则数量：54 项，沿用既有确认结果。
- 本文不授权新增字段、对象类别、枚举或业务规则。
- 冻结后如需修改，必须明确指出变更内容及影响，不得静默改变既有契约。
