# Forecasting methodology

## Data

Hourly samples of the subnet pool read from a Bittensor archive node (price, TAO and alpha reserves,
cumulative volume, per-block emissions, moving price), a daily snapshot of every subnet's moving price
(emission share, rank, emission-gate value), and hourly TAO/USD candles. Everything is aggregated to
daily bars at 00:00 UTC.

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
weekly, holding to the end, a model-guided rule (hold while the 7-day stack forecast is positive, for up
to 14 days) and an oracle upper bound. Sales are executed against the pool with price impact.

## Distribution forecasts (headline since v0.2)
Point forecasts of SN61 alpha cannot beat the random walk, but the *spread* of
future prices is forecastable: volatility clusters, crashes are asymmetric and
flow shocks widen the range. The headline forecast is therefore a full
distribution (21 quantiles of the h-step log return, days 1-7, plus 4h/12h/24h
bars), scored with the CRPS (continuous ranked probability score), which
rewards calibrated *and* narrow ranges and equals absolute error for a point
forecast.

Distribution models:
- rw_historical: random walk with the trailing year's spread of h-step returns (baseline).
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

Results (walk-forward, Sep 2025 - Dec 2026, leak-free): the combination beats
the random-walk baseline on CRPS by 2.3% at 1 day (DM p=0.009), 2.3% at 2 days
(p=0.045), 2.1% at 3 days (p=0.12, not significant) and about 0 at 5-7 days;
on the 4-hour grid by 3.1% at 4h, 2.3% at 12h and 2.0% at 24h (all p<=0.01).
Its 80% ranges held 75-81% of the time and its 95% ranges 93-96.5%.
Its median has no point skill (R^2 vs random walk <= 0 everywhere) and
direction accuracy stays near 50%: the gain is in better-shaped, better-
calibrated ranges, not in predicting direction. In the combination the random
walk keeps the largest weight at longer horizons; Chronos-3 with flow
covariates is the second-largest contributor.
Significance against the baseline uses a Diebold-Mariano test on CRPS
differences with a Newey-West variance.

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
