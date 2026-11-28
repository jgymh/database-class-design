# 共享契约 · contract

> 三人共同确认后冻结。任何字段、枚举、接口或脚本顺序的变更都必须走 PR 并通知另外两人（流程见 `CONTRIBUTING.md` 第 4 节）。
> 状态：**待三人确认**。确认后把本行改为「已冻结 v1.0，日期」。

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

关键约束：`UQ(company_id, tracking_no)`、`UQ(pickup_code_hash) WHERE status = 'WAITING'`、`PickupRecord.parcel_id` 唯一、`StorageSlot` 复合主键 `(area_id, slot_no)`、同一包裹最多一条未解决异常。

## 3. 状态与枚举（唯一来源）

| 类别 | 取值 |
|---|---|
| 包裹状态 | `WAITING` / `PICKED_UP` / `RETURNED` |
| 异常状态 | `OPEN` / `RESOLVED` |
| 账号角色 | `CUSTOMER` / `STAFF` / `ADMIN` |
| 登录结果 | `SUCCESS` / `FAIL_PASSWORD` / `FAIL_LOCKED` |
| 审计动作 | `LOGIN` / `LOGOUT` / `PICKUP_VERIFY_FAIL` / `PERMISSION_DENIED` / `PICKUP` / `RETURN` / `EXCEPTION_RESOLVE` |
| 滞留阈值 | 入库超过 3 天仍为 `WAITING` |

状态转换：`WAITING → PICKED_UP`、`WAITING → RETURNED`、`OPEN → RESOLVED`。SQL `CHECK`、后端常量、报告数据字典三处引用本表，禁止另写字面量。

## 4. 取件码与安全规则

- 数据库不存明文：`pickup_code_hash`（HMAC，用于核验与条件唯一）、`pickup_code_enc`（加密，仅用于用户页面展示）。
- 核验用恒定时间比较；连续失败 5 次锁定 10 分钟，失败写 `PICKUP_VERIFY_FAIL` 审计日志。
- 审计表只追加：应用账号仅 `INSERT` / `SELECT`，`REVOKE UPDATE, DELETE`；`row_hash` 链式防篡改，由触发器维护。
- 会话变量 `app.current_customer_id` 由后端 `SET LOCAL` 写入，不接收前端传入。

## 5. 接口约定

- 前缀 `/api`；资源名复数 `snake_case`；写操作用 `POST`，查询用 `GET`。
- 统一响应：`{ "code": 0, "data": ..., "message": "ok" }`；失败时 `code` 非 0，`message` 为用户可读中文，**不回显 SQL 错误与表结构**。
- 统一错误码：`0` 成功 / `401` 未登录 / `403` 无权限 / `404` 资源不存在 / `409` 状态冲突（重复取件、货位占用）/ `422` 参数校验失败 / `423` 账号锁定 / `429` 请求过频。
- 登录态由后端会话确定，用户编号不从请求参数读取。

接口清单在开发前由 C 补全到本节，A、B 评审。

## 6. SQL 脚本顺序与初始化数据

| 编号 | 文件 | 内容 |
|---|---|---|
| 00 | `00_schema.sql` | 建表、主外键、`CHECK` |
| 10 | `10_constraints.sql` | 部分唯一索引、审计触发器 |
| 20 | `20_seed.sql` | 虚构初始化数据 |
| 30 | `30_queries.sql` | Q1—Q13 业务与安全查询 |
| 40 | `40_views_indexes.sql` | 视图、索引、`EXPLAIN` |
| 50 | `50_transactions.sql` | 入库/取件事务、并发实验 A/B/C |
| 60 | `60_security.sql` | `GRANT` / `REVOKE`、RLS、只读账号 |

初始化规模（拟定）：学生 30 / 教职工 10 / 工作人员 4 / 快递公司 4 / 区域 3 / 货位 100 / 包裹 160 / 异常 12 / 登录尝试 20 / 审计日志 40，其中越权拒绝 8、核验失败 10。需覆盖零收件用户、超 5 件用户、跨月数据、滞留、开放异常、停用货位、锁定账号。

## 7. 验收口径

- Q7 平均值包含零收件用户；Q9 入库按 `arrived_at`、取件按 `picked_up_at` 统计；Q11 占用率按启用货位计算。
- 至少提交 10 条查询及结果；至少 2 个业务视图；至少 2 个索引并有 `EXPLAIN` 前后对比。
- 安全测试 S1—S7 每项保留输入、预期、实际结果与证据。

## 8. 变更记录

| 版本 | 日期 | 变更 | 提出人 | 影响范围 |
|---|---|---|---|---|
| v1.0 | 待填 | 初始契约 | 三人共同 | 全部 |
