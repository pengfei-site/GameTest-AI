# 0001_identity_organization：身份认证与组织权限 DDL 设计
## 0001\_identity\_organization：身份认证与组织权限 DDL 设计

**文档状态：** DDL 设计稿  
**迁移编号：** `0001_identity_organization`  
**目标数据库：** PostgreSQL 16+  
**目标表数量：** 10 张

---

## 一、设计范围

本次迁移建立以下 10 张表：

| 序号 | 表名 | 用途 |
| --- | --- | --- |
| 1 | `users` | 全局用户账号 |
| 2 | `organizations` | 组织信息 |
| 3 | `roles` | 固定角色目录 |
| 4 | `permissions` | 权限目录 |
| 5 | `memberships` | 用户与组织的成员关系 |
| 6 | `role_permissions` | 角色权限关联 |
| 7 | `user_sessions` | 登录会话 |
| 8 | `email_verification_tokens` | 邮箱验证令牌 |
| 9 | `password_reset_tokens` | 密码重置令牌 |
| 10 | `organization_invitations` | 组织成员邀请 |

### 设计约定

*   主键统一使用 UUID。
*   时间字段统一使用 `TIMESTAMPTZ`。
*   数据库默认时间使用 `NOW()`。
*   可变状态使用 `VARCHAR + CHECK`，暂不使用 PostgreSQL ENUM。
*   密码只保存安全哈希，不保存明文。
*   会话和一次性令牌只保存 Token Hash。
*   `roles`、`permissions` 是全局固定目录。
*   用户可以加入多个组织。
*   同一个组织允许存在多个 Owner。
*   第一版每个 Membership 只配置一个主角色。

---

## 二、完整 DDL 草案

### 1\. users

全局用户账号，不直接绑定单一组织。

```
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    email VARCHAR(320) NOT NULL,
    email_normalized VARCHAR(320) NOT NULL,
    password_hash TEXT NOT NULL,

    display_name VARCHAR(100),
    avatar_file_id UUID,

    status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (status IN (
            'pending',
            'active',
            'suspended',
            'deleted'
        )),

    email_verified_at TIMESTAMPTZ,
    last_login_at TIMESTAMPTZ,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ,

    CONSTRAINT uq_users_email_normalized
        UNIQUE (email_normalized)
);
```

设计说明：

*   `email` 保存展示用邮箱。
*   `email_normalized` 保存规范化邮箱，用于登录和唯一性判断。
*   注册和登录服务必须使用同一套邮箱规范化规则。
*   `password_hash` 使用 Argon2id 等安全哈希算法生成。
*   `pending` 表示尚未完成邮箱验证。
*   `deleted` 可以用于账号软删除，不立即破坏历史业务数据。
*   `avatar_file_id` 暂时只保留字段设计，后续文件模块完成后再建立外键。

### 2\. organizations

组织主体。

```
CREATE TABLE organizations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    name VARCHAR(150) NOT NULL,
    slug VARCHAR(100) NOT NULL,
    description TEXT,

    status VARCHAR(20) NOT NULL DEFAULT 'active'
        CHECK (status IN (
            'active',
            'suspended',
            'archived'
        )),

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    archived_at TIMESTAMPTZ,

    CONSTRAINT uq_organizations_slug
        UNIQUE (slug)
);
```

设计说明：

*   `slug` 用于组织的唯一标识。
*   不设置单一 Owner 字段。
*   Owner 身份由 `memberships` 中的角色决定。
*   组织删除不通过普通级联删除完成。
*   未来独立部署与 SaaS 都使用同一套组织模型。

### 3\. roles

系统固定角色目录。

```
CREATE TABLE roles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    code VARCHAR(50) NOT NULL,
    name VARCHAR(100) NOT NULL,
    description TEXT,

    organization_id UUID,

    is_system BOOLEAN NOT NULL DEFAULT TRUE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_roles_organization
        FOREIGN KEY (organization_id)
        REFERENCES organizations(id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_roles_scope_system
        CHECK (
            (organization_id IS NULL AND is_system = TRUE)
            OR
            (organization_id IS NOT NULL AND is_system = FALSE)
        )
);

CREATE UNIQUE INDEX uq_roles_platform_code
    ON roles(code)
    WHERE organization_id IS NULL;

CREATE UNIQUE INDEX uq_roles_org_code
    ON roles(organization_id, code)
    WHERE organization_id IS NOT NULL;
```

第一版固定角色：

| code | 名称 | 权限定位 |
| --- | --- | --- |
| `owner` | Owner | 组织最高管理权限 |
| `admin` | Admin | 组织管理权限 |
| `test_lead` | Test Lead | 测试管理与审核 |
| `tester` | Tester | 日常测试业务操作 |
| `viewer` | Viewer | 只读访问 |

### 4\. permissions

系统权限目录。

```
CREATE TABLE permissions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    code VARCHAR(100) NOT NULL,
    name VARCHAR(100) NOT NULL,
    description TEXT,

    module VARCHAR(50) NOT NULL,

    scope VARCHAR(20) NOT NULL
        CHECK (scope IN ('organization', 'platform')),

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_permissions_scope_code UNIQUE (scope, code)
);
```

权限编码建议：

| 模块 | 权限编码示例 |
| --- | --- |
| 项目 | `project.read`、`project.create`、`project.update`、`project.delete` |
| 需求 | `requirement.read`、`requirement.create`、`requirement.update`、`requirement.delete` |
| 测试点 | `test_point.read`、`test_point.create`、`test_point.update`、`test_point.delete` |
| 测试用例 | `test_case.read`、`test_case.create`、`test_case.update`、`test_case.delete` |
| 审核 | `test_case.approve`、`test_case.review` |
| 成员 | `member.read`、`member.invite`、`member.update_role`、`member.remove` |
| 组织 | `organization.read`、`organization.update`、`organization.manage` |
| AI | `ai.configure`、`ai.execute`、`ai.usage.read` |

权限编码应作为后端鉴权依据，不能只依赖前端隐藏按钮。

### 5\. memberships

用户与组织的成员关系。

```
CREATE TABLE memberships (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,
    user_id UUID NOT NULL,
    role_id UUID NOT NULL,

    status VARCHAR(20) NOT NULL DEFAULT 'active'
        CHECK (status IN (
            'active',
            'suspended',
            'removed'
        )),

    joined_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_memberships_org_user
        UNIQUE (organization_id, user_id),

    CONSTRAINT uq_memberships_org_id_id
        UNIQUE (organization_id, id),

    CONSTRAINT fk_memberships_organization
        FOREIGN KEY (organization_id)
        REFERENCES organizations(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_memberships_user
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_memberships_role
        FOREIGN KEY (role_id)
        REFERENCES roles(id)
        ON DELETE RESTRICT
);

CREATE INDEX idx_memberships_user
    ON memberships(user_id);

CREATE INDEX idx_memberships_org_status
    ON memberships(organization_id, status);
```

关键设计：

*   一个用户可以加入多个组织。
*   一个组织可以拥有多个 Owner。
*   第一版一个 Membership 只有一个主角色。
*   同一用户不能在同一组织重复创建成员关系。
*   移除成员时优先修改状态，不直接删除记录。

**最后一个 Owner 保护规则：**

数据库普通 CHECK 约束无法可靠判断一个组织是否至少还有一个有效 Owner。

因此，所有角色降级、成员移除、账号停用等可能影响 Owner 数量的操作，都必须：

1.  开启数据库事务。
2.  使用 `SELECT ... FOR UPDATE` 锁定对应组织记录。
3.  查询该组织当前有效 Owner 数量。
4.  判断本次操作是否会移除最后一个有效 Owner。
5.  如果会导致 Owner 数量为零，则拒绝操作。
6.  否则更新 Membership 并提交事务。

所有可能改变 Owner 状态的入口必须走同一套服务逻辑。

### 6\. role\_permissions

角色与权限的多对多关系。

```
CREATE TABLE role_permissions (
    role_id UUID NOT NULL,
    permission_id UUID NOT NULL,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    PRIMARY KEY (role_id, permission_id),

    CONSTRAINT fk_role_permissions_role
        FOREIGN KEY (role_id)
        REFERENCES roles(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_role_permissions_permission
        FOREIGN KEY (permission_id)
        REFERENCES permissions(id)
        ON DELETE RESTRICT
);

CREATE INDEX idx_role_permissions_permission
    ON role_permissions(permission_id);

CREATE OR REPLACE FUNCTION enforce_role_permission_scope()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $
DECLARE
    v_role_organization_id UUID;
    v_role_code VARCHAR(50);
    v_permission_scope VARCHAR(20);
BEGIN
    SELECT r.organization_id, r.code, p.scope
      INTO v_role_organization_id, v_role_code, v_permission_scope
      FROM roles r
      CROSS JOIN permissions p
     WHERE r.id = NEW.role_id
       AND p.id = NEW.permission_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Role or permission does not exist';
    END IF;

    IF v_role_organization_id IS NOT NULL THEN
        IF v_permission_scope <> 'organization' THEN
            RAISE EXCEPTION 'Organization roles may only receive organization-scope permissions';
        END IF;
    ELSIF v_role_code IN ('owner', 'admin', 'test_lead', 'tester', 'viewer') THEN
        IF v_permission_scope <> 'organization' THEN
            RAISE EXCEPTION 'Built-in business roles may only receive organization-scope permissions';
        END IF;
    ELSE
        IF v_permission_scope <> 'platform' THEN
            RAISE EXCEPTION 'Platform administration roles may only receive platform-scope permissions';
        END IF;
    END IF;

    RETURN NEW;
END;
$;

CREATE TRIGGER trg_role_permissions_scope
BEFORE INSERT OR UPDATE OF role_id, permission_id
ON role_permissions
FOR EACH ROW
EXECUTE FUNCTION enforce_role_permission_scope();
```

权限分配建议：

*   Owner：拥有全部组织级业务权限。
*   Admin：拥有组织管理、成员管理及业务管理权限，但不能绕过 Owner 保护规则。
*   Test Lead：测试点、测试用例管理和审核权限。
*   Tester：日常项目、需求、测试点和测试用例操作权限。
*   Viewer：只读权限。

角色和权限的初始数据应通过 Alembic Migration 写入，不依赖应用启动时自动初始化。

### 7\. user\_sessions

登录会话管理。

```
CREATE TABLE user_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    user_id UUID NOT NULL,

    token_hash TEXT NOT NULL,

    ip_address INET,
    user_agent TEXT,

    expires_at TIMESTAMPTZ NOT NULL,
    last_used_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_user_sessions_token_hash
        UNIQUE (token_hash),

    CONSTRAINT fk_user_sessions_user
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE RESTRICT
);

CREATE INDEX idx_user_sessions_user
    ON user_sessions(user_id);

CREATE INDEX idx_user_sessions_expiry
    ON user_sessions(expires_at);

CREATE INDEX idx_user_sessions_active
    ON user_sessions(user_id, expires_at)
    WHERE revoked_at IS NULL;
```

设计说明：

*   Cookie 中使用不可预测的随机 Token。
*   数据库只保存 Token Hash。
*   退出登录时写入 `revoked_at`。
*   过期会话由清理任务处理。
*   Cookie 建议设置 HttpOnly、Secure、SameSite，并配置 CSRF 防护。

### 8\. email\_verification\_tokens

邮箱验证令牌。

```
CREATE TABLE email_verification_tokens (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    user_id UUID NOT NULL,

    token_hash TEXT NOT NULL,

    expires_at TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_email_verification_token_hash
        UNIQUE (token_hash),

    CONSTRAINT fk_email_verification_user
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE CASCADE
);

CREATE INDEX idx_email_verification_user
    ON email_verification_tokens(user_id);

CREATE INDEX idx_email_verification_expiry
    ON email_verification_tokens(expires_at);
```

规则：

*   一个验证 Token 只能成功消费一次。
*   验证时必须检查 Token Hash、有效期和消费状态。
*   邮箱验证成功后更新 `users.email_verified_at`。
*   不保存明文验证 Token。

### 9\. password\_reset\_tokens

密码重置令牌。

```
CREATE TABLE password_reset_tokens (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    user_id UUID NOT NULL,

    token_hash TEXT NOT NULL,

    expires_at TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_password_reset_token_hash
        UNIQUE (token_hash),

    CONSTRAINT fk_password_reset_user
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE CASCADE
);

CREATE INDEX idx_password_reset_user
    ON password_reset_tokens(user_id);

CREATE INDEX idx_password_reset_expiry
    ON password_reset_tokens(expires_at);
```

规则：

*   重置成功后标记 `consumed_at`。
*   密码修改后应撤销该用户其他有效会话。
*   重置 Token 过期后不能继续使用。
*   应限制同一用户短时间内的重置请求频率。

### 10\. organization\_invitations

组织成员邀请。

```
CREATE TABLE organization_invitations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,

    invited_email VARCHAR(320) NOT NULL,
    invited_email_normalized VARCHAR(320) NOT NULL,

    role_id UUID NOT NULL,

    token_hash TEXT NOT NULL,

    invited_by_user_id UUID NOT NULL,

    status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'accepted', 'revoked', 'expired')),

    expires_at TIMESTAMPTZ NOT NULL,

    accepted_at TIMESTAMPTZ,
    revoked_at TIMESTAMPTZ,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_org_invitations_token_hash
        UNIQUE (token_hash),

    CONSTRAINT fk_org_invitations_org
        FOREIGN KEY (organization_id)
        REFERENCES organizations(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_org_invitations_role
        FOREIGN KEY (role_id)
        REFERENCES roles(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_org_invitations_inviter
        FOREIGN KEY (invited_by_user_id)
        REFERENCES users(id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_org_invitation_state_timestamps
        CHECK (
            (status = 'pending' AND accepted_at IS NULL AND revoked_at IS NULL)
            OR
            (status = 'accepted' AND accepted_at IS NOT NULL AND revoked_at IS NULL)
            OR
            (status = 'revoked' AND accepted_at IS NULL AND revoked_at IS NOT NULL)
            OR
            (status = 'expired' AND accepted_at IS NULL AND revoked_at IS NULL)
        )
);

CREATE INDEX idx_org_invitations_org
    ON organization_invitations(organization_id);

CREATE UNIQUE INDEX uq_org_invitation_pending_email
    ON organization_invitations(organization_id, invited_email_normalized)
    WHERE status = 'pending';

CREATE INDEX idx_org_invitations_email
    ON organization_invitations(
        organization_id,
        invited_email_normalized
    );

CREATE INDEX idx_org_invitations_expiry
    ON organization_invitations(expires_at);
```

邀请接受规则：

1.  Token Hash 必须匹配。
2.  邀请不能过期。
3.  邀请不能已撤销。
4.  邀请不能已接受。
5.  当前登录用户邮箱必须与 `invited_email_normalized` 一致。
6.  接受邀请时，必须在同一事务内创建或恢复 Membership，并更新 `accepted_at`。
7.  同一邀请不能被重复接受。
8.  邀请发起人必须是该组织具有邀请权限的有效成员。

---

## 三、角色与权限初始化

角色、权限目录和角色权限映射必须由迁移脚本写入。

推荐迁移结构：

```
migrations/
└── versions/
    └── 0001_identity_organization.py
```

迁移内容分为：

1.  创建 10 张表。
2.  创建索引与约束。
3.  插入 5 个固定角色。
4.  插入初始权限目录。
5.  插入角色权限映射。
6.  执行基础数据完整性检查。

后续新增权限时，应通过新的迁移版本维护权限目录，避免旧组织的权限状态随应用重启发生不可控变化。

---

## 四、关键安全约束

| 安全场景 | 设计要求 |
| --- | --- |
| 密码存储 | Argon2id 哈希 |
| 登录会话 | HttpOnly Cookie |
| 会话数据库 | 只保存 Token Hash |
| 邮箱验证 | 一次性 Token |
| 密码重置 | 一次性 Token |
| 邀请接受 | 邮箱匹配 + 一次性消费 |
| 组织隔离 | Membership 组织上下文验证 |
| 权限验证 | 后端根据权限编码校验 |
| Owner 保护 | 事务锁 + 最后 Owner 检查 |
| 用户删除 | 软删除或受控归档 |
| 组织删除 | RESTRICT，走显式归档流程 |

---

## 五、迁移验收清单

### 数据结构

- [ ] 10 张表全部创建成功。
- [ ] UUID 主键和时间字段符合规范。
- [ ] 所有外键均有明确删除策略。
- [ ] 所有唯一约束与必要索引创建成功。
- [ ] 固定角色和权限种子数据正确。

### 身份认证

- [ ] 同一规范化邮箱不能重复注册。
- [ ] 不同大小写的同一邮箱不能绕过唯一约束。
- [ ] 密码只保存哈希。
- [ ] 登录会话只保存 Token Hash。
- [ ] 退出登录后会话立即失效。
- [ ] 邮箱验证 Token 只能使用一次。
- [ ] 密码重置 Token 只能使用一次。

### 组织与权限

- [ ] 一个用户可以加入多个组织。
- [ ] 一个组织可以存在多个 Owner。
- [ ] 同一用户不能重复加入同一组织。
- [ ] 移除最后一个有效 Owner 必须失败。
- [ ] Owner 降级为普通成员时必须执行 Owner 数量检查。
- [ ] 用户不能通过修改请求参数访问其他组织的数据。
- [ ] 角色权限关系不能重复插入。

### 组织邀请

- [ ] 邀请只能被目标邮箱对应的账号接受。
- [ ] 已过期邀请不能接受。
- [ ] 已撤销邀请不能接受。
- [ ] 已接受邀请不能再次接受。
- [ ] 接受邀请与 Membership 创建必须具备事务一致性。

---

## 六、回滚原则

本迁移进入生产环境后，不应通过简单执行 `DROP TABLE` 回滚。

回滚分为两个层次：

*   Schema 回滚：仅在确认没有依赖数据、没有后续迁移引用时执行。
*   数据回滚：涉及真实用户、组织、会话或邀请数据时，必须采用备份恢复或专门的数据修复迁移。

生产环境禁止将删除整组身份数据作为普通迁移降级操作。

---

## 七、本阶段交付结论

`0001_identity_organization` 完成后，系统具备：

*   全局用户身份体系。
*   邮箱密码认证基础。
*   多组织成员关系。
*   多 Owner 组织模型。
*   固定角色与权限目录。
*   登录会话管理。
*   邮箱验证与密码重置。
*   组织成员邀请机制。

本阶段不包含项目、需求、测试点和测试用例表，也不包含实际 API、邮件发送和前端登录页面。

这些内容将在后续迁移和应用服务阶段实现。

#### 已确认的身份与组织约束补充（AUTH-02～AUTH-06）

- roles.organization_id IS NULL 表示平台级角色，平台角色 is_system = TRUE；organization_id IS NOT NULL 表示组织级角色，组织角色 is_system = FALSE。平台级 code 全局唯一，组织级按 (organization_id, code) 唯一。第一版 Owner、Admin、Test Lead、Tester、Viewer 为平台预置业务角色；它们只分配 organization scope 权限。
- permissions.scope 仅允许 organization / platform。平台预置业务角色和组织自定义角色关联组织权限；真正的平台管理角色关联平台权限。Role/Permission 作用域组合必须由受控写入逻辑或数据库约束强制校验，不得仅依赖前端约定。
- 有效 Owner 必须同时满足 Membership active、User active 且角色为 Owner。影响 Owner 有效性的事务在 PostgreSQL READ COMMITTED 下先单独锁定所有相关 Organization 行（多组织按主键升序），锁成功后用下一条独立 SQL 重新统计有效 Owner；不得把锁与统计合并成同一语句。User 停用/删除须覆盖其全部组织；若任一组织会失去最后一个有效 Owner，拒绝整个操作。
- Session 固定有效期 7 天，不使用独立 Refresh Token，不自动续期。每次认证必须检查 Token Hash、撤销状态、数据库当前时间下的 expires_at，以及 User 当前 status='active'。User suspended/deleted 时同一事务撤销全部未撤销 Session；用户恢复 active 后不恢复旧 Session。Session 历史保留 90 天，每日最多清理 1000 条已撤销或已过期记录；清理按 revoked_at / expires_at 分别计算 90 天保留期。Session 的 User 外键使用 RESTRICT，避免历史保留期内因 User 物理删除级联丢失。
- last_used_at 初始化为数据库当前时间；认证成功后采用单条条件 UPDATE，距离上次更新时间超过 5 分钟才刷新。可使用 clock_timestamp()，该字段不参与 Session 有效性判断。
- User 逻辑删除采用同一事务：先完成全部组织 Owner 检查与锁定，再将 User 状态置为 deleted、active/suspended Membership 置为 removed、撤销该用户发出的 pending 邀请、撤销全部有效 Session，并执行已确认的个人信息去标识化与审计脱敏。任何步骤失败均回滚。
- 邀请默认有效期 7 天，使用数据库时间创建 expires_at 并在接受时重新校验。重新发送创建新记录和新 Token，旧 pending 邀请改为 revoked；过期 pending 可由受控流程转为 expired。状态只允许 pending/accepted/revoked/expired，accepted/revoked/expired 为终态。
- 邀请创建、重新发送、接受、撤销及过期处理，针对同一 organization_id + invited_email_normalized 先获取同一事务级 Advisory Lock，再锁邀请行；接受流程随后锁 Membership 行，统一锁顺序为邀请对象锁 → 邀请行锁 → Membership 行锁。邀请、Membership 创建/恢复和状态更新在同一事务内完成；并发冲突需重新读取并按 Membership 状态规则处理。
- 邀请状态时间约束：pending 时 accepted_at/revoked_at 均为空；accepted 时仅 accepted_at 非空；revoked 时仅 revoked_at 非空；expired 时两者均为空。是否已过期由受控事务按数据库时间判断，不在 CHECK 中使用 now()。
- 将 pending 转为 expired 时，受控事务必须在取得邀请对象锁及邀请行锁后，使用数据库时间确认 expires_at <= clock_timestamp()；邀请接受操作也必须在锁后重新判断有效期。
- 邀请接受时：不存在 Membership 则创建 active；active 则拒绝；removed 则恢复原记录、保留 joined_at 并采用新邀请 role_id；suspended 则拒绝自动恢复。Membership 的 UNIQUE (organization_id, user_id) 是防重保障。
- User 最终物理删除必须独立执行；只有所有历史关联依赖达到各自保留期限并依法清理后才可评估。不得为方便删除而清空历史 User UUID。

## MERGE-02 补充：组织角色作用域引用

`memberships.role_id` 与 `organization_invitations.role_id` 的单列 FK 只保证角色存在，不能保证角色为平台角色或当前组织角色。保留 role_id → roles.id 单列 FK，并增加数据库触发器：允许 `roles.organization_id IS NULL`（平台预置角色）或等于子记录 organization_id；拒绝其他组织角色。触发器覆盖 INSERT/UPDATE，并阻止已被引用角色改变作用域。邀请接受时在同一事务再次校验。role_permissions 继续由现有角色/权限 scope 触发器验证。User 是全局身份，历史操作者不强制要求当前 Membership；需要当前成员资格的审核行为另引用 memberships。平台角色的 NULL 作用域不能用 MATCH FULL 替代。


### MERGE-02 SQL 约束补充：Membership 与 Invitation 角色作用域

```sql
CREATE OR REPLACE FUNCTION enforce_organization_role_scope()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    v_role_org UUID;
BEGIN
    SELECT organization_id INTO v_role_org
      FROM roles
     WHERE id = NEW.role_id
     FOR SHARE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Role does not exist' USING ERRCODE = '23503';
    END IF;

    IF v_role_org IS NOT NULL AND v_role_org <> NEW.organization_id THEN
        RAISE EXCEPTION 'Role belongs to another organization'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_memberships_role_scope
BEFORE INSERT OR UPDATE OF organization_id, role_id ON memberships
FOR EACH ROW EXECUTE FUNCTION enforce_organization_role_scope();

CREATE TRIGGER trg_organization_invitations_role_scope
BEFORE INSERT OR UPDATE OF organization_id, role_id ON organization_invitations
FOR EACH ROW EXECUTE FUNCTION enforce_organization_role_scope();
```

角色作用域被引用后不得原位改变。另需在 roles 上增加 BEFORE UPDATE 保护：若存在 Membership 或 Invitation 引用该角色，拒绝改变 organization_id/is_system；角色迁移须先迁移引用并在受控事务完成。


### MERGE-02 SQL 约束补充：防止被引用角色改变作用域

```sql
CREATE OR REPLACE FUNCTION prevent_referenced_role_scope_change()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.organization_id IS DISTINCT FROM OLD.organization_id
       OR NEW.is_system IS DISTINCT FROM OLD.is_system THEN
        IF EXISTS (SELECT 1 FROM memberships WHERE role_id = OLD.id)
           OR EXISTS (SELECT 1 FROM organization_invitations WHERE role_id = OLD.id)
           OR EXISTS (SELECT 1 FROM role_permissions WHERE role_id = OLD.id) THEN
            RAISE EXCEPTION 'Cannot change scope of a referenced role'
                USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_roles_scope_immutable_when_referenced
BEFORE UPDATE OF organization_id, is_system
ON roles
FOR EACH ROW EXECUTE FUNCTION prevent_referenced_role_scope_change();
```

角色作用域检查与角色作用域变更保护共同防止：已被组织 A 使用的组织角色被改成组织 B 角色，或平台角色被原位转换成组织角色。确需迁移角色时，必须先在受控事务内迁移 Membership/Invitation 引用。


权限 scope 同样不能在已有角色权限关系后原位变更：

```sql
CREATE OR REPLACE FUNCTION prevent_referenced_permission_scope_change()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.scope IS DISTINCT FROM OLD.scope
       AND EXISTS (
           SELECT 1 FROM role_permissions WHERE permission_id = OLD.id
       ) THEN
        RAISE EXCEPTION 'Cannot change scope of a permission already assigned to roles'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_permissions_scope_immutable_when_assigned
BEFORE UPDATE OF scope ON permissions
FOR EACH ROW EXECUTE FUNCTION prevent_referenced_permission_scope_change();
```
