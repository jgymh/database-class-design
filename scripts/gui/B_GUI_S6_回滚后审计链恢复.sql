-- 用途：B 本人手工截图 S6 恢复；依赖：00—60；顺序：篡改检测回滚后；作者：B。
SELECT
    '回滚后审计链检查' AS check_stage,
    COUNT(*) AS chain_errors
FROM verify_audit_chain();
