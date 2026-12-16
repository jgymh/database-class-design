# 网络安全特色设计与 STRIDE 威胁建模（报告 5.9 / 7.6 / 8.6 节）

> 负责人：A（组长）负责分析与章节组织；**实现归 B（数据库层）与 C（应用层）**，三者不重复实现、不互相等待。
> 定位：安全是**数据库设计的增值特色**，不是另做一个安全系统。它把教材里的完整性约束、视图、权限、事务与审计串成一条可讲解、可演示、可写进报告的主线，**不新增评分项，也不扩大系统范围**。

---

## 1. 安全设计主线与分层

```text
身份鉴别 → 授权与最小权限 → 输入与注入防护 → 业务操作留痕 → 日志防篡改 → 安全测试验证
```

| 层次 | 主要措施 | 落到课程哪个知识点 | 主责 |
|---|---|---|---|
| 数据库层 | 最小权限账号、`GRANT`/`REVOKE`、归属过滤视图、脱敏视图、生成列 + 唯一索引、审计表只追加 | DDL、视图、权限、约束 | B |
| 应用层 | 口令加盐散列、会话与 CSRF、参数化查询、RBAC、资源归属校验、失败锁定 | 前后端系统实现 | C |
| 传输与配置 | HTTPS（本地演示可用自签证书）、`.env` 与 `.gitignore`、测试数据全虚构 | 系统运行说明 | C |
| 审计与追溯 | 链式哈希审计日志、越权与爆破留痕、哈希链完整性校验 | 事务与一致性、测试 | B（表与触发器）/ A（报告） |

报告中逐层说明，**避免只写「我们用了加密」这种无法验证的表述**。

## 2. STRIDE 威胁建模表（核心论据）

用一张表说明「为什么做这些设计」，这是安全特色最容易被答辩老师认可的论据。

| 威胁 | 本系统中的具体场景 | 对应防护 | 实现层 | 验证用例 |
|---|---|---|---|---|
| 仿冒 Spoofing | 弱口令、口令撞库、会话被窃取 | 加盐散列（Argon2id/bcrypt）、失败锁定、`HttpOnly`/`Secure`/`SameSite` 会话 | C | S1、S4 |
| 篡改 Tampering | 直接改包裹状态、人工改审计日志 | 状态 `CHECK` + 事务；审计表 `REVOKE UPDATE/DELETE` + 哈希链 | B | S5、S6 |
| 否认 Repudiation | 用户否认取件、工作人员否认操作 | `security_audit_log` 与 `parcel_event` 双留痕，记录操作者与来源 IP | B / C | S6、Q13 |
| 信息泄露 Information Disclosure | 越权查看他人包裹、手机号与取件码泄露、报错回显 SQL | 资源归属校验 + 归属过滤视图、脱敏视图、统一错误响应、不返回摘要字段 | C / B | S2、S7 |
| 拒绝服务 DoS | 取件码爆破、登录接口刷请求 | 失败 5 次锁定 10 分钟、频率限制、恒定时间比较 | C | S4 |
| 权限提升 Elevation | 普通用户调用管理员接口、拼接 SQL 绕过鉴权 | 后端强制 RBAC、参数化查询、数据库账号非超级用户 | C / B | S1、S3 |

**为什么三层都要做（参数化查询 / 归属过滤视图 / 后端归属校验）**：三者防的是不同失效点。参数化查询防注入构造；后端归属校验防「接口被直接调用、身份由前端伪造」；归属过滤视图是当应用层出现疏漏或直连数据库时的第二道防线。任一单点失效，另外两层仍可拦截，这叫纵深防御。答辩常被追问，务必准备。

## 3. 关键机制说明

### 3.1 取件码不落明文

| 字段 | 内容 | 解决的问题 |
|---|---|---|
| `pickup_code_hash` | HMAC(取件码) 的 SHA-256 摘要 | 核验（恒定时间比较）+ 当前待取取件码唯一（生成列 + 唯一索引） |
| `pickup_code_enc` | 加密后的取件码 | 仅供用户页面展示取件码 |

两个字段分工不同：**哈希不可逆，用于验证；加密可逆，用于展示**。只存哈希则用户看不到取件码，只存明文则数据库泄露即全量失陷。任何对外视图与接口都不得返回这两个字段及 `password_hash`、完整手机号（S7 验证）。

> 若加密存储过于复杂，可降级为「明文 + 严格访问控制 + 脱敏视图」，但必须在报告第 9 章写明取舍理由，不能悄悄省略。

### 3.2 只追加审计日志与链式哈希

```text
row_hash = SHA-256(prev_hash || 本行关键字段)
prev_hash = 上一行的 row_hash
```

- 应用账号仅 `INSERT` / `SELECT`，`REVOKE UPDATE, DELETE`；`row_hash` 由触发器维护。
- 验证时从第一行顺序重算，任意一行被修改或删除都会导致后续哈希全部不匹配，从而**定位到被篡改的行**。
- 这一设计把「事务的原子性 / 一致性」与「安全不可抵赖」连在一起讲，是本方案区别于普通管理系统的亮点。

**演示步骤**

```text
1. 触发一次越权访问，产生日志
2. 用只读账号尝试 UPDATE / DELETE 日志 → 被拒绝
3. 用管理员账号绕过权限改一行 → 重算哈希链，展示校验失败并定位行号
4. 说明：应用层权限 + 数据库权限 + 完整性校验 = 纵深防御
```

### 3.3 必做与可选（如实声明）

| 优先级 | 措施 | 验收方式 |
|---|---|---|
| 必做 | 加盐口令散列、参数化查询、后端 RBAC + 资源归属校验 | 登录测试、S1 注入测试、S2/S3 越权测试 |
| 必做 | 最小权限账号 + `GRANT`/`REVOKE` + 脱敏视图 | `sql/60_security.sql`、只读账号查询截图 |
| 必做 | 取件码不落明文、失败锁定、恒定时间比较 | 连续失败 5 次被锁定、日志有记录 |
| 必做 | 只追加审计日志 + 哈希链校验 | S6 篡改演示与重算脚本输出 |
| 必做 | `.env.example`、`.gitignore`、虚构测试数据 | 仓库无密钥、无真实个人信息 |
| 可选加分 | 归属过滤视图、TOTP 二次验证、CSRF Token、HTTPS 自签证书、备份恢复演示 | 报告第 9 章「扩展与局限」中说明 |

> **红线**：时间紧张时按「必做」逐项完成，可选项可以只写设计与未实现原因；**不要在报告里声称实现了未实现的安全措施**。答辩最容易在这里被追问穿。

### 3.4 已实现 / 仅设计 声明表（报告必须填）

| 措施 | 状态 | 证据文件 / 截图 | 未实现原因（若适用） |
|---|---|---|---|
| 加盐口令散列 | 已实现（B 种子 + C 登录） | `sql/20_seed.sql`、`scripts/generate_seed.py`（演示账号 Argon2id 独立随机盐）；`backend/services/crypto.py`（`hash_password` / `verify_password`，`pwd_algo=argon2id_v1`）、`backend/services/auth_service.py`；证据 `C-F-02`、`C-S1`，单元测试 `test_crypto_pickup_codes.py` | — |
| 参数化查询 | 已实现（B 脚本 + C 接口） | B 验收脚本使用绑定参数（`scripts/validate_mysql.py`、`scripts/mysql_common.py`）；`backend/` 全部 SQL 使用 PyMySQL `%s` 参数绑定，`backend/services/validation.py` 的 `escape_like` 转义 LIKE 通配符；证据 `C-S1`、`C-F-05`、`C-F-10` | — |
| 后端 RBAC + 归属校验 | 已实现（C） | `backend/api/common.py`（`require_roles` 会话/CSRF/角色校验、越权写 `PERMISSION_DENIED` 审计）、`backend/services/customer_service.py`（本人包裹归属校验 + `customer_parcel_masked_view` / `@current_customer_id`）；证据 `C-P-01` — `C-P-04`、`C-S2`、`C-S3` | MySQL 8 无原生 RLS，采用「归属过滤视图 + 会话变量 + 后端归属校验」；`@current_customer_id` 由可信后端连接设置，不是共享连接账号的独立身份隔离 |
| 最小权限 + 脱敏视图 | 已实现（B） | `sql/60_security.sql`、`sql/40_views_indexes.sql`；验收记录 S5 / S6 / S7-DB-VIEWS / VIEW-BASE-CONSISTENCY | — |
| 取件码不明文落库 | 已实现（B 存储 + C 核验展示） | `sql/00_schema.sql`（`pickup_code_hash` / `pickup_code_enc`）、`scripts/generate_seed.py`；`backend/services/crypto.py`（HMAC-SHA256 核验、AES-256-GCM 仅在本人接口按密文解密展示）、`backend/services/parcel_service.py`；证据 `C-F-03`、`C-F-04`、`C-S7` | — |
| 失败锁定与恒定时间比较 | 已实现（C） | `backend/services/parcel_service.py`（同一包裹连续 5 次取件核验失败锁定 10 分钟，锁定期内即使取件码正确也返回 423；计数独立于登录失败）、`backend/services/crypto.py`（`hmac.compare_digest` 比较取件码 HMAC）、`backend/services/auth_service.py`（账号登录失败 5 次锁定 10 分钟）；证据 `C-T-03`、`C-S4`、`C-P-04` | — |
| 只追加日志 + 哈希链 | 已实现（B） | `sql/10_constraints.sql`（触发器 / 链校验函数）、`sql/60_security.sql`（`REVOKE`）、`scripts/verify_audit.py`；S5 / S6 / AUDIT-INDEPENDENT / AUDIT-TAIL-BOUNDARY / AUDIT-CONCURRENT | 局限：仅检查库内现存链，不保证发现尾删或整链重写；未部署外部不可篡改归档，不能写「不可抵赖」 |
| 归属过滤视图 | 已实现（B） | `sql/60_security.sql`；`docs/B_数据库实现与交接.md`「权限与安全边界」 | `SET @current_customer_id` 由可信后端写入，不是共享连接账号的独立身份隔离 |
| CSRF Token / TOTP / HTTPS | 部分实现（CSRF Token 已实现；TOTP、HTTPS 未实现，可选） | `backend/api/auth.py` 登录与 `/api/auth/me` 下发会话 `csrf_token`，`backend/api/common.py` 对非 GET/HEAD/OPTIONS 请求校验 `X-CSRF-Token`（`hmac.compare_digest`），`frontend/static/js/api.js` 自动附带；全部写请求用例（如 `C-F-02`、`C-F-03`、`C-P-02`、`C-P-03`）携带令牌通过，接口契约见 `docs/contract.md` 第 5 节 | TOTP 二次验证与 HTTPS 自签证书为可选加分项，课程设计范围内未实现；本地演示使用 HTTP，正式部署需由反向代理启用 HTTPS；报告第 9 章写明取舍理由与风险 |

> **状态口径**：`已实现（C）` / `部分实现` 依据 `backend/` 源码与 `assets/c_evidence/`（MySQL 8 实测运行编号 `20261216-172011`，20/20 通过）填写，由 C 对真实性负责；`已实现（B）` 项依据 B 已归档证据填写，最终由 B 确认。更新：2026-12-16（C 补填应用层项，B/A 项未改动）。填表只依据仓库内可核查文件，不依据口头进度。
>
> A 统稿时向 B、C 逐项收取证据，**各自对本部分真实性负责**，不得代填；答辩时须如实区分「已实现 / 仅设计」。

## 4. 报告三节的组织提纲（A 执笔）

| 报告节 | 写什么 | 素材来源 |
|---|---|---|
| **5.9 数据库安全对象** | 最小权限账号划分、`GRANT`/`REVOKE` 语句、脱敏视图定义、生成列 + 唯一索引的安全作用、归属过滤视图与 `SET SESSION`、审计表触发器与哈希链 | B：`sql/10_constraints.sql`、`sql/60_security.sql` |
| **7.6 网络安全设计与实现** | 四层设计表、STRIDE 表、取件码双字段、口令散列与会话、失败锁定、统一错误响应；逐项标注「已实现 / 设计」 | C：登录鉴权与输入校验代码；A：STRIDE 分析 |
| **8.6 安全测试** | S1—S7 输入、预期、实际结果、证据编号；哈希链校验输出；未通过项在「设计局限」说明 | C：S1—S7 记录；B：S5/S6 SQL 输出 |

**写作口径**：每写一项措施，紧跟一句「落到哪个课程知识点」和「怎么验证」，不要堆砌名词。

## 5. 与评分标准的对应

| 评分模块 | 安全设计带来的可验证内容 |
|---|---|
| SQL 数据库实现（20） | 生成列 + 唯一索引、脱敏与统计视图、`GRANT`/`REVOKE`、归属过滤视图脚本 |
| 事务与并发（10） | 核验失败与业务操作在同一事务留痕、回滚时日志一致 |
| 前后端系统实现（15） | 登录鉴权、越权拦截、输入校验、错误消息不泄露结构 |
| 测试与报告答辩（5+5） | S1—S7 用例、STRIDE 分析、哈希链验证、答辩可解释 |

> 课程重点仍是 ER/EER、规范化、SQL、事务与真实数据库连接的系统实现。安全内容的作用是让原有模块的「设计依据」讲得更充分，不能挤掉主线。

## 6. 安全红线（一票否决）

- 不提交 `.env`、口令、密钥、证书私钥；仓库只提交 `.env.example`。
- 初始化数据全部虚构，不得使用真实姓名、手机号、运单号。
- 不硬编码密钥、不拼接 SQL、不明文存口令。
- 不向前端返回 `password_hash`、`pickup_code_hash`、`pickup_code_enc`、完整手机号。
- 审计表 `REVOKE UPDATE, DELETE`；`detail` 中禁止写入口令、取件码明文与密钥。

---

**评审点**：B 确认 `sql/60_security.sql` 能支撑 5.9 节；C 确认 S1—S7 证据齐备后，A 才在报告中写「已实现」。
