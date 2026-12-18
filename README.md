# 校园快递站包裹管理系统

张嘉豪负责需求、建模与报告，王易卓负责数据库实现和并发实验，杨睿麟负责应用开发与演示。系统使用 Flask、PyMySQL 和 MySQL 8.0.40，页面通过真实数据库接口办理入库、取件、异常处理和退回。

## 阅读顺序

| 材料 | 文件 |
|---|---|
| 总结报告 | [Word](reports/课程设计总结报告.docx)　[PDF](reports/课程设计总结报告.pdf) |
| 业务与模型 | [需求说明](docs/01_需求说明.md)　[ER 图](docs/02_ER图.png)　[EER 图](docs/02_EER图.png)　[全局关系图](docs/03_全局关系图.png) |
| 数据库设计 | [模型说明](docs/02_ER_EER_设计说明.md)　[规范化与函数依赖](docs/03_关系模式与规范化分析.md)　[数据字典](docs/04_数据字典.md) |
| 实现 | [查询脚本](sql/30_queries.sql)　[MySQL 实现和索引对照](docs/MySQL8_迁移说明.md)　[接口清单](docs/contract.md) |
| 事务与并发报告 | [Word](reports/事务与并发控制实验报告.docx)　[PDF](reports/事务与并发控制实验报告.pdf)　[复现实验](docs/B_并发实验复现与录制.md) |
| 应用与测试 | [运行说明](docs/C_应用实现与运行说明.md)　[系统用例](docs/09_测试记录模板.md)　[数据库实测](assets/mysql_evidence/验收记录.md)　[应用实测与页面截图](assets/c_evidence/应用测试记录.md) |

## 第一次运行

在项目的解压副本中操作，保留原包。使用本机 MySQL 8.0.40、Python 3.12 或 3.13 和 PowerShell。本轮验证用 Python 3.13.7。请在独立的课程实例中使用有建库、建例程、建用户、查看账号及授权能力的管理员。观察锁等待需要启用 performance_schema 并允许管理员读取相关表。应用运行时不使用管理员连接。

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
mysql -h 127.0.0.1 -P 3306 -u root -p -e "CREATE DATABASE campus_parcel CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
~~~

按 [配置说明](docs/C_应用实现与运行说明.md) 填写 `.env` 的两条连接串、应用数据库口令、会话密钥、两把取件码密钥和虚构账号口令。将示例中的占位值全部换掉。管理员口令含特殊字符时应在连接串中进行 URL 编码。如果已有同名库，请改用新库名并同步两条连接串。端口也要与本机一致。

~~~powershell
.\.venv\Scripts\python.exe scripts\generate_seed.py
.\.venv\Scripts\python.exe scripts\run_b.py
.\.venv\Scripts\python.exe scripts\setup_app_roles.py
.\.venv\Scripts\python.exe -m backend.run
~~~

打开 [本机登录页](http://127.0.0.1:5000/)。普通用户 `test_customer_01`、工作人员 `test_employee_01`、管理员 `test_employee_04` 都使用本机 `SEED_PASSWORD`。以后直接运行最后一条命令。请保留原配置，换密钥后旧密文将无法解密。

部署程序只接受空库，已有表或视图时会停止。若在中途出错，应先排除原因，再改用新空库。账号授权脚本不会重置已有账号的口令或回收其他库的权限。默认库使用原有四个角色名，其他库使用带库名摘要的账号。已有同名账号且口令不符时应选新库名。

## 复现实验

用项目副本分别运行下面三条命令。运行前先退出正在修改种子文件的程序。两套验收各自创建随机测试库并在结束时清理，只在本地改写对应证据。不要同时运行两套验收。

~~~powershell
.\.venv\Scripts\python.exe -m pytest backend\tests -q
.\.venv\Scripts\python.exe scripts\validate_mysql.py
.\.venv\Scripts\python.exe scripts\run_c_app_tests.py
~~~

本次单元测试通过 21 项，数据库通过 113 项，应用通过 20 项，共 188 条应用断言。系统用例按场景另归纳为 39 项。建库、查询和双会话日志在 `assets/mysql_evidence`，应用日志与 18 张页面截图在 `assets/c_evidence`。种子时间相对执行时刻生成，跨月统计可能变化。姓名、手机号和包裹资料均为虚构数据。
