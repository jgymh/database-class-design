-- 用途：B 本人手工截图 X-B；依赖：本会话已保存回滚前观测；作者：B。
-- 执行顺序见 docs/B_并发实验复现与录制.md，须在原会话完成前一阶段。
-- 必须在原会话 B 执行，插入回滚后实测结果并合并展示。
WITH after_read AS (
    INSERT INTO b_gui_xb_observations
    SELECT 'A回滚后', pg_backend_pid(),
        CURRENT_SETTING('transaction_isolation'), parcel_id, status
    FROM parcel WHERE parcel_id = 31
    RETURNING
        stage,
        reader_pid,
        isolation_level,
        parcel_id,
        observed_status
)
SELECT
    stage,
    reader_pid,
    isolation_level,
    parcel_id,
    observed_status
FROM b_gui_xb_observations
UNION ALL
SELECT
    stage,
    reader_pid,
    isolation_level,
    parcel_id,
    observed_status
FROM after_read
ORDER BY stage DESC;