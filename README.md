# 校园快递站包裹管理系统 · 数据库设计与实现

> 课程设计仓库 · 三人小组
> 仓库地址：https://github.com/jgymh/database-class-design

面向校园用户、快递站工作人员和管理员的包裹管理系统。业务主线为「快递到站 → 入库分配货位 → 待取查询 → 核验取件 → 异常处理 → 退回 → 统计分析」，覆盖 ER/EER 建模、关系规范化、SQL 实现、事务与并发控制、前后端系统开发，并以**网络安全**（最小权限、脱敏视图、只追加审计日志与链式哈希、取件码防爆破）作为特色。

> 本仓库为课程设计项目，所有数据均为虚构测试数据；方案中的规则、规模与运行结果以最终报告为准。

## 技术栈（数据库已按契约 v2.0 迁移到 MySQL 8）

| 层次 | 选型 |
|---|---|
| 数据库 | **MySQL 8.0.40**（InnoDB / utf8mb4 / READ COMMITTED；从 PostgreSQL 17 全量迁移，见 `docs/MySQL8_迁移说明.md`） |
| 后端 | Python 3.12+ / Flask，PyMySQL 驱动，参数化 SQL，业务操作在事务内完成 |
| 前端 | HTML / CSS / JavaScript，同源 CSP，API 基地址取自前端配置 |
| 工具 | Git + GitHub PR 评审、`.editorconfig`、可选 `pre-commit` |

## 目录结构

```text
repo/
├─ README.md              # 本文件：项目简介、快速开始、分工
├─ CONTRIBUTING.md        # 分支、提交、代码风格、评审、安全红线
├─ .editorconfig / .gitignore / .env.example
├─ docs/                  # 契约、需求、ER/EER、规范化、数据字典、报告骨架、MySQL 8 迁移说明、B/C 交付说明
├─ sql/                   # 00_schema.sql → 60_security.sql（MySQL 8）+ labs/ 双会话脚本
├─ backend/               # C：Flask 应用工厂、api/、services/、db/、tests/、requirements*.txt
├─ frontend/              # C：登录页、用户页、工作人员/管理员工作台与静态资源
├─ scripts/               # 种子生成、MySQL 部署与授权、C 应用验收测试、B 的 MySQL 验收脚本
└─ assets/                # b_evidence/ 为 PG 阶段历史证据；mysql_evidence/ 为 MySQL 8 实测证据；c_evidence/ 为 C 应用验收记录与页面截图
```

## 快速开始

### 应用版（C 全栈，含 MySQL 8 部署）

前置：本机已有可连接的 **MySQL 8.0.x**（默认示例端口 3306；若使用其他端口，如本机课程实验实例 3307，请同步修改 `.env` 中连接串端口）。先用管理员账号创建空库（库名与连接串一致）：

```powershell
mysql -h 127.0.0.1 -P 3306 -u root -e "CREATE DATABASE IF NOT EXISTS campus_parcel CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;"
```

在仓库根目录的 PowerShell 中执行（配置项见 `.env.example`，复制为 `.env` 并填写本机值，`.env` 不提交）。详见 [C 应用实现与运行说明](docs/C_应用实现与运行说明.md)。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# 1) 填写 .env：B_DATABASE_URL（mysql://root:<管理员口令>@127.0.0.1:3306/campus_parcel）、
#    DATABASE_URL（mysql://app_admin:<应用口令>@127.0.0.1:3306/campus_parcel，应用运行时按请求角色改用其他最小权限账号）、
#    APP_DB_PASSWORD（>=12 字符，与 DATABASE_URL 中口令一致）、SECRET_KEY（>=16 字符）、
#    PICKUP_CODE_HMAC_KEY / PICKUP_CODE_AES_KEY（各 64 位十六进制）、SEED_PASSWORD（>=16 字符）
# 2) 生成虚构种子与演示账号口令摘要，按 00—60 部署到 MySQL，再部署应用最小权限账号并启动
.\.venv\Scripts\python.exe scripts\generate_seed.py
.\.venv\Scripts\python.exe scripts\run_b.py
.\.venv\Scripts\python.exe scripts\setup_app_roles.py
.\.venv\Scripts\python.exe -m backend.run
# 3) 浏览器打开 http://127.0.0.1:5000/ 登录
#    演示账号：test_customer_01..40（CUSTOMER）、test_employee_01..03（STAFF）、test_employee_04（ADMIN），
#    口令均为 .env 中的 SEED_PASSWORD。用户页 /customer.html，工作人员/管理员工作台 /staff.html。
# 4) 测试：单元测试 pytest backend\tests；20 项应用验收与证据生成 scripts\run_c_app_tests.py
```

说明：

- `scripts/run_b.py` 按 00—60 顺序把 MySQL 脚本部署到 `B_DATABASE_URL` 指向的库，不会自动清空非空库；需要重来时新建空库并修改 `.env` 库名或手动重建空库。
- `sql/60_security.sql` 创建 `app_customer`、`app_staff`、`report_reader` 三个最小权限账号（授权硬编码到 `campus_parcel` 库）；`scripts/setup_app_roles.py` 按 `B_DATABASE_URL` 的实际目标库幂等授权，统一设置四个应用账号（含补齐的 `app_admin`）口令为 `APP_DB_PASSWORD`。该脚本可能重置应用账号的库级授权，部署其他库后请对开发库重新执行一次。
- `generate_seed.py` 会用本机密钥重写 `sql/20_seed.sql`，提交前请用 `git restore sql/20_seed.sql` 恢复跟踪版本；`run_c_app_tests.py` 只操作独立测试库 `campus_parcel_c_apptest`，结束后自动恢复种子文件与原开发库授权。
- MySQL 8 无原生 RLS：本人包裹使用 `customer_parcel_masked_view` + 会话变量 `@current_customer_id` + 后端归属校验；`sp_complete_pickup` 不校验输入取件码，由后端在同一事务内完成锁定、HMAC 核验、失败锁定与 `CALL sp_complete_pickup`。

### B 数据库部分（单独验证）

B 的 MySQL 8 部署、验证脚本与证据见 `docs/MySQL8_迁移说明.md` 与 `scripts/mysql_common.py`、`scripts/validate_mysql.py`；最近实测 88 项通过、证据位于 `assets/mysql_evidence/`。`assets/b_evidence/`、`docs/B_测试记录与证据对照.md` 中 PostgreSQL 17 阶段的 86 项验收、原图与报告阶段稿为历史证据，不作为 MySQL 版验收依据；`scripts/validate_b.py`、`scripts/requirements-b.txt` 等 PG 阶段脚本保留作历史追溯。

脚本编号、执行顺序与初始数据规模属于共享契约，先看 [contract.md](docs/contract.md) 与 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 三人分工

| 成员 | 主责 | 主要交付物 |
|---|---|---|
| A（组长 · 建模与文档） | 需求、ER/EER、逻辑设计与规范化、报告统稿、答辩 | 需求说明、ER/EER 图、规范化分析、数据字典、STRIDE 表、课程设计报告 |
| B（数据库与事务） | DDL、查询、视图、索引、事务并发、数据库层安全 | `sql/` 全部 MySQL 脚本、13 条查询及结果、并发实验记录、授权/归属过滤视图/审计触发器 |
| C（全栈与安全测试） | Flask API、前端、应用层安全、联调、测试与演示 | `backend/`、`frontend/`、登录鉴权、S1—S7 安全测试记录、演示视频、仓库维护 |

安全边界：B 管数据库层（约束、脱敏视图、最小权限、只追加审计），C 管应用层（散列、会话/CSRF、参数化查询、失败锁定），A 负责报告中的安全章节与威胁建模。完整阶段排期见 `docs/校园快递站包裹管理系统_设计思路.md` 第二十节。

## 文档索引

### 总体与契约

| 文件 | 内容 |
|---|---|
| `docs/校园快递站包裹管理系统_设计思路.md` | 总体方案 23 节（含网络安全、三人分工、仓库协作规范） |
| `docs/样例与要求.txt` | 课程设计样例与评分标准 |
| `docs/contract.md` | **唯一契约**：表名、状态枚举、接口格式、错误码、脚本顺序；已冻结 v2.1 · 2026-12-16（v2.0 MySQL 8 选型 + 第 5 节接口清单） |
| `docs/MySQL8_迁移说明.md` | PostgreSQL → MySQL 8 特性替代对照、重新实测结果、证据来源边界 |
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
| `docs/进度检查清单.md` | 带日期的 4 周排期与提交物终检 |
| `docs/A_收口进度与素材对照.md` | A 统稿用：已到位素材 ↔ 剩余收口活 ↔ 视频分镜素材 ↔ 报告口径红线（更新至 12/16，C 已交付） |
| `docs/09_测试记录模板.md` | 39 项系统用例逐项归档 + 汇总；区分 88 项数据库检查与 21 项单元测试 |

> 建模文档（01—04）已定稿并与 `contract.md` 对齐；排期日期为建议值，需按课程实际截止日期调整。

### B 数据库交付

| 文件 / 目录 | 内容 |
|---|---|
| `sql/00_schema.sql` — `sql/60_security.sql` | MySQL 8 版：14 张业务/安全表 + `audit_chain_seq`、约束与 3 个生成列唯一索引、虚构种子、Q1—Q13、视图与索引、入库/取件存储过程与触发器、账号权限与归属过滤视图 |
| `sql/labs/` | X-A / X-B / X-C 三组双会话并发复现脚本（各 2 个会话文件） |
| `assets/mysql_evidence/` | MySQL 8 实测证据：Q1—Q13 CSV、88 项验收记录、环境/执行计划 JSON、CLI 输出、导出结果渲染图与来源说明 |
| `assets/b_evidence/` | PostgreSQL 阶段历史证据（86 项验收、27 张 DBeaver 原图等），仅作追溯，不作为 MySQL 版验收依据 |
| `docs/B_数据库实现与交接.md`、`docs/B_应用联调交接清单.md` 等 | 数据库实现、与 C 的事务衔接约定、并发实验、证据口径与已知局限 |
| `scripts/mysql_common.py`、`scripts/validate_mysql.py` | MySQL 连接/脚本切分部署与 88 项自动验收脚本 |
| `scripts/generate_seed.py`、`scripts/run_b.py`、`scripts/setup_app_roles.py` | C 应用联调所需的 MySQL 种子生成、00—60 部署与应用账号授权脚本 |

### C 应用交付（PR #5 / #6 已合并 `main`）

| 文件 / 目录 | 内容 |
|---|---|
| `backend/` | Flask 应用工厂、认证/会话/CSRF、包裹入库/检索/取件核验/退回/异常、统计、基础数据维护、审计与哈希链校验、`tests/` 21 项单元测试、`requirements*.txt`（PyMySQL 驱动） |
| `frontend/` | 登录页、用户页（本人包裹与取件码）、工作人员/管理员工作台（入库、检索、取件、退回、异常、统计、基础数据、审计），同源 CSP 兼容 |
| `.env.example` | MySQL 8 连接与运行配置样例（无真实密钥） |
| `scripts/setup_app_roles.py` | 幂等创建/更新 `app_customer`、`app_staff`、`report_reader`、`app_admin` 四个 MySQL 应用账号并按实际目标库授权（不改 B 的 `sql/00—60`） |
| `scripts/run_c_app_tests.py` | 自动重建独立 MySQL 测试库并执行 20 项应用验收（F-01—F-10、T-03、P-01—P-04、S1—S4、S7），生成证据 |
| `assets/c_evidence/` | `应用测试记录.md`、`app_test_records.json`、`logs/<用例>.json`（20 份，MySQL 8 实测）、`screenshots/`（18 张关键页面截图，2026-12-16 在 MySQL 8.0.40 环境由真实浏览器访问当前应用采集） |
| `docs/C_应用实现与运行说明.md` | 分层架构、MySQL 安全实现、演示账号生成、首次初始化与启动、测试命令、已知限制 |
| `docs/C_测试记录与证据对照.md` | 20 项用例逐项对照、S1—S7 归属、截图来源、与 B 核对事项、复跑方法 |

最近结果：单元测试 21/21 通过；MySQL 8.0.40 上应用验收 20/20 通过（188 条断言，运行编号 `20261216-172011`）。

### 当前进度（更新至 2026-12-16）

- **A**：建模与安全分析文档已定稿；契约按第 8 节升级 v2.1；`09_测试记录模板.md` 39 项系统用例全部归档；报告 24 页阶段稿已按 MySQL 8 口径修订，第 7—9 章与封面署名待定稿。
- **B**：数据库侧已按契约全量迁移到 MySQL 8.0.40，重新实测 88/88 通过；12/16 用 C 修正后的 `security_event_statistics_view` 定义复跑仍为 88/88，证据见 `assets/mysql_evidence/`。
- **C**：除演示视频外任务全部完成并合并 `main`（PR #5 / #6）：`backend/`、`frontend/`、契约 §5 接口清单、MySQL 8 部署/初始化脚本、`setup_app_roles.py`、20 项应用验收（20/20、188 条断言，运行编号 `20261216-172011`）、21 项单元测试（21/21）、18 张页面截图与两份 C 文档。**仅完整系统演示视频未录制**（杨一人独立完成，18 分镜见 `docs/08_演示视频脚本.md`）。
- 课程 8.1 最终提交清单 8 类中 **7 类已到位**，仅缺演示视频；详见 `docs/A_收口进度与素材对照.md`、`docs/进度检查清单.md`、`docs/小组剩余任务清单.md` 与 `docs/MySQL8_迁移说明.md`。

> 报告口径红线（见 `docs/B_数据库实现与交接.md`、`docs/MySQL8_迁移说明.md`）：哈希链不能写成「任意删除都一定能检测」或「不可抵赖」；160 条数据下 EXPLAIN 仍为顺序扫描，不得声称提速；Q13 的安全审计只是初始化样例，不代表通过应用层攻击测试；S1—S4 与 S7 接口响应已由 C 在 `assets/c_evidence/` 实测（20/20 通过），数据库角色测试不能替代应用验收。MySQL 8 无原生 RLS，只能写「归属过滤视图 + 会话上下文 + 后端归属校验」；`sp_complete_pickup` 不核验输入取件码，核验在 `backend/services/parcel_service.py`；TOTP 与 HTTPS 未实现，声明表标「部分实现」。`assets/mysql_evidence/rendered/` 是导出结果渲染图，不是 GUI 现场截图；C 的 18 张页面截图已于 2026-12-16 在 MySQL 8.0.40 环境由真实浏览器重新采集，属页面呈现与角色可见性证据，接口与数据库断言仍以 `assets/c_evidence/logs/` 的自动用例日志为准；不得把 PG 阶段 27 张原图改称 MySQL 现场截图。

## 提交物

课程设计总结报告、需求分析说明、ER/EER 图、规范化分析与数据字典、SQL 脚本、事务与并发实验报告、安全设计与 S1—S7 测试记录、前后端源代码、运行说明、测试截图与完整演示视频。

> 状态（2026-12-16）：除「完整系统运行演示视频」外均已到位；报告为 24 页阶段稿，视频按 `CONTRIBUTING.md` 走外链或课程平台附件，不进仓库。

## 协作约定（摘要）

`main` 受保护，只经 PR 合并；提交信息用 Conventional Commits；SQL 标识符统一 `snake_case`；状态枚举与接口格式以 `docs/contract.md` 为唯一来源；禁止提交 `.env`、口令与真实个人信息。全部细则见 [CONTRIBUTING.md](CONTRIBUTING.md)。
