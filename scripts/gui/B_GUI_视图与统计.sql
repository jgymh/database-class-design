-- 用途：用户手动截图查询；依赖：00—60；顺序：初始化后；作者：B。
-- B 业务视图验收：包括没有包裹业务的公司。

SELECT
    company_id,
    company_name,
    inbound_count,
    waiting_count,
    picked_up_count,
    returned_count,
    overdue_count
FROM company_parcel_statistics_view
ORDER BY company_id;
