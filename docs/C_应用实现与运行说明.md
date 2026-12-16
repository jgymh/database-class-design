# C（杨）应用实现与运行说明

本文件对应 C 的交付：`backend/`（Flask API）、`frontend/`（页面与静态资源）、`backend/requirements*.txt`（依赖清单）、`.env.example`（配置样例）、`scripts/setup_app_roles.py`（应用数据库角色部署）与 `scripts/run_c_app_tests.py`（应用验收与证据生成）。接口字段以 [`contract.md`](contract.md) v1.1 第 5 节为准；测试结论见 [`C_测试记录与证据对照.md`](C_测试记录与证据对照.md)。

## 1. 目录与分层

```text
backend/
├─ __init__.py            # 应用工厂 create_app(settings=None, db=None)：蓝图、CSP/安全响应头、统一 JSON 响应与错误处理、页面入口
├─ run.py                 # 开发服务器入口：python -m backend.run
├─ config.py              # Settings 与 .env 读取（密钥只从环境读取，缺失/占位值拒绝启动）
├─ constants.py           # 契约第 3、4 节枚举与阈值的唯一后端定义
├─ api/                   # 路由层：参数校验 + 授权 + 统一响应，不放业务事务
│  ├─ common.py           # require_roles（会话/CSRF/角色）、JSON 解析、limit/offset、客户端 IP
│  ├─ auth.py             # /api/auth/*
│  ├─ me.py               # /api/me/parcels*（CUSTOMER 本人包裹）
│  ├─ reference.py        # /api/reference/options
│  ├─ parcels.py          # /api/parcels*（检索、入库、详情、取件、退回、异常登记）
│  ├─ exceptions.py       # /api/exceptions*（查询、解决）
│  ├─ stats.py            # /api/statistics/*
│  └─ admin.py            # /api/admin/*（仅 ADMIN）
├─ services/              # 业务规则与事务边界
│  ├─ auth_service.py     # 登录校验、失败计数/锁定、登录尝试、审计
│  ├─ customer_service.py # RLS 视图 + 本人包裹详情、取件码解密、越权审计
│  ├─ parcel_service.py   # 入库、检索、详情、取件核验与状态机、退回
│  ├─ exception_service.py# 异常登记/解决与事件、审计
│  ├─ admin_service.py    # 用户/员工/账号状态/公司/区域/货位维护
│  ├─ audit_service.py    # 审计日志与登录尝试分页查询、哈希链校验
│  ├─ stats_service.py    # 总览、公司视图、月度、占用率、滞留、安全统计
│  ├─ crypto.py           # Argon2id 口令散列、取件码 HMAC-SHA256 与 AES-256-GCM 加解密
│  ├─ rate_limit.py       # 进程内滑动窗口限流
│  ├─ serialize.py        # 时间与 Decimal 序列化
│  └─ validation.py       # 长度/正则/枚举/整数/布尔校验与 LIKE 转义
├─ db/
│  ├─ connection.py       # 每次操作独立连接 + 事务；SET LOCAL ROLE 切换最小权限角色
│  └─ errors.py           # 约束名/SQLSTATE → 中文业务错误（不泄露 SQL 细节）
├─ tests/                 # pytest 单元测试（21 项）
├─ requirements.txt       # 运行依赖（固定版本）
└─ requirements-dev.txt   # 追加 pytest
frontend/
├─ index.html             # 登录页（按角色跳转 /customer.html 或 /staff.html）
├─ customer.html          # 校园用户页：本人包裹、取件码、详情/时间线
├─ staff.html             # 工作人员/管理员工作台：入库、检索、取件、退回、异常、统计、基础数据、审计
└─ static/
   ├─ css/app.css、favicon.svg
   └─ js/config.js、api.js、login.js、customer.js、staff.js
scripts/
├─ setup_app_roles.py     # 创建/授权 app_admin 组与 parcel_app 登录账号
└─ run_c_app_tests.py     # 重建独立测试库并执行 20 项应用测试，生成 assets/c_evidence/
```

分层约定：`api/` 只做请求解析、参数校验、角色/CSRF 检查与响应包装；`services/` 负责业务规则和事务（同一事务内写业务表、事件与审计）；`db/` 负责连接、`SET LOCAL ROLE`、重试与错误翻译。SQL 全部参数化，动态排序/片段用 `psycopg.sql` 组合，LIKE 输入经 `escape_like` 转义。

## 2. 角色、会话与安全实现

- **数据库最小权限**：运行账号 `parcel_app` 为非超级用户登录角色，仅继承 `app_customer`、`app_staff`、`report_reader` 与 `app_admin`。每个请求按业务需要 `SET LOCAL ROLE`（连接事务级生效，随事务结束回退）：本人包裹用 `app_customer`（视图 RLS 通过 `SET LOCAL app.current_customer_id` 生效且来自会话）、统计视图用 `report_reader`、工作人员业务用 `app_staff`、管理员维护用 `app_admin`。`app_admin` 由 `scripts/setup_app_roles.py` 幂等创建并授权 8 张基础表 DML、序列与 `verify_audit_chain()`；未修改 B 的 `sql/00—60` 脚本。
- **登录与会话**：Argon2id 校验口令（`pwd_algo=argon2id_v1`）；登录成功建立签名 Cookie 会话并生成 `csrf_token`；账号连续口令错误 5 次锁定 10 分钟（锁定期间登录返回 423）；停用账号登录返回 403 且已有会话下一次请求即 401。每次登录成功/失败/锁定均写 `login_attempt` 与 `LOGIN` 审计。
- **CSRF**：除 `POST /api/auth/login` 外，所有非 `GET/HEAD/OPTIONS` 请求须带 `X-CSRF-Token`（取自登录响应或 `/api/auth/me`），否则 403。
- **取件码**：入库时生成 6 位随机数字，库中只存 `pickup_code_hash`（HMAC-SHA256，条件唯一）与 `pickup_code_enc`（AES-256-GCM）；明文仅入库响应返回一次，用户页面展示时按会话 `customer_id` 解密本人待取包裹的密文。核验使用 HMAC 恒定时间比较；错误返回 422 与剩余次数，连续失败 5 次锁定该包裹核验 10 分钟（第 6 次即使正确也 423）；失败计数取同一包裹的 `PICKUP_VERIFY_FAIL/FAILED` 审计条数，与账号的登录失败计数完全独立。
- **越权与审计**：角色不符或用户访问他人包裹统一 403，并写 `PERMISSION_DENIED / DENIED` 审计（目标类型按资源映射为 `PARCEL`/`COMPANY`/`SLOT`/`VIEW`/`ACCOUNT`）；取件、退回、异常解决等关键操作写对应审计与包裹事件，和业务写入同一事务。
- **事务与状态机**：入库、取件、退回、异常解决、创建用户（账号 + `customer` + 子类）、创建员工（账号 + `employee`）均在单事务完成，失败整体回滚；行锁顺序统一为先包裹后异常/货位，减少死锁；可重试的序列化/死锁错误由 `Database.run` 有限重试。
- **响应与页面安全**：统一响应体 `{code, data, message}`，错误 `code` 等于 HTTP 状态码，不返回 `password_hash`、`pickup_code_hash`、`pickup_code_enc`、`pwd_algo`，手机号一律脱敏；错误处理不回显 SQL/堆栈；页面与 `/api/` 响应带 `X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: no-referrer`，页面启用仅同源 CSP（无内联脚本/事件/`style` 属性），`/api/` 响应 `Cache-Control: no-store`。
- **限流**：登录 60 次/分钟/IP；取件核验 30 次/分钟/账号；超限 429。当前限流器为进程内内存实现，多进程/多实例部署需换成共享存储（如 Redis）。

## 3. 环境要求与配置

- PostgreSQL 17（已由 B 的脚本建库、建角色）
- Python 3.12+（本次在 Windows 11 + Python 3.14.6 验证）
- 依赖安装（仓库根目录）：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
```

- 配置：复制 `.env.example` 为仓库根目录 `.env` 并填写本机值（`.env` 已被 `.gitignore` 忽略，禁止提交）：

| 变量 | 用途 |
|---|---|
| `B_DATABASE_URL` | 管理员/属主连接，供 `run_b.py`、`generate_seed.py`、`setup_app_roles.py` 使用 |
| `DATABASE_URL` | 应用运行连接，登录角色 `parcel_app`（`postgresql://parcel_app:<口令>@host:5432/<库>`） |
| `APP_DB_PASSWORD` | `setup_app_roles.py` 为 `parcel_app` 设置的口令（≥12 字符，与 `DATABASE_URL` 一致） |
| `SECRET_KEY` | 会话签名密钥（≥16 位随机字符串） |
| `PICKUP_CODE_HMAC_KEY` | 取件码 HMAC 密钥（32 字节随机值的 64 位十六进制） |
| `PICKUP_CODE_AES_KEY` | 取件码加密密钥（32 字节随机值的 64 位十六进制） |
| `SEED_PASSWORD` | 演示账号统一初始口令（≥16 字符随机测试口令；与种子中 Argon2 摘要一致） |
| `SESSION_COOKIE_SECURE` / `SESSION_MINUTES` | 会话 Cookie Secure 标志（本地 HTTP 为 `false`）/ 无操作过期分钟数（默认 30） |
| `APP_HOST` / `APP_PORT` | 开发服务器监听地址（默认 `127.0.0.1:5000`） |

生成随机值示例：

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48)); print(secrets.token_hex(32)); print(secrets.token_hex(32)); print(secrets.token_urlsafe(18))"
```

## 4. 首次初始化、演示账号生成与启动

在**空库**（UTF8，`TEMPLATE template0`）上按序执行：

```powershell
# 1) 按本机 .env 密钥与演示口令重新生成虚构种子 sql/20_seed.sql（含 Argon2 口令摘要、取件码 HMAC/密文）
.\.venv\Scripts\python.exe scripts\generate_seed.py
# 2) 按 00→60 顺序部署表、约束、种子、查询、视图、事务函数与权限/RLS
.\.venv\Scripts\python.exe scripts\run_b.py
# 3) 创建 app_admin 组角色与 parcel_app 登录账号并授权（可重复执行，每个数据库一次）
.\.venv\Scripts\python.exe scripts\setup_app_roles.py
# 4) 启动应用
.\.venv\Scripts\python.exe -m backend.run
```

注意：

- `generate_seed.py` 会用本机密钥重写 `sql/20_seed.sql`。提交代码前请用 `git checkout -- sql/20_seed.sql` 恢复仓库跟踪版本，避免把本机生成物混入提交；测试脚本 `run_c_app_tests.py` 已自动快照并在结束时恢复该文件。
- `run_b.py` 发现非空库会拒绝重复导入种子，不会自动清库；需要重来时请新建空库并相应修改 `.env` 中数据库名。
- `backend.run` 仅用于本地开发演示（Flask 内置服务器）；`debug=False`。
- 启动后访问：
  - 登录页 `http://127.0.0.1:5000/`
  - 用户页 `http://127.0.0.1:5000/customer.html`（需 CUSTOMER 登录）
  - 工作人员/管理员工作台 `http://127.0.0.1:5000/staff.html`（需 STAFF 或 ADMIN 登录）
- 页面 API 基地址来自 `frontend/static/js/config.js` 的 `window.APP_CONFIG.apiBase`（默认空串 = 同源），不写死在业务脚本中。

### 演示账号

由 `generate_seed.py` 生成的虚构账号（口令均为 `.env` 中的 `SEED_PASSWORD`）：

| 用户名 | 账号编号 | 角色 | 绑定信息 |
|---|---|---|---|
| `test_customer_01` … `test_customer_30` | 1—30 | `CUSTOMER` | `customer_id` 1—30，学生（`student_no` `TEST-STUDENT-001`…`TEST-STUDENT-030`） |
| `test_customer_31` … `test_customer_40` | 31—40 | `CUSTOMER` | `customer_id` 31—40，教职工（`staff_no` `TEST-STAFF-031`…`TEST-STAFF-040`） |
| `test_employee_01` … `test_employee_03` | 41—43 | `STAFF` | `employee_id` 1—3（工作人员） |
| `test_employee_04` | 44 | `ADMIN` | `employee_id` 4（管理员） |

种子初始规模：44 个账号、40 个校园用户、4 名员工、4 家快递公司、3 个区域、100 个货位（97 个启用）、160 个包裹（70 `WAITING`、75 `PICKED_UP`、15 `RETURNED`）、12 条异常（6 条 `OPEN`）、若干登录尝试与审计日志。`test_customer_01` 初始有 12 件包裹，可用于 F-04 演示。种子中的手机号、姓名、运单号均为虚构数据。

## 5. 页面功能

- **登录页 `/`**：用户名/口令登录，按返回角色跳转：`CUSTOMER → /customer.html`，`STAFF`/`ADMIN → /staff.html`；显示登录失败、锁定与停用提示。
- **用户页 `/customer.html`**：本人包裹列表与状态筛选、待取包裹展示取件码（历史包裹不显示）、包裹详情（基础信息、异常、事件时间线）、退出登录。
- **工作台 `/staff.html`**：工作台总览；入库（选择快递公司/收件人/区域/货位，提交后一次性展示 6 位取件码）；多条件检索与包裹详情；取件核验（显示剩余尝试次数，锁定提示）；退回（填写原因）；异常登记/列表/解决；统计分析（总览、公司、月度、占用率、滞留、安全事件）；管理员额外可见基础数据维护（用户、员工、账号启停、快递公司、区域与货位）与审计查询（审计日志、哈希链校验、登录尝试）。记录修改类请求自动附带 `X-CSRF-Token`，401 时回到登录页。

## 6. 测试与证据

```powershell
# 单元测试（21 项：口令/取件码加解密、校验规则、限流、序列化、应用工厂页面与 CSP/404/401）
.\.venv\Scripts\python.exe -m pytest backend\tests -q

# 应用端 20 项验收测试（自动建独立测试库 campus_parcel_c_apptest、重建种子与对象、执行并生成证据）
.\.venv\Scripts\python.exe scripts\run_c_app_tests.py
```

`run_c_app_tests.py` 的行为：

1. 用 `.env` 中的管理员连接 `DROP/CREATE DATABASE campus_parcel_c_apptest`（`ENCODING 'UTF8' TEMPLATE template0`），据此派生 `parcel_app` 连接的测试 DSN；
2. 快照 `sql/20_seed.sql`，以测试库 DSN 为环境变量依次执行 `generate_seed.py`、`run_b.py`、`setup_app_roles.py`，结束后无条件恢复种子文件；
3. 用 Flask 测试客户端通过真实 HTTP 路由 + 真实 PostgreSQL 执行 20 项用例（F-01—F-10、T-03、P-01—P-04、S1—S4、S7），每步记录请求/响应、数据库核对 SQL 与断言结果，并对口令、CSRF 令牌、正确取件码脱敏；
4. 输出 `assets/c_evidence/应用测试记录.md`、`assets/c_evidence/app_test_records.json` 与 `assets/c_evidence/logs/<用例编号>.json`；
5. 运行中若修改了开发库之外的状态仅在测试库内发生，不影响 `campus_parcel` 开发库；默认保留测试库便于复查（可重复运行，每次重建）。

可选项：`--db-name <名>` 指定其他测试库，`--output-dir <目录>` 指定输出位置，`--keep-db` 为兼容保留参数（默认即保留）。

最近一次结果：单元测试 21/21 通过；应用验收 20/20 通过（共 188 条断言，运行编号 `20261216-163657`，测试库 `campus_parcel_c_apptest`）。关键页面截图 18 张位于 `assets/c_evidence/screenshots/`，由真实浏览器（Headless Chrome）访问本应用页面采集，作为页面呈现与角色可见性证据。

## 7. 已知限制

- 限流器为单进程内存实现，重启或多进程部署后计数不共享；生产部署建议放反向代理或共享存储。
- 未提供口令自助修改/找回、分页翻页 UI（列表接口已支持 `limit`/`offset`，前端按默认上限展示）。
- 种子数据中已包含虚构的历史 `PICKUP_VERIFY_FAIL` 审计与异常记录，演示取件核验/异常流程时请选择无历史异常与失败记录的待取包裹（自动用例已按此规则选包）。
- SQL 视图与统计口径依赖数据库时区设置 `Asia/Shanghai`（与 B 的脚本一致）；跨时区部署需统一数据库/会话时区。
- 演示服务器为 Flask 内置开发服务器，绑定 `127.0.0.1`，未启用 HTTPS；如启用 HTTPS 部署需设置 `SESSION_COOKIE_SECURE=true`。
