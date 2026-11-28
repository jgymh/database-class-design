-- 用途：双会话分步实验；依赖：00—60；顺序：初始化后按各步骤；作者：B。
-- X-C 会话 2；作者 B。按编号分段执行，连接相同专用验证库。
DO $$ BEGIN IF current_database() NOT LIKE 'campus_parcel_b_verify_%'
    THEN RAISE EXCEPTION 'Use a dedicated B validation database'; END IF; END $$;

-- 步骤 2：取得另一行锁。
BEGIN;

SELECT parcel_id
FROM parcel
WHERE parcel_id = 33
FOR UPDATE;

-- 步骤 4：会话 1 等待 33 时，申请会话 1 持有的 32，形成环路。

SELECT parcel_id
FROM parcel
WHERE parcel_id = 32
FOR UPDATE;

-- 步骤 5：记录死锁错误及成功解除阻塞的一方，两边回滚。

ROLLBACK;

-- 步骤 6：改为同一顺序重试；若先等待另一会话提交，等待结束后继续成功。
BEGIN;

SELECT parcel_id
FROM parcel
WHERE parcel_id IN (
                        32,
                        33)
ORDER BY parcel_id
FOR
UPDATE;

COMMIT;
