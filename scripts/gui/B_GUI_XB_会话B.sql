-- 用途：B 本人手工截图 X-B；依赖：00—60；顺序：按会话步骤；作者：B。
DO $$ BEGIN
    IF current_database() <> 'campus_parcel_b_verify_gui_20261215' THEN
        RAISE EXCEPTION 'Use the dedicated GUI verification database';
    END IF;
END $$;
-- 将实际读取保存到本会话临时表；后续在同一会话追加回滚后观测。
SET application_name = 'B_XB_B';
CREATE TEMP TABLE b_gui_xb_observations (
    stage TEXT,
    reader_pid INTEGER,
    isolation_level TEXT,
    parcel_id INTEGER,
    observed_status TEXT
) ON COMMIT PRESERVE ROWS;
INSERT INTO b_gui_xb_observations
SELECT 'A未提交时', pg_backend_pid(),
    CURRENT_SETTING('transaction_isolation'), parcel_id, status
FROM parcel WHERE parcel_id = 31;
SELECT
    stage,
    reader_pid,
    isolation_level,
    parcel_id,
    observed_status
FROM b_gui_xb_observations;
