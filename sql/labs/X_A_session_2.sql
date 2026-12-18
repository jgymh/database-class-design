SET SESSION time_zone = '+08:00';
-- X-A 会话 2（MySQL 8 / InnoDB）：与会话 1 同时取同件。
SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED;
START TRANSACTION;
-- 观察锁等待：另一终端执行
--   SELECT * FROM performance_schema.data_lock_waits;
--   SELECT trx_id, trx_state, trx_query FROM information_schema.innodb_trx;
CALL sp_complete_pickup(20, 2);
-- 会话 1 提交后，本会话因 status <> 'WAITING' 收到 SIGNAL SQLSTATE '45000'。
ROLLBACK;
