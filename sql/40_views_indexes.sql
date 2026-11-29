-- 40_views_indexes.sql
-- 用途：两个业务视图、两个安全视图与索引计划；作者：B；依赖：00—30；顺序：40。
-- 索引前后证据由 validate_b.py 在专用验证库保存，不删除已有索引。
BEGIN;
CREATE OR REPLACE VIEW overdue_parcels_view WITH (security_barrier = TRUE) AS
SELECT
    p.parcel_id,
    cc.company_name,
    p.tracking_no,
    c.name AS customer_name,
    LEFT(c.phone, 3) || '****' || RIGHT(c.phone, 4) AS masked_phone,
    p.area_id,
    p.slot_no,
    p.arrived_at,
    CURRENT_TIMESTAMP - p.arrived_at AS overdue_duration,
    EXISTS (
        SELECT 1
        FROM exception_record AS e
        WHERE e.parcel_id = p.parcel_id AND e.status = 'OPEN'
    ) AS has_open_exception
FROM parcel AS p
JOIN courier_company AS cc ON cc.company_id = p.company_id
JOIN customer AS c ON c.customer_id = p.customer_id
WHERE p.status = 'WAITING' AND p.arrived_at < CURRENT_TIMESTAMP - INTERVAL '3 days';

CREATE OR REPLACE VIEW company_parcel_statistics_view AS
SELECT
    cc.company_id,
    cc.company_name,
    COUNT(p.parcel_id) AS inbound_count,
    COUNT(p.parcel_id) FILTER (WHERE p.status = 'PICKED_UP') AS picked_up_count,
    COUNT(p.parcel_id) FILTER (WHERE p.status = 'WAITING') AS waiting_count,
    COUNT(p.parcel_id) FILTER (WHERE p.status = 'RETURNED') AS returned_count,
    COUNT(p.parcel_id) FILTER (
        WHERE p.status = 'WAITING'
            AND p.arrived_at < CURRENT_TIMESTAMP - INTERVAL '3 days'
    ) AS overdue_count
FROM courier_company AS cc
LEFT JOIN parcel AS p ON p.company_id = cc.company_id
GROUP BY cc.company_id, cc.company_name;

-- 显式限制本人数据；缺失上下文返回零行；由可信后端 SET LOCAL 写入。
CREATE OR REPLACE VIEW customer_parcel_masked_view WITH (security_barrier = TRUE) AS
SELECT
    p.parcel_id,
    p.customer_id,
    cc.company_name,
    LEFT(p.tracking_no, 5) || '****' || RIGHT(p.tracking_no, 4) AS masked_tracking_no,
    c.name AS customer_name,
    LEFT(c.phone, 3) || '****' || RIGHT(c.phone, 4) AS masked_phone,
    p.status,
    p.arrived_at,
    p.area_id,
    p.slot_no
FROM parcel AS p
JOIN customer AS c ON c.customer_id = p.customer_id
JOIN courier_company AS cc ON cc.company_id = p.company_id
WHERE p.customer_id = NULLIF(CURRENT_SETTING('app.current_customer_id', TRUE), '')::INTEGER;

-- 只读安全统计，不暴露审计明细中的身份或来源地址。
CREATE OR REPLACE VIEW security_event_statistics_view AS
SELECT
    (occurred_at AT TIME ZONE 'Asia/Shanghai')::DATE AS event_date,
    COUNT(*) FILTER (
        WHERE action = 'LOGIN' AND result IN ('DENIED', 'FAILED')
    ) AS login_failures,
    COUNT(*) FILTER (
        WHERE action = 'PICKUP_VERIFY_FAIL' AND result IN ('DENIED', 'FAILED')
    ) AS pickup_verify_failures,
    COUNT(*) FILTER (
        WHERE action = 'PERMISSION_DENIED' AND result IN ('DENIED', 'FAILED')
    ) AS permission_denials
FROM security_audit_log
GROUP BY 1;

CREATE INDEX IF NOT EXISTS idx_parcel_customer_time ON parcel (customer_id, arrived_at);
CREATE INDEX IF NOT EXISTS idx_parcel_status_time ON parcel (status, arrived_at);
CREATE INDEX IF NOT EXISTS idx_exception_parcel_status ON exception_record (parcel_id, status);
COMMIT;

ANALYZE parcel;
EXPLAIN (ANALYZE, BUFFERS)
SELECT
    parcel_id,
    arrived_at
FROM parcel
WHERE customer_id = 1
ORDER BY arrived_at;
EXPLAIN (ANALYZE, BUFFERS)
SELECT parcel_id
FROM parcel
WHERE status = 'WAITING' AND arrived_at < CURRENT_TIMESTAMP - INTERVAL '3 days';
