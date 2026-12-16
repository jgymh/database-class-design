# B 今日工作规范复查与整改记录

> **来源声明**：本文件记录 PostgreSQL 17.12 阶段的历史实测（2026-12-15 及之前），保留原始编号、SQLSTATE 与错误码以便追溯。数据库选型已按 `docs/contract.md` v2.0 统一为 MySQL 8.0.40，本文件内容**不作为 MySQL 版验收依据**；MySQL 8 重新实测的 88 项记录见 `assets/mysql_evidence/`。

日期：2026-11-28。范围：本地 `feature/b-sql` 上今日完成的数据库工作。核查依据为课程原始要求、组员版分工、A 的需求与数据字典、冻结 v1.0 契约及 CONTRIBUTING；按校园快递站业务实现，不将课程图书馆示例原样照搬。

本轮数据库自动验收 75 项均符合预期。该结果不表示应用系统已经验收、截图视频已经齐全或组员已 review。规范复查后按用户要求上传至团队仓库 `feature/b-sql`，已创建[草稿 PR #1](https://github.com/jgymh/database-class-design/pull/1)。冻结契约未修改，main 未合并。

## 逐项核对

| 要求及来源 | 核查与整改结果 | 实际证据或交付物 | 状态 |
| --- | --- | --- | --- |
| 组员版：B 只负责数据库与事务 | 工作限于 SQL、数据、查询、视图、事务、安全 SQL 及交接资料；未写 C 的前端/API 或 A 的报告正文 | 本地 Git 差异；B 交接说明 | 本地范围符合 |
| 字典与冻结契约：14 表及键、类型、枚举 | 直接读取权威文档，比对 14 表、87 字段、PK/UQ/FK、RESTRICT、12 处枚举及 3 类生成列 + 唯一索引 | CONTRACT-KEYS、SCHEMA-14、完整性拒绝用例 | 通过 |
| 空库可运行且可重复执行 | 修正仅凭 account 非空就跳过种子的判断；种子检查 14 表；部分基础数据则拒绝；已有数据不清空；定义单独部署有显式参数 | INIT-EMPTY、INIT-PARTIAL、SEED-PARTIAL-GUARD、INIT-SCHEMA-DRIFT、SEED-GUARD、RERUN、delivery_checks.json | 通过 |
| 组员版：虚构数据与边界场景 | 数量保持冻结计划；零业务公司、零收件用户、超5件、跨月、停用货位、开放异常、锁定账号均覆盖 | SEED-COUNTS、SEED-STATUS、SEED-ZERO、QUERY-ORACLE | 通过 |
| 需求：异常有事件留痕 | 首轮只有入库/取件/退回事件250条；补12异常登记、6异常解决，现268条；人员和时间与异常表逐条核对 | SEED-EXCEPTION-EVENTS；20_seed.sql | 已整改 |
| 样例应能解释业务与审计对应 | 修正成功取件审计的时间/工作人员与真实取件记录不对应、登录样例来源不一致的问题；新种子成功记录按来源生成 | SEED-AUDIT-FACTS | 已整改 |
| 查询至少10条；组内Q1—Q13 | 13条均执行并导出；包含JOIN、聚合、HAVING、子查询、日期及集合查询；Q7含零用户、Q9分别按两类时间、Q11仅启用货位、Q13仅失败类 | Q1—Q13_result.csv、QUERY-ORACLE | 通过 |
| 组员版：新增用户/公司、联系修改、停用货位、异常登记与解决、删除未引用数据 | 补新增账号/用户/唯一学生子类的参数化事务；新盐摘要；演示后回滚；异常示例加同一包裹锁、事件及处理审计 | demo_customer_crud.py、30_queries.sql、DML-CUSTOMER、DML-ROLLBACK | 已整改 |
| 两个业务视图与安全脱敏 | 两个业务视图、两个安全视图；与基表核对；不输出秘密字段或完整手机号 | VIEW-BASE-CONSISTENCY、S7-DB-VIEWS | 通过 |
| 至少两个索引及实际计划对比 | 三个查询索引；两条查询保存前后EXPLAIN ANALYZE/FORMAT=JSON，160条小样本仍顺序扫描，不声称提速 | INDEX-PLANS、index_plans.json | 通过 |
| 入库/取件必须原子完成 | 锁定、检查、记录/状态/事件/审计在同事务；事件或审计失败时全部回滚；核验HMAC及失败锁定仍交C | T-INBOUND-SUCCESS、T-SUCCESS、T-01/02、T-AUDIT-ROLLBACK | 数据库部分通过 |
| 三个真实双会话实验 | 记录重复取件阻塞关系及冲突；未提交修改不可见；1213死锁实际出现；升序重试改为两个会话同步启动并记录提交结果 | X-A/B/C、X-C-RETRY；6份 sql/labs 脚本 | 自动实验通过；手工片段待录 |
| 最小权限、只追加审计、哈希链 | 组角色无登录密码；普通应用角色不能改删日志；独立Python重算；篡改、尾删边界与并发追加有实际验证；不宣称外部不可篡改或不可抵赖 | S5、S6、AUDIT-TAIL-BOUNDARY、AUDIT-CONCURRENT、独立链头校验 | 数据库部分通过 |
| SQL/Python风格与运行命令 | 整理显式列清单、4空格、脚本头及依赖；Python函数补类型和简短docstring；black/ruff通过；补规范中verify_audit_chain.py兼容入口 | SQL/工具源码、静态检查输出、delivery_checks.json | 已整改 |
| 本地环境与交付可复现 | 补B环境模板；固定依赖；包内含权威字典和契约；无Git目录也可记录源文件摘要；包内逐文件SHA-256 | scripts/b.env.example、requirements-b*.txt、B_delivery_manifest.json | 已整改；包校验另记 |
| 证据应标真实来源与版本 | 不再硬写开发前提交号，记录HEAD/状态/文件摘要；初轮66记录与22图历史归档；保留两张用户截图原像素；默认仅更新文字证据 | environment.json、history/、gui_screenshots.json | 已整改 |
| 分支与提交规范 | 保持feature/b-sql，按中文Conventional Commits提交，后续按授权推送B分支并建立草稿PR；未合并main | git log、PR #1、github_submission.json | 已上传；组员评审待完成 |

## 数据库与证据版本

- 新演示库：`campus_parcel_b_demo_20261128`，已从空库初始化并重复运行；B脚本的本地默认连接指向此库。业务/安全数量为160包裹、12异常、268事件、40审计。
- 本轮故障及并发实验库名称从 `assets/b_evidence/environment.json` 读取。该库保留实验状态，不作为干净演示数据源。
- 旧 `campus_parcel` 库及其DBeaver连接保留；原始GUI_01/02仍是旧库的真实截图。旧初始化审计不改写、不冒充新版样例。旧参考链头归档在history，当前project_audit_anchor对应新演示库。
- 当前75项结果为数据库自动检查，输入、预期、实际和带时区时间见test_records.json。命令行空库/重复运行与独立审计见delivery_checks.json。打包、脱离Git复现和保密检查见release_checks.json。

## 尚待协作或人工完成

1. C落实登录、会话、资源归属、取件码恒定时间核验、连续失败5次锁定10分钟；按契约完成S1—S4及S7接口响应测试。本轮没有用数据库角色检查替代应用验收。
2. A/B/C评审取件码编码和接口衔接，A统稿报告。管理员维护API与部署登录角色仍需C落实，三种MySQL 用户账号组角色不代表完整部署账号已交付。
3. 团队清单中的补充查询/事务现场截图、双会话视频片段和完整系统视频待人工采集。助手准备SQL和画面、说明截图范围；用户自己截图发送后再命名保存。当前只有两张用户原始GUI截图，不写成“所有截图齐全”。
4. 其他组员尚未review；现已按用户后续上传要求推送B分支并创建草稿PR #1，等待评审。未达到需要人工review及最终提交物齐全的团队DoD，不能宣称项目已最终交付。

建表采取非破坏性IF NOT EXISTS加目录核对，替代规范示意中的DROP重建，以满足已有数据保留和可重复部署。发现契约漂移即停止，不自行修改A的契约。该取舍已写入B交接说明，供后续组员review。
