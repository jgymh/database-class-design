# ER 概念设计与 EER 扩展模型（报告第 3 章）

> 负责人：A（组长）　状态：已定稿，B 据此建表
> 命名：图中为**概念名**（驼峰），落库名一律 `snake_case`，见 [`04_数据字典.md`](04_数据字典.md) 与 [`contract.md`](contract.md)。
> 图源文件：[`02_ER图.mmd`](02_ER图.mmd)、[`02_EER图.mmd`](02_EER图.mmd)；位图：[`02_ER图.png`](02_ER图.png)、[`02_EER图.png`](02_EER图.png)。图源与 PNG 一起提交。

---

## 3.1 实体与属性

核心业务实体 12 个，安全增强实体 2 个。

| 概念实体 | 落库表名 | 主要属性 | 设计作用 |
|---|---|---|---|
| Account 账号 | `account` | 账号编号、用户名、口令摘要、算法版本、角色、启用状态、失败次数、锁定截止时间 | 登录与权限控制 |
| Customer 校园用户 | `customer` | 用户编号、账号编号、姓名、手机号、用户类型 | 收件人公共信息（超类） |
| StudentCustomer 学生用户 | `student_customer` | 用户编号、学号、专业 | 学生身份特有信息（子类） |
| StaffCustomer 教职工用户 | `staff_customer` | 用户编号、工号、部门 | 教职工身份特有信息（子类） |
| Employee 工作人员 | `employee` | 员工编号、账号编号、工号、姓名、手机号 | 业务操作人员 |
| CourierCompany 快递公司 | `courier_company` | 公司编号、公司名称、联系电话 | 基础数据 |
| StorageArea 存储区域 | `storage_area` | 区域编号、区域名称、位置说明 | 货位拥有者实体 |
| StorageSlot 货位 | `storage_slot` | 区域编号、货位编号、启用状态 | 弱实体，定位包裹 |
| Parcel 包裹 | `parcel` | 包裹编号、公司、运单号、收件人、货位、取件码摘要/密文、状态、入库时间、入库人 | 核心业务对象 |
| PickupRecord 取件记录 | `pickup_record` | 取件记录编号、包裹编号、办理人、取件时间 | 一次成功取件事实 |
| ExceptionRecord 异常记录 | `exception_record` | 异常编号、包裹编号、类型、状态、描述、登记/处理人、时间、结果 | 异常处理过程 |
| ParcelEvent 包裹事件 | `parcel_event` | 事件编号、包裹编号、事件类型、前后状态、操作人、时间、说明 | 业务操作追溯 |
| LoginAttempt 登录尝试 | `login_attempt` | 尝试编号、账号、尝试用户名、时间、来源 IP、UA、结果、原因 | 安全审计（只追加） |
| SecurityAuditLog 安全审计日志 | `security_audit_log` | 日志编号、时间、操作者、动作、目标、结果、来源 IP、明细、`prev_hash`、`row_hash` | 链式哈希防篡改（只追加） |

> 两张安全表**不参与核心业务 ER 的主要联系**，在报告 5.9 / 7.6 节单独说明「只追加、不可改」的设计约束。ER 图主体保持 12 个业务实体，不因安全扩展变得难以讲解。

## 3.2 键与实体联系（含基数）

| 实体联系 | 基数 | 说明 |
|---|---|---|
| `account` — `customer` | 1 : 0..1 | 一账号最多绑定一个校园用户，`customer.account_id` 唯一 |
| `account` — `employee` | 1 : 0..1 | 一账号最多绑定一个工作人员 |
| `customer` — `parcel` | 1 : N | 一用户可收多个包裹，一包裹对应一用户 |
| `courier_company` — `parcel` | 1 : N | 一公司对应多个包裹 |
| `storage_area` — `storage_slot` | 1 : N | 一区域包含多个货位（弱实体依赖） |
| `storage_slot` — `parcel` | 1 : N（按历史） | 一货位在不同时间可存放多个包裹 |
| `employee` — `parcel` | 1 : N | 一工作人员办理多件入库 |
| `parcel` — `pickup_record` | 1 : 0..1 | 尚未取件则无记录；有则至多一条 |
| `employee` — `pickup_record` | 1 : N | 一工作人员办理多次取件 |
| `parcel` — `exception_record` | 1 : N | 一包裹可有多条历史异常 |
| `parcel` — `parcel_event` | 1 : N | 一包裹可有多条操作事件 |
| `employee` — `parcel_event` | 1 : N | 操作人追溯 |

**必须专门解释的一对关系**：

> 「一个货位历史上对应多个包裹」与「一个货位当前最多存放一个待取包裹」不矛盾。前者是历史联系（1:N），后者是带状态条件的业务约束（由生成列 + 唯一索引实现，只对 `status = 'WAITING'` 生效）。

**ER 图（骨架，完整属性见 `02_ER图.mmd`）**：

```mermaid
erDiagram
    ACCOUNT ||--o| CUSTOMER : "绑定"
    ACCOUNT ||--o| EMPLOYEE : "绑定"
    CUSTOMER ||--o| STUDENT_CUSTOMER : "特殊化"
    CUSTOMER ||--o| STAFF_CUSTOMER : "特殊化"
    CUSTOMER ||--o{ PARCEL : "收件"
    COURIER_COMPANY ||--o{ PARCEL : "承运"
    STORAGE_AREA ||--o{ STORAGE_SLOT : "拥有(弱实体)"
    STORAGE_SLOT ||--o{ PARCEL : "存放(历史)"
    EMPLOYEE ||--o{ PARCEL : "办理入库"
    PARCEL ||--o| PICKUP_RECORD : "产生"
    EMPLOYEE ||--o{ PICKUP_RECORD : "办理取件"
    PARCEL ||--o{ EXCEPTION_RECORD : "登记异常"
    PARCEL ||--o{ PARCEL_EVENT : "记录事件"
    EMPLOYEE ||--o{ PARCEL_EVENT : "操作"
```

## 3.3 参与约束

**完全参与（必须存在）**
- 每个包裹必须关联一个收件用户、一个快递公司、一个已登记入库的货位。
- 每个货位必须属于一个存储区域。
- 取件记录、异常记录、事件记录必须关联已有包裹。

**部分参与（可以为空）**
- 用户可以暂时没有任何包裹。
- 货位可以暂时没有存放包裹。
- 包裹可以没有取件记录或异常记录。

## 3.4 弱实体设计

将 `StorageSlot` 设计为弱实体：A 区的 01 号货位与 B 区的 01 号货位仅凭 `slot_no` 无法区分，必须用 `(area_id, slot_no)` 共同标识。

- 拥有者实体：`StorageArea`。
- 部分键（ discriminator ）：`slot_no`。
- 落库：复合主键 `(area_id, slot_no)`，`area_id` 同时是外键。
- 报告价值：既展示弱实体与复合主键，又为「当前货位唯一占用」的并发约束提供明确的标识基础。

## 3.5 多对多联系如何体现

从包裹业务整体看，`customer` 与 `courier_company` 形成多对多：一个用户可收到多个公司的包裹，一个公司可为多个用户配送。**这一联系由 `parcel` 关联实现**，并且同一用户与同一公司之间可以发生多次包裹业务，因此不能用 `(customer_id, company_id)` 作为 `parcel` 主键。

报告结论：**带有多次业务发生记录的联系，需要保存独立的业务记录标识**（`parcel_id`）。

## 3.6 EER 继承模型

```text
Customer（超类：用户编号、账号、姓名、手机号、用户类型）
   ├── StudentCustomer（学号、专业）
   └── StaffCustomer（工号、部门）
```

| 约束 | 取值 | 理由 |
|---|---|---|
| 完全特殊化（total） | 是 | 服务对象限定为学生与教职工，每个校园用户必须属于一个子类 |
| 不相交特殊化（disjoint） | 是 | 约定按一种主要身份登记，同一用户不能同时属于两个子类 |

这是**范围约定**，不是现实世界必然。若后续要接收校外人员包裹，可增加子类或调整约束，在第 9 章「可扩展方向」说明。

**映射策略：超类一张表 + 每个子类一张表**
- 子表 `customer_id` 同时作为主键与外键；`student_no` / `staff_no` 各自唯一。
- 创建用户时在同一事务内写超类与对应子类；后端统一创建入口检查类型一致性。
- **重要局限**：仅靠子表外键**不能自动保证**每个用户恰好属于一个子类。若要求数据库层严格保证完全与互斥，需增加延迟约束触发器（可选，报告如实说明）。

**EER 图**：

```mermaid
classDiagram
    direction TB
    class ACCOUNT {
        +int account_id PK
        +varchar username UK
        +varchar role
    }
    class CUSTOMER {
        <<超类>>
        +int customer_id PK
        +int account_id FK_UK
        +varchar name
        +varchar phone
        +varchar customer_type
    }
    class STUDENT_CUSTOMER {
        <<子类>>
        +int customer_id PK_FK
        +varchar student_no UK
        +varchar major
    }
    class STAFF_CUSTOMER {
        <<子类>>
        +int customer_id PK_FK
        +varchar staff_no UK
        +varchar department
    }
    class PARCEL {
        +int parcel_id PK
        +int customer_id FK
        +varchar status
    }
    ACCOUNT "1" -- "0..1" CUSTOMER : 绑定登录账号
    CUSTOMER "1" -- "0..N" PARCEL : 收件
    CUSTOMER <|-- STUDENT_CUSTOMER : 完全 / 不相交
    CUSTOMER <|-- STAFF_CUSTOMER : 完全 / 不相交
```

## 3.7 关键设计决策（答辩用）

| 问题 | 回答要点 |
|---|---|
| 为什么区分账号、校园用户和工作人员？ | 账号管登录与权限，校园用户管收件业务属性，工作人员管操作人追溯；三者生命周期与属性完全不同，合并会造成大量空列与权限混淆。EER 的「业务身份」与「权限角色」也是两个维度。 |
| 为什么把校园用户拆成超类和两个子类？ | 学生有学号/专业，教职工有工号/部门；拆开避免超类表出现互斥的空属性，并满足课程对 EER 继承结构的要求。 |
| 为什么货位适合设计为弱实体？ | `slot_no` 只在区域内唯一，脱离区域无法标识，符合弱实体的标识依赖与存在依赖。 |
| 为什么取件记录需要单独建表？ | 取件是一次已完成的业务事实，需记录办理人与时间；与包裹当前状态是不同概念。`parcel_id` 唯一约束保证一件包裹最多取一次。 |
| 为什么不在取件表重复存收件人？ | `parcel_id → customer_id` 已可推出，重复存储会产生额外的一致性维护。基础版本不支持代取，无需「实际代取人」。 |
| 为什么不单独维护「货位是否占用」？ | 占用是「是否存在 WAITING 包裹」的派生状态，人工维护字段会与包裹状态不一致。`is_enabled` 只表示是否允许使用。 |
| 为什么一个货位历史对应多个包裹、当前却只能有一个？ | 历史是 1:N 联系，当前是带状态条件的约束；后者用生成列 + 唯一索引在数据库层兜底。 |

## 3.8 与后续章节的衔接

- 关系模式转换与函数依赖分解 → [`03_关系模式与规范化分析.md`](03_关系模式与规范化分析.md)（报告第 4 章）。
- 字段类型、键、约束的逐项定义 → [`04_数据字典.md`](04_数据字典.md)（报告 4.7 节）。
- 安全表的只追加约束、归属过滤视图、脱敏视图与哈希链 → [`05_STRIDE_威胁建模.md`](05_STRIDE_威胁建模.md)（报告 5.9 / 7.6 节）。

---

**评审点**：B 检查每个联系与约束能否用 MySQL 8 的键、外键、`CHECK`、生成列 + 唯一索引实现；C 检查接口所需字段是否都能从模型取得。
