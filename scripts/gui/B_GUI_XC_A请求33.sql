-- 用途：X-C 会话 A 交叉加锁；依赖：本会话已锁32；作者：B。
-- 执行顺序见 docs/B_并发实验复现与录制.md，须在原会话完成前一阶段。
-- A请求B持有的33。形成死锁后，一个会话将返回40P01。
SELECT parcel_id FROM parcel WHERE parcel_id = 33 FOR UPDATE;
ROLLBACK;