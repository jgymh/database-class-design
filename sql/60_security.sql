-- 60_security.sql
-- 用途：最小权限账号、只追加审计、只读视图与归属过滤；MySQL 8 版由 A 移植；依赖：00—50；顺序：60。
-- MySQL 8 差异：NOLOGIN 组角色 + pg_roles -> MySQL 用户（无 NOLOGIN 概念，口令由部署方配置）；
--   归属过滤视图 POLICY -> 会话变量 @current_customer_id + 脱敏视图 + 后端归属校验；
--   REVOKE ... FROM PUBLIC -> MySQL 无 PUBLIC 角色，改为逐账号显式 REVOKE/GRANT；
--   GRANT EXECUTE ON FUNCTION -> GRANT EXECUTE ON PROCEDURE（MySQL 8 存储过程权限）。
-- 安全边界不变：应用账号不能改删审计表；统计账号只读两个统计视图；用户只能看本人脱敏数据。

CREATE USER IF NOT EXISTS 'app_customer'@'localhost' IDENTIFIED BY RANDOM PASSWORD;
CREATE USER IF NOT EXISTS 'app_staff'@'localhost' IDENTIFIED BY RANDOM PASSWORD;
CREATE USER IF NOT EXISTS 'report_reader'@'localhost' IDENTIFIED BY RANDOM PASSWORD;
-- 上面三条会输出随机口令，仅供本地一次性演示库；部署方应 ALTER USER 改为受控口令，不写入仓库。

REVOKE ALL PRIVILEGES, GRANT OPTION FROM 'app_customer'@'localhost';
REVOKE ALL PRIVILEGES, GRANT OPTION FROM 'app_staff'@'localhost';
REVOKE ALL PRIVILEGES, GRANT OPTION FROM 'report_reader'@'localhost';

GRANT SELECT ON campus_parcel.* TO 'app_staff'@'localhost';
GRANT INSERT, UPDATE ON campus_parcel.parcel TO 'app_staff'@'localhost';
GRANT INSERT, UPDATE ON campus_parcel.exception_record TO 'app_staff'@'localhost';
GRANT INSERT ON campus_parcel.pickup_record TO 'app_staff'@'localhost';
GRANT INSERT ON campus_parcel.parcel_event TO 'app_staff'@'localhost';
GRANT INSERT ON campus_parcel.login_attempt TO 'app_staff'@'localhost';
GRANT INSERT ON campus_parcel.security_audit_log TO 'app_staff'@'localhost';
GRANT UPDATE (failed_attempts, locked_until) ON campus_parcel.account TO 'app_staff'@'localhost';
REVOKE UPDATE, DELETE, DROP ON campus_parcel.security_audit_log FROM 'app_staff'@'localhost';
REVOKE UPDATE, DELETE, DROP ON campus_parcel.login_attempt FROM 'app_staff'@'localhost';
GRANT EXECUTE ON PROCEDURE campus_parcel.sp_complete_pickup TO 'app_staff'@'localhost';
GRANT EXECUTE ON PROCEDURE campus_parcel.sp_register_inbound TO 'app_staff'@'localhost';
GRANT EXECUTE ON FUNCTION campus_parcel.fn_audit_row_hash TO 'app_staff'@'localhost';

-- 用户账号仅可读本人脱敏视图；不给基表、摘要和密文的 SELECT。
GRANT SELECT ON campus_parcel.customer_parcel_masked_view TO 'app_customer'@'localhost';
GRANT SELECT ON campus_parcel.v_audit_chain_check TO 'app_staff'@'localhost';
GRANT SELECT ON campus_parcel.company_parcel_statistics_view TO 'report_reader'@'localhost';
GRANT SELECT ON campus_parcel.security_event_statistics_view TO 'report_reader'@'localhost';

-- MySQL 8 无原生 归属过滤视图：customer_parcel_masked_view 的 WHERE p.customer_id = fn_current_customer_id()
-- 承担归属过滤，可信后端在每个事务内 SET @current_customer_id = <会话用户编号>。
-- 这不是共享连接账号本身的身份隔离；掌握连接账号者可自行设置会话变量，仍需后端 RBAC + 归属校验。
