-- 用途：双会话分步实验；依赖：00—60；顺序：初始化后按各步骤；作者：B。
-- X-B 会话 2；作者 B。独立连接，与会话 1 使用相同的专用验证库。
DO $$ BEGIN IF current_database() NOT LIKE 'campus_parcel_b_verify_%'
    THEN RAISE EXCEPTION 'Use a dedicated B validation database'; END IF; END $$;

-- 步骤 2：在会话 1 未提交时普通读取，应读到已提交的 WAITING。
BEGIN ISOLATION LEVEL READ COMMITTED;

SELECT
    parcel_id,
    status
FROM parcel
WHERE parcel_id = 31;

COMMIT;

-- 步骤 4：会话 1 回滚后再执行，状态仍为 WAITING。

SELECT
    parcel_id,
    status
FROM parcel
WHERE parcel_id = 31;
