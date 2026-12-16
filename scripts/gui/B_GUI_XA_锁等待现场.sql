-- 用途：B 本人手工截图 X-A；依赖：00—60；顺序：按会话步骤；作者：B。
-- 两个独立会话争取同一包裹，显示数据库实际阻塞关系。
SELECT
    CASE WHEN application_name = 'B_XA_A' THEN '会话A'
         ELSE '会话B' END AS session,
    pid AS backend_pid,
    state,
    wait_event_type,
    wait_event,
    pg_blocking_pids(pid) AS blocked_by
FROM pg_stat_activity
WHERE datname = CURRENT_DATABASE()
    AND application_name IN ('B_XA_A', 'B_XA_B')
ORDER BY application_name;
