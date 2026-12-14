> **版本治理补充（2026-12-14）**：本文是既有 Prompt V2 候选资产说明，不是新正式 Requirement Analysis 1.0 的最终 Prompt 规格。新 1.0 的业务职责、分析边界和证据规则以 [Requirement Analysis 1.0 业务流程与领域规格](./Requirement-Analysis-1.0-业务流程与领域规格.md) 为准。后续应基于该业务规格重新整理正式 Prompt 1.0；不得仅将本文标题、Prompt 版本号或 Schema 版本号替换为 1.0，也不得在本轮文档治理中注册、启用或调用真实模型。

# 需求分析 Prompt V2 正式文本与变量契约

- Prompt 版本：2
- 输出 Schema 版本：2.0
- 状态：已编写，尚未注册或启用
- 对应代码：`backend/app/requirements/prompt_v2.py`
- 对应 Schema：[requirement-analysis-v2.schema.json](../../backend/app/requirements/schemas/requirement-analysis-v2.schema.json)
- 架构决策：[ADR-022：需求分析 Prompt V1 → V2 契约、兼容与启用策略](../decisions/ADR-022-需求分析Prompt-V1到V2契约兼容与启用策略.md)
- 主契约：[V1 → V2 字段迁移与 Schema 契约](./需求分析Prompt-V1到V2迁移与Schema契约.md)

## 文档职责

本文维护 Prompt 的具体文本、变量及输出约定。V1/V2 兼容、版本一致性、Question 元数据端到端保真和启用门禁以 [ADR-022](../decisions/ADR-022-需求分析Prompt-V1到V2契约兼容与启用策略.md) 为准；本文不另行定义架构决策。

## 1. 生效边界

本文件和 Python 常量定义 V2 Prompt 的候选正式文本。当前数据库中的 V1 Prompt Version 与默认执行配置保持不变；只有明确指定 Schema 版本 2.0 且 Prompt 合同完全匹配时，才进入候选 V2 执行路径。该路径尚未注册或启用为默认版本。

Prompt 只有在后续完成 Executor、ResultWriter、问题元数据持久化、API 契约和真实样本回归后，才允许注册为新的 Prompt Version 并启用。

## 2. 角色与分析目标

V2 延续 V1 的资深游戏测试工程师角色。目标不是生成测试点，而是把原始游戏策划需求解析为结构化、可追溯的需求模型，为后续测试点生成提供输入。

## 3. System Prompt

System Prompt 的唯一权威实现位于：

`backend/app/requirements/prompt_v2.py` 的 `SYSTEM_PROMPT_V2`。

其规则覆盖：
- 原始需求是唯一业务事实来源；
- 明确事实与推断内容的确认状态；
- source_text 原文证据；
- 业务规则、前置条件、状态、数值约束、异常、非功能需求；
- 策划设计意图与设计风险（design_intents / design_risks）；
- questions 与 analysis_warnings 的职责边界；
- 编号和关联完整性；
- 严格 JSON 输出协议。

不得在数据库 Prompt 文本、Executor 硬编码文本和本文档中维护多个互不一致的 Prompt 副本。创建 V2 AITask 时，Executor 所需的 System Prompt 正文及版本号必须随 User Prompt、变量 Schema 和输出 Schema 一并冻结到任务 execution_snapshot；Worker 只读取该快照，不得在执行时回退读取当前代码常量。注册数据库 Prompt Version 时，仍须从代码常量复制并保存精确版本快照。

## 4. User Prompt 与变量

User Prompt 模板：

```text
请仅依据以下原始游戏策划需求执行需求分析。不要把本提示中的示例、说明或分析规则当成需求内容。

<原始需求>
{{requirement}}
</原始需求>

返回符合 Requirement Analysis Schema 版本 2.0 的 JSON 对象。
```

变量契约：

| 变量 | 类型 | 必需 | 约束 |
|---|---|---|---|
| `requirement` | string | 是 | 非空原始需求文本 |

不允许添加未声明变量。变量名必须与当前 Executor 的 `_render_prompt` 支持列表一致。

## 5. 输出契约

顶层响应严格为：
- `analysis_result`：十一类结构化分析字段，包含 `design_intents` 和 `design_risks`；
- `questions`：结构化待确认问题数组。

完整字段、枚举、编号、范围规则及关联约束以 JSON Schema 为准。Prompt 文本不能替代 Pydantic 校验。

## 6. 关键提示词约束

1. 不得从行业惯例补充原文没有写明的功能。
2. 不得把推断的登录状态、网络异常、性能指标等写成 confirmed。
3. source_text 必须可在原始需求中找到；证据校验只允许空白格式差异。
4. 无法判断数值比较关系时 operator 使用 unknown。
5. 只有明确知道范围上下界和边界包含性时才使用 range。
6. 无异常、非功能需求、设计意图或设计风险时，对应集合返回空数组。
7. 不得把建议确认方向写成已经生效的规则。
8. 不得把 questions、analysis_warnings 与 design_risks 混为一谈。
9. 设计意图使用 DI 编号；设计风险使用 DR 编号，并关联真实存在的设计意图和需求事实来源。
10. 对推断得到的设计风险必须标记 needs_confirmation；不得在缺少玩家分层、配置或收益数据时编造差异结论。

## 7. 自动化测试

`backend/tests/test_requirement_analysis_v2_prompt.py` 覆盖：
- User Prompt 只包含一个 requirement 变量；
- variables_schema 与变量声明一致；
- System Prompt 包含证据、严格响应结构和防臆测约束；
- output_schema 与 V2 契约版本一致；
- Prompt 元数据与 Schema 版本一致。

## 8. 启用前置条件

- [x] V2 Pydantic 与 JSON Schema CI 全部通过。
- [x] Executor 使用任务快照中的 V2 System Prompt，且解析完整 V2 envelope。
- [x] ResultWriter 不丢弃 question_type、related_rule_ids、impact、suggested_resolution。
- [x] RequirementQuestion 的持久化和 API 读取支持扩展问题字段。
- [x] analysis_schema_version、Prompt 合同与 AITask execution_snapshot 保持一致。
- [ ] 真实需求样本完成 V1/V2 同样本对比。
- [x] 原文证据、规则引用、空数组、异常和数值边界自动化验收通过。
- [ ] 真实模型调用与输出质量验收。
- [ ] 用户确认后再创建数据库 Prompt Version 并启用。

## 9. 样本数据限制

Legacy V1 的 `legacy-v1/tests/test_requirement_schema.py` 是 Pydantic Schema 示例，不包含完整原始需求文本，不能作为 V1/V2 质量对比基准。正式对比必须使用保留原始策划需求文本及 V1 输出的真实样本；不得根据 V1 输出反向编造原始需求。
