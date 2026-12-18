# C（杨）测试记录与证据对照

对照 A 的[09_测试记录模板](09_测试记录模板.md)与[小组剩余任务清单](小组剩余任务清单.md)，本文件给出 C 负责的 20 项应用端用例（F-01—F-10、T-03、P-01—P-04、S1—S4、S7）的输入、预期、实际、证据、结论与测试时间，并说明与 B（王）证据的分工与核对项。数据库与并发相关项（X-A/B/C、S5、S6、Q1—Q13）的 MySQL 8 版证据见 [`MySQL8_迁移说明.md`](MySQL8_迁移说明.md) 与 `assets/mysql_evidence/`；PG 阶段历史记录见 [`B_测试记录与证据对照.md`](B_测试记录与证据对照.md)。

- **执行方式**：`scripts/run_c_app_tests.py` 全自动执行。每次运行在独立 MySQL 测试库 `campus_parcel_c_apptest` 上重建对象与虚构种子（`generate_seed.py` → `run_b.py` → `setup_app_roles.py`），通过 Flask 应用真实路由 + 真实 MySQL 8.0 执行每个用例的 HTTP 请求、数据库核对与断言；结束后恢复仓库内 `sql/20_seed.sql`，并重新按原开发库执行 `setup_app_roles.py` 恢复应用账号授权（`sql/60_security.sql` 会全局回收应用账号权限），不修改开发库 `campus_parcel` 数据。
- **最近一次运行**：编号 `20261216-172011`，时间 2026-12-16 17:20:11—17:20:19（Asia/Shanghai），测试人 C（杨），环境 Python 3.14.6 + MySQL 8.0.40（Windows 11 本机 MySQL 实例，InnoDB / READ COMMITTED，会话时区 `+08:00`）。
- **结果**：20 / 20 通过，共 188 条断言；同时后端单元测试 `pytest backend/tests` 21 / 21 通过。
- **证据目录** `assets/c_evidence/`：
  - [应用测试记录.md](../assets/c_evidence/应用测试记录.md)：脚本自动生成的完整记录（含每条用例全部断言明细）；
  - [app_test_records.json](../assets/c_evidence/app_test_records.json)：机器可读汇总；
  - `logs/<用例编号>.json`：每项用例的逐步请求（方法、路径、脱敏请求体）、响应（状态码、脱敏响应体）、数据库核对 SQL 与结果、断言列表与起止时间；
  - `screenshots/`：18 张真实浏览器（Headless Chrome）页面截图，2026-12-16 采集于当前 MySQL 8.0.40 环境（本机开发库 `campus_parcel`，应用 `127.0.0.1:5000`）；仅作页面呈现与角色可见性证据，接口与数据库契约仍以本次 MySQL 自动用例日志为准（见第 2 节）。
- **脱敏**：证据日志中的口令、CSRF 令牌、正确取件码均以 `***` 或占位文本替代；不含会话 Cookie、`.env` 密钥与真实个人信息；测试中使用的姓名、手机号均为虚构值，错误取件码示例为 `000000`。

## 1. 20 项用例逐项对照

| 用例编号 | 输入 | 预期结果 | 实际结果 | 证据编号 / 日志 | 结论 | 测试人 / 时间 |
|---|---|---|---|---|---|---|
| F-01 | 管理员 `test_employee_04`、工作人员 `test_employee_01`、用户 `test_customer_01` 分别调用 `POST /api/auth/login` 与 `/api/auth/me`；访问页面入口 `/`、`/staff.html`、`/customer.html`；客户访问 `/api/me/parcels` 与工作人员接口 `/api/parcels`；客户退出后再次调用 `/api/auth/me`。 | 三种角色均登录成功并返回各自角色与页面身份；管理员/工作人员可用工作人员接口，用户仅可用本人包裹接口（访问工作人员接口返回 403）；退出后会话失效返回 401。 | 页面入口 `/` 返回 200 且为 `text/html`；`/staff.html`、`/customer.html` 均 200；三类角色登录结果 `["ADMIN", "STAFF", "CUSTOMER"]`；客户访问 `/api/parcels` → 403，访问 `/api/me/parcels` → 200；退出后 `/api/auth/me` → 401；写 `LOGOUT` 审计。 | `C-F-01` · [logs/F-01.json](../assets/c_evidence/logs/F-01.json)；截图 `F-01_登录页.png`、`F-01_管理员工作台.png` | 通过 | C（杨） 2026-12-16 17:20:15 |
| F-02 | 管理员 `POST /api/admin/customers`：学生 `c_stu_1216172015`（学号 `CS1216172015`，专业 计算机科学与技术）、教职工 `c_emp_1216172015`（工号 `ES1216172015`，部门 后勤保障处），口令为测试口令；再重复学号、重复用户名注册；最后用新学生登录。 | 账号、`customer` 与对应子类（`student_customer`/`staff_customer`）同事务写入；重复学号/用户名 409 且无残留；新学生可登录。 | 学生 `customer_id=41`、教职工 `customer_id=42`，账号角色 `CUSTOMER`、`pwd_algo=argon2id_v1`、`$argon2id$` 摘要与对应子类一致；重复学号 409，`account=0, customer=0, student_customer` 仅原 1 条；重复用户名 409；新学生登录 200 `role=CUSTOMER`。 | `C-F-02` · [logs/F-02.json](../assets/c_evidence/logs/F-02.json)；截图 `F-02_基础数据用户维护.png` | 通过 | C（杨） 2026-12-16 17:20:16 |
| F-03 | 工作人员 `GET /api/reference/options` 选取区域 3 空闲启用货位，`POST /api/parcels` 入库（company 1、customer 1、tracking `C-APP-1216172015`）；核对取件码与库中密文/HMAC、事件；重复运单入库、向已占用货位入库。 | 入库成功返回一次性 6 位取件码，状态 `WAITING`；密文解密与 HMAC 一致，写 `INBOUND` 事件，货位占用；重复运单/货位 409。 | HTTP 200 `parcel_id=161`，货位 3-06；取件码 6 位（日志已脱敏），AES-GCM 解密一致且 HMAC 核验通过；`parcel` 表仅含 `pickup_code_enc`、`pickup_code_hash` 与条件唯一键生成列 `waiting_pickup_code_key`（无明文列）；`INBOUND` 事件 1 条，选项 `is_occupied=true`；重复运单 409、占用货位 409。 | `C-F-03` · [logs/F-03.json](../assets/c_evidence/logs/F-03.json)；截图 `F-03_入库结果与取件码.png` | 通过 | C（杨） 2026-12-16 17:20:16 |
| F-04 | 用户 `test_customer_01`（`customer_id=1`）调用 `/api/me/parcels` 与本人待取包裹详情；与数据库按 `customer_id` 对照集合、取件码与脱敏字段。 | 仅返回本人包裹；待取件附 6 位取件码且与密文解密一致，历史件取件码 `null`；手机号脱敏；不包含他人包裹。 | 返回 13 件，与库中本人包裹集合 `[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 161]` 完全一致；13 件待取取件码均与密文解密一致（日志已脱敏）；手机号均为 `3位+****+4位`；详情 `parcel_id=161` 取件码一致。 | `C-F-04` · [logs/F-04.json](../assets/c_evidence/logs/F-04.json)；截图 `F-04_用户本人包裹页.png`、`F-04_用户包裹详情.png` | 通过 | C（杨） 2026-12-16 17:20:16 |
| F-05 | 工作人员 `/api/parcels` 依次按 `company_id=2`、`tracking_no`（新入库运单及通配符 `%`）、收件人姓名、`company_id=1+customer+status=WAITING` 组合过滤，与数据库独立查询对照。 | 各条件及组合结果与数据库一致；`LIKE` 通配符被转义不返回全部。 | 公司 2 共 53 条一致；运单精确命中 `[161]`；单独 `%` 返回 0 条（已转义）；组合条件命中 5 条，与数据库 oracle 一致且有序。 | `C-F-05` · [logs/F-05.json](../assets/c_evidence/logs/F-05.json)；截图 `F-05_包裹检索与详情.png` | 通过 | C（杨） 2026-12-16 17:20:16 |
| F-06 | 工作人员对无异常待取包裹提交由密文解密得到的正确 6 位取件码取件（日志脱敏）；随后重复取件。 | 取件成功 200：写 `pickup_record`、状态 `PICKED_UP`、`PICKUP` 事件与审计各 1 条（同事务），货位释放；重复取件 409。 | HTTP 200 `pickup_id=76`，`status=PICKED_UP`，`slot_released=true`；取件记录 1、`PICKUP` 事件 1、审计 1（操作者为工作人员账号）；货位 1-19 待取占用数 0；重复取件 409。 | `C-F-06` · [logs/F-06.json](../assets/c_evidence/logs/F-06.json)；截图 `F-06_取件选中包裹.png`、`F-06_取件成功货位释放.png` | 通过 | C（杨） 2026-12-16 17:20:16 |
| F-07 | 工作人员登记 `DAMAGED` 异常、重复登记；OPEN 时取件；查询异常列表；解决异常并重复解决；解决后再取件。 | 登记 OPEN；重复登记 409；OPEN 阻断取件 409 且状态不变；解决后 `RESOLVED` 写事件与审计；随后取件成功释放货位。 | 登记 200 `exception_id=14` `OPEN`；重复登记 409；OPEN 期间取件 409；`/api/exceptions?parcel_id=` 查到 1 条 OPEN；解决 200 `RESOLVED`，含处理人/时间/说明，`EXCEPTION_OPEN`/`EXCEPTION_RESOLVE` 事件各 1；重复解决 409；随后取件 200 `PICKED_UP` 货位 1-20 释放。 | `C-F-07` · [logs/F-07.json](../assets/c_evidence/logs/F-07.json)；截图 `F-07_异常详情.png`、`F-07_异常列表.png` | 通过 | C（杨） 2026-12-16 17:20:16 |
| F-08 | 工作人员对无异常待取包裹提交退回原因；重复退回；对已退回包裹尝试取件。 | 退回成功：状态 `RETURNED`，写 `RETURN` 事件（人员/时间/原因）与 `RETURN` 审计，货位释放；重复退回或取件 409。 | HTTP 200 `parcel_id=21` `RETURNED` `slot_released=true`；`RETURN` 事件 `remark` 等于原因且时间/操作人齐全；审计 1 条；货位占用 0；重复退回 409“仅待取件状态的包裹可以办理退回”；取件 409。 | `C-F-08` · [logs/F-08.json](../assets/c_evidence/logs/F-08.json)；截图 `F-08_退回列表.png` | 通过 | C（杨） 2026-12-16 17:20:17 |
| F-09 | 工作人员调用 6 个统计接口（`overview`、`companies`、`monthly`、`occupancy`、`overdue`、`security`），逐字段与 MySQL 8 独立 SQL 对照。 | 总览计数、公司统计、月度趋势、区域占用率、滞留列表与安全事件统计均与数据库一致；公司合计等于总数；近 7 天汇总等于按日之和。 | 总览 12 项一致（总包裹 161、待取 68、占用 68/97、滞留 50、开放异常 6）；公司 4 行合计 161；4 个月份一致（入库 161、取件 77）；3 个区域占用率按启用货位计算一致；滞留 50 件、`overdue_days≥3`、手机号脱敏；安全按日视图一致，近 7 天失败类：登录 10、核验 10、越权 9。 | `C-F-09` · [logs/F-09.json](../assets/c_evidence/logs/F-09.json)；截图 `F-09_统计分析.png` | 通过 | C（杨） 2026-12-16 17:20:17 |
| F-10 | 管理员停用空闲货位并尝试入库、停用待取占用货位；停用/恢复学生账号并检查旧会话；删除被引用公司与新建未引用公司（增改删）；尝试停用当前登录管理员；查询审计日志、哈希链校验与登录尝试。 | 停用货位后入库 409、占用货位不可停用；停用账号立即生效（旧会话 401）；被引用数据删除 409、未引用数据可增改删；不能停用自己（422）；审计/登录尝试可查询，哈希链校验有效。 | 货位 3-07 `is_enabled=false`，入库 409“货位已停用，无法入库”，占用货位停用 409；账号停用后 `/api/auth/me` 401，恢复后可再登录；停用自己 422；公司 1 删除 409，新建公司改名+改电话后删除成功 `deleted=true`；审计日志 5 条、共 51 条，含 `prev_hash`/`row_hash`，按 `action=LOGIN` 过滤生效；`verify` 返回 `valid=true`、`total_logs=51`、`last_log_id=51`；登录尝试按用户名过滤命中 3/3。 | `C-F-10` · [logs/F-10.json](../assets/c_evidence/logs/F-10.json)；截图 `F-10_区域与货位维护.png`、`S7_审计日志查询.png`、`S7_登录尝试查询.png` | 通过 | C（杨） 2026-12-16 17:20:17 |
| T-03 | 记录包裹/取件/事件/货位/登录失败计数快照；对无异常待取包裹提交错误 6 位取件码，再核对数据库。 | 错误码 422（剩余 4 次），`PICKUP_VERIFY_FAIL/FAILED` 审计提交 1 条；包裹仍 `WAITING`、无取件记录、事件数不变、货位仍占用；登录失败计数与 `login_attempt` 不变。 | HTTP 422 `remaining_attempts=4`；失败审计 1 条、无 `PICKUP` 审计；状态/取件记录/事件数不变，货位占用 1；账号 `failed_attempts=0, locked_until=null`，`login_attempt` 行数不变。 | `C-T-03` · [logs/T-03.json](../assets/c_evidence/logs/T-03.json) | 通过 | C（杨） 2026-12-16 17:20:17 |
| P-01 | 用户 1 请求 `/api/me/parcels/<用户乙待取包裹>`，并请求不存在编号 999999。 | 访问他人包裹 403，响应不含用户乙数据，写 `PERMISSION_DENIED` 审计；不存在 404。 | HTTP 403“无权访问该包裹” `data=null`，响应无对方运单号/姓名/取件码；审计 actor=1、target=PARCEL 且 detail 含“他人包裹”；999999 → 404。 | `C-P-01` · [logs/P-01.json](../assets/c_evidence/logs/P-01.json) | 通过 | C（杨） 2026-12-16 17:20:17 |
| P-02 | 用户 1 携带会话与 CSRF 令牌 `POST /api/parcels`（合法入库参数，tracking `C-FORBID-1216172015`）。 | 403 拒绝、写 `PERMISSION_DENIED` 审计、包裹与事件均未创建、货位未被占用。 | HTTP 403“无权执行该操作”；库中无该运单包裹；审计 `PERMISSION_DENIED` target=PARCEL detail 含 `POST /api/parcels`。 | `C-P-02` · [logs/P-02.json](../assets/c_evidence/logs/P-02.json) | 通过 | C（杨） 2026-12-16 17:20:17 |
| P-03 | 工作人员携带会话与 CSRF 令牌调用 `GET /api/admin/customers` 与 `POST /api/admin/courier_companies`。 | 均 403、写 `PERMISSION_DENIED` 审计、公司未创建。 | 两个请求均 403“无权执行该操作”；公司未创建；两次越权均写审计（覆盖两条路径）。 | `C-P-03` · [logs/P-03.json](../assets/c_evidence/logs/P-03.json)；截图 `P-03_工作人员角色视图.png` | 通过 | C（杨） 2026-12-16 17:20:17 |
| P-04 | 管理员创建学生 `c_p04_1216172015` 并登录；管理员停用该账号；旧会话访问 `/api/auth/me`；正确口令重新登录；恢复启用后再登录。 | 停用后登录 403 不建会话，`login_attempt` 记 `FAIL_LOCKED`（account disabled）、`LOGIN` 审计 `DENIED`；旧会话立即 401；恢复后可登录。 | 停用后旧会话 401；登录 403“账号已停用，请联系管理员”；`login_attempt`：`FAIL_LOCKED` / `account disabled`，审计 detail 含“账号已停用”；恢复启用后登录 200。 | `C-P-04` · [logs/P-04.json](../assets/c_evidence/logs/P-04.json) | 通过 | C（杨） 2026-12-16 17:20:18 |
| S1 | 未登录客户端 `POST /api/auth/login`，`username` 与 `password` 均为 `' OR '1'='1`；再访问 `/api/auth/me`，核对 `login_attempt` 与审计。 | 401 仅提示“用户名或密码错误”，无 SQL 错误/表结构泄露、不建会话；`login_attempt` 以参数化方式记录注入串为未知用户名；写 `LOGIN/FAILED` 审计。 | HTTP 401 `data=null`；响应无 SQLSTATE/SELECT/FROM/mysql/pymysql/password_hash/Traceback 等泄露；`login_attempt` 记录注入串、`FAIL_PASSWORD`、`unknown username`；`/api/auth/me` 401。 | `C-S1` · [logs/S1.json](../assets/c_evidence/logs/S1.json) | 通过 | C（杨） 2026-12-16 17:20:18 |
| S2 | 用户 1 将本人包裹详情 URL 改为他人待取包裹编号；同时请求本人详情作对照并核对越权审计。 | 篡改后 403 且不返回他人数据（无运单号/姓名/取件码），写 `PERMISSION_DENIED` 审计；本人仍可读。 | 本人详情 200；他人包裹 403 `data=null`，无敏感数据；审计 actor=1、target=PARCEL、detail 含“他人包裹”。 | `C-S2` · [logs/S2.json](../assets/c_evidence/logs/S2.json) | 通过 | C（杨） 2026-12-16 17:20:18 |
| S3 | 用户 1 携带会话与 CSRF 令牌调用 `POST /api/admin/courier_companies` 与 `GET /api/admin/customers`。 | 403 且基础数据未变化；审计 `PERMISSION_DENIED`（actor=用户账号，`target_type=COMPANY`，detail 含方法与路径）。 | 两接口均 403“无权执行该操作”；公司未创建；审计 target=COMPANY、detail 含 `POST /api/admin/courier_companies`。 | `C-S3` · [logs/S3.json](../assets/c_evidence/logs/S3.json) | 通过 | C（杨） 2026-12-16 17:20:18 |
| S4 | 工作人员对无异常待取包裹连续 5 次提交错误取件码，第 6 次提交正确取件码；核对响应、审计、计数与包裹状态。 | 前 4 次 422（剩余 4/3/2/1），第 5 次 422 且 `remaining_attempts=0, locked_minutes=10`；第 6 次即使正确也 423；`PICKUP_VERIFY_FAIL/FAILED` 恰 5 条（连续 1—5）；包裹仍 `WAITING` 无取件记录；不影响登录失败计数。 | 错误次数序列 `[4,3,2,1]`，第 5 次 422 `locked_minutes=10`；第 6 次 423 “该包裹取件核验已锁定，请约 10 分钟后再试”，`retry_after_minutes=10`，`locked_until` 为第 5 次失败时间 +10 分钟（MySQL DATETIME 本地 `+08:00` 与接口时间一致）；审计恰 5 条；货位仍占用；员工账号 `failed_attempts=0`。 | `C-S4` · [logs/S4.json](../assets/c_evidence/logs/S4.json)；截图 `S4_取件码错误剩余次数.png` | 通过 | C（杨） 2026-12-16 17:20:18 |
| S7 | 扫描本次运行全部接口响应（JSON 键与字符串值），并额外调用基础数据列表、审计日志、登录尝试等接口；检查 4 个数据库视图列名及客户脱敏视图样本。 | 所有响应不出现 `password_hash`、`pickup_code_hash`、`pickup_code_enc`、`pwd_algo` 与完整 11 位手机号；视图无敏感存储列，脱敏视图输出 `3位+****+4位`。 | 扫描 107 个响应，敏感字段 0 处、完整手机号 0 处；响应含 `masked_phone`；4 个视图 23 列中敏感列 0；`customer_parcel_masked_view`（`app_customer` 账号事务内 `SET @current_customer_id = 1`）返回 13 行（=本人包裹数），手机号/运单号均脱敏。 | `C-S7` · [logs/S7.json](../assets/c_evidence/logs/S7.json)；截图 `S7_审计日志查询.png`、`S7_登录尝试查询.png` | 通过 | C（杨） 2026-12-16 17:20:18 |

## 2. 关键页面截图（交组长归档与视频分镜引用）

截图位于 `assets/c_evidence/screenshots/`，共 18 张，文件名即 `<用例编号>_<简述>.png`，由 Headless Chrome 访问本应用真实页面采集。**来源说明**：这 18 张截图为 2026-12-16 在 MySQL 8.0.40 环境（本机开发库 `campus_parcel`，应用 `127.0.0.1:5000`）访问当前代码页面采集的页面证据；它们只用于页面呈现与角色可见性说明，接口与数据库断言仍以本次 MySQL 自动测试日志（`assets/c_evidence/logs/`）为准。完整清单与对应页面见[应用测试记录.md](../assets/c_evidence/应用测试记录.md)第 2 节。

## 3. S1—S7 对照（供 A 归档与 `05_STRIDE_威胁建模.md` 第 3.4 节）

| 编号 | 用例 | 证据归属 | 结论与证据 |
|---|---|---|---|
| S1 | 登录框 SQL 注入 | C | 通过：401 无 SQL 泄露，注入串以绑定参数记录；[logs/S1.json](../assets/c_evidence/logs/S1.json) |
| S2 | 篡改 URL 读取他人包裹 | C | 通过：403 无他人数据 + `PERMISSION_DENIED` 审计；[logs/S2.json](../assets/c_evidence/logs/S2.json) |
| S3 | 普通用户调用管理员接口 | C | 通过：403 + `PERMISSION_DENIED` 审计（`target_type=COMPANY`）；[logs/S3.json](../assets/c_evidence/logs/S3.json) |
| S4 | 连续 5 次错误取件码 | C | 通过：5 条 `PICKUP_VERIFY_FAIL` 审计，第 6 次 423 锁定 10 分钟，计数独立于登录失败；[logs/S4.json](../assets/c_evidence/logs/S4.json) |
| S5 | 应用账号改删审计日志 | B | MySQL 8 实测权限拒绝（errno 1044），见 [MySQL8_迁移说明.md](MySQL8_迁移说明.md) 与 `assets/mysql_evidence/`；[B_测试记录与证据对照.md](B_测试记录与证据对照.md) 为 PG 阶段历史记录 |
| S6 | 修改日志后哈希链校验 | B | MySQL 8 实测触发器 + `v_audit_chain_check` 检出篡改，见 [MySQL8_迁移说明.md](MySQL8_迁移说明.md)；应用端校验接口见 F-10（`valid=true`） |
| S7 | 接口返回值与视图输出脱敏 | C | 通过：107 个响应无敏感字段/完整手机号，4 个视图列与脱敏视图样本核对；[logs/S7.json](../assets/c_evidence/logs/S7.json) |

## 4. 与 B（王）核对事项

1. **取件完成后货位释放**：F-06、F-07、F-08 均核对库中该货位无 `WAITING` 占用且 `/api/reference/options` 的 `is_occupied=false`，与 B 的入库/取件事务结果一致。
2. **取件失败计数独立于登录失败**：T-03、S4 在产生取件核验失败后核对 `account.failed_attempts`、`locked_until` 与 `login_attempt` 行数均未变化；连续失败次数只取同一包裹的 `PICKUP_VERIFY_FAIL/FAILED` 审计条数。
3. **应用最小权限账号**：MySQL 8 无原生 RLS，应用按请求角色分别使用 `app_customer`、`app_staff`、`report_reader` 账号连接，`app_admin` 由 `scripts/setup_app_roles.py` 按管理员维护需要补充（`sql/60_security.sql` 仅创建前三个账号且授权硬编码到 `campus_parcel`，本脚本按 `B_DATABASE_URL` 实际库幂等授权并统一设置口令）。本人包裹通过视图内 `@current_customer_id` 会话变量过滤 + 后端归属校验双重控制；未改动 B 的 `sql/00—60` 业务逻辑脚本，仅修正 `sql/40_views_indexes.sql` 中 `security_event_statistics_view` 对本地 `+08:00` DATETIME 重复 `CONVERT_TZ` 导致的日期偏移。
4. **种子数据**：自动测试每次用本机 `.env` 密钥重新生成 `sql/20_seed.sql` 再部署，结束后恢复仓库跟踪版本；种子含虚构的历史异常与取件核验失败记录，用例按“无异常、无失败历史”规则选包。

## 5. 复跑方法

```powershell
# 仓库根目录，.env 已配置 B_DATABASE_URL / DATABASE_URL / APP_DB_PASSWORD / SECRET_KEY / 两个取件码密钥 / SEED_PASSWORD
.\.venv\Scripts\python.exe -m pytest backend\tests -q        # 单元测试，预期 21 passed
.\.venv\Scripts\python.exe scripts\run_c_app_tests.py         # 重建独立 MySQL 测试库，跑 20 项并重写 assets/c_evidence/
```

测试库默认名为 `campus_parcel_c_apptest`（可用 `--db-name` 另指定）；脚本会 `DROP DATABASE IF EXISTS` 后重建该 MySQL 库，请勿把它指向日常使用的开发库。首次运行前需确认 `.env` 中管理员连接具备建库权限、`APP_DB_PASSWORD` 与 `DATABASE_URL` 中应用口令一致、目标 MySQL 8 实例可连接（默认模板端口 3306；使用本地其他端口时修改连接串）。
