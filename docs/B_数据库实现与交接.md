# B 数据库实现与交接

B 已依据冻结 v1.0 契约和 A 的数据字典实现 14 张表、初始化数据、Q1—Q13、业务与安全视图、索引、数据库事务及角色权限。数据库侧验证结果保存在 `assets/b_evidence/`；这些结果支持数据库层结论，应用接口和前端的端到端验收由 C 完成。

## 文件与执行顺序

| 文件 | 内容 |
| --- | --- |
| `sql/00_schema.sql` | 数据字典中的 14 张表，字段顺序、类型和可空性均经过目录核对；主外键、唯一及 CHECK 约束 |
| `sql/10_constraints.sql` | 三类条件唯一索引、审计串行追加触发器、数据库链校验函数 |
| `sql/20_seed.sql` | 虚构初始化数据，时间相对事务开始时间计算；拒绝向已有业务数据的库重新导入 |
| `sql/30_queries.sql` | Q1—Q13、实际可执行且最终回滚的增删改示例 |
| `sql/40_views_indexes.sql` | 两个业务视图、两个安全视图、三个查询索引及 EXPLAIN |
| `sql/50_transactions.sql` | 数据库侧入库与取件事务函数，三个并发实验的 SQL 次序说明 |
| `sql/60_security.sql` | 三个 NOLOGIN 组角色、最小权限、只追加日志、RLS 策略 |
| `scripts/generate_seed.py` | 从本机环境密钥生成种子数据；不输出口令或取件码 |
| `scripts/run_b.py` | 按编号执行全部 SQL，已有数据时跳过种子，不自动清库 |
| `scripts/validate_b.py` | 新建专用验证库，执行约束、查询、视图、权限、事务、并发与复跑验证 |
| `scripts/verify_audit.py` | 独立 Python 重算哈希，可核对此前归档的链头 |

建表、索引、函数、视图和权限定义可重复执行。种子脚本单独执行时要求空业务表；运行器在已有账号数据时跳过它。脚本不会用 DROP 或 TRUNCATE 自动清除已有业务数据。若需重新生成完整数据，应由操作者明确选用新建数据库。

## 本地运行

在仓库根目录执行 PowerShell 命令：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r scripts/requirements-b.txt
.\.venv\Scripts\python.exe scripts/generate_seed.py
.\.venv\Scripts\python.exe scripts/run_b.py
.\.venv\Scripts\python.exe scripts/validate_b.py
.\.venv\Scripts\python.exe scripts/verify_audit.py
```

先在不提交的 `.env` 中设置 `B_DATABASE_URL`（管理员或具备本次初始化权限的连接）、`PICKUP_CODE_HMAC_KEY`、`PICKUP_CODE_AES_KEY` 和 `SEED_PASSWORD`。没有 B 专用连接时，脚本使用 `DATABASE_URL`。本次电脑的连接和密钥已经配置在本地，未写入提交文件。

两个取件码密钥均采用 32 字节十六进制文本；测试口令至少 16 个字符。所有测试账号使用该测试口令，但每个账号独立生成 Argon2id 盐。`.env` 与 `.venv/` 受现有 `.gitignore` 排除。

`validate_b.py` 需要建库和建角色权限。它只在新建、带时间后缀的 `campus_parcel_b_verify_...` 数据库中做故障、篡改和并发实验，验证库保留供复核。`campus_parcel` 项目库不执行这些破坏性实验。证据目录保存最近一次完整验证结果，后续运行会更新它。

## 初始化数据与查询口径

初始化包括 44 个账号、40 个校园用户（30 学生、10 教职工）、4 名工作人员（含管理员）、4 家公司、3 个区域、100 个货位、160 件包裹（70 待取、75 已取、15 退回）、75 条取件记录、12 条异常、20 条登录尝试、40 条安全审计。姓名、学号、手机号和运单号均为虚构测试值。

用户 1 有 12 件包裹，用户 39、40 无包裹，公司 4 无业务；共有 97 个启用货位，70 个当前被占用。Q7 的平均值为 160/40=4，包含零收件用户。Q9 分别按入库、取件时间按上海时区分月。Q11 以启用货位为分母。Q13 只统计审计表近 7 天的 DENIED/FAILED：初始化样例分别为登录失败 10、核验失败 10、越权拒绝 8。

这些安全日志是初始化样例，不代表已经通过应用层攻击测试。Q1—Q13 的实际输出各保存在一个 CSV 文件中。

## 事务调用与 C 的衔接

`b_register_inbound(company_id, tracking_no, customer_id, area_id, slot_no, code_hash, code_enc, employee_id)` 锁定货位、检查启用和占用、插入包裹与入库事件。摘要、密文由可信后端准备；函数不接收明文取件码。

`b_complete_pickup(parcel_id, employee_id)` 完成锁定包裹、状态和异常检查、插入取件记录、更新状态、写事件与成功审计。它只实现数据库事务部分，**不核验用户提交的取件码**。C 应在同一事务中先取得包裹行锁，再核验登录态、操作权限、失败锁定和 HMAC，成功后调用此函数，最后统一提交。不要把它直接暴露成无需核验的 HTTP 入口。

```text
BEGIN
  由可信会话确定用户和工作人员身份
  SELECT 需要核验的包裹字段 FROM parcel WHERE parcel_id = 参数 FOR UPDATE
  C 在后端执行 HMAC 和恒定时间比较，检查失败锁定
  成功：SELECT b_complete_pickup(包裹编号, 工作人员编号)
  失败：写 PICKUP_VERIFY_FAIL，保存失败计数/锁定结果，不办理取件
COMMIT
```

核验失败时应保留失败日志，不能在写完日志后又无条件回滚整个失败尝试。失败锁定对象、计数位置和应用返回方式仍需 C 按契约落实；本次没有复用账号的登录失败字段来冒充取件失败计数。

生成器的取件码格式为 HMAC-SHA256 的 64 位小写十六进制摘要，密文为 `v1:` 加 URL-safe Base64，解码后是 12 字节随机 nonce、AES-256-GCM 密文与 16 字节认证标签，AAD 为空。该格式可容纳在字典的 VARCHAR(128) 中；这是 B 的测试数据编码，需由 C 评审并采用或通过契约流程变更。换电脑联调前，使用当地 `.env` 重新生成种子并导入新库；不能指望其他环境的密钥解开已提交的演示密文。

## 并发实验与实际证据

| 实验 | 执行次序 | 本次验证内容 |
| --- | --- | --- |
| X-A 重复取件 | T1 取包裹 20 暂不提交；T2 同时取同件；观察锁等待；T1 提交 | `pg_stat_activity` 与 `pg_blocking_pids` 记录真实阻塞；T2 恢复后得到 23514；最终仅一条成功取件 |
| X-B 未提交修改与回滚 | T1 修改 21 未提交；T2 READ COMMITTED 普通查询；T1 回滚 | T2 读到 WAITING，回滚后仍为 WAITING，未出现脏读 |
| X-C 死锁 | T1 先锁 22、T2 先锁 23，再各自申请另一行 | 一个会话收到 40P01，另一个提交；完整回滚后按编号升序重试均成功 |

另验证了正常取件的四项写入，以及故意让事件写入失败时，取件记录、状态、安全日志或新入库包裹均不残留。实验输入、预期、实际、会话 PID、SQLSTATE 与结论见 `test_records.json`。

## 权限与安全边界

`app_staff`、`app_customer`、`report_reader` 是 NOLOGIN 组角色，不是网页登录用户。登录账号及组成员关系应由部署方配置，不把数据库密码写进 SQL。工作人员组可进行业务事务，但没有审计表和登录尝试表的 UPDATE、DELETE、TRUNCATE 权限；统计组只读两个统计视图，不能读包裹基表。

RLS 的用户编号由可信后端 `SET LOCAL app.current_customer_id` 写入，缺失时返回零行；用户组只能读取自己的安全列和脱敏视图。该上下文防止后端漏写归属条件，不是共享数据库连接账号本身的用户认证。掌握共享连接账号并能任意执行 SQL 的人可以设置会话变量，因此不得把这一机制描述为独立抵御任意 SQL 执行的身份隔离。

两个业务视图为 `overdue_parcels_view`、`company_parcel_statistics_view`；两个安全视图为 `customer_parcel_masked_view`、`security_event_statistics_view`。视图不输出口令摘要、取件码摘要、取件码密文或完整手机号。工作人员基表读取供可信后端核验使用，C 仍须明确列出 API 可返回字段。

本次已执行 S5、S6 和 S7 的数据库视图部分。S1 注入接口、S2/S3 HTTP 越权、S4 连续失败锁定，以及 S7 接口响应检查由 C 完成，不能用数据库角色测试代替。

校园用户“恰好属于一个子类”仍按 A 的字典交由统一后端创建事务保证，本次没有擅自增加字段或扩展数据库触发器。管理员基础数据维护接口及其专用部署角色需 C 与小组确定，不能把 `app_staff` 的权限当成全部管理员接口已完成。

## 哈希链校验与局限

每条审计使用固定 64 个零作为首行前序值，按 `log_id`、UTC 微秒时间戳、动作、目标、结果及其他审计字段的 JSON 数组计算 SHA-256。触发器在事务级 advisory lock 内重新分配日志编号并串行追加；序列允许间隙，不表示行数。支持 READ COMMITTED，其他更强快照隔离级别的审计追加会以 0A000 明确拒绝，避免旧快照下错误接链。

数据库函数和独立 Python 校验均已执行。权限可阻止普通应用账号改日志，链可发现内容修改和中间链接破坏；**仅检查数据库内现存链，不能保证发现尾部删除或整条链重写**。校验脚本可核对此前归档的链头，测试也实际展示了“无锚点漏检尾删、有此前锚点检测到”的差异。

```powershell
.\.venv\Scripts\python.exe scripts/verify_audit.py --write-anchor 本机归档位置.json
.\.venv\Scripts\python.exe scripts/verify_audit.py --anchor 本机归档位置.json
```

仓库内的 `project_audit_anchor.json` 是本次项目库的参考值，其可信性取决于保存位置；本次未部署外部不可篡改归档。不要沿用原方案“任意删除都一定能检测”或“哈希链提供不可抵赖”的过强说法。

## 执行计划与提交状态

`idx_parcel_customer_time`、`idx_parcel_status_time`、`idx_exception_parcel_status` 已建立。两条查询均保留默认规划器下索引前后的 EXPLAIN ANALYZE 与 BUFFERS；当前 160 条包裹数据下仍采用顺序扫描，没有强制关闭顺序扫描，也没有据此声称提速。

结果 JSON、CSV 与由真实输出排版的 22 张 PNG 证据图位于 `assets/b_evidence/`。其中新增的 `GUI_01_环境与数据.png`、`GUI_02_公司统计视图.png` 是两张原始 DBeaver 界面截图；其余 PNG 为结果整理图。截图对应的 SQL 位于 `scripts/gui/`，采集信息见 `gui_screenshots.json`。

补充验收已验证正常入库、审计写入失败时整笔取件回滚、视图与基表一致、重复导入种子被拒绝，最近一轮共 66 项记录，全部符合预期。双会话逐步复现脚本位于 `sql/labs/`，操作说明见 `B_并发实验复现与录制.md`。完整系统与双会话现场视频仍由 C 按总视频安排录制，不能把静态截图视为已录完视频。

B 的实现和证据留在本地 `feature/b-sql`，本次未代替 A 修改报告正文，也未向远端推送或代替组员进行评审。今日工作过程与待协作事项见 `工作日志/2026-11-28_B数据库开发工作日志.md`。
