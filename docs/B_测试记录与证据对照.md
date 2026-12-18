# 数据库实验记录索引

本次自动验收 113 项全部通过。每项预期、实际值和时间保存在[数据库记录](../assets/mysql_evidence/test_records.json)。[部署和导出](../assets/mysql_evidence/delivery_checks.json)记录两次空库建立过程与 13 次查询导出。

| 复查内容 | 对应记录 |
|---|---|
| 表、视图和字段 | SCHEMA 系列 |
| 主外键、业务唯一键、检查约束 | I-01 至 I-09 和 I-SLOT-ONLY |
| 取件与入库发生错误后的撤销 | ROLLBACK-ERROR、ROLLBACK-INSIDE 和 ROLLBACK-AFTER |
| 登录日志与审计权限 | CONNECT、ALLOW、S5 和 S7 |
| 中间日志被改动、链尾被删、跨时区复算 | S6、AUDIT-UTC |
| 重复取件、回滚和死锁 | [按时间排列的 SQL 与结果](../assets/mysql_evidence/concurrency.json) |
| 两个查询建立组合索引前后的变化 | [执行计划](../assets/mysql_evidence/index_plans.json) |

[实验报告](../reports/事务与并发控制实验报告.pdf)给出了执行顺序和结果解释。[复跑步骤](B_并发实验复现与录制.md)可在一个终端中完成。
