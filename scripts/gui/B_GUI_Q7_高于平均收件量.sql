-- 用途：B 本人手工截图 Q7；依赖：00—60；顺序：初始化后；作者：B。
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
