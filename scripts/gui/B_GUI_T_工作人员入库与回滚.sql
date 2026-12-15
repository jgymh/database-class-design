-- 用途：B 本人手工截图入库事务；依赖：00—60；顺序：初始化后；作者：B。
-- 工作人员入库，核对状态及事件，回滚后检查有无残留
BEGIN;
SET LOCAL ROLE app_staff;
SELECT b_register_inbound(1,'TEST-GUI-STAFF',1,3,'32',
    REPEAT('e',64),'rollback-only probe',1);
SELECT
    CURRENT_USER,
    p.tracking_no,
    p.status,
    e.event_type
FROM parcel AS p JOIN parcel_event AS e USING (parcel_id)
WHERE p.tracking_no='TEST-GUI-STAFF';
ROLLBACK;
SELECT COUNT(*) AS residual_rows FROM parcel WHERE tracking_no='TEST-GUI-STAFF';
