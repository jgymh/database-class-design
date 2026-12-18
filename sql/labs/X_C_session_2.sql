SET SESSION time_zone = '+08:00';
-- X-C 会话 2：先锁 23，再申请 22，制造交叉加锁。
SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED;
START TRANSACTION;
SELECT parcel_id FROM parcel WHERE parcel_id = 23 FOR UPDATE;
SELECT parcel_id FROM parcel WHERE parcel_id = 22 FOR UPDATE;
COMMIT;
-- 死锁后按编号升序重试：两会话均 22 -> 23，均提交成功，见 B_并发实验复现与录制。
