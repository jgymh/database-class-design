-- 用途：双会话分步实验；依赖：00—60；顺序：初始化后按各步骤；作者：B。
-- X-B 会话 1；作者 B。按步骤选中执行，不要整页一次运行。
DO $$ BEGIN IF current_database() NOT LIKE 'campus_parcel_b_verify_%'
    THEN RAISE EXCEPTION 'Use a dedicated B validation database'; END IF; END $$;

-- 步骤 1：修改但不提交。
BEGIN;

UPDATE parcel
SET status = 'RETURNED'
WHERE parcel_id = 31;

SELECT
    parcel_id,
    status
FROM parcel
WHERE parcel_id = 31;

-- 步骤 3：会话 2 普通读取后，再单独执行回滚。

ROLLBACK;
