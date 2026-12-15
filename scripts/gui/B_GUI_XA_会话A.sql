-- 用途：B 本人手工截图 X-A；依赖：00—60；顺序：按会话步骤；作者：B。
-- 会话 A：取件成功后暂不提交，等待会话 B 发起竞争。
DO $$ BEGIN
    IF current_database() <> 'campus_parcel_b_verify_gui_20261215' THEN
        RAISE EXCEPTION 'Use the dedicated GUI verification database';
    END IF;
END $$;
BEGIN;
SET LOCAL ROLE app_staff;
SET LOCAL application_name = 'B_XA_A';
SELECT pg_backend_pid() AS session_a_pid;
SELECT b_complete_pickup(30, 1); -- B_GUI_XA_A

-- 第二阶段：会话 B 等待时，仅单独执行以下提交语句。
COMMIT;
