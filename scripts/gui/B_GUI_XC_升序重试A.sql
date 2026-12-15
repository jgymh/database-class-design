-- 用途：B 本人手工截图 X-C 统一顺序重试；依赖：死锁两方均回滚；作者：B。
DO $$ BEGIN
    IF current_database() <> 'campus_parcel_b_verify_gui_20261215' THEN
        RAISE EXCEPTION 'Use the dedicated GUI verification database';
    END IF;
END $$;
BEGIN;
SET LOCAL ROLE app_staff;
SET LOCAL application_name = 'B_XC_RETRY_A';
SELECT
    pg_backend_pid() AS session_pid,
    parcel_id
FROM parcel
WHERE parcel_id IN (32, 33)
ORDER BY parcel_id
FOR UPDATE;
-- B 请求相同升序后等待时，再在本会话单独 COMMIT。
