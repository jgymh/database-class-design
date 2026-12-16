# B 测试记录与证据对照

> **来源声明**：本文件记录 PostgreSQL 17.12 阶段的历史实测（2026-12-15 及之前），保留原始编号、SQLSTATE 与错误码以便追溯。数据库选型已按 `docs/contract.md` v2.0 统一为 MySQL 8.0.40，本文件内容**不作为 MySQL 版验收依据**；MySQL 8 重新实测的 88 项记录见 `assets/mysql_evidence/`。

对照A的[09测试模板](09_测试记录模板.md)全部39行，提供B侧输入、预期、实际、证据和范围。A据此统稿，C补充应用证据。86条自动检查不等于39个完整系统用例全部通过。

自动执行人为B automation，日期2026-12-15，86项全部通过。数据库为campus_parcel_b_verify_20261215_212331_098249。完整记录：[test_records.json](../assets/b_evidence/test_records.json)、[环境与源码摘要](../assets/b_evidence/environment.json)。

手工原图由用户在独立DBeaver库采集，日期2026-12-15，另有2026-11-28两张旧库原图。每张归属、时间和SHA256见[原图清单](../assets/b_evidence/gui_screenshots.json)。并发步骤及原图链接见[B事务与并发实验报告](B_事务与并发实验报告.md)。测试人区分B自动化执行与用户手工截图。

## 模板39行逐项对照

| 模板编号 | 输入 | 预期 | 实际 | 自动证据编号 | 结论 |
| --- | --- | --- | --- | --- | --- |
| F-01 | 三类角色分别登录 | 进入对应页面 | 无前后端实现，未执行登录 | 尚无应用证据 | 待C实际测试 |
| F-02 | 创建学生/教职工 | 父子类同事务，身份唯一 | 学生CRUD及唯一性通过；完整两类接口待C | DML-CUSTOMER, I-01-STUDENT, I-01-STAFF | 数据库部分通过；应用待C |
| F-03 | 入库并分配货位 | WAITING与入库事件 | app_staff入库和事件正确；随机码及接口调用待C | T-INBOUND-SUCCESS, T-STAFF-INBOUND | 数据库部分通过；应用待C |
| F-04 | 本人包裹查询 | 只显示本人包裹及受控取件码 | 本人12行、他人0行；取件码展示及接口响应待C | RLS-OWNER, S7-DB-VIEWS | 数据库部分通过；应用待C |
| F-05 | 多条件检索 | 公司/运单/收件人过滤正确 | 固定样例与独立预期一致，接口参数绑定待C | Q2, QUERY-ORACLE | 数据库部分通过；应用待C |
| F-06 | 正常取件 | 记录/状态/事件/审计一致 | 四项写入和工作人员调用通过，输入码核验待C | T-SUCCESS, T-STAFF-ROLE | 数据库部分通过；应用待C |
| F-07 | 异常登记/解决 | OPEN禁止取件，解决后可继续 | 异常DML和事件一致、OPEN阻断通过；接口全流程待C | DML-ROLLBACK, SEED-EXCEPTION-EVENTS, T-OPEN | 数据库部分通过；应用待C |
| F-08 | 包裹退回 | RETURNED、人员/时间/原因 | app_staff样例状态/事件/审计正确；回滚无残留，接口待C | DML-RETURN, DML-RETURN-ROLLBACK | 数据库部分通过；应用待C |
| F-09 | 统计查询 | 视图及13条查询符合数据 | CSV、独立预期、视图基表对照通过，页面待C | QUERY-ORACLE, VIEW-BASE-CONSISTENCY | 数据库部分通过；应用待C |
| F-10 | 基础数据维护 | 禁用生效，被引用不可删除 | 学生CRUD、禁用货位拒绝、RESTRICT通过；管理员接口待C | DML-CUSTOMER, T-DISABLED-SLOT, I-09 | 数据库部分通过；应用待C |
| I-01 | 重复用户名/学号/工号 | 23505 | SQLSTATE与预期一致；具体输入/约束见附录和JSON | I-01-USER, I-01-STUDENT, I-01-STAFF | 通过（B数据库范围） |
| I-02 | 重复公司与运单组合 | 23505 | SQLSTATE与预期一致；具体输入/约束见附录和JSON | I-02 | 通过（B数据库范围） |
| I-03 | 不存在的用户/货位 | 23503 | SQLSTATE与预期一致；具体输入/约束见附录和JSON | I-03-CUSTOMER, I-03-SLOT | 通过（B数据库范围） |
| I-04 | 非法状态 | 23514 | SQLSTATE与预期一致；具体输入/约束见附录和JSON | I-04 | 通过（B数据库范围） |
| I-05 | 已占用货位 | 23505 | SQLSTATE与预期一致；具体输入/约束见附录和JSON | I-05 | 通过（B数据库范围） |
| I-06 | 第二条取件记录 | 23505 | SQLSTATE与预期一致；具体输入/约束见附录和JSON | I-06 | 通过（B数据库范围） |
| I-07 | 第二条OPEN异常 | 23505 | SQLSTATE与预期一致；具体输入/约束见附录和JSON | I-07 | 通过（B数据库范围） |
| I-08 | 处理早于登记 | 23514 | SQLSTATE与预期一致；具体输入/约束见附录和JSON | I-08 | 通过（B数据库范围） |
| I-09 | 删除被引用数据 | 23503 | SQLSTATE与预期一致；具体输入/约束见附录和JSON | I-09 | 通过（B数据库范围） |
| T-01 | 取件事件写入故障 | 整笔回滚 | WAITING，无新增取件或事件 | T-01 | 通过（B数据库范围） |
| T-02 | 入库事件写入故障 | 包裹/事件无残留 | 失败后新增包裹数0 | T-02, T-STAFF-INBOUND-ROLLBACK | 通过（B数据库范围） |
| T-03 | 核验失败及审计一致性 | 失败日志保留，业务不变 | 输入码失败计数及日志提交待C；审计失败回滚仅支持成功事务原子性 | T-AUDIT-ROLLBACK | 待C实际测试 |
| P-01 | 用户甲读乙接口 | 403/404且无他人数据 | DB归属过滤通过，HTTP和越权日志待C | RLS-OWNER | 数据库部分通过；应用待C |
| P-02 | 普通用户调用入库接口 | 拒绝 | 受限锁函数42501，HTTP鉴权待C | P-CUSTOMER-SLOT-LOCK | 数据库部分通过；应用待C |
| P-03 | 工作人员调用管理员接口 | 拒绝 | 没有管理员接口及连接角色配置 | 尚无应用证据 | 待C实际测试 |
| P-04 | 停用账号登录 | 拒绝 | 没有实际登录代码 | 尚无应用证据 | 待C实际测试 |
| X-A | 竞争同件取件 | 等待后仅成功一次 | GUI真实等待、23514、最终取件1条；自动化另库复核 | X-A | 通过（B数据库范围） |
| X-B | A未提交修改，B前后读取 | 无脏读，回滚不变 | GUI同一B连接READ COMMITTED两次均WAITING | X-B | 通过（B数据库范围） |
| X-C | 反序加锁，再升序重试 | 死锁及重试成功 | GUI40P01等待环；新会话升序后均COMMIT并idle | X-C, X-C-RETRY | 通过（B数据库范围） |
| Q-01 | Q1—Q13 | 结果符合契约口径 | 13条及独立预期均通过 | QUERY-ORACLE, Q1, Q2, Q3, Q4, Q5, Q6, Q7, Q8, Q9, Q10, Q11, Q12, Q13 | 通过（B数据库范围） |
| Q-02 | 视图/基表对照 | 结果一致 | 业务统计逐项一致 | VIEW-BASE-CONSISTENCY | 通过（B数据库范围） |
| Q-03 | 索引前后EXPLAIN | 保留实际计划 | 160行样例前后仍Seq Scan；无提速结论 | INDEX-PLANS | 通过（B数据库范围） |
| S1 | 登录框SQL注入 | 拒绝且不泄露SQL | 无登录接口；B参数化脚本不能代替攻击测试 | 尚无应用证据 | 待C实际测试 |
| S2 | 篡改他人包裹URL | 拒绝并记越权日志 | DB归属过滤有记录，URL及响应未测试 | RLS-OWNER | 待C实际测试 |
| S3 | 普通用户调用管理员接口 | 拒绝并记PERMISSION_DENIED | 实际接口与攻击请求尚无 | 尚无应用证据 | 待C实际测试 |
| S4 | 连续5次错误取件码 | 第6次锁定及5条失败日志 | 种子日志只是样例；实际输入核验/计数未完成 | 尚无应用证据 | 待C实际测试 |
| S5 | 应用角色修改/删除审计 | 42501 | 两张日志表UPDATE/DELETE/TRUNCATE均拒绝；有用户原图 | S5-security_audit_log-UPDATE, S5-security_audit_log-DELETE, S5-security_audit_log-TRUNCATE, S5-login_attempt-UPDATE, S5-login_attempt-DELETE, S5-login_attempt-TRUNCATE | 通过（B数据库范围） |
| S6 | 临时改日志，校验再回滚 | 定位异常，恢复正常 | ROW_HASH_MISMATCH；回滚后0异常；保留尾删边界 | S6, AUDIT-INDEPENDENT, AUDIT-TAIL-BOUNDARY | 通过（B数据库范围） |
| S7 | 视图与实际响应字段 | 无敏感存储字段 | 数据库视图及列权限通过，HTTP响应尚无 | S7-DB-VIEWS, P-CUSTOMER-SECRET | 数据库部分通过；应用待C |

“待C实际测试”表示尚无测试对象，不能计为通过或已发现缺陷。F、P、S7的数据库子结果不能代替HTTP/前端结果。T-03需要失败尝试日志与计数一致提交；T-AUDIT-ROLLBACK验证成功业务中审计失败回滚，二者不是同一测试。

## 自动化86项原始记录索引

逐项对应JSON数组，保留输入、预期、实际和执行时间。长字段仅在此表缩写，完整原始值未改动；执行人为每条记录内tested_by。

| 编号 | 输入 | 预期 | 实际 | 结果 | 执行时间 |
| --- | --- | --- | --- | --- | --- |
| INIT-EMPTY | Runner detects truly empty tables | empty | empty | 通过 | 2026-12-15T21:23:31.830322+08:00 |
| INIT-PARTIAL | Only company exists: runner refuses partial initialization | ValueError | ValueError | 通过 | 2026-12-15T21:23:31.833719+08:00 |
| SEED-PARTIAL-GUARD | Direct seed refuses an existing company row | P0001 | P0001 | 通过 | 2026-12-15T21:23:31.837236+08:00 |
| INIT-SCHEMA-DRIFT | Remove company/tracking unique constraint in rollback transaction | Rejected | true | 通过 | 2026-12-15T21:23:31.846080+08:00 |
| CONTRACT-KEYS | Compare keys, RESTRICT, enums and partial uniques with frozen docs | 14 tables / 87 columns / 12 enum checks | {"tables":14,"columns":87,"enum_checks":12,"issues":[]} | 通过 | 2026-12-15T21:23:31.893017+08:00 |
| SCHEMA-14 | Compare PostgreSQL catalog with A data dictionary | 14 identical table layouts | {"tables":14,"mismatches":[]} | 通过 | 2026-12-15T21:23:31.898382+08:00 |
| SEED-COUNTS | COUNT each business/security table | {"account":44,"customer":40,"student_customer":30,"staff_customer":10,"employee":4,"courier_company":4,"storage_area":3,"storage_slot":100,"…（完整值见JSON） | {"account":44,"customer":40,"student_customer":30,"staff_customer":10,"employee":4,"courier_company":4,"storage_area":3,"storage_slot":100,"parcel":160,"pickup_record":75,"exception_record":12,"parcel…（完整值见JSON） | 通过 | 2026-12-15T21:23:31.900568+08:00 |
| SEED-STATUS | Parcel status distribution | {"WAITING":70,"PICKED_UP":75,"RETURNED":15} | {"RETURNED":15,"PICKED_UP":75,"WAITING":70} | 通过 | 2026-12-15T21:23:31.900568+08:00 |
| SEED-EXCEPTION-EVENTS | Match every exception open/resolve to actor and timestamp | [] | [] | 通过 | 2026-12-15T21:23:31.901347+08:00 |
| SEED-AUDIT-FACTS | Successful pickup and login samples correspond to source records | [] | [] | 通过 | 2026-12-15T21:23:31.902993+08:00 |
| SEED-ZERO | Find users with no parcels | Includes zero-parcel users | [[39],[40]] | 通过 | 2026-12-15T21:23:31.903493+08:00 |
| AUDIT-INITIAL | verify_audit_chain() | [] | [] | 通过 | 2026-12-15T21:23:31.904493+08:00 |
| AUDIT-INDEPENDENT | Python hashlib reserializes UTC microseconds and recomputes every SHA-256 | 40 valid rows | {"valid":true,"row_count":40,"last_log_id":80,"last_row_hash":"36ab2f245e39c457167e6f12d78cb566646d7502e4b7c18896ea2886a2004a66","anchor_checked":false} | 通过 | 2026-12-15T21:23:31.905493+08:00 |
| SEED-CRYPTO | Decrypt 160 fixture codes and compare HMAC; verify fixture Argon2id password | All valid; no plaintext codes/passwords printed | {"codes_checked":160,"valid":true,"password_verified":true} | 通过 | 2026-12-15T21:23:31.952554+08:00 |
| Q1 | -- Q1 当前全部待取包裹。<br>SELECT<br>    parcel_id,<br>    company_id,<br>    tracking_no,<br>    customer_id,<br>    area_id,<br>    slot_no,<br>    arrived_at<br>FROM parcel…（完整值见JSON） | Query executes; independently checked below | {"columns":["parcel_id","company_id","tracking_no","customer_id","area_id","slot_no","arrived_at"],"rows":[[23,2,"TEST-PARCEL-00023",12,1,"23","2026-12-07 10:23:31.847989+08:00"],[47,2,"TEST-PARCEL-00…（完整值见JSON） | 通过 | 2026-12-15T21:23:31.954586+08:00 |
| Q2 | -- Q2 按公司、运单号片段和收件人条件检索。API 须绑定参数。<br>SELECT<br>    p.parcel_id,<br>    cc.company_name,<br>    p.tracking_no,<br>    c.name,<br>    p.status<br>FROM parcel AS p…（完整值见JSON） | Query executes; independently checked below | {"columns":["parcel_id","company_name","tracking_no","name","status"],"rows":[[1,"测试快递公司1","TEST-PARCEL-00001","测试用户01","WAITING"],[4,"测试快递公司1","TEST-PARCEL-00004","测试用户01","WAITING"],[7,"测试快递公司1","TE…（完整值见JSON） | 通过 | 2026-12-15T21:23:31.956643+08:00 |
| Q3 | -- Q3 指定用户的全部包裹及取件时间；未取件也保留。<br>SELECT<br>    p.parcel_id,<br>    p.tracking_no,<br>    p.status,<br>    p.arrived_at,<br>    pr.picked_up_at<br>FROM parcel AS p…（完整值见JSON） | Query executes; independently checked below | {"columns":["parcel_id","tracking_no","status","arrived_at","picked_up_at"],"rows":[[7,"TEST-PARCEL-00007","WAITING","2026-12-07 14:23:31.847989+08:00",null],[6,"TEST-PARCEL-00006","WAITING","2026-12-…（完整值见JSON） | 通过 | 2026-12-15T21:23:31.957752+08:00 |
| Q4 | -- Q4 公司入库量，包含尚无业务的公司。<br>SELECT<br>    cc.company_id,<br>    cc.company_name,<br>    COUNT(p.parcel_id) AS inbound_count<br>FROM courier_company AS cc<br>LEF…（完整值见JSON） | Query executes; independently checked below | {"columns":["company_id","company_name","inbound_count"],"rows":[[1,"测试快递公司1",54],[2,"测试快递公司2",53],[3,"测试快递公司3",53],[4,"测试快递公司4",0]],"row_count":4} | 通过 | 2026-12-15T21:23:31.959483+08:00 |
| Q5 | -- Q5 累计收件超过 5 件的用户。<br>SELECT<br>    c.customer_id,<br>    c.name,<br>    COUNT(p.parcel_id) AS parcel_count<br>FROM customer AS c<br>JOIN parcel AS p ON p.c…（完整值见JSON） | Query executes; independently checked below | {"columns":["customer_id","name","parcel_count"],"rows":[[1,"测试用户01",12]],"row_count":1} | 通过 | 2026-12-15T21:23:31.960483+08:00 |
| Q6 | -- Q6 尚无包裹业务的快递公司。<br>SELECT<br>    cc.company_id,<br>    cc.company_name<br>FROM courier_company AS cc<br>WHERE NOT EXISTS (<br>    SELECT 1<br>    FROM parcel …（完整值见JSON） | Query executes; independently checked below | {"columns":["company_id","company_name"],"rows":[[4,"测试快递公司4"]],"row_count":1} | 通过 | 2026-12-15T21:23:31.962253+08:00 |
| Q7 | -- Q7 用户平均收件量包含零收件用户。<br>WITH customer_counts AS (<br>    SELECT<br>        c.customer_id,<br>        c.name,<br>        COUNT(p.parcel_id) AS parcel_count…（完整值见JSON） | Query executes; independently checked below | {"columns":["customer_id","name","parcel_count"],"rows":[[1,"测试用户01",12]],"row_count":1} | 通过 | 2026-12-15T21:23:31.963893+08:00 |
| Q8 | -- Q8 入库超过 3 天且仍待取。<br>SELECT<br>    p.parcel_id,<br>    cc.company_name,<br>    p.tracking_no,<br>    c.name,<br>    p.arrived_at<br>FROM parcel AS p<br>JOIN couri…（完整值见JSON） | Query executes; independently checked below | {"columns":["parcel_id","company_name","tracking_no","name","arrived_at"],"rows":[[23,"测试快递公司2","TEST-PARCEL-00023","测试用户12","2026-12-07 10:23:31.847989+08:00"],[47,"测试快递公司2","TEST-PARCEL-00047","测试用户…（完整值见JSON） | 通过 | 2026-12-15T21:23:31.965858+08:00 |
| Q9 | -- Q9 入库和取件分别按自身时间聚合，再对齐月份，避免连接乘积。<br>WITH inbound AS (<br>    SELECT<br>        DATE_TRUNC('month', arrived_at AT TIME ZONE 'Asia/Shanghai') AS mont…（完整值见JSON） | Query executes; independently checked below | {"columns":["month","inbound_count","pickup_count"],"rows":[["2026-09",18,12],["2026-10",52,52],["2026-11",20,11],["2026-12",70,0]],"row_count":4} | 通过 | 2026-12-15T21:23:31.968206+08:00 |
| Q10 | -- Q10 同时收过指定公司 1 和 2 的用户。<br>SELECT<br>    c.customer_id,<br>    c.name<br>FROM customer AS c<br>WHERE EXISTS (<br>    SELECT 1<br>    FROM parcel AS p<br>    WHER…（完整值见JSON） | Query executes; independently checked below | {"columns":["customer_id","name"],"rows":[[1,"测试用户01"],[2,"测试用户02"],[3,"测试用户03"],[4,"测试用户04"],[5,"测试用户05"],[6,"测试用户06"],[7,"测试用户07"],[8,"测试用户08"],[9,"测试用户09"],[10,"测试用户10"],[11,"测试用户11"],[12,"测试用户12"]…（完整值见JSON） | 通过 | 2026-12-15T21:23:31.970168+08:00 |
| Q11 | -- Q11 分母只包含启用货位；NULLIF 避免零容量除零。<br>SELECT<br>    a.area_id,<br>    a.area_name,<br>    COUNT(s.slot_no) FILTER (WHERE s.is_enabled) AS enabled_slots,<br> …（完整值见JSON） | Query executes; independently checked below | {"columns":["area_id","area_name","enabled_slots","occupied_slots","occupancy_percent"],"rows":[[1,"A区",33,33,"100.00"],[2,"B区",32,32,"100.00"],[3,"C区",32,5,"15.63"]],"row_count":3} | 通过 | 2026-12-15T21:23:31.971802+08:00 |
| Q12 | -- Q12 有开放异常的待取包裹。<br>SELECT<br>    p.parcel_id,<br>    p.tracking_no,<br>    e.exception_type,<br>    e.description,<br>    e.reported_at<br>FROM parcel AS p<br>JO…（完整值见JSON） | Query executes; independently checked below | {"columns":["parcel_id","tracking_no","exception_type","description","reported_at"],"rows":[[1,"TEST-PARCEL-00001","DAMAGED","虚构异常场景","2026-12-14 20:23:31.847989+08:00"],[2,"TEST-PARCEL-00002","INFO_E…（完整值见JSON） | 通过 | 2026-12-15T21:23:31.973518+08:00 |
| Q13 | -- Q13 只统计审计表近 7 天失败类结果，不把成功登录计入。<br>SELECT<br>    COUNT(*) FILTER (WHERE action = 'LOGIN') AS login_failures,<br>    COUNT(*) FILTER (WHERE action =…（完整值见JSON） | Query executes; independently checked below | {"columns":["login_failures","pickup_verify_failures","permission_denials"],"rows":[[10,10,8]],"row_count":1} | 通过 | 2026-12-15T21:23:31.975661+08:00 |
| QUERY-ORACLE | Independent seed totals, zero-inclusive average, monthly totals, enabled slot capacity, audit failure totals | Q1=70; Q5/Q7 user 1; Q6 company 4; Q9 totals160/75; Q11 capacity97/occupied70; Q12=6; Q13=10/10/8 | {"q1":70,"q5":[[1,"测试用户01",12]],"q6":[[4,"测试快递公司4"]],"q7":[[1,"测试用户01",12]],"q9":[["2026-09",18,12],["2026-10",52,52],["2026-11",20,11],["2026-12",70,0]],"q11":[[1,"A区",33,33,"100.00"],[2,"B区",32,32,"…（完整值见JSON） | 通过 | 2026-12-15T21:23:31.977197+08:00 |
| DML-CUSTOMER | Create account/customer/student, update phone, delete unreferenced test data; rollback | Valid subtype and no residual rows | {"created_account_customer_student":true,"contact_update_verified":true,"deleted_only_new_unreferenced_test_user":true,"transaction_rolled_back":true,"before":[44,40],"after":[44,40],"passed":true} | 通过 | 2026-12-15T21:23:32.024939+08:00 |
| DML-ROLLBACK | Run locked exception registration/resolution, CRUD and rollback | 160 parcels / 12 exceptions / 268 events / original phone | [[160,12,268,"13800000001"]] | 通过 | 2026-12-15T21:23:32.029940+08:00 |
| INDEX-PLANS | EXPLAIN ANALYZE before/after two query-specific indexes | Both actual plans retained | {"before":["Sort","Seq Scan"],"after":["Sort","Seq Scan"]} | 通过 | 2026-12-15T21:23:32.046390+08:00 |
| I-01-USER | INSERT INTO account (username,password_hash,pwd_algo,role) SELECT username,password_hash,pwd_algo,role FROM account WHERE account_id=1 | SQLSTATE 23505 | {"sqlstate":"23505","message":"duplicate key value violates unique constraint \"uq_account_username\""} | 通过 | 2026-12-15T21:23:32.048931+08:00 |
| I-01-STUDENT | INSERT INTO student_customer (customer_id,student_no) SELECT 31,student_no FROM student_customer WHERE customer_id=1 | SQLSTATE 23505 | {"sqlstate":"23505","message":"duplicate key value violates unique constraint \"uq_student_customer_student_no\""} | 通过 | 2026-12-15T21:23:32.050309+08:00 |
| I-01-STAFF | INSERT INTO staff_customer (customer_id,staff_no) SELECT 1,staff_no FROM staff_customer WHERE customer_id=31 | SQLSTATE 23505 | {"sqlstate":"23505","message":"duplicate key value violates unique constraint \"uq_staff_customer_staff_no\""} | 通过 | 2026-12-15T21:23:32.052445+08:00 |
| I-02 | UPDATE parcel SET tracking_no=(SELECT tracking_no FROM parcel WHERE parcel_id=1),company_id=1 WHERE parcel_id=20 | SQLSTATE 23505 | {"sqlstate":"23505","message":"duplicate key value violates unique constraint \"uq_parcel_company_tracking\""} | 通过 | 2026-12-15T21:23:32.054977+08:00 |
| I-03-CUSTOMER | UPDATE parcel SET customer_id=999999 WHERE parcel_id=20 | SQLSTATE 23503 | {"sqlstate":"23503","message":"insert or update on table \"parcel\" violates foreign key constraint \"fk_parcel_customer_id\""} | 通过 | 2026-12-15T21:23:32.057096+08:00 |
| I-03-SLOT | UPDATE parcel SET slot_no='UNKNOWN' WHERE parcel_id=20 | SQLSTATE 23503 | {"sqlstate":"23503","message":"insert or update on table \"parcel\" violates foreign key constraint \"fk_parcel_area_id_slot_no\""} | 通过 | 2026-12-15T21:23:32.059254+08:00 |
| I-04 | UPDATE parcel SET status='INVALID' WHERE parcel_id=20 | SQLSTATE 23514 | {"sqlstate":"23514","message":"new row for relation \"parcel\" violates check constraint \"chk_parcel_status\""} | 通过 | 2026-12-15T21:23:32.060994+08:00 |
| I-05 | UPDATE parcel SET area_id=1,slot_no='02' WHERE parcel_id=20 | SQLSTATE 23505 | {"sqlstate":"23505","message":"duplicate key value violates unique constraint \"uq_waiting_slot\""} | 通过 | 2026-12-15T21:23:32.063288+08:00 |
| I-CODE | UPDATE parcel SET pickup_code_hash=(SELECT pickup_code_hash FROM parcel WHERE parcel_id=21) WHERE parcel_id=20 | SQLSTATE 23505 | {"sqlstate":"23505","message":"duplicate key value violates unique constraint \"uq_waiting_pickup_code\""} | 通过 | 2026-12-15T21:23:32.064292+08:00 |
| I-06 | INSERT INTO pickup_record (parcel_id,handled_by,picked_up_at) VALUES (71,1,CURRENT_TIMESTAMP) | SQLSTATE 23505 | {"sqlstate":"23505","message":"duplicate key value violates unique constraint \"uq_pickup_record_parcel_id\""} | 通过 | 2026-12-15T21:23:32.066685+08:00 |
| I-07 | INSERT INTO exception_record (parcel_id,exception_type,description,status,reported_by,reported_at) VALUES (1,'OTHER','constraint probe','OPE…（完整值见JSON） | SQLSTATE 23505 | {"sqlstate":"23505","message":"duplicate key value violates unique constraint \"uq_open_exception\""} | 通过 | 2026-12-15T21:23:32.068685+08:00 |
| I-08 | UPDATE exception_record SET resolved_at=reported_at-INTERVAL '1 second' WHERE exception_id=7 | SQLSTATE 23514 | {"sqlstate":"23514","message":"new row for relation \"exception_record\" violates check constraint \"chk_exception_time\""} | 通过 | 2026-12-15T21:23:32.069685+08:00 |
| I-09 | DELETE FROM courier_company WHERE company_id=1 | SQLSTATE 23503 | {"sqlstate":"23503","message":"update or delete on table \"courier_company\" violates foreign key constraint \"fk_parcel_company_id\" on table \"parcel\""} | 通过 | 2026-12-15T21:23:32.072674+08:00 |
| I-RESOLUTION | UPDATE exception_record SET status='RESOLVED' WHERE exception_id=1 | SQLSTATE 23514 | {"sqlstate":"23514","message":"new row for relation \"exception_record\" violates check constraint \"chk_exception_resolution\""} | 通过 | 2026-12-15T21:23:32.074679+08:00 |
| T-INBOUND-SUCCESS | Register inbound to enabled free slot 3/32; ROLLBACK | WAITING / 3 / 32 / one inbound event | ["WAITING",3,"32",1] | 通过 | 2026-12-15T21:23:32.077191+08:00 |
| T-SUCCESS | BEGIN; SELECT b_complete_pickup(20,1); inspect four writes; ROLLBACK | PICKED_UP / 1 / 1 / 1 | ["PICKED_UP",1,1,1] | 通过 | 2026-12-15T21:23:32.080192+08:00 |
| T-01 | Force parcel_event INSERT failure during pickup | P0001; WAITING / 0 / 0 | {"sqlstate":"P0001","after":["WAITING",0,0]} | 通过 | 2026-12-15T21:23:32.083747+08:00 |
| T-02 | Force event failure after inbound INSERT | P0001; no parcel left | {"sqlstate":"P0001","remaining":0} | 通过 | 2026-12-15T21:23:32.087068+08:00 |
| T-OPEN | SELECT b_complete_pickup(1,1) | SQLSTATE 23514 | {"sqlstate":"23514","message":"Unresolved exception blocks pickup"} | 通过 | 2026-12-15T21:23:32.089067+08:00 |
| T-DISABLED-SLOT | SELECT b_register_inbound(1,'TEST-DISABLED',1,1,'34',repeat('b',64),'database-only probe',1) | SQLSTATE 23514 | {"sqlstate":"23514","message":"Slot disabled"} | 通过 | 2026-12-15T21:23:32.091067+08:00 |
| T-AUDIT-ROLLBACK | Force audit INSERT failure after pickup record/status/event writes | P0001; WAITING / 0 / 0 / 0 | {"sqlstate":"P0001","state":["WAITING",0,0,0]} | 通过 | 2026-12-15T21:23:32.093567+08:00 |
| VIEW-BASE-CONSISTENCY | Compare company and overdue views against base-table aggregates | Same totals and overdue count | {"company_view":["160","70","75","15"],"base":[160,70,75,15],"overdue_view":53,"overdue_base":53} | 通过 | 2026-12-15T21:23:32.096965+08:00 |
| SEED-GUARD | Execute seed SQL again against non-empty business database | P0001; data count unchanged | {"sqlstate":"P0001","before":160,"after":160} | 通过 | 2026-12-15T21:23:32.103781+08:00 |
| T-STAFF-INBOUND | Staff receives parcel at 3/32 with one event | ["app_staff","WAITING",1] | ["app_staff","WAITING",1] | 通过 | 2026-12-15T21:23:32.107515+08:00 |
| T-STAFF-SLOT-LOCK | Second session requests same slot NOWAIT | 55P03 | 55P03 | 通过 | 2026-12-15T21:23:32.179965+08:00 |
| T-STAFF-INBOUND-ROLLBACK | Rollback staff inbound | 0 | 0 | 通过 | 2026-12-15T21:23:32.182129+08:00 |
| P-STAFF-SLOT-WRITE | SET LOCAL ROLE app_staff; UPDATE storage_slot SET is_enabled=FALSE WHERE FALSE | SQLSTATE 42501 | {"sqlstate":"42501","message":"permission denied for table storage_slot"} | 通过 | 2026-12-15T21:23:32.184041+08:00 |
| P-CUSTOMER-SLOT-LOCK | SET LOCAL ROLE app_customer; SELECT public.b_lock_inbound_slot(3,'32') | SQLSTATE 42501 | {"sqlstate":"42501","message":"permission denied for function b_lock_inbound_slot"} | 通过 | 2026-12-15T21:23:32.185542+08:00 |
| P-READER-SLOT-LOCK | SET LOCAL ROLE report_reader; SELECT public.b_lock_inbound_slot(3,'32') | SQLSTATE 42501 | {"sqlstate":"42501","message":"permission denied for function b_lock_inbound_slot"} | 通过 | 2026-12-15T21:23:32.187274+08:00 |
| T-STAFF-OCCUPIED | SET LOCAL ROLE app_staff; SELECT b_register_inbound(1,'TEST-STAFF-BUSY',1,1,'01',repeat('e',64),'probe',1) | SQLSTATE 23505 | {"sqlstate":"23505","message":"Slot occupied"} | 通过 | 2026-12-15T21:23:32.189600+08:00 |
| T-STAFF-DISABLED | SET LOCAL ROLE app_staff; SELECT b_register_inbound(1,'TEST-STAFF-OFF',1,1,'34',repeat('e',64),'probe',1) | SQLSTATE 23514 | {"sqlstate":"23514","message":"Slot disabled"} | 通过 | 2026-12-15T21:23:32.191676+08:00 |
| T-STAFF-NO-SLOT | SET LOCAL ROLE app_staff; SELECT b_register_inbound(1,'TEST-STAFF-NONE',1,3,'99',repeat('e',64),'probe',1) | SQLSTATE P0002 | {"sqlstate":"P0002","message":"Slot not found"} | 通过 | 2026-12-15T21:23:32.193322+08:00 |
| T-STAFF-ROLE | Trusted staff role executes database-side pickup; ROLLBACK | PICKED_UP | PICKED_UP | 通过 | 2026-12-15T21:23:32.196842+08:00 |
| S5-security_audit_log-UPDATE | SET LOCAL ROLE app_staff; UPDATE "security_audit_log" SET "detail"='forbidden' WHERE FALSE | SQLSTATE 42501 | {"sqlstate":"42501","message":"permission denied for table security_audit_log"} | 通过 | 2026-12-15T21:23:32.198342+08:00 |
| S5-security_audit_log-DELETE | SET LOCAL ROLE app_staff; DELETE FROM "security_audit_log" WHERE FALSE | SQLSTATE 42501 | {"sqlstate":"42501","message":"permission denied for table security_audit_log"} | 通过 | 2026-12-15T21:23:32.199843+08:00 |
| S5-security_audit_log-TRUNCATE | SET LOCAL ROLE app_staff; TRUNCATE "security_audit_log" | SQLSTATE 42501 | {"sqlstate":"42501","message":"permission denied for table security_audit_log"} | 通过 | 2026-12-15T21:23:32.201383+08:00 |
| S5-login_attempt-UPDATE | SET LOCAL ROLE app_staff; UPDATE "login_attempt" SET "reason"='forbidden' WHERE FALSE | SQLSTATE 42501 | {"sqlstate":"42501","message":"permission denied for table login_attempt"} | 通过 | 2026-12-15T21:23:32.203351+08:00 |
| S5-login_attempt-DELETE | SET LOCAL ROLE app_staff; DELETE FROM "login_attempt" WHERE FALSE | SQLSTATE 42501 | {"sqlstate":"42501","message":"permission denied for table login_attempt"} | 通过 | 2026-12-15T21:23:32.205658+08:00 |
| S5-login_attempt-TRUNCATE | SET LOCAL ROLE app_staff; TRUNCATE "login_attempt" | SQLSTATE 42501 | {"sqlstate":"42501","message":"permission denied for table login_attempt"} | 通过 | 2026-12-15T21:23:32.207241+08:00 |
| S6 | Owner modifies first audit detail; verify; ROLLBACK | First modified row is identified | [[2,"ROW_HASH_MISMATCH"]] | 通过 | 2026-12-15T21:23:32.210065+08:00 |
| AUDIT-TAIL-BOUNDARY | Owner deletes tail; compare plain chain check and prior anchor; ROLLBACK | Plain chain cannot detect tail deletion; archived anchor detects it | {"unanchored":{"valid":true,"row_count":39,"last_log_id":78,"last_row_hash":"0a4abeff2ca58f243692723cdbc487c8d19ea20878d971c3dd49e415a0dc88d2","anchor_checked":false},"anchored":{"valid":false,"proble…（完整值见JSON） | 通过 | 2026-12-15T21:23:32.213065+08:00 |
| AUDIT-ISOLATION | SET TRANSACTION ISOLATION LEVEL REPEATABLE READ; INSERT INTO security_audit_log(action,result) VALUES ('LOGIN','FAILED') | SQLSTATE 0A000 | {"sqlstate":"0A000","message":"Audit append requires READ COMMITTED; retry the complete transaction"} | 通过 | 2026-12-15T21:23:32.214570+08:00 |
| S7-DB-VIEWS | Inspect all four view columns and masked phone output | No secret fields or full phone output | {"columns":[["company_parcel_statistics_view","company_id"],["company_parcel_statistics_view","company_name"],["company_parcel_statistics_view","inbound_count"],["company_parcel_statistics_view","pick…（完整值见JSON） | 通过 | 2026-12-15T21:23:32.220291+08:00 |
| RLS-OWNER | app_customer: missing context -> set local customer 1 -> query another customer | 0 / 12 / 0 / 12 | [0,12,0,12] | 通过 | 2026-12-15T21:23:32.223398+08:00 |
| P-CUSTOMER-SECRET | SET LOCAL ROLE app_customer; SELECT pickup_code_enc FROM parcel | SQLSTATE 42501 | {"sqlstate":"42501","message":"permission denied for table parcel"} | 通过 | 2026-12-15T21:23:32.225418+08:00 |
| P-READER-BASE | SET LOCAL ROLE report_reader; SELECT parcel_id FROM parcel | SQLSTATE 42501 | {"sqlstate":"42501","message":"permission denied for table parcel"} | 通过 | 2026-12-15T21:23:32.227420+08:00 |
| P-READER-VIEW | report_reader reads company aggregate | 160 | 160 | 通过 | 2026-12-15T21:23:32.229420+08:00 |
| DML-RETURN | app_staff executes the marked return example for parcel20; inspect status, event, actor/time/reason and audit | ["RETURNED",1,true,1,0] | ["RETURNED",1,true,1,0] | 通过 | 2026-12-15T21:23:32.232477+08:00 |
| DML-RETURN-ROLLBACK | Rollback the complete return example; inspect original state and absence of return event/audit | ["WAITING",0,0] | ["WAITING",0,0] | 通过 | 2026-12-15T21:23:32.234772+08:00 |
| X-A | T1 pickup20 holds row lock; T2 pickup20 waits; T1 COMMIT; T2 rechecks | Observed lock, 23514 conflict, exactly one pickup | {"t1_pid":205076,"t2_pid":205244,"wait":[["Lock",[205076]]],"sqlstates":["23514"],"final":["PICKED_UP",1]} | 通过 | 2026-12-15T21:23:32.419073+08:00 |
| X-B | T1 changes21 without COMMIT; T2 READ COMMITTED reads; T1 ROLLBACK | WAITING before/after | ["WAITING","WAITING"] | 通过 | 2026-12-15T21:23:32.421817+08:00 |
| X-C | T1 locks22 then23; T2 locks23 then22 | One 40P01 victim and one commit | [{"pid":205828,"result":"40P01","detail":"Process 205828 waits for ShareLock on transaction 1337; blocked by process 204240.\nProcess 204240 waits for ShareLock on transaction 1336; blocked by process…（完整值见JSON） | 通过 | 2026-12-15T21:23:32.683766+08:00 |
| X-C-RETRY | Retry both complete transactions with ascending lock order | Both committed | [{"pid":204240,"result":"COMMITTED"},{"pid":205828,"result":"COMMITTED"}] | 通过 | 2026-12-15T21:23:32.687119+08:00 |
| AUDIT-CONCURRENT | Two concurrent audit INSERT transactions | No errors, valid hash chain | {"errors":[],"chain":[]} | 通过 | 2026-12-15T21:23:32.797339+08:00 |
| RERUN | Rerun non-destructive definition scripts | Parcel count unchanged | [160,160] | 通过 | 2026-12-15T21:23:32.808263+08:00 |

## 历史与现场证据保留

原84项记录另存[历史84项验收](../assets/b_evidence/history/2026-12-15_84项验收/test_records.json)，没有改写旧运行结论。新增DML-RETURN和DML-RETURN-ROLLBACK验证当前退回事务示例。86项结果与27张用户原图分属各自运行，不混写数据库或时间。
