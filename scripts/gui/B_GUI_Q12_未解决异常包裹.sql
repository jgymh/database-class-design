-- 用途：B 本人手工截图 Q12；依赖：00—60；顺序：初始化后；作者：B。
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
