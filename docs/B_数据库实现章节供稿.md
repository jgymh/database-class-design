# B 数据库实现章节供稿

> **来源声明**：本文件记录 PostgreSQL 17.12 阶段的历史实测（2026-12-15 及之前），保留原始编号、SQLSTATE 与错误码以便追溯。数据库选型已按 `docs/contract.md` v2.0 统一为 MySQL 8.0.40，本文件内容**不作为 MySQL 版验收依据**；MySQL 8 重新实测的 88 项记录见 `assets/mysql_evidence/`。

本文件提供报告第5章的B素材，由A按整体报告格式统稿。依据冻结contract-v1.0、数据字典、当前SQL实现及86项验收记录，不改动A的报告正文。

## 5.1 数据库环境与执行顺序

采用PostgreSQL 17.12。数据库对象按00_schema、10_constraints、20_seed、30_queries、40_views_indexes、50_transactions、60_security顺序部署。定义脚本可重复安装，运行器核对字段、键及枚举；种子仅向空库导入，部分初始化或契约漂移会被拒绝。

自动验收库和DBeaver现场库分别记录。初始化规模为160件包裹，现场X-A有意提交一次取件后数量分布发生变化。报告使用某份结果时，应同时引用所属数据库与执行时间。

## 5.2 表结构与字段类型

系统包含12张业务表与login_attempt、security_audit_log两张安全表，共14张表、87个字段，完整字段定义引用04_数据字典.md。账号与业务身份分离，customer映射学生和教职工子类，employee保存操作人信息。storage_slot使用(area_id,slot_no)复合主键，包裹保留历史货位引用。

标识使用INTEGER，结构化短文本用VARCHAR，说明和审计详情用TEXT，时间采用TIMESTAMPTZ。业务月份和日期统计明确转换到Asia/Shanghai，审计哈希统一为UTC微秒序列化。

B的实现一致性复核见B_模型与字典实现复核.md。超类恰有一个匹配子类的创建规则仍由可信后端统一事务落实，现有DDL不单独保证所有跨表特殊化条件。

## 5.3 完整性约束与删除策略

| 规则 | 对象 | 作用 |
| --- | --- | --- |
| 区域内货位唯一 | storage_slot复合主键 | 区分不同区域的同号货位 |
| 公司内运单唯一 | uq_parcel_company_tracking | 公司与运单号共同识别业务包裹 |
| 当前货位占用唯一 | uq_waiting_slot | 仅限制WAITING包裹，历史记录保留 |
| 当前待取码摘要唯一 | uq_waiting_pickup_code | 状态条件下防止待取码摘要冲突 |
| 单次取件事实唯一 | uq_pickup_record_parcel_id | 同一包裹最多一条取件记录 |
| 单条开放异常 | uq_open_exception | 同一包裹最多一条OPEN异常 |
| 业务引用保护 | 命名外键及ON DELETE RESTRICT | 防止删除仍被引用的账号、公司、用户、货位等 |
| 状态和日期合法性 | 命名CHECK | 拒绝非法枚举、处理时间早于登记时间及不完整的解决状态 |

独立验收的I-01至I-09及扩展用例验证23505、23503、23514拒绝结果，完整输入和约束名见test_records.json。约束不替代应用的用户身份判断。

## 5.4 虚构初始化数据

| 对象 | 数量 |
| --- | ---: |
| account / customer | 44 / 40 |
| student_customer / staff_customer | 30 / 10 |
| employee / courier_company | 4 / 4 |
| storage_area / storage_slot | 3 / 100 |
| parcel / pickup_record | 160 / 75 |
| exception_record / parcel_event | 12 / 268 |
| login_attempt / security_audit_log | 20 / 40 |

包裹初始为70待取、75已取、15退回。用户1有12件，用户39与40无包裹，公司4无业务。事件包含160入库、75取件、15退回、12异常登记和6异常解决。种子密码使用独立盐的Argon2id，取件码只存HMAC摘要与AES-GCM密文，密钥和本机口令不提交。

## 5.5 复杂查询

| 编号 | 查询目标 | 关键实现 |
| --- | --- | --- |
| Q1 | 当前待取清单 | 状态过滤及排序 |
| Q2 | 公司、运单片段、收件人组合检索 | 多表连接固定样例，API使用绑定参数 |
| Q3 | 指定用户全部包裹及取件时间 | LEFT JOIN保留未取件包裹 |
| Q4 | 公司入库量 | LEFT JOIN、聚合并保留零业务公司 |
| Q5 | 累计超过5件的用户 | GROUP BY、HAVING |
| Q6 | 无包裹业务公司 | NOT EXISTS |
| Q7 | 高于全部用户平均收件量 | 含零用户的COUNT、AVG和子查询 |
| Q8 | 超过3天仍待取 | 时间窗口及状态过滤 |
| Q9 | 月度入库与取件量 | 两类时间独立聚合、FULL JOIN对齐月份 |
| Q10 | 同时收过两家指定公司包裹的用户 | 集合条件组合 |
| Q11 | 区域占用率 | 仅启用货位作分母，NULLIF处理零容量 |
| Q12 | 有OPEN异常的待取包裹 | 业务与异常表连接 |
| Q13 | 近7天失败类安全事件 | FILTER聚合及DENIED/FAILED条件 |

13条查询均有实际CSV结果及独立预期核对。Q7初始平均160/40=4，用户1的12件高于平均；Q9初始总计160入库、75取件；Q11容量97、占用70；Q13初始化样例为10/10/8，其结果随时间窗口变化。截图中的Q8仅展示前6条，CSV保留完整结果。

## 5.6 视图

overdue_parcels_view提供滞留清单及开放异常提示；company_parcel_statistics_view提供公司入库、待取、已取、退回与滞留数量，包含零业务公司。customer_parcel_masked_view依当前用户上下文过滤并掩码运单号、手机号；security_event_statistics_view按上海日期统计失败类事件。VIEW-BASE-CONSISTENCY验证业务视图与基表统计一致。

## 5.7 索引及执行计划

建立idx_parcel_customer_time(customer_id,arrived_at)、idx_parcel_status_time(status,arrived_at)、idx_exception_parcel_status(parcel_id,status)，分别支持用户历史、待取时序、包裹异常检查。条件唯一索引同时承担业务约束。

两条查询的EXPLAIN ANALYZE/BUFFERS前后结果保存在index_plans.json。现场同一用户查询的无索引与有索引EXPLAIN均为Sort加Seq Scan。160条样例规模下，优化器估计顺序扫描代价较低，不能预先声称索引提高了速度。无索引原图的部分估算参数被截断，完整独立重跑文本见gui_index_plan_comparison.json。

## 5.8 数据库权限

app_staff、app_customer、report_reader为NOLOGIN权限组。部署方为连接账号分配对应组成员关系。工作人员可以执行受限业务事务，审计和登录尝试表没有UPDATE、DELETE、TRUNCATE权限；普通用户仅可读授权安全列与本人脱敏视图；统计角色仅可读指定统计视图。

工作人员货位上锁使用固定的受限函数，不开放货位直接UPDATE权限。S5及其扩展用例验证权限拒绝。数据库组角色与网站CUSTOMER/STAFF/ADMIN登录身份分别处理。

## 5.9 数据库安全对象的B素材

RLS依赖可信后端在事务内设置app.current_customer_id，缺失时返回0行。RLS-OWNER实测缺上下文/本人/他人条件/本人视图为0/12/0/12。共享连接账号能够设置会话变量，所以后端身份、归属校验仍是必要条件。

审计触发器在事务级advisory lock内串行追加哈希链，数据库函数与独立Python校验均有实际记录。S6临时改动一条日志后定位到ROW_HASH_MISMATCH，回滚恢复正常。只校验现存库内链不能独立保证发现尾删或整链重写，归档锚点的可信性取决于保存位置。该机制不构成完整的不可抵赖证明。

对应STRIDE声明表，B已实现最小权限、脱敏、密文及HMAC存储、只追加审计和RLS。参数化只确认B脚本范围。恒定时间输入核验、失败锁定、HTTP越权和可选CSRF/TOTP/HTTPS均按C的实际代码与证据另行确认。

## 交付引用

第6章使用B_事务与并发实验报告.md。第8章使用B_测试记录与证据对照.md。章节写作不得将86项数据库验收等同于完整系统验收，截图来源与执行时间见gui_screenshots.json。
