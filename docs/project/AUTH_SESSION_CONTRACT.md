# QA Core 登录与会话合同

> 状态：`0.1-implemented`（合成数据库和 API 路由已实现；未连接真实 Pilot 数据库或完成浏览器登录）
> 确认日期：2026-08-24

认证 API 仅有`POST /api/v1/auth/login`、`POST /api/v1/auth/logout`和`GET /api/v1/auth/me`；没有注册、邀请、找回密码或自动创建账号入口。

连续失败 5 次锁定 15 分钟；成功登录重置失败计数。会话令牌随机生成，数据库仅保存 SHA-256 摘要，默认有效期 60 分钟；退出或到期令牌均拒绝。

若未配置`QA_CORE_DATABASE_URL`，认证 API 受控拒绝，绝不创建 SQLite 文件、默认账号或密码。配置认证数据库后，问答、资料、商品和订单查询接口必须携带有效会话；未登录或已过期会话返回 401 和请求编号。未配置认证数据库的公开合成演示保持开放，不得被表述为 Pilot 访问控制已完成。Cookie 使用`HttpOnly`、`SameSite=Strict`和`Path=/`；当`QA_CORE_HTTPS_ENABLED=true`时登录和 CSRF Cookie 都启用`Secure`，退出请求要求匹配的 CSRF Cookie 与`X-CSRF-Token`。

临时 SQLite 合成库已验证迁移到`0002_auth_sessions_lockout`、登录、退出、会话过期和失败锁定。未连接 PostgreSQL、未创建真实管理员、未测试浏览器 Cookie jar，也没有把现有公开演示业务 API 改为认证必需。
