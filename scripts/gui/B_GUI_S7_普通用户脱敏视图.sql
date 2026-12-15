-- 用途：B 本人手工截图 S7；依赖：00—60；顺序：初始化后；作者：B。
-- S7 脱敏视图，仅显示当前用户的部分结果
BEGIN;
SET LOCAL ROLE app_customer;
SET LOCAL app.current_customer_id = '1';
SELECT
    customer_id,
    masked_tracking_no,
    masked_phone,
    status
FROM customer_parcel_masked_view
ORDER BY parcel_id LIMIT 5;
ROLLBACK;
