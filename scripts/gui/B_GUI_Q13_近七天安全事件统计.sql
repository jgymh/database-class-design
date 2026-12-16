-- 用途：B 本人手工截图 Q13；依赖：00—60；顺序：初始化后；作者：B。
-- Q13 只统计审计表近 7 天失败类结果，不把成功登录计入。
SELECT
    COUNT(*) FILTER (WHERE action = 'LOGIN') AS login_failures,
    COUNT(*) FILTER (WHERE action = 'PICKUP_VERIFY_FAIL') AS pickup_verify_failures,
    COUNT(*) FILTER (WHERE action = 'PERMISSION_DENIED') AS permission_denials
FROM security_audit_log
WHERE occurred_at >= CURRENT_TIMESTAMP - INTERVAL '7 days'
    AND occurred_at <= CURRENT_TIMESTAMP AND result IN ('DENIED', 'FAILED');
