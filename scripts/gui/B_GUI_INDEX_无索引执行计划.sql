-- 用途：B 本人手工截图索引对比；依赖：00—60；顺序：初始化后；作者：B。
-- 仅专用验证库，临时移除索引，获取计划后回滚恢复。
BEGIN;
DROP INDEX public.idx_parcel_customer_time;
EXPLAIN
SELECT
    parcel_id,
    arrived_at
FROM parcel
WHERE customer_id = 1
ORDER BY arrived_at;
ROLLBACK;
