# AI 配置中心 JA-04 前端浏览器联合验收结项记录

**日期：** 2026-12-23  
**验收方式：** 用户在本地 E2E 环境执行真实浏览器检查并报告结果  
**结论：** 部分通过（已执行场景全部通过；JA-04-04 暂缓、未验证）

## 1. 验收前环境预检

- 本地分支：`refactor/v2.0.0-architecture`。
- 本地 HEAD 与远程主线 HEAD 一致：`1036b42971ed08ba950a331e85107fd18d85c88f`。
- Node.js：`v26.13.1`；npm：`11.20.0`。
- API readiness：HTTP 200，database 状态 ok；前端：HTTP 200。
- Docker Client / Server：`29.10.1`。
- 容器状态：API healthy、PostgreSQL healthy、Worker running。
- 本地 E2E Compose 文件：`docker-compose.local-e2e.yml`。未指定 `-f` 的默认 `docker compose ps` 因仓库不存在默认命名配置文件而报错；随后通过容器列表核实服务状态，未启动或重启容器。

## 2. 真实浏览器验收矩阵

| 编号 | 场景 | 结果 | 记录 |
|---|---|---|---|
| JA-04-01 | 无权限角色 | 通过 | AI 配置中心导航隐藏；直接访问未展示配置数据 |
| JA-04-02 | 只读角色 | 通过 | Provider、Model、Prompt Template / Version、配置审计可查看；没有写入入口 |
| JA-04-03 | 可管理角色（Gate 关闭） | 通过 | 管理权限与 Capability 识别正常；四个写入 Gate 关闭时，写入入口保持关闭 |
| JA-04-04 | Capability 加载、失败、刷新期间 fail-closed | 暂缓 / 未验证 | 用户决定本轮不执行该故障场景 |
| JA-04-05 | 组织 A→B→A 切换 | 通过 | Provider、Model、Prompt、Audit 和 Capability 随组织切换；Provider 编辑表单、Prompt 选中资源 / 版本详情无旧组织残留；审计分页重置；切回 A 后数据恢复 |
| 专项 | 系统 Prompt 只读 | 通过 | 系统 Prompt 不能编辑、启停或追加版本 |

## 3. 验收结论

**JA-04 整体部分通过。** 已执行的真实浏览器场景全部通过；JA-04-04 未执行，不能记为通过，也不能用组件测试替代真实浏览器故障场景证据。

JA-04-03 的结论仅覆盖可管理角色在四个写入 Gate 保持关闭时的权限识别和安全降级行为；由于本轮没有开启 Gate，不代表创建、编辑、启停或追加 Prompt Version 等真实写入流程已经通过浏览器验收。

## 4. 安全与证据边界

- 四个写入 Gate 均保持关闭：`AUDIT_WRITES_ENABLED`、`PROVIDER_WRITES_ENABLED`、`MODEL_WRITES_ENABLED`、`PROMPT_WRITES_ENABLED`。
- 未修改任何配置，未调用真实 Provider，未创建 AI 任务，未部署，未启用 AI Review。
- 未收集或记录账号密码、Token、API Key。
- 本记录依据用户在本地真实浏览器中的验收反馈；没有将未执行场景推定为通过。
- 本次文档同步为 docs-only；不表示本次文档提交另行运行代码 CI。
