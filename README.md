# 校园快递站包裹管理系统 · 数据库设计与实现

> 课程设计仓库 · 三人小组
> 仓库地址：https://github.com/jgymh/database-class-design

面向校园用户、快递站工作人员和管理员的包裹管理系统。业务主线为「快递到站 → 入库分配货位 → 待取查询 → 核验取件 → 异常处理 → 退回 → 统计分析」，覆盖 ER/EER 建模、关系规范化、SQL 实现、事务与并发控制、前后端系统开发，并以**网络安全**（最小权限、脱敏视图、只追加审计日志与链式哈希、取件码防爆破）作为特色。

> 本仓库为课程设计项目，所有数据均为虚构测试数据；方案中的规则、规模与运行结果以最终报告为准。

## 技术栈（数据库已按契约冻结）

| 层次 | 选型 |
|---|---|
| 数据库 | PostgreSQL 17（当前冻结契约使用的数据库） |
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
├─ backend/               # C：Flask 应用工厂、api/、services/、db/、tests/、requirements*.txt
├─ frontend/              # C：登录页、用户页、工作人员/管理员工作台与静态资源
├─ scripts/               # 初始化、契约核对、哈希链校验、演示辅助脚本；setup_app_roles.py、run_c_app_tests.py 为 C 补充
└─ assets/                # b_evidence/ 为 B 的查询与验收证据；c_evidence/ 为 C 的应用测试日志、记录与页面截图
```

## 快速开始

### 应用版（C 全栈，含 B 数据库部署）

前置：PostgreSQL 17 已启动，并已用 `createdb -h localhost -p 5432 -U postgres -E UTF8 -T template0 campus_parcel` 创建空库；在仓库根目录的 PowerShell 中执行，配置项见 `.env.example`（复制为 `.env` 并填写本机值，`.env` 不提交）。详见 [C应用实现与运行说明](docs/C_应用实现与运行说明.md)。

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# 1) 填写 .env：B_DATABASE_URL、DATABASE_URL、APP_DB_PASSWORD（>=12 字符）、SECRET_KEY（>=16 字符）、
#    PICKUP_CODE_HMAC_KEY / PICKUP_CODE_AES_KEY（各 64 位十六进制）、SEED_PASSWORD（>=16 字符）
# 2) 生成虚构种子与演示账号口令摘要，按 00—60 部署，再部署应用最小权限角色并启动
.\.venv\Scripts\python.exe scripts\generate_seed.py
.\.venv\Scripts\python.exe scripts\run_b.py
.\.venv\Scripts\python.exe scripts\setup_app_roles.py
.\.venv\Scripts\python.exe -m backend.run
# 3) 浏览器打开 http://127.0.0.1:5000/ 登录
#    演示账号：test_customer_01..40（CUSTOMER）、test_employee_01..03（STAFF）、test_employee_04（ADMIN），
#    口令均为 .env 中的 SEED_PASSWORD。用户页 /customer.html，工作人员/管理员工作台 /staff.html。
# 4) 测试：单元测试 pytest backend\tests；20 项应用验收与证据生成 scripts\run_c_app_tests.py
~~~

注意：`generate_seed.py` 会用本机密钥重写 `sql/20_seed.sql`，提交前请用 `git checkout -- sql/20_seed.sql` 恢复跟踪版本；`run_b.py` 拒绝在非空库重复导入种子，需重来时新建空库并修改 `.env` 库名。`run_c_app_tests.py` 只操作独立测试库 `campus_parcel_c_apptest`，不影响开发库。

### B 数据库部分（单独验证）

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r scripts/requirements-b.txt
if (-not (Test-Path .env)) { Copy-Item scripts/b.env.example .env }
# 本机填写.env；先用PostgreSQL的createdb创建与B_DATABASE_URL一致的UTF8空库。
# createdb -h localhost -p 5432 -U postgres -E UTF8 -T template0 campus_parcel
.\.venv\Scripts\python.exe scripts/generate_seed.py
.\.venv\Scripts\python.exe scripts/run_b.py
.\.venv\Scripts\python.exe scripts/demo_customer_crud.py
.\.venv\Scripts\python.exe scripts/validate_b.py
.\.venv\Scripts\python.exe scripts/render_b_evidence.py
~~~

run_b.py按00—60编号部署，只执行30的查询段；可回滚DML另在虚构种子库执行。validate_b.py需建库/建角色权限，在新建的专用验证库运行故障和并发试验，不清理原项目库。生成种子会更新sql/20_seed.sql，请先配置本机密钥，不把本机口令或.env上传。

脚本编号、执行顺序与初始数据规模属于共享契约，先看[contract.md](docs/contract.md)与[CONTRIBUTING.md](CONTRIBUTING.md)。

## 三人分工

| 成员 | 主责 | 主要交付物 |
|---|---|---|
| A（组长 · 建模与文档） | 需求、ER/EER、逻辑设计与规范化、报告统稿、答辩 | 需求说明、ER/EER 图、规范化分析、数据字典、STRIDE 表、课程设计报告 |
| B（数据库与事务） | DDL、查询、视图、索引、事务并发、数据库层安全 | `sql/` 全部脚本、13 条查询及结果、并发实验记录、GRANT/RLS/审计触发器 |
| C（全栈与安全测试） | Flask API、前端、应用层安全、联调、测试与演示 | `backend/`、`frontend/`、登录鉴权、S1—S7 安全测试记录、演示视频、仓库维护 |

安全边界：B 管数据库层（约束、脱敏视图、最小权限、只追加审计），C 管应用层（散列、会话/CSRF、参数化查询、失败锁定），A 负责报告中的安全章节与威胁建模。完整阶段排期见 `docs/校园快递站包裹管理系统_设计思路.md` 第二十节。

## 文档索引

### 总体与契约

| 文件 | 内容 |
|---|---|
| `docs/校园快递站包裹管理系统_设计思路.md` | 总体方案 23 节（含网络安全、三人分工、仓库协作规范） |
| `docs/样例与要求.txt` | 课程设计样例与评分标准 |
| `docs/contract.md` | **唯一契约**：表名、状态枚举、接口格式、错误码、脚本顺序；v1.1 已补全第 5 节接口清单 |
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
| [单人录制脚本](docs/08_演示视频脚本.md) | 杨独立录制，包含 18 个分镜与双会话实验步骤 |
| [小组剩余任务清单](docs/小组剩余任务清单.md) | 组长、王、杨各自待完成的事项与交付物 |
| `docs/09_测试记录模板.md` | 第 8 章测试证据 |
| `docs/组长任务卡.md` | 组长一页速查 |
| `docs/进度检查清单.md` | 带日期的 4 周排期与提交物终检（勾验至 12/15） |
| `docs/A_收口进度与素材对照.md` | A 统稿用：已到位素材 ↔ 剩余收口活 ↔ 等 C 清单 ↔ 报告口径红线 |

> 建模文档（01—04）已定稿并与 `contract.md` 对齐。排期日期为建议值，需按课程实际截止日期调整。

### B 数据库交付（首轮已合并，本轮经PR #3评审）

| 文件 / 目录 | 内容 |
|---|---|
| `sql/00_schema.sql` — `sql/60_security.sql` | 14 张表、约束与条件唯一索引、虚构种子、Q1—Q13、视图与索引、事务函数、角色权限与 RLS |
| `sql/labs/` | X-A / X-B / X-C 三组双会话并发复现脚本（各 2 个会话文件） |
| `assets/b_evidence/` | 最新86项自动验收、原84项历史记录、Q1—Q13 CSV、执行计划/哈希锚点及27张用户DBeaver原图；本轮移除助手生成结果图 |
| `docs/B_数据库实现与交接.md` | 数据库实现、与 C 的事务衔接约定、证据口径与已知局限 |
| `docs/B_并发实验复现与录制.md` | 双会话演示片段的复现与录制说明 |
| `docs/B_规范复查与整改记录.md`、`docs/工作日志/` | 规范复查、整改项与开发工作日志 |
| docs/B_职责逐项验收清单.md | 全部B职责、证据落点与仍需团队参与的环节 |
| docs/B_事务与并发实验报告.md | 正式事务与三项并发实验报告 |
| docs/B_数据库实现章节供稿.md、docs/B_模型与字典实现复核.md | 报告供稿与模型落库复核 |
| docs/B_测试记录与证据对照.md | 模板39行的B结果及86项自动检查索引 |
| docs/B_应用联调交接清单.md、docs/B_答辩与录制提词.md | C接入约定、待联调项和B讲解素材 |
| `scripts/` | 部署、字典契约核对、验证、哈希链校验与证据渲染脚本 |

### C 应用交付（待评审合并）

| 文件 / 目录 | 内容 |
|---|---|
| `backend/` | Flask 应用工厂、认证/会话/CSRF、包裹入库/检索/取件核验/退回/异常、统计、基础数据维护、审计与哈希链校验、`tests/` 21 项单元测试、`requirements*.txt` |
| `frontend/` | 登录页、用户页（本人包裹与取件码）、工作人员/管理员工作台（入库、检索、取件、退回、异常、统计、基础数据、审计），同源 CSP 兼容 |
| `scripts/setup_app_roles.py` | 幂等创建管理员组 `app_admin` 与登录角色 `parcel_app` 并授权（不改 B 的 `sql/00—60`） |
| `scripts/run_c_app_tests.py` | 自动重建独立测试库并执行 20 项应用验收（F-01—F-10、T-03、P-01—P-04、S1—S4、S7），生成证据 |
| `assets/c_evidence/` | `应用测试记录.md`、`app_test_records.json`、`logs/<用例>.json`（20 份）、`screenshots/`（18 张关键页面） |
| `docs/C_应用实现与运行说明.md` | 分层架构、安全实现、演示账号生成、首次初始化与启动、测试命令、已知限制 |
| `docs/C_测试记录与证据对照.md` | 20 项用例逐项对照、S1—S7 归属、关键截图清单、与 B 核对事项、复跑方法 |

最近结果：单元测试 21/21 通过；应用验收 20/20 通过（188 条断言，运行编号 `20261216-163657`）。

### 当前进度（更新至 2026-12-16）

- **A**：建模与安全分析文档已定稿；`05` 声明表的 B 侧项已按归档证据填写，报告正文与测试记录汇总待收口。
- **B**：首轮75项版本经PR #1合并main；本轮修复入库权限、补齐退回事务示例及正式交付文档，最新86/86通过，经[PR #3](https://github.com/jgymh/database-class-design/pull/3)评审，尚未合并。详见[B职责验收清单](docs/B_职责逐项验收清单.md)。
- **C**：`backend/`、`frontend/`、`docs/contract.md` v1.1 接口清单、20 项应用测试记录与证据（S1—S4、S7 接口侧）、关键页面截图及运行说明已在分支 `feature/c-app` 完成，待评审合并；正式演示视频尚未录制。
- 详见 `docs/A_收口进度与素材对照.md`，以及 `docs/进度检查清单.md` 的勾验状态。

> 报告口径红线（见 `docs/B_数据库实现与交接.md`）：哈希链不能写成「任意删除都一定能检测」或「不可抵赖」；160 条数据下 EXPLAIN 仍为顺序扫描，不得声称提速；Q13 的安全审计只是初始化样例，不代表通过应用层攻击测试；S1/S2/S3/S4 与 S7 接口响应必须由 C 完成，数据库角色测试不能替代。

## 提交物

课程设计总结报告、需求分析说明、ER/EER 图、规范化分析与数据字典、SQL 脚本、事务与并发实验报告、安全设计与 S1—S7 测试记录、前后端源代码、运行说明、测试截图与完整演示视频。

## 协作约定（摘要）

`main` 受保护，只经 PR 合并；提交信息用 Conventional Commits；SQL 标识符统一 `snake_case`；状态枚举与接口格式以 `docs/contract.md` 为唯一来源；禁止提交 `.env`、口令与真实个人信息。全部细则见 [CONTRIBUTING.md](CONTRIBUTING.md)。
