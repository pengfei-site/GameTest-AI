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

`AESGCMSecretStore` 支持传入多个 key version 的 keyring，并以 active key version 加密新数据。轮换期间保留旧 key version 用于读取历史密文；完成重加密与核验后，才可从部署密钥管理中撤销旧密钥。当前 Settings 工厂首期只装载活动密钥；生产轮换流程接入多版本部署密钥注入前，必须单独完成运维流程与演练。

## 当前边界

SecretStore 适配器已实现并有单元测试；Provider Config ORM/API 与数据库持久化集成将在 PR-05 后续切片完成。当前不代表真实 Provider API 已接通。
