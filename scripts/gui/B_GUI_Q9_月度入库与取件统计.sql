-- 用途：B 本人手工截图 Q9；依赖：00—60；顺序：初始化后；作者：B。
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
