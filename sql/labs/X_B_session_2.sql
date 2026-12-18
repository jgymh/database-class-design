SET SESSION time_zone = '+08:00';
-- X-B 会话 2：READ COMMITTED 普通查询，不出现脏读。
SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED;
START TRANSACTION;
SELECT parcel_id, status FROM parcel WHERE parcel_id = 21;  -- 期望 WAITING
-- 会话 1 回滚后再次读取
SELECT parcel_id, status FROM parcel WHERE parcel_id = 21;  -- 仍为 WAITING
COMMIT;
