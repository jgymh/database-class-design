-- 30_queries.sql
-- 用途：Q1—Q13 与可回滚增删改示例；作者：B；依赖：00、10、20；顺序：30。
-- 无 psql 专用语法，可在 DBeaver 执行；编号供证据脚本分段保存。

-- Q1 当前全部待取包裹。
SELECT
    parcel_id,
    company_id,
    tracking_no,
    customer_id,
    area_id,
    slot_no,
    arrived_at
FROM parcel
WHERE status = 'WAITING'
ORDER BY arrived_at, parcel_id;

-- Q2 按公司、运单号片段和收件人条件检索。API 须绑定参数。
SELECT
    p.parcel_id,
    cc.company_name,
    p.tracking_no,
    c.name,
    p.status
FROM parcel AS p
JOIN courier_company AS cc ON cc.company_id = p.company_id
JOIN customer AS c ON c.customer_id = p.customer_id
WHERE cc.company_id = 1
    AND p.tracking_no LIKE 'TEST-PARCEL-%'
    AND c.customer_id = 1
ORDER BY p.parcel_id;

-- Q3 指定用户的全部包裹及取件时间；未取件也保留。
SELECT
    p.parcel_id,
    p.tracking_no,
    p.status,
    p.arrived_at,
    pr.picked_up_at
FROM parcel AS p
LEFT JOIN pickup_record AS pr ON pr.parcel_id = p.parcel_id
WHERE p.customer_id = 1
ORDER BY p.arrived_at, p.parcel_id;

-- Q4 公司入库量，包含尚无业务的公司。
SELECT
    cc.company_id,
    cc.company_name,
    COUNT(p.parcel_id) AS inbound_count
FROM courier_company AS cc
LEFT JOIN parcel AS p ON p.company_id = cc.company_id
GROUP BY cc.company_id, cc.company_name
ORDER BY inbound_count DESC, cc.company_id;

-- Q5 累计收件超过 5 件的用户。
SELECT
    c.customer_id,
    c.name,
    COUNT(p.parcel_id) AS parcel_count
FROM customer AS c
JOIN parcel AS p ON p.customer_id = c.customer_id
GROUP BY c.customer_id, c.name
HAVING COUNT(p.parcel_id) > 5
ORDER BY parcel_count DESC, c.customer_id;

-- Q6 尚无包裹业务的快递公司。
SELECT
    cc.company_id,
    cc.company_name
FROM courier_company AS cc
WHERE NOT EXISTS (
    SELECT 1
    FROM parcel AS p
    WHERE p.company_id = cc.company_id
)
ORDER BY cc.company_id;

-- Q7 用户平均收件量包含零收件用户。
WITH customer_counts AS (
    SELECT
        c.customer_id,
        c.name,
        COUNT(p.parcel_id) AS parcel_count
    FROM customer AS c
    LEFT JOIN parcel AS p ON p.customer_id = c.customer_id
    GROUP BY c.customer_id, c.name
)
SELECT
    customer_id,
    name,
    parcel_count
FROM customer_counts
WHERE parcel_count > (SELECT AVG(parcel_count) FROM customer_counts)
ORDER BY parcel_count DESC, customer_id;

-- Q8 入库超过 3 天且仍待取。
SELECT
    p.parcel_id,
    cc.company_name,
    p.tracking_no,
    c.name,
    p.arrived_at
FROM parcel AS p
JOIN courier_company AS cc ON cc.company_id = p.company_id
JOIN customer AS c ON c.customer_id = p.customer_id
WHERE p.status = 'WAITING'
    AND p.arrived_at < CURRENT_TIMESTAMP - INTERVAL '3 days'
ORDER BY p.arrived_at, p.parcel_id;

-- Q9 入库和取件分别按自身时间聚合，再对齐月份，避免连接乘积。
WITH inbound AS (
    SELECT
        DATE_TRUNC('month', arrived_at AT TIME ZONE 'Asia/Shanghai') AS month,
        COUNT(*) AS inbound_count
    FROM parcel
    GROUP BY 1
), picked AS (
    SELECT
        DATE_TRUNC('month', picked_up_at AT TIME ZONE 'Asia/Shanghai') AS month,
        COUNT(*) AS pickup_count
    FROM pickup_record
    GROUP BY 1
)
SELECT
    TO_CHAR(COALESCE(i.month, p.month), 'YYYY-MM') AS month,
    COALESCE(i.inbound_count, 0) AS inbound_count,
    COALESCE(p.pickup_count, 0) AS pickup_count
FROM inbound AS i
FULL JOIN picked AS p ON p.month = i.month
ORDER BY month;

-- Q10 同时收过指定公司 1 和 2 的用户。
SELECT
    c.customer_id,
    c.name
FROM customer AS c
WHERE EXISTS (
    SELECT 1
    FROM parcel AS p
    WHERE p.customer_id = c.customer_id AND p.company_id = 1
)
    AND EXISTS (
        SELECT 1
        FROM parcel AS p
        WHERE p.customer_id = c.customer_id AND p.company_id = 2
    )
ORDER BY c.customer_id;

-- Q11 分母只包含启用货位；NULLIF 避免零容量除零。
SELECT
    a.area_id,
    a.area_name,
    COUNT(s.slot_no) FILTER (WHERE s.is_enabled) AS enabled_slots,
    COUNT(p.parcel_id) FILTER (WHERE s.is_enabled) AS occupied_slots,
    ROUND(
        100.0 * COUNT(p.parcel_id) FILTER (WHERE s.is_enabled)
        / NULLIF(COUNT(s.slot_no) FILTER (WHERE s.is_enabled), 0), 2
    ) AS occupancy_percent
FROM storage_area AS a
LEFT JOIN storage_slot AS s ON s.area_id = a.area_id
LEFT JOIN parcel AS p ON p.area_id = s.area_id
    AND p.slot_no = s.slot_no AND p.status = 'WAITING'
GROUP BY a.area_id, a.area_name
ORDER BY a.area_id;

-- Q12 有开放异常的待取包裹。
SELECT
    p.parcel_id,
    p.tracking_no,
    e.exception_type,
    e.description,
    e.reported_at
FROM parcel AS p
JOIN exception_record AS e ON e.parcel_id = p.parcel_id
WHERE p.status = 'WAITING' AND e.status = 'OPEN'
ORDER BY p.parcel_id;

-- Q13 只统计审计表近 7 天失败类结果，不把成功登录计入。
SELECT
    COUNT(*) FILTER (WHERE action = 'LOGIN') AS login_failures,
    COUNT(*) FILTER (WHERE action = 'PICKUP_VERIFY_FAIL') AS pickup_verify_failures,
    COUNT(*) FILTER (WHERE action = 'PERMISSION_DENIED') AS permission_denials
FROM security_audit_log
WHERE occurred_at >= CURRENT_TIMESTAMP - INTERVAL '7 days'
    AND occurred_at <= CURRENT_TIMESTAMP AND result IN ('DENIED', 'FAILED');

-- DML_EXAMPLES 所有演示回滚；仅在尚未做取件实验的虚构种子库中选段执行。
-- 运行器只运行前面的查询。异常与取件先锁同一 parcel，避免检查竞态。
BEGIN;
INSERT INTO courier_company (company_name)
VALUES ('TEST-DML-UNREFERENCED');
UPDATE customer SET phone = '13800009999' WHERE customer_id = 1;
UPDATE storage_slot SET is_enabled = FALSE WHERE area_id = 3 AND slot_no = '32';
DO $$
BEGIN
    PERFORM parcel_id FROM parcel WHERE parcel_id = 20 FOR UPDATE;
    IF NOT EXISTS (SELECT 1 FROM parcel WHERE parcel_id = 20 AND status = 'WAITING') THEN
        RAISE EXCEPTION 'Use fresh seed data before pickup experiments';
    END IF;
END;
$$;
INSERT INTO exception_record (
    parcel_id,
    exception_type,
    description,
    status,
    reported_by,
    reported_at
) VALUES (20, 'OTHER', '测试异常登记', 'OPEN', 1, CURRENT_TIMESTAMP);
INSERT INTO parcel_event (
    parcel_id,
    event_type,
    before_status,
    after_status,
    operated_by,
    remark
) VALUES (20, 'EXCEPTION_OPEN', 'WAITING', 'WAITING', 1, '测试异常登记');
UPDATE exception_record
SET
    status = 'RESOLVED',
    resolved_by = 2,
    resolved_at = CURRENT_TIMESTAMP,
    resolution = '测试处理完成'
WHERE parcel_id = 20 AND status = 'OPEN';
INSERT INTO parcel_event (
    parcel_id,
    event_type,
    before_status,
    after_status,
    operated_by,
    remark
) VALUES (20, 'EXCEPTION_RESOLVE', 'WAITING', 'WAITING', 2, '测试异常处理完成');
INSERT INTO security_audit_log (
    actor_account_id,
    action,
    target_type,
    target_id,
    result
) VALUES (42, 'EXCEPTION_RESOLVE', 'PARCEL', 20, 'SUCCESS');

-- DML_RETURN_BEGIN
-- 固定编号仅用于虚构种子演示；实际接口须绑定包裹、操作人和原因。
DO $$
BEGIN
    PERFORM parcel_id FROM parcel WHERE parcel_id = 20 FOR UPDATE;
    IF NOT EXISTS (SELECT 1 FROM parcel WHERE parcel_id = 20 AND status = 'WAITING') THEN
        RAISE EXCEPTION 'Return requires a waiting parcel' USING ERRCODE = '23514';
    END IF;
    IF NOT EXISTS (
        SELECT 1
        FROM employee AS e
        JOIN account AS a ON a.account_id = e.account_id
        WHERE e.employee_id = 2 AND a.is_active AND a.role IN ('STAFF', 'ADMIN')
            AND (a.locked_until IS NULL OR a.locked_until <= CURRENT_TIMESTAMP)
    ) THEN
        RAISE EXCEPTION 'Inactive or invalid employee' USING ERRCODE = '42501';
    END IF;
END;
$$;
UPDATE parcel SET status = 'RETURNED' WHERE parcel_id = 20;
INSERT INTO parcel_event (
    parcel_id,
    event_type,
    before_status,
    after_status,
    operated_by,
    remark
) VALUES (20, 'RETURN', 'WAITING', 'RETURNED', 2, '测试退回原因');
INSERT INTO security_audit_log (
    actor_account_id,
    action,
    target_type,
    target_id,
    result,
    detail
) VALUES (
    (SELECT account_id FROM employee WHERE employee_id = 2),
    'RETURN', 'PARCEL', 20, 'SUCCESS', '测试退回原因'
);
-- DML_RETURN_END
DELETE FROM courier_company WHERE company_name = 'TEST-DML-UNREFERENCED';
ROLLBACK;
