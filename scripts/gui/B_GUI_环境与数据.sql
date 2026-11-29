-- 用途：用户手动截图查询；依赖：00—60；顺序：初始化后；作者：B。
-- B 数据库验收：仅查询，供 DBeaver 界面取证。

SELECT
    '数据库版本' AS check_item,
    current_setting('server_version') AS actual_value
UNION ALL
SELECT
    '当前数据库',
    current_database()
UNION ALL
SELECT
    '业务及安全表数量',
    COUNT(*)::TEXT
FROM pg_catalog.pg_tables
WHERE schemaname = 'public'
UNION ALL
SELECT
    '包裹总量',
    SUM(inbound_count)::TEXT
FROM company_parcel_statistics_view
UNION ALL
SELECT
    '待取包裹',
    SUM(waiting_count)::TEXT
FROM company_parcel_statistics_view
UNION ALL
SELECT
    '已取包裹',
    SUM(picked_up_count)::TEXT
FROM company_parcel_statistics_view
UNION ALL
SELECT
    '退回包裹',
    SUM(returned_count)::TEXT
FROM company_parcel_statistics_view;
