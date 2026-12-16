# A 收口进度与素材对照（更新至 2026-12-16 · C 已交付）

> 用途：组长 A 统稿报告、填声明表、归档测试记录时，一眼看清「哪些素材已到位、能写哪几章、还在等谁」。
> 状态基线：远端 `main` 的 PR #6 合并版（契约 **v2.1** · MySQL 8.0.40），文件数以仓库 main 分支为准；B 的数据库侧与 C 的应用侧均已交付，仅**演示视频**未录制。

## 1. 一句话结论

A/B/C 三侧素材全部到位，**报告九章均可定稿**；`05` 声明表、`09` 测试记录模板、`C_测试记录与证据对照.md` 已互相衔接。当前唯一卡口是 **C 的完整系统演示视频**，以及 A 基于成片的终审、组员署名与模拟答辩。

## 2. A 剩余收口活逐项对照

| 收口项 | 现在能做 | 依据文件 | 还差什么 |
|---|---|---|---|
| 报告第 2 章 需求分析 | ✅ 可直接搬 | `01_需求说明.md` | — |
| 报告第 3 章 概念设计 | ✅ 可直接搬 | `02_ER_EER_设计说明.md`、`02_ER图.png`、`02_EER图.png`、`.mmd` 源 | — |
| 报告第 4 章 逻辑设计与规范化 | ✅ 可直接搬，并与 DDL 对照 | `03_关系模式与规范化分析.md`、`04_数据字典.md`、`sql/00_schema.sql`、CONTRACT-KEYS | — |
| 报告第 5 章 SQL 与 5.9 安全对象 | ✅ B 素材已齐 | `sql/00`—`60`、`sql/40_views_indexes.sql`、`assets/mysql_evidence/Q*_result.csv` | — |
| 报告第 6 章 事务与并发 | ✅ B 素材已齐 | `sql/50_transactions.sql`、`sql/labs/`、`docs/B_并发实验复现与录制.md`、`test_records.json`（X-A/B/C） | 双会话画面由 C 在视频中演示 |
| 报告 7.1—7.4 应用设计与接口 | ✅ C 素材已齐 | `C_应用实现与运行说明.md`、`backend/`、`frontend/`、`docs/contract.md` 第 5 节接口清单 | — |
| 报告 7.6 网络安全设计与实现 | ✅ 可写 B+C 全链路 | `05_STRIDE_威胁建模.md`、`docs/B_数据库实现与交接.md`、`backend/services/crypto.py`、`backend/api/common.py` | — |
| 报告 8.6 安全测试 | ✅ S1—S7 全部有证据 | `assets/c_evidence/`（C 的 S1—S4、S7）、`assets/mysql_evidence/验收记录.md`（B 的 S5、S6） | — |
| `05` 第 3.4 声明表 | ✅ 9 项全部填妥 | 见该表证据列；已实现 8 项 + 部分实现 1 项（CSRF 已实现、TOTP/HTTPS 未实现） | 答辩前 B、C 各自确认本部分真实性 |
| `09_测试记录模板.md` 汇总 | ✅ 39 项系统用例全部归档 | `09_测试记录模板.md` 第 8 节；C 的 20 项 + B 的 88 项自动化检查 + 21 项单元测试 | — |
| 进度检查清单勾验 | ✅ 已回填至 12/16 | `进度检查清单.md` | 第 4 周收口项按课程实际 ddl 重排 |
| 演示视频终审 | ❌ 未开始 | `08_演示视频脚本.md`（18 分镜）、`docs/B_并发实验复现与录制.md` | C 录制（杨一人独立完成） |
| 30 分钟模拟答辩 | ❌ 未开始 | `07_答辩提纲.md`（13 题） | 视频成片 + 三人各自模块证据齐全后召集 |

## 3. C 素材与视频分镜的对应（给 C 录制用）

| 分镜 | 素材来源 |
|---|---|
| 03 空库按编号跑通 | `scripts/generate_seed.py`、`scripts/run_b.py`、`scripts/setup_app_roles.py`；`docs/C_应用实现与运行说明.md` 第 4 节 |
| 11 视图与 Q1—Q13 抽样 | `assets/mysql_evidence/Q1_result.csv`—`Q13_result.csv`、`index_plans.json`、`assets/c_evidence/logs/F-09.json` |
| 14 哈希链校验 | `assets/c_evidence/logs/F-10.json`（`valid=true`、`total_logs=51`）、`scripts/verify_audit.py`、`v_audit_chain_check` |
| 16 双会话并发 | `sql/labs/` 六份脚本、`docs/B_并发实验复现与录制.md`、`test_records.json` 的 X-A/B/C |
| 17 EXPLAIN 前后对比 | `index_plans.json`（当前 160 条数据仍顺序扫描） |
| 页面操作全流程 | `assets/c_evidence/screenshots/` 18 张、`assets/c_evidence/logs/F-01`—`F-10` |

> 视频由杨一人录完，组长只看成片，王无需另录数据库片段；三人不必同时在线（见 `小组剩余任务清单.md`）。

## 4. 已收口的「等 C 清单」（原 6 项全部到位）

1. ✅ `backend/`：Flask 应用工厂、api/、services/、db/、tests/，登录鉴权、会话 / CSRF、参数化查询、RBAC 与资源归属校验。
2. ✅ `frontend/`：登录页、用户页、工作人员/管理员工作台，同源 CSP，页面数据来自真实数据库。
3. ✅ 取件码核验的事务衔接：锁包裹 → HMAC 恒定时间比较 → 失败锁定与 `PICKUP_VERIFY_FAIL` 日志 → `CALL sp_complete_pickup` → 统一提交（`C-T-03`、`C-S4`、`C-F-06`）。
4. ✅ S1—S4 与 S7 接口响应测试记录（`assets/c_evidence/logs/`），未用数据库角色测试替代应用验收。
5. ✅ 管理员基础数据维护 API 与 `scripts/setup_app_roles.py` 四个应用账号（含补齐全的 `app_admin`）。
6. ⬜ **演示视频**（18 分镜）——唯一未交项。

## 5. 写报告与答辩必须守的口径红线

- 哈希链**只检查数据库内现存链**，不保证发现尾部删除或整条链重写；未部署外部不可篡改归档，**不能写「任意删除都一定能检测」或「不可抵赖」**。
- 160 条包裹的小样本下，两条查询在默认规划器下**仍采用顺序扫描**，保留 `EXPLAIN FORMAT=JSON` 前后计划，**不得声称提速**。
- Q13 统计的登录失败 10 / 核验失败 10 / 越权拒绝 8 是**初始化样例**，不代表已通过应用层攻击测试；应用层攻击测试以 `assets/c_evidence/` 的 S1—S4、S7 为准。
- 归属过滤视图的 `SET @current_customer_id` 由可信后端写入，**不是共享连接账号本身的身份隔离**；掌握共享账号能任意执行 SQL 的人可设置会话变量。**MySQL 8 无原生 RLS**，只能写「归属过滤视图 + 会话上下文 + 后端归属校验」。
- `app_staff` / `app_customer` / `report_reader` / `app_admin` 是 **MySQL 用户账号，不是网页登录用户**；登录账号与组成员关系由部署方配置。
- MySQL 版的 `sp_complete_pickup` **不核验用户提交的取件码**，不要描述成可直接暴露的 HTTP 入口；核验在 `backend/services/parcel_service.py`。
- 「恰好属于一个子类」由后端统一创建事务保证（`C-F-02`），B 未擅自增加触发器或字段。
- `assets/c_evidence/screenshots/` 18 张为界面代码未变更的前期联调阶段采集，`assets/mysql_evidence/rendered/` 为导出结果渲染图，**均不得改称 MySQL 8 GUI 现场截图**；PG 阶段 27 张 DBeaver 原图仅作历史追溯。
- TOTP 二次验证与 HTTPS **未实现**（可选加分项），声明表标「部分实现」，答辩如实说明取舍。

## 6. 下一步（A 可独立推进）

1. 按 `06_报告骨架.md` 定稿报告九章：第 7—9 章改用 `backend/`、`frontend/` 与 C 的 20 项实测结果，不再写「尚未提交 / 仍需联调」。
2. 按 `09_测试记录模板.md` 第 8 节汇总归档：39 项系统用例 + 88 项数据库检查 + 21 项单元测试，三套统计单位在报告中分开表述。
3. 补封面三人姓名、学号、班级与分工署名；拿到课程实际 ddl 后重排 `进度检查清单.md` 第 4 周日期。
4. 收到 C 的视频成片后终审（顺序、账号、口令/密钥遮挡、程序版本一致），组织 30 分钟模拟答辩，再按 `CONTRIBUTING.md` 打最终提交包。
