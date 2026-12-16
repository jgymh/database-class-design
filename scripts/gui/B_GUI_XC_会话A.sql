-- 用途：B 本人手工截图 X-C；依赖：00—60；顺序：分会话阶段执行；作者：B。
DO $$ BEGIN
    IF current_database() <> 'campus_parcel_b_verify_gui_20261215' THEN
        RAISE EXCEPTION 'Use the dedicated GUI verification database';
    END IF;
END $$;
-- 第一阶段锁32，保持事务，第二阶段在原会话交叉请求。
BEGIN;
SET LOCAL ROLE app_staff;
SET LOCAL application_name = 'B_XC_A';
SET LOCAL statement_timeout = '0';
SET LOCAL lock_timeout = '0';
SELECT
    pg_backend_pid() AS session_pid,
    parcel_id
FROM parcel WHERE parcel_id = 32 FOR UPDATE;
