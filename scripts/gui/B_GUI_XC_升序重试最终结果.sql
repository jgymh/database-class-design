-- 用途：B 本人手工截图 X-C 重试结果；依赖：两会话按32/33升序锁定并提交；作者：B。
-- 执行顺序见 docs/B_并发实验复现与录制.md，须在原会话完成前一阶段。
-- 读取实际后端状态与最后执行语句，不使用固定成功值。
SELECT
    CASE WHEN pid = 195140 THEN '会话A' ELSE '会话B' END AS session,
    pid AS backend_pid,
    state,
    xact_start IS NULL AS transaction_closed,
    pg_blocking_pids(pid) AS blocked_by,
    BTRIM(SPLIT_PART(BTRIM(query), CHR(10), -1)) AS last_statement
FROM pg_stat_activity
WHERE datname = CURRENT_DATABASE()
    AND pid IN (195140, 189176)
ORDER BY session;
