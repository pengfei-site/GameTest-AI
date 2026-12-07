# PostgreSQL E2E scripts

本目录存放 PostgreSQL E2E 角色隔离与运行验收所需的可执行 SQL、PowerShell、Shell 脚本。

## 实施记录

实施背景、身份与权限设计、迁移过程、实际执行证据、CI/本地验收结果及未完成事项统一维护在：

- [E2E PostgreSQL Role Isolation 实施记录](../../../../docs/implementation/E2E-PostgreSQL-Role-Isolation实施记录.md)

## 执行约束

- 执行任何写操作前，先阅读上述实施记录中的当前状态、安全边界和执行顺序。
- 不要按历史记录中的旧命令或旧阶段提示重复执行已完成的角色/所有权/ACL迁移。
- 不要提交本地备份、环境变量文件、密码、密钥或包含敏感数据的验收产物。
- 不得删除 PostgreSQL 数据卷；不得使用 `docker compose down -v` 或 `docker volume prune`。
