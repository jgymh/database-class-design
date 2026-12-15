-- 用途：X-C 会话 B 交叉加锁；依赖：本会话已锁33；作者：B。
-- 执行顺序见 docs/B_并发实验复现与录制.md，须在原会话完成前一阶段。
-- B请求A持有的32；错误取证后在原会话执行ROLLBACK。
SELECT parcel_id FROM parcel WHERE parcel_id = 32 FOR UPDATE;