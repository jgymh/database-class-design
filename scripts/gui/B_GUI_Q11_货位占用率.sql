-- 用途：B 本人手工截图 Q11；依赖：00—60；顺序：初始化后；作者：B。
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
