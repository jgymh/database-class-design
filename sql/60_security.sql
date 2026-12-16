-- 60_security.sql
-- 用途：最小权限组角色、只追加审计、只读视图与 RLS；作者：B；依赖：00—50；顺序：60。
-- 组角色 NOLOGIN，不在 SQL 中保存密码。后端连接账号及成员关系由部署方单独配置。
BEGIN;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_customer') THEN
        CREATE ROLE app_customer NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_staff') THEN
        CREATE ROLE app_staff NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'report_reader') THEN
        CREATE ROLE report_reader NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN ('app_customer', 'app_staff', 'report_reader')
        AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)) THEN
        RAISE EXCEPTION 'Existing role has excessive cluster privileges; inspect before deployment';
    END IF;
END;
$$;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO app_customer, app_staff, report_reader;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM app_customer, app_staff, report_reader;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM app_customer, app_staff, report_reader;

-- 后端工作人员连接角色；账号口令摘要仅供可信后端登录校验，不是接口输出。
GRANT SELECT ON account, customer, student_customer, staff_customer, employee,
    courier_company, storage_area, storage_slot, parcel, pickup_record,
    exception_record, parcel_event, login_attempt, security_audit_log TO app_staff;
GRANT INSERT, UPDATE ON parcel, exception_record TO app_staff;
GRANT INSERT ON pickup_record, parcel_event, login_attempt, security_audit_log TO app_staff;
GRANT UPDATE (
    failed_attempts,
    locked_until
) ON account TO app_staff;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_staff;
REVOKE UPDATE, DELETE, TRUNCATE ON security_audit_log, login_attempt FROM app_staff;

-- 用户角色仅可读本人安全列与脱敏视图，不可读取账号表、摘要和密文。
GRANT SELECT (
    parcel_id,
    company_id,
    tracking_no,
    customer_id,
    area_id,
    slot_no,
    status,
    arrived_at
) ON parcel TO app_customer;
GRANT SELECT ON customer_parcel_masked_view TO app_customer;
GRANT SELECT ON overdue_parcels_view, company_parcel_statistics_view,
    customer_parcel_masked_view, security_event_statistics_view TO app_staff;
GRANT SELECT ON company_parcel_statistics_view, security_event_statistics_view TO report_reader;

-- 默认函数权限需显式收回，否则函数会被 PUBLIC 执行。
REVOKE ALL ON FUNCTION public.b_lock_inbound_slot(INTEGER, TEXT)
    FROM PUBLIC, app_customer, report_reader;
GRANT EXECUTE ON FUNCTION public.b_lock_inbound_slot(INTEGER, TEXT) TO app_staff;
REVOKE ALL ON FUNCTION b_complete_pickup(INTEGER, INTEGER) FROM PUBLIC;
REVOKE ALL ON FUNCTION b_register_inbound(INTEGER, TEXT, INTEGER, INTEGER, TEXT, TEXT, TEXT, INTEGER) FROM PUBLIC;
REVOKE ALL ON FUNCTION audit_row_hash(public.security_audit_log) FROM PUBLIC;
REVOKE ALL ON FUNCTION verify_audit_chain() FROM PUBLIC;
REVOKE ALL ON FUNCTION maintain_audit_chain() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION b_complete_pickup(INTEGER, INTEGER),
    b_register_inbound(INTEGER, TEXT, INTEGER, INTEGER, TEXT, TEXT, TEXT, INTEGER),
    audit_row_hash(public.security_audit_log), maintain_audit_chain() TO app_staff;

ALTER TABLE parcel ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS parcel_owner_policy ON parcel;
CREATE POLICY parcel_owner_policy ON parcel FOR SELECT TO app_customer
    USING (customer_id = nullif(current_setting('app.current_customer_id', TRUE), '')::INTEGER);
DROP POLICY IF EXISTS parcel_staff_policy ON parcel;
CREATE POLICY parcel_staff_policy ON parcel FOR ALL TO app_staff USING (TRUE) WITH CHECK (TRUE);
COMMIT;
