-- 00_schema.sql
-- Purpose: 14 tables from docs/04_数据字典.md (MySQL 8 port by A).
-- Dependencies: none; first script.
-- Order: 00 -> 10 -> 20 -> 30 -> 40 -> 50 -> 60.
-- MySQL 8.0.40 / InnoDB / utf8mb4. DDL 隐式提交，不使用 BEGIN/COMMIT 包裹。

CREATE TABLE IF NOT EXISTS account (
    account_id INT NOT NULL AUTO_INCREMENT,
    username VARCHAR(64) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    pwd_algo VARCHAR(32) NOT NULL,
    role VARCHAR(16) NOT NULL,
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    failed_attempts SMALLINT NOT NULL DEFAULT 0,
    locked_until DATETIME(6),
    password_changed_at DATETIME(6),
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    CONSTRAINT pk_account PRIMARY KEY (account_id),
    CONSTRAINT uq_account_username UNIQUE (username),
    CONSTRAINT chk_account_role CHECK (role IN ('CUSTOMER', 'STAFF', 'ADMIN'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS customer (
    customer_id INT NOT NULL AUTO_INCREMENT,
    account_id INTEGER NOT NULL,
    name VARCHAR(64) NOT NULL,
    phone VARCHAR(20) NOT NULL,
    customer_type VARCHAR(16) NOT NULL,
    CONSTRAINT pk_customer PRIMARY KEY (customer_id),
    CONSTRAINT uq_customer_account_id UNIQUE (account_id),
    CONSTRAINT fk_customer_account_id FOREIGN KEY (account_id)
        REFERENCES account (account_id) ON DELETE RESTRICT,
    CONSTRAINT chk_customer_customer_type CHECK (customer_type IN ('STUDENT', 'STAFF_MEMBER'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS student_customer (
    customer_id INTEGER NOT NULL,
    student_no VARCHAR(32) NOT NULL,
    major VARCHAR(64),
    CONSTRAINT pk_student_customer PRIMARY KEY (customer_id),
    CONSTRAINT uq_student_customer_student_no UNIQUE (student_no),
    CONSTRAINT fk_student_customer_customer_id FOREIGN KEY (customer_id)
        REFERENCES customer (customer_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS staff_customer (
    customer_id INTEGER NOT NULL,
    staff_no VARCHAR(32) NOT NULL,
    department VARCHAR(64),
    CONSTRAINT pk_staff_customer PRIMARY KEY (customer_id),
    CONSTRAINT uq_staff_customer_staff_no UNIQUE (staff_no),
    CONSTRAINT fk_staff_customer_customer_id FOREIGN KEY (customer_id)
        REFERENCES customer (customer_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS employee (
    employee_id INT NOT NULL AUTO_INCREMENT,
    account_id INTEGER NOT NULL,
    employee_no VARCHAR(32) NOT NULL,
    name VARCHAR(64) NOT NULL,
    phone VARCHAR(20),
    CONSTRAINT pk_employee PRIMARY KEY (employee_id),
    CONSTRAINT uq_employee_account_id UNIQUE (account_id),
    CONSTRAINT uq_employee_employee_no UNIQUE (employee_no),
    CONSTRAINT fk_employee_account_id FOREIGN KEY (account_id)
        REFERENCES account (account_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS courier_company (
    company_id INT NOT NULL AUTO_INCREMENT,
    company_name VARCHAR(64) NOT NULL,
    contact_phone VARCHAR(20),
    CONSTRAINT pk_courier_company PRIMARY KEY (company_id),
    CONSTRAINT uq_courier_company_company_name UNIQUE (company_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS storage_area (
    area_id INT NOT NULL AUTO_INCREMENT,
    area_name VARCHAR(32) NOT NULL,
    location_description VARCHAR(128),
    CONSTRAINT pk_storage_area PRIMARY KEY (area_id),
    CONSTRAINT uq_storage_area_area_name UNIQUE (area_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS storage_slot (
    area_id INTEGER NOT NULL,
    slot_no VARCHAR(16) NOT NULL,
    is_enabled TINYINT(1) NOT NULL DEFAULT 1,
    CONSTRAINT pk_storage_slot PRIMARY KEY (area_id, slot_no),
    CONSTRAINT fk_storage_slot_area_id FOREIGN KEY (area_id)
        REFERENCES storage_area (area_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS parcel (
    parcel_id INT NOT NULL AUTO_INCREMENT,
    company_id INTEGER NOT NULL,
    tracking_no VARCHAR(64) NOT NULL,
    customer_id INTEGER NOT NULL,
    area_id INTEGER NOT NULL,
    slot_no VARCHAR(16) NOT NULL,
    pickup_code_hash CHAR(64) NOT NULL,
    pickup_code_enc VARCHAR(128) NOT NULL,
    status VARCHAR(16) NOT NULL,
    arrived_at DATETIME(6) NOT NULL,
    received_by INTEGER NOT NULL,
    CONSTRAINT pk_parcel PRIMARY KEY (parcel_id),
    CONSTRAINT fk_parcel_company_id FOREIGN KEY (company_id)
        REFERENCES courier_company (company_id) ON DELETE RESTRICT,
    CONSTRAINT fk_parcel_customer_id FOREIGN KEY (customer_id)
        REFERENCES customer (customer_id) ON DELETE RESTRICT,
    CONSTRAINT fk_parcel_area_id_slot_no FOREIGN KEY (area_id, slot_no)
        REFERENCES storage_slot (area_id, slot_no) ON DELETE RESTRICT,
    CONSTRAINT fk_parcel_received_by FOREIGN KEY (received_by)
        REFERENCES employee (employee_id) ON DELETE RESTRICT,
    CONSTRAINT chk_parcel_status CHECK (status IN ('WAITING', 'PICKED_UP', 'RETURNED')),
    CONSTRAINT uq_parcel_company_tracking UNIQUE (company_id, tracking_no)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS pickup_record (
    pickup_id INT NOT NULL AUTO_INCREMENT,
    parcel_id INTEGER NOT NULL,
    handled_by INTEGER NOT NULL,
    picked_up_at DATETIME(6) NOT NULL,
    CONSTRAINT pk_pickup_record PRIMARY KEY (pickup_id),
    CONSTRAINT uq_pickup_record_parcel_id UNIQUE (parcel_id),
    CONSTRAINT fk_pickup_record_parcel_id FOREIGN KEY (parcel_id)
        REFERENCES parcel (parcel_id) ON DELETE RESTRICT,
    CONSTRAINT fk_pickup_record_handled_by FOREIGN KEY (handled_by)
        REFERENCES employee (employee_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS exception_record (
    exception_id INT NOT NULL AUTO_INCREMENT,
    parcel_id INTEGER NOT NULL,
    exception_type VARCHAR(24) NOT NULL,
    description TEXT NOT NULL,
    status VARCHAR(16) NOT NULL,
    reported_by INTEGER NOT NULL,
    reported_at DATETIME(6) NOT NULL,
    resolved_by INTEGER,
    resolved_at DATETIME(6),
    resolution TEXT,
    CONSTRAINT pk_exception_record PRIMARY KEY (exception_id),
    CONSTRAINT fk_exception_record_parcel_id FOREIGN KEY (parcel_id)
        REFERENCES parcel (parcel_id) ON DELETE RESTRICT,
    CONSTRAINT fk_exception_record_reported_by FOREIGN KEY (reported_by)
        REFERENCES employee (employee_id) ON DELETE RESTRICT,
    CONSTRAINT fk_exception_record_resolved_by FOREIGN KEY (resolved_by)
        REFERENCES employee (employee_id) ON DELETE RESTRICT,
    CONSTRAINT chk_exception_record_exception_type CHECK (exception_type IN ('DAMAGED', 'INFO_ERROR', 'MISPLACED', 'OTHER')),
    CONSTRAINT chk_exception_record_status CHECK (status IN ('OPEN', 'RESOLVED')),
    CONSTRAINT chk_exception_resolution CHECK (
        (status = 'OPEN' AND resolved_by IS NULL AND resolved_at IS NULL AND resolution IS NULL)
        OR (status = 'RESOLVED' AND resolved_by IS NOT NULL AND resolved_at IS NOT NULL AND resolution IS NOT NULL)
    ),
    CONSTRAINT chk_exception_time CHECK (resolved_at >= reported_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS parcel_event (
    event_id INT NOT NULL AUTO_INCREMENT,
    parcel_id INTEGER NOT NULL,
    event_type VARCHAR(24) NOT NULL,
    before_status VARCHAR(16),
    after_status VARCHAR(16),
    operated_by INTEGER NOT NULL,
    occurred_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    remark TEXT,
    CONSTRAINT pk_parcel_event PRIMARY KEY (event_id),
    CONSTRAINT fk_parcel_event_parcel_id FOREIGN KEY (parcel_id)
        REFERENCES parcel (parcel_id) ON DELETE RESTRICT,
    CONSTRAINT fk_parcel_event_operated_by FOREIGN KEY (operated_by)
        REFERENCES employee (employee_id) ON DELETE RESTRICT,
    CONSTRAINT chk_parcel_event_event_type CHECK (event_type IN ('INBOUND', 'PICKUP', 'RETURN', 'EXCEPTION_OPEN', 'EXCEPTION_RESOLVE')),
    CONSTRAINT chk_parcel_event_before_status CHECK (before_status IN ('WAITING', 'PICKED_UP', 'RETURNED')),
    CONSTRAINT chk_parcel_event_after_status CHECK (after_status IN ('WAITING', 'PICKED_UP', 'RETURNED'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS login_attempt (
    attempt_id INT NOT NULL AUTO_INCREMENT,
    account_id INTEGER,
    username_attempted VARCHAR(64) NOT NULL,
    attempted_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    ip_address VARCHAR(45),
    user_agent TEXT,
    result VARCHAR(16) NOT NULL,
    reason VARCHAR(128),
    CONSTRAINT pk_login_attempt PRIMARY KEY (attempt_id),
    CONSTRAINT fk_login_attempt_account_id FOREIGN KEY (account_id)
        REFERENCES account (account_id) ON DELETE RESTRICT,
    CONSTRAINT chk_login_attempt_result CHECK (result IN ('SUCCESS', 'FAIL_PASSWORD', 'FAIL_LOCKED'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS security_audit_log (
    log_id INT NOT NULL AUTO_INCREMENT,
    occurred_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    actor_account_id INTEGER,
    action VARCHAR(32) NOT NULL,
    target_type VARCHAR(24),
    target_id INTEGER,
    result VARCHAR(16) NOT NULL,
    ip_address VARCHAR(45),
    detail TEXT,
    prev_hash CHAR(64) NOT NULL,
    row_hash CHAR(64) NOT NULL,
    CONSTRAINT pk_security_audit_log PRIMARY KEY (log_id),
    CONSTRAINT fk_security_audit_log_actor_account_id FOREIGN KEY (actor_account_id)
        REFERENCES account (account_id) ON DELETE RESTRICT,
    CONSTRAINT chk_security_audit_log_action CHECK (action IN ('LOGIN', 'LOGOUT', 'PICKUP_VERIFY_FAIL', 'PERMISSION_DENIED', 'PICKUP', 'RETURN', 'EXCEPTION_RESOLVE')),
    CONSTRAINT chk_security_audit_log_target_type CHECK (target_type IN ('PARCEL', 'ACCOUNT', 'SLOT', 'COMPANY', 'VIEW')),
    CONSTRAINT chk_security_audit_log_result CHECK (result IN ('SUCCESS', 'DENIED', 'FAILED'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

