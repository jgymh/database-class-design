-- 10_constraints.sql
-- 用途：条件唯一约束（MySQL 生成列替代 PG 部分索引）与并发安全审计哈希链；MySQL 8 版由 A 移植。
-- 依赖：00_schema.sql。仅在空库部署流程中执行一次。
-- MySQL 8 不支持部分索引、PL/pgSQL、advisory xact lock、行类型函数参数，统一按下表替代：
--   WHERE status='WAITING' 唯一索引 -> STORED 生成列 + 唯一索引（NULL 不参与唯一性）
--   jsonb_build_array + sha256       -> JSON_ARRAY + SHA2(...,256)
--   pg_advisory_xact_lock            -> audit_chain_seq 单行 UPDATE 形成事务级行锁
--   nextval(pg_get_serial_sequence) -> LAST_INSERT_ID 序列表
--   RAISE EXCEPTION ... ERRCODE      -> SIGNAL SQLSTATE '45000'

-- 序列表：触发器内 UPDATE 单行形成事务级串行，避免两会话先取号后反序提交。
CREATE TABLE IF NOT EXISTS audit_chain_seq (
    id TINYINT NOT NULL PRIMARY KEY,
    last_log_id INT NOT NULL DEFAULT 0
) ENGINE=InnoDB;
INSERT IGNORE INTO audit_chain_seq (id, last_log_id) VALUES (1, 0);

-- 三个条件唯一约束：生成列只在满足状态时取业务键，否则为 NULL。
ALTER TABLE parcel
    ADD COLUMN waiting_pickup_code_key CHAR(64)
        GENERATED ALWAYS AS (CASE WHEN status = 'WAITING' THEN pickup_code_hash ELSE NULL END) STORED,
    ADD COLUMN waiting_slot_key VARCHAR(64)
        GENERATED ALWAYS AS (CASE WHEN status = 'WAITING'
            THEN CONCAT(area_id, ':', slot_no) ELSE NULL END) STORED;
ALTER TABLE exception_record
    ADD COLUMN open_parcel_key VARCHAR(32)
        GENERATED ALWAYS AS (CASE WHEN status = 'OPEN' THEN CAST(parcel_id AS CHAR) ELSE NULL END) STORED;

CREATE UNIQUE INDEX uq_waiting_pickup_code ON parcel (waiting_pickup_code_key);
CREATE UNIQUE INDEX uq_waiting_slot ON parcel (waiting_slot_key);
CREATE UNIQUE INDEX uq_open_exception ON exception_record (open_parcel_key);

-- 时间以 UTC 微秒整数序列化；JSON_ARRAY 保留 NULL 与字段边界，避免拼接歧义。
DROP FUNCTION IF EXISTS fn_audit_row_hash;
DELIMITER $$
CREATE FUNCTION fn_audit_row_hash(
    p_prev_hash CHAR(64), p_log_id INT, p_occurred_at DATETIME(6),
    p_actor_account_id INT, p_action VARCHAR(32), p_target_type VARCHAR(24),
    p_target_id INT, p_result VARCHAR(16), p_ip_address VARCHAR(45), p_detail TEXT
) RETURNS CHAR(64)
DETERMINISTIC
READS SQL DATA
BEGIN
    RETURN SHA2(CAST(JSON_ARRAY(
        p_prev_hash, p_log_id,
        CAST(TIMESTAMPDIFF(MICROSECOND, '1970-01-01 08:00:00', p_occurred_at) AS UNSIGNED),
        p_actor_account_id, p_action, p_target_type, p_target_id,
        p_result, p_ip_address, p_detail
    ) AS CHAR), 256);
END$$
DELIMITER ;

DROP TRIGGER IF EXISTS trg_security_audit_chain;
DELIMITER $$
CREATE TRIGGER trg_security_audit_chain
BEFORE INSERT ON security_audit_log
FOR EACH ROW
BEGIN
    DECLARE last_hash CHAR(64);
    IF @@transaction_isolation <> 'READ-COMMITTED' THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Audit append requires READ COMMITTED; retry the complete transaction';
    END IF;
    UPDATE audit_chain_seq SET last_log_id = LAST_INSERT_ID(last_log_id + 1) WHERE id = 1;
    SET NEW.log_id = LAST_INSERT_ID();
    -- 链尾必须按 log_id 取最后一行，不能用 MAX(row_hash)（字典序最大不等于链尾）。
    SET last_hash = (SELECT row_hash FROM security_audit_log ORDER BY log_id DESC LIMIT 1);
    SET NEW.prev_hash = COALESCE(last_hash, REPEAT('0', 64));
    SET NEW.row_hash = fn_audit_row_hash(
        NEW.prev_hash, NEW.log_id, NEW.occurred_at, NEW.actor_account_id,
        NEW.action, NEW.target_type, NEW.target_id, NEW.result, NEW.ip_address, NEW.detail);
END$$
DELIMITER ;

-- 返回首个断点；哈希重算和链接连续性均检查。空结果表示当前可见链一致。
-- 无外部可信链头/长度时不能检测整条链被重写或末尾被删除，详见迁移说明。
CREATE OR REPLACE VIEW v_audit_chain_check AS
WITH checked AS (
    SELECT
        l.log_id,
        l.prev_hash AS stored_previous,
        COALESCE(LAG(l.row_hash) OVER (ORDER BY l.log_id), REPEAT('0', 64)) AS expected_previous,
        l.row_hash AS stored_hash,
        fn_audit_row_hash(l.prev_hash, l.log_id, l.occurred_at, l.actor_account_id,
            l.action, l.target_type, l.target_id, l.result, l.ip_address, l.detail) AS computed_hash
    FROM security_audit_log AS l
)
SELECT log_id AS bad_log_id,
       CASE WHEN stored_previous <> expected_previous
            THEN 'PREVIOUS_HASH_MISMATCH' ELSE 'ROW_HASH_MISMATCH' END AS problem
FROM checked
WHERE stored_previous <> expected_previous OR stored_hash <> computed_hash
ORDER BY log_id
LIMIT 1;
