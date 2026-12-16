# 贡献规范 · CONTRIBUTING

适用对象：本课程设计三人小组的全部提交（SQL、Python、前端、文档、截图）。

三条原则：

1. **契约优先**：表名、字段、状态枚举、接口格式以 `docs/contract.md` 为唯一来源，改契约必须先改文档并通知另外两人。
2. **单一事实来源**：同一份信息只在一处定义，其他位置引用而非复制；报告数据字典必须与 SQL 一致。
3. **可复现**：任何脚本都能从空库按顺序跑通，任何测试结论都有截图或输出存档。

---

## 1. 分支模型

```text
main（受保护，只接受 PR）
  └─ feature/a-model      成员 A：需求、ER/EER、规范化、报告
  └─ feature/b-sql        成员 B：DDL、查询、视图、事务、安全 SQL
  └─ feature/c-app        成员 C：后端、前端、联调、测试
     （可选）fix/*  test/*  docs/*
```

- 每人只在自己分支提交，任务完成合并后删除分支。
- 禁止直接 `push` 到 `main`；禁止用 `git push --force` 覆盖他人提交。
- 起步时由 C 建立仓库骨架（README、.gitignore、.env.example、目录），A 建立 `docs/contract.md`。

## 2. 提交信息（Conventional Commits）

格式：`<type>: <中文短句>`，前缀统一，描述不超过 30 字，不写「更新」「修改」这类无信息量的话。

| type | 用于 | 示例 |
|---|---|---|
| `sql` | 建表、约束、查询、视图、索引、权限 | `sql: 新增待取取件码生成列 + 唯一索引` |
| `feat` | 后端/前端功能 | `feat(api): 取件核验失败锁定` |
| `fix` | 修 bug 或口径错误 | `fix: 修正滞留视图的日期比较` |
| `docs` | 报告、数据字典、契约、图 | `docs: 同步数据字典中的审计表字段` |
| `test` | 测试用例与结果记录 | `test: 补充 S2 越权访问用例` |
| `refactor` | 不改行为的重构 | `refactor: 抽取事务上下文管理器` |
| `chore` | 配置、依赖、脚手架 | `chore: 固定 Flask 依赖版本` |

一次提交只做一件事；SQL、代码、文档若属于同一契约变更，可以同一 PR，但要拆成多个清晰 commit。

## 3. PR 与评审

- PR 标题用提交信息格式，描述里写：改了什么、为什么、如何验证、影响哪些契约。
- 每个 PR 至少一名其他成员 review 通过才能合并；涉及 `sql/` 或 `docs/contract.md` 的 PR 必须 B 或 A 参与。
- 评审清单：能否跑通 / 命名是否合规 / 是否同步文档 / 是否附证据 / 是否含 secrets / 是否影响他人模块。
- 发现契约不一致时，在 PR 中提出并回到契约变更流程，不要在自己分支里"顺手改掉"。

## 4. 共享契约变更流程

```text
发起 PR 修改 docs/contract.md（写明影响范围）
   ↓
至少一人评审 → 合并
   ↓
同步修改 SQL 脚本、后端常量、前端字段、报告数据字典、测试用例
   ↓
在 PR 评论或群内通知另外两人
```

契约内容：表与字段命名、主键/外键、状态枚举（`WAITING` / `PICKED_UP` / `RETURNED` / `OPEN` / `RESOLVED`）、错误码、审计 `action` 取值、取件码规则、`sql/` 脚本编号与执行顺序、初始化数据规模。

**状态枚举只在 `docs/contract.md` 定义一次**，SQL `CHECK`、后端常量、报告数据字典三处引用；禁止在代码里散落字符串字面量。

## 5. 命名规范

| 对象 | 规则 | 示例 |
|---|---|---|
| 表 / 列 | 全小写 `snake_case`，表名用单数 | `parcel`、`security_audit_log`、`pickup_code_hash` |
| 主键 / 外键 | `<实体>_id`，外键与被引用列同名 | `customer_id`、`company_id` |
| 索引 / 约束 / 触发器 / 视图 / 策略 | `idx_`、`uq_`、`trg_`、`*_view`、`*_policy` | `idx_parcel_customer_arrived`、`overdue_parcels_view` |
| SQL 脚本 | 两位数字前缀 + 短名 | `00_schema.sql`、`60_security.sql` |
| Python | 函数/变量 `snake_case`，类 `PascalCase`，常量 `UPPER_SNAKE` | `verify_pickup_code()`、`ParcelStatus.WAITING` |
| 前端 | JS `camelCase`，HTML/CSS `kebab-case` | `fetchParcels()`、`parcel-list` |
| 截图 | `<实验编号>_<简述>.png` | `Q13_安全审计统计.png`、`S2_越权拒绝.png` |

> MySQL 8 未加引号的标识符会折叠成小写。文档里的 `Parcel`、`OverdueParcelsView` 是概念名，**落库必须 `snake_case`**，不要使用带双引号的驼峰标识符。

## 6. SQL 风格

- 关键字大写；显式列名，禁止 `SELECT *`；每列一行，4 空格缩进；每条语句以分号结尾。
- 每个脚本带文件头注释：用途、依赖脚本、执行顺序、作者。
- 脚本可重复执行：建表用 `DROP TABLE IF EXISTS ... CASCADE`（仅在初始化脚本），视图用 `CREATE OR REPLACE VIEW`；业务脚本按编号顺序跑，不依赖人工干预。
- 约束命名统一，不要依赖数据库自动生成的名字。
- 业务写操作必须在事务里；事务脚本双会话实验要写明会话 A/B 的执行顺序。

示例：

```sql
-- 40_views_indexes.sql
-- 依赖：00_schema.sql / 20_seed.sql
CREATE OR REPLACE VIEW overdue_parcels_view AS
SELECT
    p.parcel_id,
    p.tracking_no,
    p.arrived_at,
    c.name AS customer_name
FROM parcel AS p
JOIN customer AS c ON c.customer_id = p.customer_id
WHERE p.status = 'WAITING'
  AND p.arrived_at < CURRENT_TIMESTAMP - INTERVAL 3 DAY;

CREATE INDEX idx_parcel_status_arrived
    ON parcel (status, arrived_at);
```

## 7. Python / Flask 风格

- PEP 8；`black`（行长 88）+ `ruff` 格式化与静态检查；函数写类型注解与一行 docstring。
- 应用工厂 + 蓝图分层：`api/` 只做参数校验与响应，`services/` 放业务规则与事务，`db/` 放连接与 SQL。
- **所有 SQL 参数化**，禁止 f-string / `+` 拼接；数据库错误不原样返回前端。
- 配置只从环境变量读取；`current_setting` 类会话变量由后端 `SET @current_customer_id` 写入，不接收前端传入的用户编号。
- 单元测试放 `backend/tests/`，命名 `test_<模块>_<场景>.py`。

```python
# 正确
row = db.execute(
    "SELECT status FROM parcel WHERE parcel_id = %s FOR UPDATE",
    (parcel_id,),
).fetchone()

# 禁止
row = db.execute(f"SELECT status FROM parcel WHERE parcel_id = {parcel_id}")
```

## 8. 前端风格

- 2 空格缩进，JS 变量 `camelCase`，CSS 类名 `kebab-case`；统一 `fetch` 封装处理错误码与登录失效。
- API 地址从配置读取，不硬编码 `http://localhost:5000` 到每个页面。
- 页面数据必须来自真实数据库；禁止用静态数组替代查询结果。
- 新增页面时在 `docs/` 的接口清单中登记所用接口与字段。

## 9. 文档与截图

- 报告、需求、图、截图全部进仓库：`docs/` 放图源文件（`.drawio` / `.puml`）与导出 PNG，`assets/` 放查询结果与测试截图（先压缩）。
- 报告与 `docs/校园快递站包裹管理系统_设计思路.md` 冲突时，以最终报告为准，并回写设计文档。
- 测试结论必须附证据：输入、预期结果、实际结果、截图或 SQL 输出。
- 大体积演示视频不进仓库，用外链或课程平台附件，README 中给出链接。

## 10. 配置与密钥

仓库只提交 `.env.example`，示例：

```dotenv
DATABASE_URL=postgresql://app_user:change_me@localhost:5432/campus_parcel
SECRET_KEY=replace_with_random_string
PICKUP_CODE_HMAC_KEY=replace_with_random_string
PICKUP_CODE_AES_KEY=replace_with_random_string
```

- `.env`、密钥、证书私钥、数据库口令一律不提交；口令只放本地环境或课程平台私聊。
- 初始化数据全部虚构：姓名用「测试用户 01」，手机号用 `13800000000` 段，运单号用 `TEST-...`。
- `requirements.txt` 固定依赖版本，三人用同一虚拟环境配置。

## 11. 安全红线（一票否决）

- 不硬编码密钥、不拼接 SQL、不明文存口令、不向前端返回 `password_hash` / `pickup_code_hash` / `pickup_code_enc`。
- 审计表只允许 `INSERT`、`SELECT`；`UPDATE`、`DELETE` 通过 `REVOKE` 收回。
- 每个接口后端重新校验角色与资源归属，不信任前端传入的角色或用户编号。
- 发现密钥误提交：立即作废并重新生成，然后从历史中清理，不要只删当前文件。

## 12. 完成定义（DoD）

一个 PR 合并前必须满足：

1. 代码/脚本可运行，且不影响已有功能。
2. 命名、格式、提交信息符合本规范。
3. 涉及契约的改动已同步 `docs/contract.md` 与数据字典。
4. 附带可验证证据（查询结果、测试记录或截图）。
5. 至少一名其他成员 review 通过。
6. 无 secrets、无真实个人信息、无超大二进制文件。

## 13. 本地检查（可选但推荐）

```bash
black --check backend/
ruff check backend/
python -m pytest backend/tests -q
mysql campus_parcel < sql/00_schema.sql   # 空库回归：按顺序跑完 sql/
python scripts/verify_audit_chain.py         # 哈希链完整性校验
```

`.editorconfig` 已随仓库提供；`pre-commit`（black、ruff、trailing-whitespace、end-of-file-fixer、detect-secrets）为可选增强，手动执行等价检查也可以。

## 14. 常见踩坑

- **驼峰标识符**：`CREATE TABLE BookCopy` 实际落库为 `bookcopy`，一律 `snake_case`。
- **枚举漂移**：SQL 写 `'waiting'`、后端写 `WAITING`、报告写「待取」，三处对不上；统一用大写常量并在契约里登记。
- **脚本顺序**：外键引用的表必须先建；按编号执行，不要随手插一个新文件到中间。
- **`SELECT *`**：视图列随基表变化，导致前端字段莫名消失；始终显式列名。
- **只改代码不改文档**：报告数据字典与 SQL 不一致，答辩时最容易被问住。
- **并发实验没留证据**：双会话执行顺序、锁等待与错误信息都要截图或贴 SQL 输出。

## 15. 冲突与沟通

- 合并冲突先在 PR 里说明原因，由相关模块负责人解决，不要单独 `reset --hard`。
- 契约或表结构有争议时，以「能否讲清设计依据、能否从空库复现」为标准，由 A 汇总决定并记录到 `docs/contract.md`。
- 每周一次一致性检查：ER 图、关系模式、DDL、接口字段、报告数据字典并排核对。
