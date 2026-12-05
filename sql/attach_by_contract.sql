-- Add-ons per internet customer and churn, by contract type.
-- Uses a window function to rank segments by churn rate within each contract.
WITH addon_counts AS (
    SELECT
        customerID,
        Contract,
        Churn,
          (OnlineSecurity   = 'Yes') + (OnlineBackup    = 'Yes')
        + (DeviceProtection = 'Yes') + (TechSupport     = 'Yes')
        + (StreamingTV      = 'Yes') + (StreamingMovies = 'Yes') AS n_addons
    FROM customers
    WHERE InternetService <> 'No'
),
seg AS (
    SELECT
        Contract,
        CASE WHEN n_addons = 0 THEN '0'
             WHEN n_addons <= 2 THEN '1-2'
             ELSE '3+' END                                   AS addon_band,
        COUNT(*)                                             AS customers,
        ROUND(AVG(Churn = 'Yes'), 4)                         AS churn_rate
    FROM addon_counts
    GROUP BY 1, 2
)
SELECT
    *,
    RANK() OVER (PARTITION BY Contract ORDER BY churn_rate DESC) AS churn_rank_in_contract
FROM seg
ORDER BY Contract, addon_band;
