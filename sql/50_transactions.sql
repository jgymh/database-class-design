-- 50_transactions.sql
-- 用途：入库与取件事务存储过程、三个并发实验次序说明；MySQL 8 版由 A 移植；依赖：00—40；顺序：50。
-- MySQL 8 差异：PL/pgSQL FUNCTION -> 存储过程 CALL；RAISE EXCEPTION USING ERRCODE -> SIGNAL SQLSTATE；
--   SECURITY DEFINER 函数 + 行锁 -> 存储过程内 SELECT ... FOR UPDATE；函数不校验输入取件码（同 PG 版）。
-- 调用约定与 PG 版一致：C 在同一事务内先锁包裹、HMAC 核验、失败锁定，成功后 CALL sp_complete_pickup，统一提交。

DROP PROCEDURE IF EXISTS sp_complete_pickup;
DELIMITER $$
CREATE PROCEDURE sp_complete_pickup(IN p_parcel_id INT, IN p_employee_id INT)
BEGIN
    DECLARE v_status VARCHAR(16);
    DECLARE v_open_exc INT DEFAULT 0;
    DECLARE v_active INT DEFAULT 0;
    DECLARE v_customer_id INT;

    SELECT COUNT(*) INTO v_active
    FROM employee AS e JOIN account AS a ON a.account_id = e.account_id
    WHERE e.employee_id = p_employee_id AND a.is_active = 1
      AND a.role IN ('STAFF', 'ADMIN')
      AND (a.locked_until IS NULL OR a.locked_until <= NOW(6));
    IF v_active = 0 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Inactive or invalid employee (MySQL errno 1142 analog)';
    END IF;

    SELECT status, customer_id INTO v_status, v_customer_id
    FROM parcel WHERE parcel_id = p_parcel_id FOR UPDATE;
    IF v_status IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Parcel not found';
    END IF;
    IF v_status <> 'WAITING' THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Parcel is not waiting (MySQL errno 3819 analog)';
    END IF;
    SELECT COUNT(*) INTO v_open_exc FROM exception_record
    WHERE parcel_id = p_parcel_id AND status = 'OPEN';
    IF v_open_exc > 0 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Unresolved exception blocks pickup';
    END IF;

    INSERT INTO pickup_record (parcel_id, handled_by, picked_up_at)
    VALUES (p_parcel_id, p_employee_id, NOW(6));
    UPDATE parcel SET status = 'PICKED_UP' WHERE parcel_id = p_parcel_id;
    INSERT INTO parcel_event (parcel_id, event_type, before_status, after_status, operated_by)
    VALUES (p_parcel_id, 'PICKUP', 'WAITING', 'PICKED_UP', p_employee_id);
    INSERT INTO security_audit_log (actor_account_id, action, target_type, target_id, result)
    SELECT e.account_id, 'PICKUP', 'PARCEL', p_parcel_id, 'SUCCESS'
    FROM employee AS e WHERE e.employee_id = p_employee_id;
END$$
DELIMITER ;

DROP PROCEDURE IF EXISTS sp_register_inbound;
DELIMITER $$
CREATE PROCEDURE sp_register_inbound(
    IN p_company_id INT, IN p_tracking_no VARCHAR(64), IN p_customer_id INT,
    IN p_area_id INT, IN p_slot_no VARCHAR(16), IN p_code_hash CHAR(64),
    IN p_code_enc VARCHAR(128), IN p_employee_id INT, OUT p_new_parcel_id INT)
BEGIN
    DECLARE v_enabled TINYINT(1) DEFAULT 0;
    DECLARE v_occupied INT DEFAULT 0;
    DECLARE v_active INT DEFAULT 0;

    SELECT COUNT(*) INTO v_active
    FROM employee AS e JOIN account AS a ON a.account_id = e.account_id
    WHERE e.employee_id = p_employee_id AND a.is_active = 1
      AND a.role IN ('STAFF', 'ADMIN')
      AND (a.locked_until IS NULL OR a.locked_until <= NOW(6));
    IF v_active = 0 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Inactive or invalid employee';
    END IF;

    SELECT is_enabled INTO v_enabled FROM storage_slot
    WHERE area_id = p_area_id AND slot_no = p_slot_no FOR UPDATE;
    IF v_enabled IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Slot not found';
    END IF;
    IF v_enabled = 0 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Slot disabled';
    END IF;
    SELECT COUNT(*) INTO v_occupied FROM parcel
    WHERE area_id = p_area_id AND slot_no = p_slot_no AND status = 'WAITING';
    IF v_occupied > 0 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Slot occupied (MySQL errno 1062 analog)';
    END IF;

    INSERT INTO parcel (company_id, tracking_no, customer_id, area_id, slot_no,
                        pickup_code_hash, pickup_code_enc, status, arrived_at, received_by)
    VALUES (p_company_id, p_tracking_no, p_customer_id, p_area_id, p_slot_no,
            p_code_hash, p_code_enc, 'WAITING', NOW(6), p_employee_id);
    SET p_new_parcel_id = LAST_INSERT_ID();
    INSERT INTO parcel_event (parcel_id, event_type, before_status, after_status, operated_by)
    VALUES (p_new_parcel_id, 'INBOUND', NULL, 'WAITING', p_employee_id);
END$$
DELIMITER ;

-- 并发实验次序（MySQL 8 / InnoDB，READ COMMITTED）：
-- X-A 重复取件：T1 CALL sp_complete_pickup(20,2) 未提交；T2 同件调用被行锁阻塞；
--   用 performance_schema.data_lock_waits 或 information_schema.innodb_trx 观察；T1 提交后 T2 收到
--   'Parcel is not waiting'（SIGNAL SQLSTATE 45000），最终仅一条成功取件。
-- X-B 未提交修改与回滚：T1 UPDATE parcel SET status=... 未提交；T2 SET SESSION TRANSACTION ISOLATION LEVEL
--   READ COMMITTED 后普通查询；T1 ROLLBACK；T2 两次均读到 WAITING，未出现脏读。
-- X-C 死锁：T1 先锁 22、T2 先锁 23，再各自申请另一行；一个会话收到 errno 1213 (SQLSTATE 40001)，
--   另一个提交；完整回滚后按编号升序重试均成功。详见 sql/labs 六份会话脚本。
