# AI 配置审计数据模型与 API 契约

**文档状态：** 设计契约已确认；审计数据模型、数据库保护、事务写入与审计查询 API 已交付并通过联合验收；Prompt 版本只读体验由前端首期切片补齐  
**适用范围：** GameTest-AI V2.0 AI 配置中心专项

## 1. 设计目标

为组织级 Provider、Model、Prompt Template 和 Prompt Version 的成功配置变更提供可追溯、追加式审计。审计事件与配置变更必须原子提交，审计查询必须遵守组织隔离和 RBAC。

首期不提供审计事件编辑、删除、导出或保留期自动清理。

## 2. 数据模型

建议新增表：`ai_configuration_audit_events`。

| 字段 | 类型建议 | 说明 |
|---|---|---|
| id | UUID | 主键 |
| organization_id | UUID | 所属组织；查询与租户隔离主键 |
| actor_user_id | UUID | 发起操作的用户 |
| action | varchar | 稳定事件编码 |
| resource_type | varchar | provider / model / prompt_template / prompt_version |
| resource_id | UUID | 被变更资源 ID |
| before_snapshot | JSONB nullable | 变更前白名单快照 |
| after_snapshot | JSONB nullable | 变更后白名单快照 |
| changed_fields | JSONB | 发生变化的字段名及必要的安全摘要 |
| result | varchar | 成功结果；失败请求不写入本表 |
| request_id | varchar nullable | 请求关联 ID |
| created_at | timestamptz | 事件创建时间 |

建议索引：
- `(organization_id, created_at DESC, id DESC)`：组织内稳定分页。
- `(organization_id, resource_type, resource_id, created_at DESC, id DESC)`：资源历史。
- 根据实际查询量评估 action、actor_user_id 的组合索引，不预先堆叠低收益索引。

字段约束：
- organization_id、actor_user_id、resource_id 使用适当外键或受控引用约束；具体删除策略不得导致历史审计被级联删除。
- action、resource_type、result 使用应用层枚举和数据库约束。
- changed_fields 只记录字段路径 / 安全摘要，不直接复制任意请求体。
- before_snapshot / after_snapshot 仅接受本文件定义的白名单。
- 不在审计表保存 Secret、密文、完整 Prompt 正文或可还原凭据的信息。

## 3. 追加式与事务约束

- 业务 API 不提供 UPDATE / DELETE。
- 数据库触发器拒绝 UPDATE / DELETE。
- 应用数据库账号不授予该表 UPDATE / DELETE 权限。
- 配置写入和审计事件写入必须在同一数据库事务。
- 只有配置变更和审计事件都成功时才提交。
- 审计写入失败必须回滚配置变更。
- 配置变更失败不写入成功审计事件。
- 操作者 ID、organization_id 和 request_id 在 Service / Unit of Work 中保持一致。
- 现有 Config Service 存在内部 commit 的实现；实施时必须收敛事务边界，禁止配置先 commit 后补写审计。

权限拒绝、参数校验失败等没有产生配置变更的请求不写配置变更审计表。安全事件可另由安全日志体系处理。

## 4. 快照白名单

| 资源 | 允许记录 | 禁止记录 |
|---|---|---|
| Provider | 名称、状态、Catalog 类型、凭据是否配置、凭据是否撤销 | API Key、Secret、密文 |
| Provider URL | 清理后的协议 / 主机 / 非敏感路径摘要 | userinfo、query、fragment、签名、Token、可能含凭据的路径 |
| Model | 模型编码、名称、启用状态、所属 Provider 标识 | 未筛选的任意参数 JSON |
| Prompt Template | 编码、名称、业务类型、启用状态、作用域 | 完整 Prompt 正文 |
| Prompt Version | 版本号、版本 ID、内容摘要、变更说明 | 完整 Prompt 正文 |

Model 参数 / 能力 JSON 首期只记录字段变化情况，不将未经筛选的完整 JSON 写入快照。Prompt 正文继续保存在不可变 Prompt Version 记录中，不复制到审计表。

## 5. 事件编码

| 资源 | action |
|---|---|
| Provider | `provider.created`、`provider.updated`、`provider.disabled`、`provider.enabled` |
| Provider 凭据 | `provider.credentials.replaced`、`provider.credentials.revoked` |
| Model | `model.created`、`model.updated`、`model.enabled`、`model.disabled` |
| Prompt Template | `prompt_template.created`、`prompt_template.updated`、`prompt_template.enabled`、`prompt_template.disabled` |
| Prompt Version | `prompt_version.created` |

action 是稳定机器可读契约；页面展示名称由前端映射，不得将本地化文案写入 action。

## 6. 查询 API

`GET /organizations/{org_id}/ai/configuration-audit`

权限：`ai_config.read`。

查询参数：

| 参数 | 类型 | 说明 |
|---|---|---|
| resource_type | string | 按资源类型筛选 |
| resource_id | UUID | 按资源 ID 筛选 |
| action | string | 按事件编码筛选 |
| actor_user_id | UUID | 按操作者筛选 |
| from | datetime | 起始时间，含边界 |
| to | datetime | 结束时间，含边界 |
| cursor | string nullable | 不透明游标 |
| limit | integer | 页大小，设置合理上限 |

排序固定为 `created_at DESC, id DESC`。游标必须同时编码排序键，避免相同时间戳事件在翻页时遗漏或重复。查询必须始终包含 organization_id 条件。

响应建议：

```json
{
  "data": [
    {
      "id": "00000000-0000-0000-0000-000000000000",
      "organization_id": "00000000-0000-0000-0000-000000000000",
      "actor_user_id": "00000000-0000-0000-0000-000000000000",
      "action": "provider.credentials.replaced",
      "resource_type": "provider",
      "resource_id": "00000000-0000-0000-0000-000000000000",
      "before_snapshot": {"credential_configured": true, "credential_revoked": false},
      "after_snapshot": {"credential_configured": true, "credential_revoked": false},
      "changed_fields": ["credential"],
      "result": "success",
      "request_id": "req_example",
      "created_at": "2026-12-21T10:00:00Z"
    }
  ],
  "next_cursor": null
}
```

响应快照只包含白名单字段。凭据替换事件不得通过 changed_fields、错误文本或快照暴露输入值或密文。

## 7. Prompt Version 详情 API

新增单版本详情读取能力，建议路径：

`GET /organizations/{org_id}/prompts/{prompt_template_id}/versions/{version_id}`

权限：`ai_config.read`。

要求：
- 校验模板和版本均属于当前组织，或模板为允许读取的系统级只读模板。
- 版本正文只在详情请求返回；新增 `GET /organizations/{org_id}/prompts/{prompt_template_id}/versions/metadata` 提供元数据列表。原 `GET /organizations/{org_id}/prompts/{prompt_template_id}/versions` 保持兼容，不改变既有完整版本响应。
- 保持现有版本列表接口兼容，不在本专项中破坏现有调用方。
- 版本正文不可修改；新增内容必须创建新版本。
- 不得因当前模板启用版本变化而改变历史任务所引用的 Prompt Version。

## 8. 首期保留与运维边界

- 首期不自动清理审计事件，保留期限由后续运维与合规策略决定。
- 首期不提供物理删除 API。
- 数据库超级管理员仍可能绕过数据库约束；首期不引入 WORM 或外部不可篡改存储。
- 审计读取采用游标分页；不提供全量无限制扫描。
- 所有时间范围、页大小和筛选组合均需有上限及索引验证。

## 9. 验收标准

1. 所有成功配置变更均写入一条对应审计事件。
2. 审计写入失败时配置变更回滚。
3. 凭据、密文、完整 Prompt 正文不进入审计。
4. UPDATE / DELETE 被数据库保护和应用账号权限双重阻止。
5. 查询严格组织隔离，RBAC 权限生效。
6. 游标分页稳定，不遗漏或重复相同时间戳事件。
7. Prompt Version 详情可读，旧版本不可变，列表 API 兼容。
8. 历史 AI Task 配置快照不受当前配置变化影响。
