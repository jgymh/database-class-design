-- 用途：B 本人手工截图 S5；依赖：00—60；顺序：初始化后；作者：B。
-- 预期 42501 权限拒绝。WHERE FALSE 不匹配任何行，验证后回滚。
BEGIN;
SET LOCAL ROLE app_staff;
SELECT CURRENT_USER;
UPDATE security_audit_log SET detail = 'probe' WHERE FALSE;
ROLLBACK;
