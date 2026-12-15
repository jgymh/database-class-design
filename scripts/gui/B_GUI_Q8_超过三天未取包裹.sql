-- 用途：B 本人手工截图 Q8；依赖：00—60；顺序：初始化后；作者：B。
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
ORDER BY p.arrived_at, p.parcel_id
LIMIT 6; -- 截图展示前六条，完整结果另存 CSV。
