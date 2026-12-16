# 共享契约 · contract

> 三人共同确认后冻结。任何字段、枚举、接口或脚本顺序的变更都必须走 PR 并通知另外两人（流程见 `CONTRIBUTING.md` 第 4 节）。
> 状态：**已冻结 v2.1 · 2026-12-16（MySQL 8 选型 + 第 5 节接口清单）**。v2.0（2026-12-16）将数据库选型统一改为 MySQL 8.0.40；v2.1 在 v2.0 基础上补全第 5 节接口清单（并入 v1.1 的接口约定，并按 MySQL 8 口径修订归属视图与哈希链校验描述），其余条款不变。§5 接口清单由 C 依据已实现后端补全，A、B 评审；变更走 `CONTRIBUTING.md` 第 4 节流程，按第 8 节追加版本。冻结后任何人不得私改。

## 1. 命名总则

- 落库标识符全小写 `snake_case`，表名用单数；文档中的 `Parcel`、`OverdueParcelsView` 仅为概念名。
- 主键 `<实体>_id`，外键与被引用列同名；索引 `idx_`、唯一约束 `uq_`、触发器 `trg_`、视图 `*_view`、策略 `*_policy`。
- SQL 脚本按两位数字前缀顺序执行，不插队、不改名。

## 2. 表清单（12 张核心业务表 + 2 张安全表）

| 类别 | 落库表名 |
|---|---|
| 账号与用户 | `account`、`customer`、`student_customer`、`staff_customer`、`employee` |
| 基础数据 | `courier_company`、`storage_area`、`storage_slot` |
| 业务 | `parcel`、`pickup_record`、`exception_record`、`parcel_event` |
| 安全 | `login_attempt`、`security_audit_log` |

> MySQL 8.0.40 实现：14 张业务/安全表之外另有内部辅助表 `audit_chain_seq`（审计链串行序号）；条件唯一约束由 STORED 生成列 `waiting_pickup_code_key`、`waiting_slot_key`、`open_parcel_key` 唯一索引实现；字段类型、生成列与错误码详见 `docs/MySQL8_迁移说明.md` 与 `docs/04_数据字典.md`。

关键约束：`UQ(company_id, tracking_no)`、`UQ(pickup_code_hash) WHERE status = 'WAITING'`、`PickupRecord.parcel_id` 唯一、`StorageSlot` 复合主键 `(area_id, slot_no)`、同一包裹最多一条未解决异常。

## 3. 状态与枚举（唯一来源）

| 类别 | 取值 |
|---|---|
| 包裹状态 | `WAITING` / `PICKED_UP` / `RETURNED` |
| 异常状态 | `OPEN` / `RESOLVED` |
| 账号角色 | `CUSTOMER` / `STAFF` / `ADMIN` |
| 登录结果 | `SUCCESS` / `FAIL_PASSWORD` / `FAIL_LOCKED` |
| 用户类型 `customer.customer_type` | `STUDENT` / `STAFF_MEMBER`（与 EER 子类对应） |
| 异常类型 | `DAMAGED` / `INFO_ERROR` / `MISPLACED` / `OTHER` |
| 包裹事件类型 | `INBOUND` / `PICKUP` / `RETURN` / `EXCEPTION_OPEN` / `EXCEPTION_RESOLVE` |
| 审计动作 | `LOGIN` / `LOGOUT` / `PICKUP_VERIFY_FAIL` / `PERMISSION_DENIED` / `PICKUP` / `RETURN` / `EXCEPTION_RESOLVE` |
| 审计结果 | `SUCCESS` / `DENIED` / `FAILED`（Q13 只统计失败类） |
| 审计目标类型 | `PARCEL` / `ACCOUNT` / `SLOT` / `COMPANY` / `VIEW` |
| 滞留阈值 | 入库超过 3 天仍为 `WAITING` |

状态转换：`WAITING → PICKED_UP`、`WAITING → RETURNED`、`OPEN → RESOLVED`。SQL `CHECK`、后端常量、报告数据字典三处引用本表，禁止另写字面量。

## 4. 取件码与安全规则

- 数据库不存明文：`pickup_code_hash`（HMAC，用于核验与条件唯一）、`pickup_code_enc`（加密，仅用于用户页面展示）。
- 核验用恒定时间比较；连续失败 5 次锁定 10 分钟，失败写 `PICKUP_VERIFY_FAIL` 审计日志。
- 审计表只追加：应用账号仅 `INSERT` / `SELECT`，`REVOKE UPDATE, DELETE`；`row_hash` 链式防篡改，由触发器维护。
- 会话变量 `@current_customer_id` 由后端 `SET @current_customer_id` 在事务内写入，不接收前端传入；MySQL 8 无原生 RLS，本人包裹由 `customer_parcel_masked_view` 按 `fn_current_customer_id()` 过滤并由后端再次校验归属。

## 5. 接口约定

- 前缀 `/api`；资源名复数 `snake_case`；写操作用 `POST`，查询用 `GET`。
- 统一响应：`{ "code": 0, "data": ..., "message": "ok" }`；失败时 `code` 非 0，`message` 为用户可读中文，**不回显 SQL 错误与表结构**。
- 统一错误码：`0` 成功 / `401` 未登录 / `403` 无权限 / `404` 资源不存在 / `409` 状态冲突（重复取件、货位占用）/ `422` 参数校验失败 / `423` 账号锁定 / `429` 请求过频。
- 登录态由后端会话确定，用户编号不从请求参数读取。

### 5.1 通用约定

- 前缀 `/api`；请求与响应均为 JSON（`Content-Type: application/json`）；资源名复数 `snake_case`。
- 成功响应 `HTTP 200`，`{"code": 0, "data": ..., "message": "ok"}`（部分写操作 `message` 为具体中文提示，如“入库成功”）。
- 失败响应：`HTTP 状态码` 与 `code` 相同（`401/403/404/409/422/423/429`），`data` 为 `null` 或附加信息对象（如取件核验剩余次数），`message` 为中文提示；不回显 SQL 错误、表名或堆栈。
- 页面路由：`/`（登录页）、`/customer.html`（用户页）、`/staff.html`（工作人员/管理员工作台）；静态资源前缀 `/static`。页面启用仅允许同源脚本与样式的 CSP（`default-src 'self'; script-src 'self'; style-src 'self'`），不得写内联脚本、内联事件或 `style` 属性。
- 会话：登录成功后由后端 Cookie 会话确定身份，用户编号不从请求参数读取；`SESSION_MINUTES`（默认 30）无操作过期；账号被停用后旧会话下一次请求即返回 `401`。
- CSRF：除 `POST /api/auth/login` 外的所有非 `GET/HEAD/OPTIONS` 请求必须携带请求头 `X-CSRF-Token`，值取自登录响应或 `GET /api/auth/me` 返回的 `csrf_token`；缺失或不匹配返回 `403`“请求校验失败，请刷新页面后重试”。
- 角色：公开 = 无需登录；登录 = 任意有效会话；`CUSTOMER` = 校园用户；`STAFF/ADMIN` = 工作人员或管理员；`ADMIN` = 仅管理员。角色不符返回 `403`“无权执行该操作”，并写 `PERMISSION_DENIED / DENIED` 审计日志。
- 分页：`limit` 默认 50（异常列表默认 100），范围 1—200；`offset` 默认 0。时间字段为 ISO 8601 字符串（带时区），金额/小数以数值返回。
- 登录失败保护：同一账号连续口令错误 5 次锁定 10 分钟，锁定期内登录返回 `423`；锁定与取件码核验失败计数相互独立。登录限流 60 次/分钟/IP，取件核验限流 30 次/分钟/账号，超限 `429`。
- 列表响应统一 `{ "items": [...], "count": n }`（审计日志与登录尝试为 `{items,total,limit,offset}`）。

### 5.2 认证与会话

| 方法 | 路径 | 角色 | 参数 | 返回 data |
|---|---|---|---|---|
| POST | `/api/auth/login` | 公开 | `{username, password}`（免 CSRF） | `{account_id, username, role, display_name, customer_id, employee_id, csrf_token}`；401 用户名或密码错误；403 账号已停用，请联系管理员；422 参数校验失败；423 登录失败次数过多，账号已锁定，请稍后再试；429 登录请求过于频繁，请稍后再试 |
| POST | `/api/auth/logout` | 登录 | 无 | `{logged_out: true}`，写 `LOGOUT` 审计 |
| GET | `/api/auth/me` | 登录 | 无 | `{account_id, username, role, display_name, customer_id, employee_id, employee_no, csrf_token}` |

### 5.3 用户本人包裹（`CUSTOMER`）

| 方法 | 路径 | 参数 | 返回 data |
|---|---|---|---|
| GET | `/api/me/parcels` | 查询 `status`：`WAITING`/`PICKED_UP`/`RETURNED`，留空或 `ALL` 为全部 | `{items:[{parcel_id, company_name, tracking_no, customer_name, masked_phone, status, arrived_at, area_id, slot_no, picked_up_at, has_open_exception, pickup_code}], count}`；仅本人包裹（会话 `customer_id` + 归属过滤视图 `customer_parcel_masked_view`（`@current_customer_id`）+ 后端归属校验）；`WAITING` 时 `pickup_code` 为解密后的 6 位取件码，其余状态为 `null` |
| GET | `/api/me/parcels/{parcel_id}` | 路径 `parcel_id` | 上述字段 + `handled_by_name`、`exceptions:[{exception_id, exception_type, description, status, reported_at, resolved_at, resolution}]`、`events:[{event_type, before_status, after_status, occurred_at, remark}]`；访问他人包裹 403“无权访问该包裹”并写越权审计；不存在 404“包裹不存在” |

### 5.4 工作人员包裹业务（`STAFF/ADMIN`）

| 方法 | 路径 | 参数 | 返回 data 与错误 |
|---|---|---|---|
| GET | `/api/reference/options` | 无 | `{companies:[{company_id, company_name}], customers:[{customer_id, name, customer_type, masked_phone}], areas:[{area_id, area_name}], slots:[{area_id, slot_no, is_enabled, is_occupied}], overdue_days}`（`is_occupied` 由是否存在 `WAITING` 包裹推导） |
| GET | `/api/parcels` | 查询 `company_id`、`tracking_no`（MySQL `LIKE` 子串，utf8mb4_0900_ai_ci 不区分大小写，通配符已转义）、`customer`（姓名关键字或用户编号）、`status`（`WAITING`/`PICKED_UP`/`RETURNED`/`ALL`）、`limit` | `{items:[summary], count}`；`summary = {parcel_id, company_id, company_name, tracking_no, customer_id, customer_name, masked_phone, area_id, area_name, slot_no, status, arrived_at, picked_up_at, has_open_exception, is_overdue}` |
| POST | `/api/parcels` | `{company_id, tracking_no, customer_id, area_id, slot_no}` | 入库并分配货位：`{parcel_id, company_id, company_name, tracking_no, customer_id, customer_name, area_id, area_name, slot_no, status:"WAITING", arrived_at, pickup_code}`；`pickup_code` 明文仅本次返回（库中只存 HMAC 与密文）。422 参数/公司、收件人或区域不存在；404 货位不存在；409 货位已停用，无法入库 / 货位已被占用，请选择其他货位 / 该快递公司的运单号已入库，不能重复登记 |
| GET | `/api/parcels/{parcel_id}` | 路径 | `summary` + `customer_type, received_by, received_by_name, pickup_record:{pickup_id, handled_by, handled_by_name, picked_up_at}\|null, exceptions:[...], events:[...]`；404 包裹不存在 |
| POST | `/api/parcels/{parcel_id}/pickup` | `{pickup_code}` | 核验取件码并办理取件：`{parcel_id, pickup_id, status:"PICKED_UP", picked_up_at, slot_released:true}`。404 包裹不存在；409 包裹当前状态不可办理取件 / 该包裹存在未解决异常，暂不能取件；422 取件码错误，`data:{remaining_attempts}`，连续第 5 次为 `{remaining_attempts:0, locked_minutes:10}` 并锁定该包裹核验 10 分钟；锁定期间正确取件码也返回 423，`data:{remaining_attempts:0, locked_until, retry_after_minutes}`；429 取件核验请求过于频繁，请稍后再试。每次失败写 `PICKUP_VERIFY_FAIL / FAILED` 审计（不写登录失败计数） |
| POST | `/api/parcels/{parcel_id}/return` | `{reason}`（1—200 字） | `{parcel_id, status:"RETURNED", slot_released:true}`，写 `RETURN` 事件（`remark=reason`）与 `RETURN` 审计；404；409 仅待取件状态的包裹可以办理退回 |
| POST | `/api/parcels/{parcel_id}/exceptions` | `{exception_type, description}`；`exception_type` 取 `DAMAGED`/`INFO_ERROR`/`MISPLACED`/`OTHER`，`description` 1—500 字 | `{exception_id, parcel_id, exception_type, description, status:"OPEN", reported_at}`，写 `EXCEPTION_OPEN` 事件；404；409 仅待取件状态的包裹可以登记异常 / 该包裹已有未解决的异常 |

### 5.5 异常处理（`STAFF/ADMIN`）

| 方法 | 路径 | 参数 | 返回 data 与错误 |
|---|---|---|---|
| GET | `/api/exceptions` | 查询 `status`：`OPEN`/`RESOLVED`/`ALL`，`parcel_id`，`limit`（默认 100） | `{items:[{exception_id, parcel_id, tracking_no, parcel_status, customer_name, company_name, exception_type, description, status, reported_by, reported_by_name, reported_at, resolved_by, resolved_by_name, resolved_at, resolution}], count}` |
| POST | `/api/exceptions/{exception_id}/resolve` | `{resolution}`（1—500 字） | `{exception_id, parcel_id, status:"RESOLVED"}`，写 `EXCEPTION_RESOLVE` 事件与 `EXCEPTION_RESOLVE / SUCCESS` 审计；404 异常记录不存在；409 该异常已解决，不能重复处理 |

### 5.6 统计分析（`STAFF/ADMIN`）

| 方法 | 路径 | 返回 data |
|---|---|---|
| GET | `/api/statistics/overview` | `{waiting_count, picked_up_count, returned_count, total_parcels, today_inbound, overdue_count, open_exception_count, exception_count, enabled_slot_count, occupied_slot_count, customer_count, occupancy_percent}` |
| GET | `/api/statistics/companies` | `{items:[{company_id, company_name, inbound_count, picked_up_count, waiting_count, returned_count, overdue_count}], count}`（视图 `company_parcel_statistics_view`，只读角色 `report_reader`） |
| GET | `/api/statistics/monthly` | `{items:[{month:"YYYY-MM", inbound_count, pickup_count}], count}`（入库按 `arrived_at`、取件按 `picked_up_at`，按 Asia/Shanghai 归月） |
| GET | `/api/statistics/occupancy` | `{items:[{area_id, area_name, enabled_slots, occupied_slots, occupancy_percent}], count}`（分母只含启用货位，百分比保留两位） |
| GET | `/api/statistics/overdue` | `{items:[{parcel_id, company_name, tracking_no, customer_name, masked_phone, area_id, slot_no, arrived_at, has_open_exception, overdue_days}], count}`（`overdue_parcels_view`，阈值 3 天） |
| GET | `/api/statistics/security` | `{daily:[{event_date, login_failures, pickup_verify_failures, permission_denials}], last_7_days:{login_failures, pickup_verify_failures, permission_denials}}`（只统计 `DENIED`/`FAILED`） |

### 5.7 基础数据维护与审计查询（`ADMIN`）

| 方法 | 路径 | 参数 | 返回 data 与错误 |
|---|---|---|---|
| GET | `/api/admin/customers` | 查询 `keyword`（姓名/用户名/学号/工号，`LIKE` 子串，通配符已转义） | `{items:[{customer_id, account_id, username, is_active, name, masked_phone, customer_type, student_no, major, staff_no, department, parcel_count}], count}` |
| POST | `/api/admin/customers` | `{username, password, name, phone, customer_type, student_no?, major?, staff_no?, department?}`；用户名 3—64 且匹配 `^[A-Za-z0-9_.-]+$`，口令 8—128，手机号 `^1[3-9]\d{9}$`；`STUDENT` 必填 `student_no`，`STAFF_MEMBER` 必填 `staff_no` | 账号 + `customer` + 对应子类（`student_customer`/`staff_customer`）在**同一事务**写入，任一失败整体回滚：`{account_id, customer_id, username, name, masked_phone, customer_type, student_no, major, staff_no, department}`；409 用户名已存在 / 学号已存在 / 教职工工号已存在 |
| PATCH | `/api/admin/customers/{customer_id}` | `{name?, phone?}`，至少一项 | `{customer_id, account_id, name, masked_phone, customer_type}`；404 用户不存在；422 没有可更新的字段 |
| GET | `/api/admin/employees` | 无 | `{items:[{employee_id, account_id, username, role, is_active, employee_no, name, masked_phone}], count}` |
| POST | `/api/admin/employees` | `{username, password, role, employee_no, name, phone?}`；`role` 仅 `STAFF`/`ADMIN` | 账号 + 员工同事务写入：`{account_id, employee_id, username, role, employee_no, name, masked_phone}`；422 员工角色仅支持 STAFF 或 ADMIN；409 用户名已存在 / 员工工号已存在 |
| POST | `/api/admin/accounts/{account_id}/status` | `{is_active: bool}` | `{account_id, is_active}`；422 不能停用当前登录的账号；404 账号不存在 |
| GET | `/api/admin/courier_companies` | 无 | `{items:[{company_id, company_name, contact_phone}], count}` |
| POST | `/api/admin/courier_companies` | `{company_name, contact_phone?}` | `{company_id, company_name, contact_phone}`；409 快递公司名称已存在 |
| PATCH | `/api/admin/courier_companies/{company_id}` | `{company_name, contact_phone?}` | `{company_id, company_name, contact_phone}`；404 快递公司不存在 |
| DELETE | `/api/admin/courier_companies/{company_id}` | 路径 | `{company_id, deleted: true}`；404；409 该数据已被业务记录引用，无法删除 |
| GET | `/api/admin/storage_areas` | 无 | `{items:[{area_id, area_name, location_description}], count}` |
| POST | `/api/admin/storage_areas` | `{area_name, location_description?}` | `{area_id, area_name, location_description}`；409 区域名称已存在 |
| GET | `/api/admin/storage_slots` | 查询 `area_id` | `{items:[{area_id, area_name, slot_no, is_enabled, is_occupied}], count}` |
| POST | `/api/admin/storage_slots` | `{area_id, slot_no}`；`slot_no` 匹配 `^[A-Za-z0-9_-]{1,16}$` | `{area_id, slot_no, is_enabled:true, is_occupied:false}`；422 所属区域不存在；409 该区域下货位编号已存在 |
| PATCH | `/api/admin/storage_slots/{area_id}/{slot_no}` | `{is_enabled: bool}` | `{area_id, slot_no, is_enabled}`；404 货位不存在；409 货位当前有待取包裹，不能停用 |
| GET | `/api/admin/audit_logs` | 查询 `action`、`result`、`target_type`（取值见第 3 节枚举）、`actor`（用户名关键字或账号编号）、`limit`、`offset` | `{items:[{log_id, occurred_at, actor_account_id, actor_username, action, target_type, target_id, result, ip_address, detail, prev_hash, row_hash}], total, limit, offset}`，按 `log_id` 倒序 |
| GET | `/api/admin/audit_logs/verify` | 无 | 查询数据库链校验视图 `v_audit_chain_check`：`{valid, bad_log_id, problem, total_logs, last_log_id, last_row_hash}` |
| GET | `/api/admin/login_attempts` | 查询 `username`（尝试用户名，`LIKE` 子串，通配符已转义）、`result`（`SUCCESS`/`FAIL_PASSWORD`/`FAIL_LOCKED`）、`limit`、`offset` | `{items:[{attempt_id, account_id, account_username, username_attempted, attempted_at, ip_address, result, reason}], total, limit, offset}` |

所有列表与详情响应均不返回 `password_hash`、`pickup_code_hash`、`pickup_code_enc`、`pwd_algo`，手机号一律脱敏为前 3 位 + `****` + 后 4 位。

## 6. SQL 脚本顺序与初始化数据

| 编号 | 文件 | 内容 |
|---|---|---|
| 00 | `00_schema.sql` | 建表、主外键、`CHECK` |
| 10 | `10_constraints.sql` | 生成列 + 唯一索引（等价条件唯一）、审计触发器与链校验视图 |
| 20 | `20_seed.sql` | 虚构初始化数据 |
| 30 | `30_queries.sql` | Q1—Q13 业务与安全查询 |
| 40 | `40_views_indexes.sql` | 视图、索引、`EXPLAIN` |
| 50 | `50_transactions.sql` | 入库/取件存储过程、并发实验 A/B/C |
| 60 | `60_security.sql` | `CREATE USER` / `GRANT` / `REVOKE`、归属过滤视图、只读账号 |

初始化规模（拟定）：学生 30 / 教职工 10 / 工作人员 4 / 快递公司 4 / 区域 3 / 货位 100 / 包裹 160 / 异常 12 / 登录尝试 20 / 审计日志 40，其中越权拒绝 8、核验失败 10。需覆盖零收件用户、超 5 件用户、跨月数据、滞留、开放异常、停用货位、锁定账号。

## 7. 验收口径

- Q7 平均值包含零收件用户；Q9 入库按 `arrived_at`、取件按 `picked_up_at` 统计；Q11 占用率按启用货位计算。
- 至少提交 10 条查询及结果；至少 2 个业务视图；至少 2 个索引并有 `EXPLAIN` 前后对比。
- 安全测试 S1—S7 每项保留输入、预期、实际结果与证据。

## 8. 变更记录

| 版本 | 日期 | 变更 | 提出人 | 影响范围 |
|---|---|---|---|---|
| v1.0 | 2026-11-28 | 初始契约；补齐用户类型、异常/事件类型、审计结果与目标类型枚举，字段级定义见 `04_数据字典.md` | A 发布，B/C 评审 | 全部：SQL `CHECK`、后端常量、报告数据字典 |
| v2.1 | 2026-12-16 | 在 v2.0 MySQL 8 选型基础上补全第 5 节接口清单（并入 v1.1 的认证、本人包裹、入库/检索/详情/取件/退回/异常、异常列表与解决、统计、基础数据维护、审计与登录尝试查询），明确 CSRF 头、失败响应 `code` 与 HTTP 状态码一致、分页与脱敏规则；按 MySQL 8 口径修订会话变量 `@current_customer_id`、归属过滤视图、`v_audit_chain_check` 与 `LIKE` 描述；其余条款不变 | C（杨） | 后端 API、前端页面、测试记录、报告第 5 章 |
| v2.0 | 2026-12-16 | 数据库选型统一改为 MySQL 8.0.40：类型 DATETIME(6)、INT AUTO_INCREMENT、生成列+唯一索引、存储过程与触发器、会话变量 @current_customer_id、错误码改用 MySQL errno | A 发布，B/C 评审 | 全部 SQL 脚本、验证脚本、报告数据字典与测试记录 |
| v1.1 | 2026-12-16 | 补全第 5 节接口清单（认证、本人包裹、入库/检索/详情/取件/退回/异常、异常列表与解决、统计、基础数据维护、审计与登录尝试查询），明确 CSRF 头、失败响应 `code` 与 HTTP 状态码一致、分页与脱敏规则；其余条款不变 | C（杨） | 后端 API、前端页面、测试记录、报告第 5 章 |
| v1.0 | 2026-11-28 | 初始契约；补齐用户类型、异常/事件类型、审计结果与目标类型枚举，字段级定义见 `04_数据字典.md` | A 发布，B/C 评审 | 全部：SQL `CHECK`、后端常量、报告数据字典 |
