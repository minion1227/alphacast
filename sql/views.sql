-- Analytical views over the warehouse (portable: SQLite >= 3.25, PostgreSQL, MySQL 8).
-- Created by `alphacast build`; consumed by BI tools (Tableau / Power BI) and the API.

-- Daily KPIs with rolling windows computed in SQL.
CREATE VIEW v_daily_kpis AS
SELECT
    date,
    close                                             AS price_tao,
    tao_usd,
    close * tao_usd                                   AS price_usd,
    tao_in                                            AS pool_tao,
    volume_tao,
    tao_emission_day,
    net_tao_flow,
    AVG(close)        OVER (ORDER BY date ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)  AS price_ma_7,
    AVG(close)        OVER (ORDER BY date ROWS BETWEEN 29 PRECEDING AND CURRENT ROW) AS price_ma_30,
    SUM(net_tao_flow) OVER (ORDER BY date ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)  AS net_flow_7d,
    SUM(volume_tao)   OVER (ORDER BY date ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)  AS volume_7d,
    MAX(close)        OVER (ORDER BY date ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS ath_to_date,
    net_rank,
    net_gate_value
FROM silver_daily;

-- Monthly summary (OHLC per month).
CREATE VIEW v_monthly_summary AS
SELECT
    SUBSTR(CAST(date AS CHAR(10)), 1, 7) AS month,
    MIN(low)          AS low,
    MAX(high)         AS high,
    AVG(close)        AS avg_close,
    SUM(volume_tao)   AS volume_tao,
    SUM(net_tao_flow) AS net_tao_flow,
    SUM(tao_emission_day) AS tao_emitted,
    COUNT(*)          AS days
FROM silver_daily
GROUP BY SUBSTR(CAST(date AS CHAR(10)), 1, 7);

-- Point-forecast leaderboard: regressors only, best RMSE per horizon first. Direction classifiers have
-- no RMSE (NULL), and NULLs sort first in SQLite, so they are kept out rather than ranked.
CREATE VIEW v_model_leaderboard AS
SELECT
    horizon,
    model,
    rmse,
    mae,
    r2_oos_vs_rw,
    directional_accuracy,
    dm_pvalue_vs_rw,
    RANK() OVER (PARTITION BY horizon ORDER BY rmse) AS rmse_rank
FROM gold_model_metrics
WHERE kind = 'regressor' AND rmse IS NOT NULL;

-- Direction-classifier leaderboard: ranked by Brier score (lower is better); compare with climatology.
CREATE VIEW v_classifier_leaderboard AS
SELECT
    horizon,
    model,
    brier,
    brier_climatology,
    roc_auc,
    directional_accuracy,
    RANK() OVER (PARTITION BY horizon ORDER BY brier) AS brier_rank
FROM gold_model_metrics
WHERE kind = 'classifier' AND brier IS NOT NULL;

-- Latest forecast per horizon with interval bounds in price space.
CREATE VIEW v_latest_forecast AS
SELECT f.*
FROM gold_forecasts f
JOIN (SELECT horizon, MAX(asof_date) AS asof_date FROM gold_forecasts GROUP BY horizon) m
  ON f.horizon = m.horizon AND f.asof_date = m.asof_date;
