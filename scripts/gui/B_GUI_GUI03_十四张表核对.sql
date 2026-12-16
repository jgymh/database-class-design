-- 用途：B 本人手工截图表清单；依赖：00—60；顺序：初始化后；作者：B。
-- 读取 public 模式的实际表名，两列显示，每行两张表。
WITH numbered AS (
    SELECT
        tablename,
        ROW_NUMBER() OVER (ORDER BY tablename) AS rn,
        COUNT(*) OVER () AS total_tables
    FROM pg_catalog.pg_tables
    WHERE schemaname = 'public'
)
SELECT
    (rn + 1) / 2 AS row_no,
    MAX(tablename) FILTER (WHERE rn % 2 = 1) AS table_left,
    MAX(tablename) FILTER (WHERE rn % 2 = 0) AS table_right,
    MAX(total_tables) AS total_tables
FROM numbered
GROUP BY (rn + 1) / 2
ORDER BY row_no;
