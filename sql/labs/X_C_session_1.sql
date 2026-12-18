SET SESSION time_zone = '+08:00';
-- X-C 会话 1：先锁 22，再申请 23，制造交叉加锁。
SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED;
START TRANSACTION;
SELECT parcel_id FROM parcel WHERE parcel_id = 22 FOR UPDATE;
-- 等待会话 2 锁 23 后执行下一行；其中一个会话将收到 errno 1213 (SQLSTATE 40001)。
SELECT parcel_id FROM parcel WHERE parcel_id = 23 FOR UPDATE;
COMMIT;
