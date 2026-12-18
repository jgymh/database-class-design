# 校园快递站包裹管理系统安全设计

## 1. 安全设计主线与分层

```text
身份鉴别 → 授权与最小权限 → 输入与注入防护 → 业务操作留痕 → 日志防篡改 → 安全测试验证
```

| 层次 | 主要措施 | 涉及的数据库机制 | 主责 |
|---|---|---|---|
| 数据库层 | 最小权限账号、按库授权、归属过滤视图、脱敏视图、生成列 + 唯一索引、审计表只追加 | DDL、视图、权限、约束 | B |
| 应用层 | 口令加盐散列、会话与 CSRF、参数化查询、RBAC、资源归属校验、失败锁定 | 前后端系统实现 | C |
| 传输与配置 | 本机 HTTP 演示、`.env` 与 `.gitignore`、测试数据全虚构 | 系统运行说明 | C |
| 审计与追溯 | 链式哈希审计日志、越权与爆破留痕、哈希链完整性校验 | 事务与一致性、测试 | B（表与触发器）/ A（报告） |

## 2. STRIDE 威胁建模表

| 威胁 | 本系统中的具体场景 | 对应防护 | 实现层 | 验证用例 |
|---|---|---|---|---|
| 仿冒 Spoofing | 弱口令、口令撞库、会话被窃取 | 加盐散列（Argon2id）、失败锁定、`HttpOnly` 与 `SameSite` 会话 | C | S1、S4 |
| 篡改 Tampering | 直接改包裹状态、人工改审计日志 | 状态 `CHECK` + 事务；审计表 禁止修改和删除 + 哈希链 | B | S5、S6 |
| 否认 Repudiation | 用户否认取件、工作人员否认操作 | `security_audit_log` 与 `parcel_event` 双留痕，记录操作者与来源 IP | B / C | S6、Q13 |
| 信息泄露 Information Disclosure | 越权查看他人包裹、手机号与取件码泄露、报错回显 SQL | 资源归属校验 + 归属过滤视图、脱敏视图、统一错误响应、不返回摘要字段 | C / B | S2、S7 |
| 拒绝服务 DoS | 取件码爆破、登录接口刷请求 | 失败 5 次锁定 10 分钟、频率限制、恒定时间比较 | C | S4 |
| 权限提升 Elevation | 普通用户调用管理员接口、拼接 SQL 绕过鉴权 | 后端强制 RBAC、参数化查询、数据库账号非超级用户 | C / B | S1、S3 |

应用将请求参数作为数据传给 SQL，再从登录会话读取身份，核对包裹归属。数据库视图按当前连接中的用户编号筛选记录。拥有数据库连接口令的人可以自行设置该编号，因此视图不能独立承担身份认证。

## 3. 关键机制说明

### 3.1 取件码不落明文

| 字段 | 内容 | 解决的问题 |
|---|---|---|
| `pickup_code_hash` | 使用 HMAC-SHA256 计算的取件码摘要 | 核验（恒定时间比较）+ 当前待取取件码唯一（生成列 + 唯一索引） |
| `pickup_code_enc` | 加密后的取件码 | 供授权用户查看本人待取包裹的取件码 |

两个字段分工不同：**哈希不可逆，用于验证；加密可逆，用于展示**。只存哈希则用户看不到取件码，只存明文则数据库泄露即全量失陷。任何对外视图与接口都不得返回这两个字段及 `password_hash`、完整手机号（S7 验证）。

> 若加密存储过于复杂，可降级为「明文 + 严格访问控制 + 脱敏视图」，但必须在报告第 9 章写明取舍理由，不能悄悄省略。

### 3.2 日志校验

工作人员能够查询包裹并追加事件，但没有修改审计表或删除登录记录的权限。测试连接先执行允许的读取，再尝试受限语句，两条语句均返回 1142。

触发器在同一事务中锁定序号行，取前一条摘要与本行关键字段组成 JSON 数组并计算 SHA-256。校验视图检查摘要和相邻链接。改动中间记录能查出首处异常，回滚后检查恢复正常。单独删掉最后一条时，剩余链接仍然成立。若要发现这种删减，还需独立保存可信的记录数和链尾摘要。

### 3.3 已实现措施及局限

| 措施 | 状态 | 证据文件 / 截图 | 未实现原因（若适用） |
|---|---|---|---|
| 加盐口令散列 | 已实现（B 种子 + C 登录） | `sql/20_seed.sql`、`scripts/generate_seed.py`（演示账号 Argon2id 独立随机盐）；`backend/services/crypto.py`（`hash_password` / `verify_password`，`pwd_algo=argon2id_v1`）、`backend/services/auth_service.py`；证据 `C-F-02`、`C-S1`，单元测试 `test_crypto_pickup_codes.py` | — |
| 参数化查询 | 已实现（B 脚本 + C 接口） | B 验收脚本使用绑定参数（`scripts/validate_mysql.py`、`scripts/mysql_common.py`）；`backend/` 全部 SQL 使用 PyMySQL `%s` 参数绑定，`backend/services/validation.py` 的 `escape_like` 转义 LIKE 通配符；证据 `C-S1`、`C-F-05`、`C-F-10` | — |
| 后端 RBAC + 归属校验 | 已实现（C） | `backend/api/common.py`（`require_roles` 会话/CSRF/角色校验、越权写 `PERMISSION_DENIED` 审计）、`backend/services/customer_service.py`（本人包裹归属校验 + `customer_parcel_masked_view` / `@current_customer_id`）；证据 `C-P-01` — `C-P-04`、`C-S2`、`C-S3` | MySQL 8 无原生 RLS，采用「归属过滤视图 + 会话变量 + 后端归属校验」；`@current_customer_id` 由可信后端连接设置，不是共享连接账号的独立身份隔离 |
| 最小权限 + 脱敏视图 | 已实现（B） | `scripts/setup_app_roles.py`、`sql/60_security.sql`，验收项 CONNECT、ALLOW、S5 和 S7 | — |
| 取件码不明文落库 | 已实现（B 存储 + C 核验展示） | `sql/00_schema.sql`（`pickup_code_hash` / `pickup_code_enc`）、`scripts/generate_seed.py`；`backend/services/crypto.py`（HMAC-SHA256 核验、AES-256-GCM 仅在本人接口按密文解密展示）、`backend/services/parcel_service.py`；证据 `C-F-03`、`C-F-04`、`C-S7` | — |
| 失败锁定与恒定时间比较 | 已实现（C） | `backend/services/parcel_service.py`（同一包裹连续 5 次取件核验失败锁定 10 分钟，锁定期内即使取件码正确也返回 423；计数独立于登录失败）、`backend/services/crypto.py`（`hmac.compare_digest` 比较取件码 HMAC）、`backend/services/auth_service.py`（账号登录失败 5 次锁定 10 分钟）；证据 `C-T-03`、`C-S4`、`C-P-04` | — |
| 只追加日志 + 哈希链 | 已实现（B） | `sql/10_constraints.sql`（触发器 / 链校验函数）、`scripts/mysql_checks.py`、`scripts/validate_mysql.py` 中的 S5、S6 与 AUDIT-UTC | 局限：仅检查库内现存链，不保证发现尾删或整链重写；未部署外部不可篡改归档，不能写「不可抵赖」 |
| 归属过滤视图 | 已实现（B） | `sql/60_security.sql`；`scripts/validate_mysql.py` 的 S7 检查 | `SET @current_customer_id` 由可信后端写入，不是共享连接账号的独立身份隔离 |
| CSRF Token / TOTP / HTTPS | 部分实现（CSRF Token 已实现；TOTP、HTTPS 未实现，可选） | `backend/api/auth.py` 登录与 `/api/auth/me` 下发会话 `csrf_token`，`backend/api/common.py` 对非 GET/HEAD/OPTIONS 请求校验 `X-CSRF-Token`（`hmac.compare_digest`），`frontend/static/js/api.js` 自动附带；全部写请求用例（如 `C-F-02`、`C-F-03`、`C-P-02`、`C-P-03`）携带令牌通过，接口契约见 `docs/contract.md` 第 5 节 | TOTP 二次验证与 HTTPS 自签证书为可选加分项，课程设计范围内未实现；本地演示使用 HTTP，正式部署需由反向代理启用 HTTPS；报告第 9 章写明取舍理由与风险 |
