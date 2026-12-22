# AI 配置中心权限与安全设计

**文档状态：** 设计契约已确认；组织权限上下文、审计安全基础设施及联合验收已交付；前端只读管理界面正在实施  
**适用范围：** GameTest-AI V2.0 AI 配置中心专项

## 1. 权限模型

复用现有 Organization / Membership / Role / Permission RBAC，不新建独立权限体系，不提供自定义角色编辑。

### 1.1 权限码

| 权限码 | 用途 |
|---|---|
| `ai_config.read` | 读取当前组织的 Provider、Model、Prompt 模板、Prompt 版本及配置审计 |
| `ai_config.manage` | 创建、修改、启用/禁用配置，替换或撤销 Provider 凭据，追加 Prompt 版本 |

审计读取复用 `ai_config.read`，不新增审计专用权限码。

现有 Migration 已为 Owner、Admin、Test Lead 授予上述权限。首期保持该角色映射，不扩展自定义角色能力。Tester、Viewer 默认不授予这两项权限。

### 1.2 当前组织权限查询

已交付：

`GET /organizations/{org_id}/me/permissions`

响应示例：

```json
{
  "data": {
    "organization_id": "00000000-0000-0000-0000-000000000000",
    "role_code": "test_lead",
    "permission_codes": [
      "ai_config.read",
      "ai_config.manage"
    ]
  }
}
```

安全要求：
- 必须验证当前用户在指定组织存在有效 Membership。
- 只返回当前用户在该组织的角色和权限，不返回其他成员信息或组织全量权限配置。
- 不接受客户端指定 user_id 来查询其他用户的权限。
- 组织不存在、非成员或成员失效时，遵循身份模块既有错误与信息泄露策略。
- 前端以该接口驱动权限上下文；后端资源 API 仍独立执行权限检查。

### 1.3 权限矩阵

| 角色 | 查看配置 | 修改配置 | 凭据操作 | 查看审计 |
|---|---:|---:|---:|---:|
| Owner | 是 | 是 | 是 | 是 |
| Admin | 是 | 是 | 是 | 是 |
| Test Lead | 是 | 是 | 是 | 是 |
| Tester | 否 | 否 | 否 | 否 |
| Viewer | 否 | 否 | 否 | 否 |

该矩阵是首期产品策略。实际授权仍以数据库中当前组织的 Membership / Role / Permission 关系为准。

## 2. 后端授权约束

- 所有配置读取接口和审计读取接口强制 `ai_config.read`。
- 所有配置写接口、凭据替换/撤销接口强制 `ai_config.manage`。
- 不允许只依赖前端隐藏按钮或路由守卫。
- 所有 Repository 查询必须包含 organization_id 范围，禁止通过资源 ID 绕过租户边界。
- Model 创建或更新时，必须验证 Provider 属于当前组织。
- Prompt Template 的系统级 / 组织级作用域必须在 Service 层验证；系统模板禁止修改。
- Prompt Version 只能追加，旧版本不可更新或删除。

## 3. Secret 与凭据安全

### 3.1 存储和 API
- Provider 凭据继续由既有 SecretStore 加密存储。
- API 响应只返回是否配置、是否撤销等非敏感状态。
- 任何 API、日志、异常、审计快照和前端状态都不得包含 API Key、Secret、密文或可还原凭据的材料。
- 凭据仅通过创建或替换操作提交；读取操作不回显明文。
- 不在浏览器 Local Storage、Session Storage、URL、分析事件或前端日志持久化凭据。

### 3.2 Provider URL
- 沿用现有绝对 HTTP(S) URL 校验，拒绝 URL 中嵌入用户名和密码。
- 审计只记录经过清理的 URL 信息。
- 禁止记录 query string、fragment、userinfo，以及可能含 Token、签名或其他凭据的路径片段。
- 日志和错误信息不得输出完整敏感 URL。

### 3.3 凭据撤销
- 撤销状态提交后，阻止新的执行开始使用该凭据。
- 已经发出的在途 HTTP 请求可能继续，不承诺强制中断。
- 替换凭据应显式清除撤销状态，并产生独立审计事件。
- 禁用 Provider 与撤销凭据是不同操作和不同状态，UI 文案不得混淆。

## 4. 审计安全

- 审计事件追加写入，不提供普通业务更新或删除 API。
- 数据库增加 UPDATE、DELETE 防护；应用数据库账号不授予审计表 UPDATE、DELETE 权限。
- 审计读取必须按 organization_id 隔离。
- 审计快照使用明确白名单，禁止保存 Secret、密文、完整 Prompt 正文和未经筛选的任意 JSON。
- 配置变更与审计事件处于同一数据库事务；审计失败时配置变更必须回滚。
- request_id 和操作者 ID 贯穿配置变更及审计记录。
- 权限拒绝、参数校验失败等未产生配置变更的请求不写入配置变更审计表；安全告警另走安全日志体系。

数据库超级管理员仍可能绕过应用层和表级保护。首期不建设区块链式审计或 WORM 外部存储；更高等级防篡改能力留待后续安全等级评估。

## 5. 前端安全行为

- 组织切换后清空旧组织配置缓存并重新加载权限。
- 权限加载失败时按无权限处理，不乐观开放写入口。
- 凭据输入框提交成功后清空本地输入状态，不回填服务器内容。
- 禁用 Provider、撤销凭据采用二次确认。
- 审计界面只读；对正文、URL、字段值的展示遵循审计白名单和脱敏规则。
- 所有危险操作仍需处理后端 403 / 404 / 409 等结果，不把前端状态当作最终授权结论。

## 6. 安全验收要求

1. 非成员不能读取指定组织权限和配置。
2. 无 `ai_config.read` 的成员不能读取配置或审计。
3. 无 `ai_config.manage` 的成员不能写配置或操作凭据。
4. 跨组织资源 ID 不可访问；Model 不能绑定其他组织 Provider。
5. Secret 不出现在 API 响应、日志、异常、前端持久化和审计快照。
6. 系统 Prompt 只读，旧 Prompt Version 不可修改或删除。
7. 审计写入失败时配置变更回滚。
8. 普通应用数据库账号无法 UPDATE / DELETE 审计事件。
9. 组织切换后权限和数据上下文正确刷新。
10. 历史任务 execution snapshot 不受当前配置变化影响。
