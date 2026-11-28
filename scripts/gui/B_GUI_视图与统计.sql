-- B 业务视图验收：包括没有包裹业务的公司。
SELECT company_id, company_name, inbound_count, waiting_count,
    picked_up_count, returned_count, overdue_count
FROM company_parcel_statistics_view
ORDER BY company_id;
