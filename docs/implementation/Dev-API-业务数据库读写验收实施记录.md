# Dev API 真实业务数据库读写验收实施记录

## 目标与范围

验证 Dev API 在真实 PostgreSQL Dev 数据库（`gametest_ai`）上的认证、业务读取、业务写入、更新持久化及软删除读取路径。此项验收与 E2E 数据库、Worker 任务执行和 AI Provider 调用相互独立。

## 前置条件

- Dev PostgreSQL Runtime 身份已验收：`gametest_dev` 连接 `gametest_ai`。
- Dev API 已启动，`GET /health/ready` 返回 `{"status":"ok","database":"ok"}`。
- 已有可登录且至少加入一个活动组织的 Dev 用户。
- 该用户在所选组织拥有 `project.create`、`project.read`、`project.update`、`project.delete` 权限。

## 执行文件

`backend/scripts/dev/verify_dev_api_business_rw.py`

执行命令（仓库根目录）：

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\dev\verify_dev_api_business_rw.py
```

脚本使用标准库发起真实 HTTP 请求；账号密码通过 `getpass` 隐藏输入。脚本不输出密码、访问令牌、Cookie 或连接串。

## 验收链路

1. `POST /api/v1/auth/login`：真实账号认证并建立会话。
2. `GET /api/v1/me`：读取当前用户。
3. `GET /api/v1/me/organizations`：读取活动组织。
4. `POST /api/v1/organizations/{org_id}/projects`：创建唯一 Key 的验收项目。
5. `GET /api/v1/projects/{project_id}`：读取并核对创建结果。
6. `PATCH /api/v1/projects/{project_id}`：更新名称与描述。
7. 再次 GET：确认更新已持久化。
8. `DELETE /api/v1/projects/{project_id}`：执行项目软删除。
9. `GET /api/v1/organizations/{org_id}/projects/deleted`：确认验收项目出现在已删除列表。
10. `POST /api/v1/auth/logout`：结束登录会话。

脚本在中途失败且已创建项目时，会尝试执行软删除清理。

## 数据影响与安全边界

项目 Service 的 create、update、soft-delete 分别提交事务，因此不能将多个 HTTP 请求放进单个外层回滚事务。成功验收后会保留一条软删除的验收项目记录；这是项目 API 支持的安全清理方式，不执行物理 DELETE，不修改既有项目、组织或用户。

脚本只使用 Dev API，不访问 E2E 数据库，不启动 Worker，不创建 AI Task，不触发 AI Provider 请求。不得为通过验收而放宽 Runtime ACL。

## 验收状态

- [x] 已检查项目 API 的真实认证、权限依赖及 Service 事务边界。
- [x] 已形成可执行的 Dev API 业务读写验收脚本。
- [x] 已同步 Dev 环境操作文档。
- [ ] 操作者在本机执行脚本并回传完整终端结果（不得包含密码或令牌）。
- [ ] 根据真实执行结果记录认证、业务读写、持久化及清理 Gate。
