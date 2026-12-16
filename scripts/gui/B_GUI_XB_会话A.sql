-- 用途：B 本人手工截图 X-B；依赖：00—60；顺序：按会话步骤；作者：B。
DO $$ BEGIN
    IF current_database() <> 'campus_parcel_b_verify_gui_20261215' THEN
        RAISE EXCEPTION 'Use the dedicated GUI verification database';
    END IF;
END $$;
-- 修改未提交；读完后另行在本会话执行 ROLLBACK。
BEGIN ISOLATION LEVEL READ COMMITTED;
SET LOCAL ROLE app_staff;
SET LOCAL application_name = 'B_XB_A';
UPDATE parcel SET status = 'RETURNED' WHERE parcel_id = 31;
SELECT
    pg_backend_pid() AS session_a_pid,
    CURRENT_USER,
    parcel_id,
    status AS uncommitted_status
FROM parcel WHERE parcel_id = 31;
