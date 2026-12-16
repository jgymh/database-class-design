-- 用途：B 本人手工截图 S6；依赖：00—60；顺序：初始化后；作者：B。
-- 仅专用验证库：临时改动虚构日志，校验后回滚。
BEGIN;
UPDATE security_audit_log
SET detail = 'temporary integrity probe'
WHERE log_id = (SELECT MIN(log_id) FROM security_audit_log);
SELECT
    bad_log_id,
    problem
FROM verify_audit_chain();
ROLLBACK;
