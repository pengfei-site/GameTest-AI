# AI Provider SecretStore 配置说明

PR-05 首期使用应用级 AES-256-GCM SecretStore。业务模块只依赖 `SecretStore` 协议，不直接操作密钥或密文格式。

## 部署配置

设置环境变量：
- `AI_SECRET_ENCRYPTION_KEY`：标准 Base64 编码的 32-byte 随机密钥。
- `AI_SECRET_ENCRYPTION_KEY_VERSION`：密钥版本标识，默认 `v1`。

生成密钥示例（仅在受控部署终端执行，不要把输出粘贴到聊天、日志或 Git）：

```bash
python -c "import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"
```

密钥必须由部署平台的 Secret/Environment 管理能力注入。不得写入数据库、仓库、容器镜像、任务参数、TaskEvent、错误响应或应用日志。不得在代码中设置默认密钥。

## 加密格式与上下文绑定

每次加密使用独立随机 96-bit nonce。AES-256-GCM 提供机密性与完整性校验。密文 envelope 包含格式版本、key version、nonce 和 ciphertext/tag。调用方必须提供 AAD，将密文绑定到组织、Provider 配置记录和 Secret 名称，避免密文跨记录搬移。

解密失败统一抛出不暴露底层密文/密钥信息的 `SecretDecryptionError`。缺少或无效密钥时不回退明文、不自动生成临时密钥，必须 fail closed。

## 密钥轮换

`AESGCMSecretStore` 支持传入多个 key version 的 keyring，并以 active key version 加密新数据。轮换期间保留旧 key version 用于读取历史密文；完成重加密与核验后，才可从部署密钥管理中撤销旧密钥。当前 Settings 已支持通过 `AI_SECRET_ENCRYPTION_KEYRING` 装载多个 key version，并由 `AI_SECRET_ENCRYPTION_KEY_VERSION` 指定活动写入版本；生产多实例密钥轮换、旧 key 移除和灾备恢复仍必须单独完成运维演练。

## 多版本密钥部署与轮换

当前 Settings 支持以下部署变量：

- `AI_SECRET_ENCRYPTION_KEYRING`：JSON 对象，键为 key version，值为对应 32-byte key 的标准 Base64 字符串。轮换期间必须同时包含仍在数据库中使用的全部旧版本和新的活动版本。
- `AI_SECRET_ENCRYPTION_KEY_VERSION`：当前写入使用的活动版本。
- `AI_SECRET_ENCRYPTION_KEY`：旧版单密钥配置，仅用于兼容尚未迁移到 keyring 的部署。设置 keyring 后以 keyring 为准。

示例仅展示结构，必须替换为部署 Secret Manager 中生成的独立随机密钥；不得把真实值提交到仓库：

```json
{
  "v1": "<base64-encoded-32-byte-old-key>",
  "v2": "<base64-encoded-32-byte-new-key>"
}
```

### 推荐轮换步骤

1. 在受控 Secret Manager 中生成新 32-byte key，并分配从未使用过的版本号。
2. 将旧 key 与新 key 一并注入所有 API 和 Worker 实例，先保持旧活动版本；滚动部署并确认所有实例均能读取完整 keyring。
3. 排空旧版本应用实例，确保不再有只持有旧密钥配置的进程写入 Provider 凭据。
4. 将所有 API / Worker 的 `AI_SECRET_ENCRYPTION_KEY_VERSION` 切换到新版本，并滚动重启；新凭据从此使用新 key 加密，历史密文仍可由旧 key 解密。
5. 在受控运维环境运行预检：

   ```bash
   uv run python -m app.ai_platform.rotate_secrets --batch-size 100 --dry-run
   ```

   预检会逐批验证旧密文可解密并统计待重加密数量，但回滚事务、不修改数据库。
6. 确认数据库备份可恢复后执行：

   ```bash
   uv run python -m app.ai_platform.rotate_secrets --batch-size 100
   ```

   命令按批次锁定 Provider Config，使用原 AAD 解密并以活动 key 重新加密，每批独立提交；中断后可安全重跑。命令只输出数量，不输出密钥、明文或密文。
7. 再次运行 `--dry-run`，结果应为 0；同时确认 API 和 Worker 已全部运行新活动版本，抽样验证 Provider E2E。
8. 只有在数据库无旧版本 envelope、所有进程已重启、备份恢复演练通过后，才可从运行时 keyring 移除旧 key。旧 key 的离线备份与销毁应遵循组织密钥保管策略，不能仅凭一次命令退出码立即销毁。

如果某条历史密文引用的旧 key 缺失或 AAD 不匹配，轮换会 fail closed 并中止当前批次；不得跳过错误记录、回退明文或删除密文。先恢复正确旧 key，再重新执行。批次提交是幂等的，已经切换到活动版本的记录不会重复加密。

### Provider 凭据紧急撤销

- 管理员可调用 `POST /api/v1/organizations/{org_id}/ai/providers/{provider_config_id}/credentials/revoke`，需要 `ai_config.manage` 权限。
- 撤销记录 `credential_revoked_at`、`credential_revoked_by` 和可选原因；重复撤销是幂等操作。
- Provider 的常规 `disabled` 仍只阻止新任务选用该配置；credential revoke 则阻止之后所有新的 Provider 执行，包括已经排队、使用冻结快照的任务。
- 撤销不能保证中断已经解密凭据并发出的 Provider HTTP 请求，也不能撤销供应商侧 API Key；发生泄露时还必须在 Provider 控制台撤销旧 Key。
- 通过 Provider Config PATCH 提交新凭据会生成新 envelope 并清除撤销标记；这代表显式恢复，不会自动恢复此前失败的任务。
- 当前撤销控制面记录数据库状态和操作人；外部供应商侧撤销、审批工作流和独立不可变审计日志尚未实现。

## 当前边界

SecretStore、Provider Config ORM/API、加密 envelope 持久化、OpenAI-compatible Adapter 已接通。Settings 已支持多版本 keyring，且提供批量重加密命令和 Provider 凭据撤销 API；但生产密钥注入、真实生产轮换、旧 key 移除、备份恢复和 Provider 控制台撤销仍必须在目标部署环境演练。
