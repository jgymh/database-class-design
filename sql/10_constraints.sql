-- 10_constraints.sql
-- 用途：条件唯一索引与并发安全审计哈希链；作者：B。
-- 依赖：00_schema.sql。按编号执行；重复执行不删除业务数据。
BEGIN;
SET LOCAL search_path = public, pg_catalog;

CREATE UNIQUE INDEX IF NOT EXISTS uq_waiting_pickup_code
    ON parcel (pickup_code_hash) WHERE status = 'WAITING';
CREATE UNIQUE INDEX IF NOT EXISTS uq_waiting_slot
    ON parcel (area_id, slot_no) WHERE status = 'WAITING';
CREATE UNIQUE INDEX IF NOT EXISTS uq_open_exception
    ON exception_record (parcel_id) WHERE status = 'OPEN';

-- 时间以 UTC 微秒整数序列化；JSON 数组保留 NULL 与字段边界，避免拼接歧义。
CREATE OR REPLACE FUNCTION audit_row_hash(p public.security_audit_log)
RETURNS TEXT
LANGUAGE SQL STABLE
SET search_path = pg_catalog, public
AS $$
    SELECT encode(sha256(convert_to(jsonb_build_array(
        p.prev_hash::TEXT,
        p.log_id,
        (extract(epoch FROM p.occurred_at) * 1000000)::BIGINT,
        p.actor_account_id,
        p.action,
        p.target_type,
        p.target_id,
        p.result,
        p.ip_address,
        p.detail
    )::TEXT, 'UTF8')), 'hex');
$$;

CREATE OR REPLACE FUNCTION maintain_audit_chain()
RETURNS TRIGGER
LANGUAGE plpgsql VOLATILE
SET search_path = pg_catalog, public
AS $$
DECLARE
    last_hash TEXT;
BEGIN
    IF current_setting('transaction_isolation') NOT IN ('read committed', 'read uncommitted') THEN
        RAISE EXCEPTION 'Audit append requires READ COMMITTED; retry the complete transaction'
            USING ERRCODE = '0A000';
    END IF;
    -- 单条链按事务串行追加。锁在事务提交/回滚时自动释放。
    -- 在锁内重新分配 ID，避免两个会话先取得序号后反序提交。
    PERFORM pg_advisory_xact_lock(20261128, 17);
    NEW.log_id := nextval(pg_get_serial_sequence('public.security_audit_log', 'log_id'));
    SELECT row_hash INTO last_hash
    FROM public.security_audit_log
    ORDER BY log_id DESC LIMIT 1;
    NEW.prev_hash := coalesce(last_hash, repeat('0', 64));
    NEW.row_hash := public.audit_row_hash(NEW);
    RETURN NEW;
END;
$$;

CREATE OR REPLACE TRIGGER trg_security_audit_chain
    BEFORE INSERT ON security_audit_log
    FOR EACH ROW EXECUTE FUNCTION maintain_audit_chain();

-- 返回首个断点；哈希重算和链接连续性均检查。空结果表示当前可见链一致。
-- 无外部可信链头/长度时不能检测整条链被重写或末尾被删除，详见 B 交接。
CREATE OR REPLACE FUNCTION verify_audit_chain()
RETURNS TABLE (bad_log_id INTEGER, problem TEXT)
LANGUAGE SQL STABLE
SET search_path = pg_catalog, public
AS $$
    WITH checked AS (
        SELECT
            l.log_id,
            l.prev_hash::TEXT AS stored_previous,
            coalesce(lag(l.row_hash::TEXT) OVER (ORDER BY l.log_id), repeat('0', 64)) AS expected_previous,
            l.row_hash::TEXT AS stored_hash,
            public.audit_row_hash(l) AS computed_hash
        FROM public.security_audit_log AS l
    )
    SELECT
        log_id,
        CASE WHEN stored_previous <> expected_previous
            THEN 'PREVIOUS_HASH_MISMATCH' ELSE 'ROW_HASH_MISMATCH' END
    FROM checked
    WHERE stored_previous <> expected_previous OR stored_hash <> computed_hash
    ORDER BY log_id LIMIT 1;
$$;
COMMIT;
