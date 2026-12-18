SET SESSION time_zone = '+08:00';
-- X-A 会话 1（MySQL 8 / InnoDB）：重复取件，先持锁提交。
SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED;
START TRANSACTION;
SELECT parcel_id, status FROM parcel WHERE parcel_id = 20 FOR UPDATE;
-- 另一会话在 sql/labs/X_A_session_2.sql 同时执行；此处停留以便观察锁等待。
CALL sp_complete_pickup(20, 2);
COMMIT;
