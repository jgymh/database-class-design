-- 用途：B 本人手工截图 X-A；依赖：00—60；顺序：按会话步骤；作者：B。
-- 会话 B：等待会话 A 的锁；A 提交后应报 23514，取证后跳过并回滚。
DO $$ BEGIN
    IF current_database() <> 'campus_parcel_b_verify_gui_20261215' THEN
        RAISE EXCEPTION 'Use the dedicated GUI verification database';
    END IF;
END $$;
BEGIN;
SET LOCAL ROLE app_staff;
SET LOCAL application_name = 'B_XA_B';
SET LOCAL statement_timeout = '0';
SET LOCAL lock_timeout = '0';
SELECT b_complete_pickup(30, 2); -- B_GUI_XA_B
ROLLBACK;
