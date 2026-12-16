-- 用途：B 本人手工截图 X-A；依赖：00—60；顺序：按会话步骤；作者：B。
SELECT
    p.parcel_id,
    p.status,
    COUNT(pr.pickup_id) AS pickup_count
FROM parcel AS p
LEFT JOIN pickup_record AS pr ON pr.parcel_id = p.parcel_id
WHERE p.parcel_id = 30
GROUP BY p.parcel_id, p.status;
