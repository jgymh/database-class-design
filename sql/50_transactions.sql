-- 50_transactions.sql
-- 用途：数据库侧入库/取件原子操作与并发实验入口；作者：B；依赖：00—40；顺序：50。
-- 本文件只安装函数；实验在专用验证库执行。
-- C 在同一事务先锁 parcel、检查会话/锁定状态、恒定时间核验 HMAC，再调用取件函数。
-- b_complete_pickup 仅为数据库事务部分，不提供登录、取件码核验或防爆破能力。
BEGIN;
CREATE OR REPLACE FUNCTION b_complete_pickup(
    p_parcel_id INTEGER,
    p_employee_id INTEGER
)
RETURNS INTEGER
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
DECLARE
    item public.parcel%ROWTYPE;
    actor INTEGER;
    pickup INTEGER;
BEGIN
    SELECT e.account_id INTO actor
    FROM public.employee AS e
    JOIN public.account AS a ON a.account_id = e.account_id
    WHERE e.employee_id = p_employee_id AND a.is_active AND a.role IN ('STAFF', 'ADMIN')
        AND (a.locked_until IS NULL OR a.locked_until <= CURRENT_TIMESTAMP);
    IF actor IS NULL THEN
        RAISE EXCEPTION 'Inactive or invalid employee' USING ERRCODE = '42501';
    END IF;
    SELECT
        p.parcel_id,
        p.company_id,
        p.tracking_no,
        p.customer_id,
        p.area_id,
        p.slot_no,
        p.pickup_code_hash,
        p.pickup_code_enc,
        p.status,
        p.arrived_at,
        p.received_by
    INTO item
    FROM public.parcel AS p
    WHERE p.parcel_id = p_parcel_id
    FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Parcel not found' USING ERRCODE = 'P0002';
    END IF;
    IF item.status <> 'WAITING' THEN
        RAISE EXCEPTION 'Parcel is not waiting' USING ERRCODE = '23514';
    END IF;
    IF EXISTS (
        SELECT 1
        FROM public.exception_record
        WHERE parcel_id = p_parcel_id AND status = 'OPEN'
    ) THEN
        RAISE EXCEPTION 'Unresolved exception blocks pickup' USING ERRCODE = '23514';
    END IF;
    INSERT INTO public.pickup_record (
        parcel_id,
        handled_by,
        picked_up_at
    ) VALUES (p_parcel_id, p_employee_id, CURRENT_TIMESTAMP)
    RETURNING pickup_id INTO pickup;
    UPDATE public.parcel SET status = 'PICKED_UP' WHERE parcel_id = p_parcel_id;
    INSERT INTO public.parcel_event (
        parcel_id,
        event_type,
        before_status,
        after_status,
        operated_by,
        remark
    ) VALUES (p_parcel_id, 'PICKUP', item.status, 'PICKED_UP', p_employee_id, 'Database pickup transaction');
    INSERT INTO public.security_audit_log (
        actor_account_id,
        action,
        target_type,
        target_id,
        result
    ) VALUES (actor, 'PICKUP', 'PARCEL', p_parcel_id, 'SUCCESS');
    RETURN pickup;
END;
$$;

-- 行锁需要 UPDATE 权限。仅在这个固定查询中借用所有者权限，
-- 不允许工作人员直接更新货位。无匹配行时返回 NULL，停用时返回 FALSE。
CREATE OR REPLACE FUNCTION public.b_lock_inbound_slot(
    p_area_id INTEGER,
    p_slot_no TEXT
)
RETURNS BOOLEAN
LANGUAGE SQL VOLATILE STRICT SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
    SELECT s.is_enabled
    FROM public.storage_slot AS s
    WHERE s.area_id = $1 AND s.slot_no = $2
    FOR UPDATE;
$$;
REVOKE ALL ON FUNCTION public.b_lock_inbound_slot(INTEGER, TEXT) FROM PUBLIC;

CREATE OR REPLACE FUNCTION b_register_inbound(
    p_company_id INTEGER,
    p_tracking_no TEXT,
    p_customer_id INTEGER,
    p_area_id INTEGER,
    p_slot_no TEXT,
    p_code_hash TEXT,
    p_code_enc TEXT,
    p_employee_id INTEGER
)
RETURNS INTEGER
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
DECLARE
    enabled BOOLEAN;
    actor INTEGER;
    new_parcel INTEGER;
BEGIN
    SELECT e.account_id INTO actor
    FROM public.employee AS e
    JOIN public.account AS a ON a.account_id = e.account_id
    WHERE e.employee_id = p_employee_id AND a.is_active AND a.role IN ('STAFF', 'ADMIN')
        AND (a.locked_until IS NULL OR a.locked_until <= CURRENT_TIMESTAMP);
    IF actor IS NULL THEN
        RAISE EXCEPTION 'Inactive or invalid employee' USING ERRCODE = '42501';
    END IF;
    enabled := public.b_lock_inbound_slot(p_area_id, p_slot_no);
    IF enabled IS NULL THEN
        RAISE EXCEPTION 'Slot not found' USING ERRCODE = 'P0002';
    END IF;
    IF NOT enabled THEN
        RAISE EXCEPTION 'Slot disabled' USING ERRCODE = '23514';
    END IF;
    IF EXISTS (
        SELECT 1
        FROM public.parcel
        WHERE area_id = p_area_id AND slot_no = p_slot_no AND status = 'WAITING'
    ) THEN
        RAISE EXCEPTION 'Slot occupied' USING ERRCODE = '23505';
    END IF;
    INSERT INTO public.parcel (
        company_id,
        tracking_no,
        customer_id,
        area_id,
        slot_no,
        pickup_code_hash,
        pickup_code_enc,
        status,
        arrived_at,
        received_by
    ) VALUES (
        p_company_id, p_tracking_no, p_customer_id, p_area_id, p_slot_no,
        p_code_hash, p_code_enc, 'WAITING', CURRENT_TIMESTAMP, p_employee_id
    ) RETURNING parcel_id INTO new_parcel;
    INSERT INTO public.parcel_event (
        parcel_id,
        event_type,
        before_status,
        after_status,
        operated_by,
        remark
    ) VALUES (new_parcel, 'INBOUND', NULL, 'WAITING', p_employee_id, 'Database inbound transaction');
    RETURN new_parcel;
END;
$$;
COMMIT;

-- 实验 A：T1 BEGIN -> b_complete_pickup(20,1)，暂不提交；T2 同取20并等待；
-- T1 COMMIT 后 T2 状态冲突并 ROLLBACK。保存实际等待关系与 SQLSTATE。
-- 实验 B：T1 修改21未提交；T2 READ COMMITTED 普通查询仍见 WAITING；
-- T1 ROLLBACK 后再次查询，状态不变。
-- 实验 C：T1 锁22，T2锁23；各请求另一行，观察40P01及其中一个事务中止；
-- 完整回滚后按22、23升序并发重试，两个事务均可提交。
-- 手工逐步版见 sql/labs/；自动化与输出见 scripts/validate_b.py 和 assets/b_evidence/。
