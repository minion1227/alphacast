# Forecasting methodology

## Data

Hourly samples of the subnet pool read from a Bittensor archive node (price, TAO and alpha reserves,
cumulative volume, per-block emissions, moving price), a daily snapshot of every subnet's moving price
(emission share, rank, emission-gate value), and hourly TAO/USD candles.

Timing convention. Pool snapshots are taken every 1,200 blocks (about 4 hours). The daily bar labelled
day D is the last pool snapshot on UTC day D, at about 21:10 UTC; a 4-hour bar is the snapshot itself.
Every forecast records three times: the last observation (the snapshot and block it is built on), the
issue time (when it was written; the daily job runs at 00:23 UTC), and the target observation (the
snapshot that settles it, 7,200 blocks per day ahead or 1,200 blocks per 4-hour step). The issue time
always lies between the two.

## Targets

Forward log returns of the daily close over 1, 3 and 7 days. Forecasting returns instead of price levels
keeps the target stationary; price forecasts are close * exp(predicted return).

## Base models

- random_walk: predicts zero return (tomorrow equals today). This is the benchmark every model must beat.
- drift: trailing 90-day average return.
- arma: ARMA(1,1) on daily log returns (statsmodels).
- ridge: regularised linear regression on all features (scikit-learn).
- random_forest: bagged decision trees (scikit-learn).
- xgboost: gradient-boosted trees (XGBoost).
- lstm_torch: a small LSTM over 20-day feature windows (PyTorch).
- gru_keras: a small GRU over 20-day feature windows (TensorFlow/Keras).
- logit_direction and xgb_direction: classifiers for the probability that the price goes up.

## Validation

Expanding-window walk-forward validation with 30-day test folds and a target embargo: training rows
must have their h-day target fully realised before the first test day, so no future data leaks in.

## Stacking

The stack_nnls meta-model combines base-model out-of-fold predictions with non-negative least squares.
Weights for each fold are fitted only on earlier folds (nested walk-forward). Because the random walk
predicts zero, weights summing to less than one shrink the forecast toward "no change", a sensible
default when the signal is weak. ensemble_mean (simple average) is reported as a second benchmark.

## Uncertainty

80% and 95% prediction intervals come from split-conformal quantiles of the stack's last 120 out-of-sample
residuals. Interval coverage is checked with a rolling, look-ahead-free calibration. A GARCH(1,1)
Student-t model gives a parametric volatility forecast for comparison.

## Metrics

RMSE and MAE on log returns, out-of-sample R2 versus the random walk (positive means the model beats it),
directional accuracy with a one-sided binomial test, and the Diebold-Mariano test (Newey-West variance)
against the random walk. Direction classifiers report ROC-AUC and Brier score versus climatology.
Results are also broken down by protocol regime.

## Honest expectations

Crypto returns are close to unpredictable at daily horizons. A small but statistically significant
edge over the random walk, or simply well-calibrated intervals, is a good outcome. Any model claiming
large accuracy gains should be treated as overfit until proven otherwise.

## Miner sell-timing backtest

Miners receive alpha every day and choose when to sell it. The backtest compares selling daily, selling
weekly, holding to the end, two model-guided rules (hold while the 7-day stack forecast is positive, or
while the combined distribution's 7-day P(up) is above 50%, for up to 14 days) and a seven-day sign
oracle that holds with hindsight while the realised 7-day return is positive. A decision uses the
forecast built on day D's close; the sale executes at the first pool snapshot after it (about 4 hours
later) against that snapshot's reserves, with constant-product price impact.

Result (2025-09-11 to 2026-12-01, 500 alpha a day): sell weekly +0.1% vs selling daily, distribution-guided
-0.2%, point-guided -2.3%, hold until the end -26.2%, seven-day sign oracle +8.1%. Across 12 start dates
and variations in proportional fees (0-1%), issuance (50-5,000 alpha a day) and execution delay (0-6
snapshots), neither model-guided rule beat daily selling by more than 0.03%, while daily and weekly selling
were a tie (weekly ranged from -1.6% to +2.6%). A proportional fee does not change the ranking; a fixed
cost per sale favours selling less often. Scoped conclusion: in this SN61 replay, no forecast-guided rule
earned more TAO than selling on a fixed schedule; daily, weekly and distribution-guided selling finished
within 0.2% of each other, while the point-guided rule lost 2.3% and holding lost 26%.

## Distribution forecasts (headline since v0.2)
Point forecasts of SN61 alpha cannot beat the random walk, but the *spread* of
future prices is forecastable: volatility clusters, crashes are asymmetric and
flow shocks widen the range. The headline forecast is therefore a full
distribution (21 quantiles of the h-step log return, days 1-7, plus 4h/12h/24h
bars), scored with the CRPS (continuous ranked probability score), which
rewards calibrated *and* narrow ranges and equals absolute error for a point
forecast.

Distribution models:
- rw_historical: random walk with the empirical spread of h-step returns realised over the trailing
  365 calendar days, re-estimated at every forecast origin (baseline).
- rw_ewma: random walk whose spread is scaled by EWMA volatility (half-life 11.2 days) over the same
  window, also re-estimated at every origin (baseline). Window lengths are set in calendar days, so the
  4-hour grid uses six times as many bars as the daily grid.
- garch_fhs: GJR-GARCH(1,1) with Student-t errors and filtered historical
  simulation - today's conditional volatility times the empirical distribution
  of volatility-standardised h-step returns. Captures volatility clustering and
  the leverage effect (falls raise volatility more than rises).
- qr_har: L1 linear quantile regression on HAR volatility (1/7/30-day) and flow features.
- lgbm_quantile: LightGBM gradient-boosted quantile trees on all features.
- chronos3_mini / chronos3_small / chronos3_mini_cov: Amazon Chronos-3,
  pretrained time-series transformers used zero-shot (never trained on SN61);
  the _cov variant also reads past net TAO flow, turnover, TAO/USD return and
  the emission-gate value as covariates.

Combination: weights on the simplex minimising CRPS on past out-of-fold
forecasts (nested walk-forward with embargo). The published forecast is this
plain combination (combo_crps). A two-parameter recalibration on top of it
(spread scale and median shift fitted by CRPS on the last year of errors,
combo_recal) was tested and rejected: it scored worse at every horizon.

Results (walk-forward, Sep 2025 - Dec 2026, leak-free), skill against the
stronger of the two baselines at each horizon, with 95% block-bootstrap
intervals: on the 4-hour grid +2.9% at 4h [+2.0, +3.9], +1.9% at 12h
[+0.8, +3.0] and +1.6% at 24h [-0.0, +3.0]; on the daily grid +1.0% at 1 day
[-0.4, +2.4], +0.9% at 2 days, +1.2% at 3 days and -0.4% at 7 days, every daily
interval including zero. The 4-hour evidence (about 2,830 origins per horizon)
leads; the daily results (about 450 origins) are exploratory. Against the
earlier fixed one-year baseline the daily gains had looked significant (1 day
+2.3%, p=0.009); the EWMA volatility baseline is what removes them.
Its 80% ranges held 76-81% of the time and its 95% ranges 93-96.5%, while
the baselines' 80% ranges held only 71-77%.
Its median has no point skill (R^2 vs random walk <= 0 everywhere) and
direction accuracy stays near 50%: the gain is in better-shaped, better-
calibrated ranges, not in predicting direction. In the combination the random
walk keeps the largest weight at longer horizons; Chronos-3 with flow
covariates is the second-largest contributor.
Significance uses a two-sided Diebold-Mariano test on CRPS differences with
Newey-West lags max(h-1, 4(n/100)^(2/9)), Holm-adjusted across a model's
horizons; intervals come from a circular block bootstrap of the paired CRPS
differences (block = max(h, 7 days), 2,000 resamples).

Worked example (1-day horizon). Observation: block 9,680,000 (2026-12-08
21:10:12 UTC), SubnetTAO 9,009.05 TAO and SubnetAlphaIn 2,100,428.77 alpha, so
the price is 0.0042891 TAO. Forecast: median 0.004288, 80% range
0.004129-0.004497. Target: block 9,687,200 (2026-12-09 21:10:12 UTC), 8,974.04
TAO and 2,110,513.77 alpha, price 0.0042521 (log return -0.87%), inside the 80%
range. CRPS: combination 0.0080, EWMA baseline 0.0093, historical 0.0102.

## Flows: contemporaneous mechanics vs forecasting
Monthly net TAO flow and the monthly return have a Spearman correlation of
0.93, but both are measured over the same month: in a constant-product pool,
TAO flowing in is the price rising. That is mechanics, not forecasting skill.
A lagged, out-of-sample ablation refits models with and without flow inputs on
the same folds. Quantile regression gets worse with flows on the daily grid
(-2.0% at 1 day to -7.0% at 7 days, CRPS) and is unchanged on the 4-hour grid.
Chronos-3 mini with past covariates (flow, turnover, TAO/USD, emission gate)
gains nothing at 1-4 days, +2.4-2.7% at 5-7 days (p about 0.08), and +4.1% at
24h on the 4-hour grid (p<0.001). Lagged covariates therefore help a little,
mainly in a non-linear model at the 24-hour horizon.

## Prospective track record
From 2026-12-10 the forecast spec is frozen (v2-2026-12-10). Each daily run
appends its forecasts and both baselines' forecasts to ledger/issued.csv,
which is never edited, and scores matured forecasts in ledger/outcomes.csv.
The dashboard's Track record page reports issued, scored and missed runs,
coverage, width and skill, and flags horizons with fewer than 30 scored
forecasts as too few to judge.

## Pitfall found: GARCH filter initialisation leaked the test fold
The GJR-GARCH filter started its variance recursion from the variance of the
whole series, including prices after the forecast origin. It now starts from
the estimation window's variance, and a test rewrites every price after an
origin to check that no model's forecast at that origin moves.

## Pitfall found: Chronos cross-learning leaks the future in backtests
Chronos-2 and Chronos-3 forecast all series in a batch *jointly* by default
(`cross_learning=True`). A rolling backtest that batches many forecast origins
of the same series therefore lets the context ending at day t+1 inform the
forecast made at day t. In this project's first backtest that leak made
Chronos-3 look near-perfect (1-day R^2 about 0.9, 90% direction accuracy). With
`cross_learning=False` each origin is forecast on its own, batched and single
forecasts become identical, and the honest 1-day R^2 of the Chronos median is
negative, like every other point forecast. A regression test
(test_chronos_forecasts_do_not_depend_on_batch) guards this.
