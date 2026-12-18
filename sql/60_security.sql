-- 60 安全视图。账号和权限由 scripts/setup_app_roles.py 按当前库名配置。
-- 不对实例上的共享账号执行全局权限回收。会话身份由后端提供。
-- 显式限制本人数据；缺失上下文返回零行；由可信后端 SET @current_customer_id 写入，视图经 fn_current_customer_id() 读取。
-- MySQL 8 无原生行级安全，本视图 + 后端归属校验共同构成两层防护，不是独立身份隔离。
DROP FUNCTION IF EXISTS fn_current_customer_id;
DELIMITER $$
CREATE FUNCTION fn_current_customer_id() RETURNS INT
NOT DETERMINISTIC
NO SQL
BEGIN
    RETURN NULLIF(@current_customer_id, '');
END$$
DELIMITER ;

-- MySQL 视图不能直接引用会话变量（错误 1351），改由会话函数读取。
CREATE OR REPLACE SQL SECURITY DEFINER VIEW customer_parcel_masked_view AS
SELECT p.parcel_id, p.customer_id, cc.company_name,
       CONCAT(LEFT(p.tracking_no, 5), '****', RIGHT(p.tracking_no, 4)) AS masked_tracking_no,
       c.name AS customer_name,
       CONCAT(LEFT(c.phone, 3), '****', RIGHT(c.phone, 4)) AS masked_phone,
       p.status, p.arrived_at, p.area_id, p.slot_no
FROM parcel AS p
JOIN customer AS c ON c.customer_id = p.customer_id
JOIN courier_company AS cc ON cc.company_id = p.company_id
WHERE p.customer_id = fn_current_customer_id();

-- 只读安全统计，不暴露审计明细中的身份或来源地址。
-- occurred_at 以会话时区 +08:00 的本地时间存储，按日统计直接取 DATE(occurred_at)；
-- 不应再叠加 +08 偏移（否则 16:00 之后的审计事件会被计入次日）。
CREATE OR REPLACE SQL SECURITY DEFINER VIEW security_event_statistics_view AS
SELECT DATE(occurred_at) AS event_date,
       SUM(CASE WHEN action = 'LOGIN' AND result IN ('DENIED','FAILED') THEN 1 ELSE 0 END) AS login_failures,
       SUM(CASE WHEN action = 'PICKUP_VERIFY_FAIL' AND result IN ('DENIED','FAILED') THEN 1 ELSE 0 END) AS pickup_verify_failures,
       SUM(CASE WHEN action = 'PERMISSION_DENIED' AND result IN ('DENIED','FAILED') THEN 1 ELSE 0 END) AS permission_denials
FROM security_audit_log
GROUP BY DATE(occurred_at);
