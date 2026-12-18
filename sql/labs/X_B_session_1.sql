SET SESSION time_zone = '+08:00';
-- X-B 会话 1：未提交修改，随后回滚。
SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED;
START TRANSACTION;
UPDATE parcel SET status = 'PICKED_UP' WHERE parcel_id = 21;
-- 会话 2 在 sql/labs/X_B_session_2.sql 读取；此处停留。
ROLLBACK;
