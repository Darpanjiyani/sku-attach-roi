-- Attach rate and churn by add-on SKU.
-- One row per add-on. "Eligible" = customers who have the base service
-- the add-on needs (internet for the six internet add-ons, phone for MultipleLines).
WITH long AS (
    SELECT 'MultipleLines'    AS sku, MultipleLines    AS v, Churn FROM customers UNION ALL
    SELECT 'OnlineSecurity',          OnlineSecurity,          Churn FROM customers UNION ALL
    SELECT 'OnlineBackup',            OnlineBackup,            Churn FROM customers UNION ALL
    SELECT 'DeviceProtection',        DeviceProtection,        Churn FROM customers UNION ALL
    SELECT 'TechSupport',             TechSupport,             Churn FROM customers UNION ALL
    SELECT 'StreamingTV',             StreamingTV,             Churn FROM customers UNION ALL
    SELECT 'StreamingMovies',         StreamingMovies,         Churn FROM customers
)
SELECT
    sku,
    SUM(v IN ('Yes', 'No'))                                         AS eligible,
    SUM(v = 'Yes')                                                  AS attached,
    ROUND(1.0 * SUM(v = 'Yes') / SUM(v IN ('Yes', 'No')), 4)        AS attach_rate,
    ROUND(1.0 * SUM(v = 'Yes' AND Churn = 'Yes') / SUM(v = 'Yes'), 4) AS churn_if_attached,
    ROUND(1.0 * SUM(v = 'No'  AND Churn = 'Yes') / SUM(v = 'No'), 4)  AS churn_if_not
FROM long
GROUP BY sku
ORDER BY attach_rate DESC;
