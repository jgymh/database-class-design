# 校园快递站包裹管理系统 · 数据库设计与实现

> 课程设计仓库 · 三人小组
> 仓库地址：https://github.com/jgymh/database-class-design

面向校园用户、快递站工作人员和管理员的包裹管理系统。业务主线为「快递到站 → 入库分配货位 → 待取查询 → 核验取件 → 异常处理 → 退回 → 统计分析」，覆盖 ER/EER 建模、关系规范化、SQL 实现、事务与并发控制、前后端系统开发，并以**网络安全**（最小权限、脱敏视图、只追加审计日志与链式哈希、取件码防爆破）作为特色。

> 本仓库为课程设计项目，所有数据均为虚构测试数据；方案中的规则、规模与运行结果以最终报告为准。

## 技术栈（拟定）

| 层次 | 选型 |
|---|---|
| 数据库 | **MySQL 8.0.40**（InnoDB / utf8mb4；课程《样例与要求》允许统一采用 MySQL 8.x） |
| 后端 | Python Flask，参数化 SQL，业务操作在事务内完成 |
| 前端 | HTML / CSS / JavaScript（可替换为 Vue） |
| 工具 | Git + GitHub PR 评审、`.editorconfig`、可选 `pre-commit` |

## 目录结构

```text
repo/
├─ README.md              # 本文件：项目简介、快速开始、分工
├─ CONTRIBUTING.md        # 分支、提交、代码风格、评审、安全红线
├─ .editorconfig / .gitignore / .env.example
├─ docs/                  # 契约、需求、ER/EER 源图与 PNG、规范化分析、数据字典、报告骨架、答辩与进度
├─ sql/                   # 已就位：00_schema.sql → 60_security.sql + labs/ 双会话脚本
├─ backend/               # 待 C：Flask 应用工厂、api/、services/、db/、tests/
├─ frontend/              # 待 C：页面与静态资源
├─ scripts/               # 已就位：初始化、契约核对、哈希链校验、演示辅助脚本
└─ assets/                # 已就位：b_evidence/ 为 PG 阶段历史证据；mysql_evidence/ 为 MySQL 8 实测证据
```

## 快速开始（拟定流程，实现后更新）

```bash
# 1. 配置
cp .env.example .env        # 填入本地数据库口令，.env 不提交
python -m venv .venv && source .venv/Scripts/activate   # Windows Git Bash
pip install -r requirements.txt

# 2. 建库并依次执行 SQL 脚本（顺序即文件名编号）
createdb campus_parcel
mysql campus_parcel < sql/00_schema.sql
mysql campus_parcel < sql/10_constraints.sql
mysql campus_parcel < sql/20_seed.sql
mysql campus_parcel < sql/30_queries.sql
mysql campus_parcel < sql/40_views_indexes.sql
mysql campus_parcel < sql/50_transactions.sql
mysql campus_parcel < sql/60_security.sql

# 3. 启动后端
flask --app backend.app run --debug
```

脚本编号、执行顺序与初始数据规模属于共享契约，改动前先看 `docs/contract.md` 与 `CONTRIBUTING.md`。

## 三人分工

| 成员 | 主责 | 主要交付物 |
|---|---|---|
| A（组长 · 建模与文档） | 需求、ER/EER、逻辑设计与规范化、报告统稿、答辩 | 需求说明、ER/EER 图、规范化分析、数据字典、STRIDE 表、课程设计报告 |
| B（数据库与事务） | DDL、查询、视图、索引、事务并发、数据库层安全 | `sql/` 全部脚本、13 条查询及结果、并发实验记录、GRANT/REVOKE/审计触发器 |
| C（全栈与安全测试） | Flask API、前端、应用层安全、联调、测试与演示 | `backend/`、`frontend/`、登录鉴权、S1—S7 安全测试记录、演示视频、仓库维护 |

安全边界：B 管数据库层（约束、脱敏视图、最小权限、只追加审计），C 管应用层（散列、会话/CSRF、参数化查询、失败锁定），A 负责报告中的安全章节与威胁建模。完整阶段排期见 `docs/校园快递站包裹管理系统_设计思路.md` 第二十节。

## 文档索引

### 总体与契约

| 文件 | 内容 |
|---|---|
| `docs/校园快递站包裹管理系统_设计思路.md` | 总体方案 23 节（含网络安全、三人分工、仓库协作规范） |
| `docs/样例与要求.txt` | 课程设计样例与评分标准 |
| `docs/contract.md` | **唯一契约**：表名、状态枚举、接口格式、错误码、脚本顺序；已冻结 v2.0 · 2026-12-16（MySQL 8 选型变更） |
| `CONTRIBUTING.md` | 统一代码风格、分支、提交、评审与安全红线 |
| `docs/课程设计_分工与设计思路_组员版.docx` / `.md` | 发给组员的一体化文件（分工 + 设计思路全文） |

### A（组长）已备好的交付物

| 文件 | 对应报告章节 |
|---|---|
| `docs/01_需求说明.md` | 第 2 章 |
| `docs/02_ER_EER_设计说明.md` | 3.1—3.6 |
| `docs/02_ER图.mmd` / `.png`、`docs/02_EER图.mmd` / `.png` | 3.4 / 3.5 插图（图源 + PNG 一起提交） |
| `docs/03_关系模式与规范化分析.md` | 4.1—4.6 |
| `docs/04_数据字典.md` | 4.7 |
| `docs/05_STRIDE_威胁建模.md` | 5.9 / 7.6 / 8.6 |
| `docs/06_报告骨架.md` | 全 9 章 + 附录 A—H |
| `docs/07_答辩提纲.md` | 答辩 13 题 |
| `docs/08_演示视频脚本.md` | 演示视频 18 分镜 |
| `docs/09_测试记录模板.md` | 第 8 章测试证据 |
| `docs/组长任务卡.md` | 组长一页速查 |
| `docs/进度检查清单.md` | 带日期的 4 周排期与提交物终检（勾验至 12/15） |
| `docs/A_收口进度与素材对照.md` | A 统稿用：已到位素材 ↔ 剩余收口活 ↔ 等 C 清单 ↔ 报告口径红线 |

> 建模文档（01—04）已定稿并与 `contract.md` 对齐。排期日期为建议值，需按课程实际截止日期调整。

### B 已交付（PR #1 已于 11/29 合并 main）

| 文件 / 目录 | 内容 |
|---|---|
| `sql/00_schema.sql` — `sql/60_security.sql` | 14 张表、约束与生成列 + 唯一索引、虚构种子、Q1—Q13、视图与索引、事务存储过程、用户权限与归属过滤视图 |
| `sql/labs/` | X-A / X-B / X-C 三组双会话并发复现脚本（各 2 个会话文件） |
| `assets/b_evidence/` | PG 阶段历史证据：75 项自动验收记录、Q1—Q13 结果 CSV、执行计划与哈希链锚点 JSON、27 张 GUI 原图、历史归档（不作 MySQL 版验收依据） |
| `assets/mysql_evidence/` | MySQL 8 实测证据 32 文件：13 份 CSV、`test_records.json`（88 项验收）、`delivery_checks.json`、`environment.json`、`index_plans.json`、`验收记录.md`，以及 `cli/` 真实客户端输出、`rendered/` 导出结果渲染图与 `证据说明.md` |
| `docs/B_数据库实现与交接.md` | 数据库实现、与 C 的事务衔接约定、证据口径与已知局限 |
| `docs/B_并发实验复现与录制.md` | 双会话演示片段的复现与录制说明 |
| `docs/B_规范复查与整改记录.md`、`docs/工作日志/` | 规范复查、整改项与开发工作日志 |
| `scripts/` | 部署、字典契约核对、验证、哈希链校验与证据渲染脚本 |

### 当前进度（更新至 2026-12-16）

- **A**：建模与安全分析文档已定稿；`05` 声明表的 B 侧项已按归档证据填写，报告正文与测试记录汇总待收口。
- **B**：数据库侧全部交付并合并 main；已按契约 v2.0 全量迁移到 MySQL 8.0.40，重新实测 88/88 通过（原 PG 阶段 75/75 记录保留为历史证据）。
- **C**：`backend/`、`frontend/`、S1—S4 与 S7 接口测试记录、演示视频**尚未提交**，是当前唯一卡口。
- 详见 `docs/A_收口进度与素材对照.md`，以及 `docs/进度检查清单.md` 的勾验状态。

> 报告口径红线（见 `docs/B_数据库实现与交接.md`）：哈希链不能写成「任意删除都一定能检测」或「不可抵赖」；160 条数据下 EXPLAIN 仍为顺序扫描，不得声称提速；Q13 的安全审计只是初始化样例，不代表通过应用层攻击测试；S1/S2/S3/S4 与 S7 接口响应必须由 C 完成，数据库角色测试不能替代。MySQL 8 无原生 RLS，只能写「归属过滤视图 + 会话上下文 + 后端归属校验」；`assets/mysql_evidence/rendered/` 是导出结果渲染图，**不是 GUI 现场截图**，不得把 PG 阶段 27 张原图改称 MySQL 截图（见 `assets/mysql_evidence/证据说明.md`）。

## 提交物

课程设计总结报告、需求分析说明、ER/EER 图、规范化分析与数据字典、SQL 脚本、事务与并发实验报告、安全设计与 S1—S7 测试记录、前后端源代码、运行说明、测试截图与完整演示视频。

## 协作约定（摘要）

`main` 受保护，只经 PR 合并；提交信息用 Conventional Commits；SQL 标识符统一 `snake_case`；状态枚举与接口格式以 `docs/contract.md` 为唯一来源；禁止提交 `.env`、口令与真实个人信息。全部细则见 [CONTRIBUTING.md](CONTRIBUTING.md)。
