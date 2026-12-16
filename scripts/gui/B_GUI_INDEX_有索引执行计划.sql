-- 用途：B 本人手工截图索引对比；依赖：00—60；顺序：无索引实验回滚后；作者：B。
-- 同一查询，索引已恢复。按优化器实际选择记录计划。
EXPLAIN
SELECT
    parcel_id,
    arrived_at
FROM parcel
WHERE customer_id = 1
ORDER BY arrived_at;
