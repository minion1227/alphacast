# Tableau / Power BI

The pipeline publishes a small star schema two ways. Pick whichever suits your tool.

## Option A - live connection to PostgreSQL (recommended)

Run the stack with `docker compose up -d postgres` and set
`DATABASE_URL=postgresql+psycopg://alphacast:alphacast@localhost:5432/alphacast`.
After `alphacast pipeline`, connect Tableau (PostgreSQL connector) or Power BI
(Get Data -> PostgreSQL database, server `localhost`, database `alphacast`) and use:

| Object | Grain | Use it for |
|---|---|---|
| `v_daily_kpis` | day | price (TAO and USD), 7/30-day MAs, 7-day net flow & volume, ATH-to-date, rank, gate value |
| `v_monthly_summary` | month | monthly OHLC, volume, flows, TAO emitted |
| `v_model_leaderboard` | horizon x regressor | RMSE / MAE / OOS R² / directional accuracy / DM p-value, RMSE rank per horizon (regressors only) |
| `v_classifier_leaderboard` | horizon x classifier | Brier (vs climatology) / ROC-AUC / directional accuracy, Brier rank per horizon |
| `v_latest_forecast` | horizon | point forecast with 80% / 95% bounds and P(up) |
| `gold_features` | day | every model feature and target, for ad-hoc exploration |
| `gold_regime_metrics` | horizon x regime x model | does skill survive protocol changes? |

## Option B - file extracts

`alphacast export bi` writes CSV + Parquet to `data/bi/`:
`fact_daily_market`, `fact_features`, `fact_model_metrics`, `fact_forecasts`,
`fact_backtest_predictions`, `dim_regime`.

Relationships: every `fact_*` table joins on `date`; `fact_backtest_predictions`
and `fact_model_metrics` join on `(horizon, model)`; `dim_regime` relates through
`date` ranges (use a calculated "regime" column, or the `regime` field already
present in `fact_features`).

## Suggested dashboard

1. **KPI row:** last close, 7-day forecast with its 80% interval, P(up), current rank.
2. **Price line** (log scale) with regime reference lines from `dim_regime`.
3. **Net flow bars** coloured by sign (staking vs unstaking).
4. **Leaderboard:** bars of `r2_oos_vs_rw` per model, one small multiple per horizon.
5. **Predicted vs actual** from `fact_backtest_predictions`, filtered to `stack_nnls`.
