-- 用途：双会话分步实验；依赖：00—60；顺序：初始化后按各步骤；作者：B。
-- X-A 会话 1；作者 B。仅在专用验证库操作；按步骤选中执行，不要整页一次运行。
DO $$ BEGIN IF current_database() NOT LIKE 'campus_parcel_b_verify_%'
    THEN RAISE EXCEPTION 'Use a dedicated B validation database'; END IF; END $$;

-- 步骤 1：执行以下两句，保持事务不提交。
BEGIN;

SELECT b_complete_pickup(30, 1);

-- 步骤 3：会话 2 已发起请求且等待后，再单独执行。

COMMIT;

-- 步骤 5：核对最终仅一次成功取件。

SELECT
    p.parcel_id,
    p.status,
    COUNT(pr.pickup_id) AS pickup_count
FROM parcel AS p
LEFT JOIN pickup_record AS pr ON pr.parcel_id = p.parcel_id
WHERE p.parcel_id = 30
GROUP BY
    p.parcel_id,
    p.status;
