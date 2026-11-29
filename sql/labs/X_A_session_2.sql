-- 用途：双会话分步实验；依赖：00—60；顺序：初始化后按各步骤；作者：B。
-- X-A 会话 2；作者 B。连接与会话 1 相同的专用验证库，使用独立连接。
DO $$ BEGIN IF current_database() NOT LIKE 'campus_parcel_b_verify_%'
    THEN RAISE EXCEPTION 'Use a dedicated B validation database'; END IF; END $$;

-- 步骤 2：会话 1 尚未提交时执行，将等待同一包裹的行锁。
BEGIN;

SET LOCAL statement_timeout = '60s';

SELECT b_complete_pickup(30, 2);

-- 步骤 4：会话 1 提交后，本会话得到状态冲突，单独执行回滚。

ROLLBACK;
