-- 40_views_indexes.sql
-- 用途：两个业务视图与索引计划；MySQL 8 版由 A 移植；依赖：00—30；顺序：40。
-- MySQL 8 差异：|| -> CONCAT；FILTER -> SUM(CASE WHEN)；CURRENT_SETTING -> 会话变量 @current_customer_id；
--   WITH (security_barrier) -> 视图 DEFINER + SQL SECURITY DEFINER；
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

CREATE INDEX idx_parcel_customer_time ON parcel (customer_id, arrived_at);
CREATE INDEX idx_parcel_status_time ON parcel (status, arrived_at);
CREATE INDEX idx_exception_parcel_status ON exception_record (parcel_id, status);

ANALYZE TABLE parcel;
EXPLAIN ANALYZE SELECT parcel_id, arrived_at FROM parcel
WHERE customer_id = 1 ORDER BY arrived_at;
EXPLAIN ANALYZE SELECT parcel_id FROM parcel
WHERE status = 'WAITING' AND arrived_at < DATE_SUB(NOW(6), INTERVAL 3 DAY);
