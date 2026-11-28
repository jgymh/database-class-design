-- 用途：双会话分步实验；依赖：00—60；顺序：初始化后按各步骤；作者：B。
-- X-C 会话 1；作者 B。按编号分段执行，连接专用验证库。
DO $$ BEGIN IF current_database() NOT LIKE 'campus_parcel_b_verify_%'
    THEN RAISE EXCEPTION 'Use a dedicated B validation database'; END IF; END $$;

-- 步骤 1：取得第一行锁。
BEGIN;

SELECT parcel_id
FROM parcel
WHERE parcel_id = 32
FOR UPDATE;

-- 步骤 3：会话 2 已锁定 33 后，再请求第二行锁，此时等待。

SELECT parcel_id
FROM parcel
WHERE parcel_id = 33
FOR UPDATE;

-- 步骤 5：记录一个会话的 40P01 错误后，两边均回滚。

ROLLBACK;

-- 步骤 6：两个会话均回滚后，按相同的升序执行完整重试。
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
