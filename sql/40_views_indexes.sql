-- 40_views_indexes.sql
-- 用途：两个业务视图、两个安全视图与索引计划；MySQL 8 版由 A 移植；依赖：00—30；顺序：40。
-- MySQL 8 差异：|| -> CONCAT；FILTER -> SUM(CASE WHEN)；CURRENT_SETTING -> 会话变量 @current_customer_id；
--   WITH (security_barrier) -> 视图 DEFINER + SQL SECURITY DEFINER（无 归属过滤视图，归属过滤写在视图 WHERE 中）；
--   INTERVAL '3 days' -> INTERVAL 3 DAY；EXPLAIN (ANALYZE, FORMAT=JSON) -> EXPLAIN ANALYZE / FORMAT=JSON。

CREATE OR REPLACE SQL SECURITY DEFINER VIEW overdue_parcels_view AS
SELECT p.parcel_id, cc.company_name, p.tracking_no, c.name AS customer_name,
       CONCAT(LEFT(c.phone, 3), '****', RIGHT(c.phone, 4)) AS masked_phone,
       p.area_id, p.slot_no, p.arrived_at,
       TIMESTAMPDIFF(SECOND, p.arrived_at, NOW(6)) AS overdue_seconds,
       EXISTS (SELECT 1 FROM exception_record AS e
               WHERE e.parcel_id = p.parcel_id AND e.status = 'OPEN') AS has_open_exception
FROM parcel AS p
JOIN courier_company AS cc ON cc.company_id = p.company_id
JOIN customer AS c ON c.customer_id = p.customer_id
WHERE p.status = 'WAITING' AND p.arrived_at < DATE_SUB(NOW(6), INTERVAL 3 DAY);

CREATE OR REPLACE SQL SECURITY DEFINER VIEW company_parcel_statistics_view AS
SELECT cc.company_id, cc.company_name,
       COUNT(p.parcel_id) AS inbound_count,
       SUM(CASE WHEN p.status = 'PICKED_UP' THEN 1 ELSE 0 END) AS picked_up_count,
       SUM(CASE WHEN p.status = 'WAITING' THEN 1 ELSE 0 END) AS waiting_count,
       SUM(CASE WHEN p.status = 'RETURNED' THEN 1 ELSE 0 END) AS returned_count,
       SUM(CASE WHEN p.status = 'WAITING'
                 AND p.arrived_at < DATE_SUB(NOW(6), INTERVAL 3 DAY)
                THEN 1 ELSE 0 END) AS overdue_count
FROM courier_company AS cc LEFT JOIN parcel AS p ON p.company_id = cc.company_id
GROUP BY cc.company_id, cc.company_name;

-- 显式限制本人数据；缺失上下文返回零行；由可信后端 SET @current_customer_id 写入，视图经 fn_current_customer_id() 读取。
-- MySQL 8 无原生 归属过滤视图，本视图 + 后端归属校验共同构成两层防护，不是独立身份隔离。
DROP FUNCTION IF EXISTS fn_current_customer_id;
DELIMITER $$
CREATE FUNCTION fn_current_customer_id() RETURNS INT
DETERMINISTIC
NO SQL
BEGIN
    RETURN NULLIF(@current_customer_id, '');
END$$
DELIMITER ;

-- MySQL 视图不能直接引用会话变量（错误 1351），改由确定性函数读取。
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

CREATE INDEX idx_parcel_customer_time ON parcel (customer_id, arrived_at);
CREATE INDEX idx_parcel_status_time ON parcel (status, arrived_at);
CREATE INDEX idx_exception_parcel_status ON exception_record (parcel_id, status);

ANALYZE TABLE parcel;
EXPLAIN ANALYZE SELECT parcel_id, arrived_at FROM parcel
WHERE customer_id = 1 ORDER BY arrived_at;
EXPLAIN ANALYZE SELECT parcel_id FROM parcel
WHERE status = 'WAITING' AND arrived_at < DATE_SUB(NOW(6), INTERVAL 3 DAY);
