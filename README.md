# alphacast: forecasting Bittensor subnet alpha prices

**Stacked-ensemble forecasts for a dTAO subnet token (default: SN61 RedTeam), built from raw on-chain pool
state, evaluated with leakage-free walk-forward backtests, and served through an API, a dashboard and an
LLM analyst.**

**Live dashboard: [minion1227.github.io/alphacast](https://minion1227.github.io/alphacast/)** (GitHub Pages; light and dark mode follow
your system setting). A Streamlit version also runs at [alphacast.streamlit.app](https://alphacast.streamlit.app/).

[![alphacast dashboard: 7-day outlook](docs/img/dashboard.png)](https://minion1227.github.io/alphacast/)

[![alphacast dashboard: model accuracy](docs/img/dashboard_accuracy.png)](https://minion1227.github.io/alphacast/#/accuracy)

[![alphacast dashboard: replay a forecast](docs/img/dashboard_replay.png)](https://minion1227.github.io/alphacast/#/replay)

> Research project. Crypto returns are close to unpredictable; nothing here is financial advice.
> The point is to measure honestly how much signal there is and to quantify the uncertainty.

<!-- RESULTS:START -->
![SN61 alpha price](docs/img/price.png)

## Results (SN61, data to 2026-12-09)

665 daily bars, built from 3,977 four-hourly on-chain snapshots and the daily all-subnet snapshots.
Out-of-sample period: **2025-09-11 to 2026-12-08** (about 450 daily and 2,830 four-hourly forecasts per horizon,
16 walk-forward folds). The point-forecast stack in section 1 was last refit on data to 2026-12-08.

### 1. Nothing beats the random walk, and the stack knows it

| Horizon | Random walk RMSE | Best model (OOS R² vs RW) | **Stack** (OOS R²) | XGBoost | LSTM |
|---|---|---|---|---|---|
| 1 day | 0.0639 | ARMA −0.012 | **−0.044** | −0.202 | −0.061 |
| 3 days | 0.1122 | ARMA −0.012 | **−0.082** | −0.387 | −0.091 |
| 7 days | 0.1691 | ARMA −0.033 | **−0.044** | −0.488 | −0.112 |

No learner (statistical, tree-based or deep) has a positive out-of-sample R² against "tomorrow = today",
and no Diebold-Mariano test is significant (every p > 0.8). The direction classifiers score ROC-AUC 0.46-0.53
with Brier scores worse than climatology. This is the expected result for a thinly traded token whose
emission rules changed four times in 22 months, and it is reported as it is rather than tuned away.

What the system *does* get right is **knowing when it doesn't know**. The NNLS stack learns near-zero
weights: about 0.12 in total at 1 day, and **exactly zero at 7 days, so the 7-day forecast is the random
walk**. Its RMSE is only 2-4% above the random walk's, while individual learners are up to 22% (XGBoost) and 58% (Ridge) worse.

![Stack weights](docs/img/stack_weights.png)

### 2. What *is* forecastable: the range of outcomes (headline forecast)

The direction of SN61 alpha can't be predicted, but the *shape of the distribution* of its next move can:
volatility clusters, falls are sharper than rises, and flow shocks widen the range. The headline forecast
is therefore a full distribution (21 quantiles, days 1-7 and 4h/12h/24h). It comes from a CRPS-weighted
combination of two random-walk baselines, GJR-GARCH filtered historical simulation, quantile regression,
LightGBM quantile boosting and **zero-shot Amazon Chronos-3** (mini and small, plus a variant that reads
net TAO flow, turnover, TAO/USD and the emission gate as covariates).

It is scored with CRPS (the standard score for probabilistic forecasts) against **the stronger of two
baselines at each horizon**. Both are random walks that re-estimate their spread at every forecast origin
from returns realised by then, over the trailing 365 calendar days: one uses the empirical spread of past
h-step returns, the other scales it by EWMA volatility (half-life 11.2 days). Every model, baseline and
combination sees the same information cutoff. The evidence leads with the 4-hour grid, which has six
times as many forecast origins:

| Horizon | Origins | Stronger baseline | **CRPS skill** [95% block-bootstrap CI] | vs historical spread | DM p, two-sided (Holm) | 80% range held | 95% range held |
|---|---|---|---|---|---|---|---|
| 4 hours | 2,836 | EWMA | **+2.9%** [+2.0, +3.9] | +4.3% | <0.001 (<0.001) | 78.8% | 95.0% |
| 12 hours | 2,834 | EWMA | **+1.9%** [+0.8, +3.0] | +3.1% | <0.001 (0.002) | 78.9% | 95.4% |
| 24 hours | 2,831 | EWMA | +1.6% [−0.0, +3.0] | +2.6% | 0.022 (0.17) | 79.9% | 95.4% |
| 1 day | 454 | EWMA | +1.0% [−0.4, +2.4] | +2.0% | 0.15 (1) | 78.2% | 96.3% |
| 2 days | 453 | EWMA | +0.9% [−1.2, +2.7] | +1.7% | 0.40 (1) | 80.8% | 96.5% |
| 3 days | 452 | EWMA | +1.2% [−2.1, +4.1] | +1.4% | 0.43 (1) | 79.7% | 96.2% |
| 7 days | 448 | historical | −0.4% [−3.6, +2.7] | −0.4% | 0.78 (1) | 76.8% | 92.6% |

How to read it:
- **The 4h and 12h gains hold up.** Their 95% intervals exclude zero, and they survive a Holm correction
  across all ten horizons.
- **The daily results are exploratory.** Against the fixed one-year baseline used before, the combination
  looked significant out to two days (1 day +2.3%, p 0.009; 2 days +2.3%, p 0.045). Against the EWMA
  baseline, every daily interval includes zero. About 450 daily origins are too few to separate a 1%
  skill from noise.
- **The ranges are honestly calibrated.** The combination's 80% ranges held 76-81% of the time. The
  baselines' 80% ranges held 71-77%, and their 95% ranges 91-94%.
- **The median has no point skill** (R² vs the random walk ≤ 0 at every horizon). The gain is in
  better-shaped ranges, not in calling direction.
- **No single model wins**; only the combination does. A two-parameter recalibration layered on top was
  rejected because it scored worse at every horizon.

**Method.** Intervals come from a circular block bootstrap of the paired CRPS differences (block = the
larger of the horizon and 7 days, 2,000 resamples). p-values come from a two-sided Diebold-Mariano test
with Newey-West lags of max(h−1, 4(n/100)^(2/9)).

Latest forecast, built on the pool snapshot of the 2026-12-09 close (block 9,687,200 at 21:10 UTC):
**7-day median τ0.00420, 80% range τ0.00371-τ0.00506, 95% range τ0.00300-τ0.00587, P(up) 45%,
P(fall > 10%) 16%.** Probabilities whose threshold lies beyond the outermost quantile are shown as bounds
(for example "<2.5%"), never as 0%.

![Distribution forecast](docs/img/fan.png)
![CRPS skill, 4-hour grid](docs/img/skill_4h.png)
![CRPS skill, daily](docs/img/skill_1d.png)

### 3. Flows move with the price; lagged flows add little

Monthly net TAO flow and the monthly return have a Spearman correlation of **0.93**. Both are measured
over the same month, so this is market mechanics, not a forecast: in a constant-product pool, TAO flowing
in *is* the price rising. August 2026 shows it. +4,170 TAO of inflows lifted SN61 from rank #60 to **#28**,
across the spec-440 emission-gate bar at #32. The gate value jumped from 0.16 to 0.66 and the price
doubled. Then −5,200 TAO of outflows in October-November reversed all of it.

The forecasting question is whether flows *known at the origin* improve the next forecast. An ablation
refits the same models on the same folds with and without them (gain = 1 − CRPS with / CRPS without;
`artifacts/flow_ablation.json`):

| Model | Daily grid | 4-hour grid |
|---|---|---|
| Quantile regression ± five flow features | **worse**: −2.0% (1 day), −2.4% (3 days), −7.0% (7 days), all p < 0.01 | no effect: +0.1% to −0.4%, every CI includes 0 |
| Chronos-3 mini ± past covariates (flow, turnover, TAO/USD, gate) | no effect at 1-4 days; +2.4-2.7% at 5-7 days (p 0.07-0.09) | +1.4% at 12h (p 0.02), **+4.1% at 24h** [+2.1, +6.4], p < 0.001 |

So lagged covariates carry some information about the next day's spread on the 4-hour grid, in a model
that can use them non-linearly. In a linear quantile model they mostly add noise. The Chronos covariates
bundle flows with TAO/USD and the emission gate, so this result does not isolate flows.

![Rank vs gate](docs/img/rank.png)

### 4. For a miner: sell on a schedule; no forecast-guided rule beat it in this replay

The replay covers 447 days (2025-09-11 to 2026-12-01) with 500 alpha of emissions a day. Each decision
uses only the forecast built on day D's close (the 21:10 UTC pool snapshot). The sale executes at the
**next** pool snapshot, about 4 hours later, against that snapshot's reserves with constant-product price
impact.

| Rule | TAO received vs selling daily | Sales |
|---|---|---|
| sell weekly | +0.1% | 64 |
| model-guided, distribution (hold while the combined forecast's 7-day P(up) > 50%, max 14 days) | −0.2% | 324 |
| model-guided, point (hold while the 7-day stack forecast > 0, max 14 days) | −2.3% | 226 |
| hold until the end | −26.2% | 1 |
| *seven-day sign oracle* (hindsight: holds while the realised 7-day return is positive) | +8.1% | 240 |

**Robustness.** The replay was rerun from 12 start dates 30 days apart, and for the base case with
proportional fees of 0-1%, issuance of 50, 500 and 5,000 alpha a day, and execution 0, 1 or 6 snapshots
after the signal:
- **Neither model-guided rule beat daily selling by more than 0.03% in any case** (point rule −1.0% to
  −4.3%; distribution rule −0.7% to +0.03%).
- **Daily and weekly selling are a tie.** Weekly selling was ahead from 5 of 12 start dates, with a
  median of −0.3% and a range of −1.6% to +2.6%. At 5,000 alpha a day it loses 1.6% to price impact.
- **A proportional fee scales every rule equally**, so it does not change the ranking. A fixed cost per
  sale does: the point-guided rule would need daily selling to pay more than 0.12 TAO per sale to catch
  up, while weekly selling (64 sales instead of 447) only gains from fixed costs.
- **Executing at the signal's own snapshot** (delay 0, the optimistic convention used before) gives
  weekly −0.4% and point-guided −1.0%.

The scoped conclusion: **in this SN61 replay, no forecast-guided rule earned more TAO than selling on a
fixed schedule.** The point-guided rule lost 2.3% and holding lost 26%. Daily selling, weekly selling and
the distribution-guided rule finished within 0.2% of each other. This is one subnet over 15 months, not a
general claim about dTAO.

![Selling backtest](docs/img/selling.png)

### 5. When a forecast was available: timing convention and a worked example

Every forecast carries three times: the **last observation** (the pool snapshot it is built on), the
**issue time** (when the forecast was written), and the **target observation** (the snapshot that
settles it). The daily bar labelled D is the last pool snapshot on UTC day D. Snapshots are every 1,200
blocks (about 4 hours), and the day's last one is at about 21:10 UTC. An h-day forecast is settled by the
snapshot 7,200·h blocks later. The daily job runs at 00:23 UTC, so a forecast is always issued after its
last observation and before its target; the workflow fails if not.

Worked example (a real out-of-sample origin, 1-day horizon):

1. **Observation.** Block 9,680,000 (2026-12-08 21:10:12 UTC) has `SubnetTAO` 9,009.05 TAO and
   `SubnetAlphaIn` 2,100,428.77 α, so the price is τ0.0042891. The models only see data up to this block.
2. **Forecast.** Median τ0.004288, 80% range τ0.004129-τ0.004497, 95% range τ0.003931-τ0.004904.
3. **Target.** Block 9,687,200 (2026-12-09 21:10:12 UTC) has 8,974.04 TAO and 2,110,513.77 α, so the
   price is τ0.0042521, a log return of −0.87%. It lands inside the 80% range.
4. **Score.** CRPS in log-return units: combination 0.0080, EWMA baseline 0.0093, historical baseline
   0.0102. One day proves nothing; the table above averages over every origin.

### 6. Prospective track record

The backtest above is retrospective. From 2026-12-10 the forecast spec is frozen (`v2-2026-12-10`). Each
daily run appends its forecasts, together with both baselines' forecasts, to `ledger/issued.csv`.
Existing rows are never edited. Once a target snapshot exists, the run scores the forecast in
`ledger/outcomes.csv`: realised price, CRPS against both baselines, whether it landed in the 80% and 95%
ranges, and range width. Missed daily runs are counted too.

The dashboard's **Track record** page and `GET /track-record` show the count, misses, coverage, width and
skill. Until 30 forecasts per horizon have matured, the page marks them as too few to judge. Each scored
forecast can also be replayed on the **Replay a forecast** page, labelled "Published forecast" to keep it apart from
backtest replays.

### 7. Data-quality finding worth knowing if you build on dTAO

On SN61 the swap-v3 `AlphaSqrtPrice` storage **froze at 0.004071 from late June to mid-August 2026**
while the real pool price moved between about 0.004 and 0.009 (daily closes 0.0041 to 0.0087). Every price in this project is therefore taken
from the reserves and verified against the runtime's `swap_currentAlphaPrice` (see "Data" below).

**Backtesting pitfall: Chronos cross-learning leaks the future.** Chronos-2 and Chronos-3 forecast every series
in a batch jointly by default (`cross_learning=True`). In a rolling backtest that batches consecutive
origins of one series, the context ending at day t+1 then informs the forecast for day t. In this project's
first run that made Chronos-3 look near-perfect (1-day R² ≈ 0.9, 90% direction accuracy). With
`cross_learning=False`, batched and single forecasts are identical and Chronos's honest 1-day R² is
negative. `test_chronos_forecasts_do_not_depend_on_batch` guards this.

**Second look-ahead, found while hardening the baselines: GARCH filter initialisation.** The GJR-GARCH
filter started its variance recursion from the variance of the whole series, including the test fold.
It now starts from the estimation window's variance. `test_forecast_at_an_origin_ignores_every_later_price`
rewrites every price after an origin and checks that no model's forecast at that origin moves.

### 8. RAG analyst retrieval quality

On 21 labelled questions with the offline LSA embeddings: recall@1 0.90, recall@3 0.95, MRR 0.92.
The one miss ("what is net TAO flow?") retrieves weekly notes that mention the term, a known weakness of
lexical embeddings that the OpenAI embedding mode is meant to address.

### Verification status

| Component | Status |
|---|---|
| Chain ingestion, features, all 10 point learners (incl. PyTorch and TensorFlow), stacking, all 7 distribution models (incl. Chronos-3 on CPU), backtests, SQLite warehouse and views, BI exports, report, FastAPI, Streamlit, RAG (offline), notebooks | **run end-to-end on real data** |
| Unit and end-to-end tests | 75 passed (synthetic fixtures, no network) |
| PySpark parity test | written; needs Java, so it runs in CI |
| PostgreSQL, MongoDB, Redis, Airflow, Docker, Kubernetes, S3, Snowflake, BigQuery, Databricks, R benchmark, OpenAI generation | code and config written but **not executed** in the reference run (need Docker, accounts or keys) |
| Other subnets | the pipeline runs for any netuid (`NETUID=19 alphacast pipeline`), but **every result above is SN61 only**; no cross-subnet comparison has been run yet |
<!-- RESULTS:END -->

## Why this project

Subnet miners are paid in their subnet's alpha token. Every day they must decide whether to sell their alpha
for TAO now or hold it, and that requires a view on where the alpha price is going and how uncertain that
view is. alphacast answers three questions:

1. **What will the alpha price be in 1, 3 and 7 days?** The answer is a point forecast with calibrated 80% and 95% intervals and P(up).
2. **Does any model actually beat "tomorrow = today"?** Every model is tested out-of-sample against random-walk baselines, with bootstrap intervals and significance tests.
3. **Does the forecast help a miner?** A sell-timing backtest executes sales against the real pool, with price impact.

## Architecture

```mermaid
flowchart LR
  subgraph Sources
    A[Bittensor archive nodes<br/>JSON-RPC storage reads]:::src
    B[TAO/USD candles<br/>Binance public data]:::src
  end
  subgraph Bronze
    P[(Parquet raw)]
    M[(MongoDB raw docs)]
  end
  subgraph "Silver / Gold (SQL warehouse)"
    S[silver_intraday / silver_daily]
    G[gold_features + SQL views]
  end
  subgraph Modelling
    F[pandas features<br/>PySpark / Databricks port]
    W[walk-forward backtest<br/>10 base learners]
    K[NNLS stack + conformal<br/>intervals + GARCH]
  end
  subgraph Serving
    API[FastAPI + Redis cache]
    D[Streamlit / Plotly report]
    R[RAG analyst<br/>LangChain + FAISS + OpenAI]
    BI[Tableau / Power BI<br/>Snowflake / BigQuery / S3]
  end
  A --> P --> S
  B --> P
  P -.-> M
  S --> F --> G --> W --> K
  K --> API & D & R & BI
  classDef src fill:#eef5fd,stroke:#257de0
```

Orchestration: an **Airflow** DAG (`dags/alphacast_daily.py`) or a **Kubernetes CronJob** (`k8s/`) runs the
daily batch. The API is a stateless **Docker** container that reads the latest artifacts, which are synced
through **S3**.

## Data: reading the chain directly

No paid API is needed. `alphacast.ingest` reads Subtensor storage over plain JSON-RPC: it computes
`twox128(pallet) ++ twox128(item) ++ hasher(netuid)` storage keys and decodes the SCALE values itself,
including `U64F64` and `I96F32` fixed-point numbers. That keeps the install light (no `bittensor` SDK, no
Rust toolchain) and makes every number auditable.

| Field | Storage item | Used for |
|---|---|---|
| spot price | `SubnetTAO / SubnetAlphaIn` (= runtime `swap_currentAlphaPrice`) | target |
| pool reserves | `SubnetTAO`, `SubnetAlphaIn`, `SubnetAlphaOut` | liquidity, flows, supply |
| volume | `SubnetVolume` (cumulative) | turnover |
| emissions | `SubnetTaoInEmission`, `SubnetAlphaInEmission`, `SubnetAlphaOutEmission` | TAO injection, sell pressure |
| moving price | `SubnetMovingPrice` (all subnets) | emission share, rank, spec-440 gate value |

The decoded price is checked against the runtime's own `swap_currentAlphaPrice`
(`alphacast check-price`). That check caught a real data trap: on SN61 the swap-v3 `AlphaSqrtPrice`
storage **froze at 0.004071 from late June to mid-August 2026** while the true pool price moved between
about 0.004 and 0.009. A naive "read the sqrt price" decoder would have flattened six weeks of history right
before the September rally. The reserve ratio matches the runtime in every regime (exactly after June
2026, within 0.03% while swap-v3 was active), so it is the price used everywhere. Public archive nodes meter historical reads, so the
ingester spreads them across several endpoints with paced workers, exponential cool-down and resumable
checkpoints.

## Features (49)

* **Price dynamics:** multi-horizon returns and lags, realised and rolling volatility, RSI, MACD, Bollinger z-score, MA ratios, drawdown from ATH, spot vs on-chain moving price
* **Pool and flows:** log TAO reserve, **net TAO flow** (pool TAO change minus emission injection) over 1 and 7 days and as an EMA, turnover, volume z-score, alpha supply growth
* **Emissions:** TAO injected per day, emission yield, zero-emission flag
* **Network / emission gate:** the subnet's moving-price share, its rank among all subnets, and the spec-440 gate value `g(s) = s³/(s³+θ³)` with θ = the 32nd-ranked share
* **Market:** TAO/USD returns and volatility
* **Protocol regimes** (`config/regimes.yaml`): dTAO launch, Taoflow, first halving, price-based shares, emission gate

## Models

| Family | Learner | Stack |
|---|---|---|
| Baseline | random walk, drift | sklearn |
| Cross-check | auto.arima and ETS on identical folds | R `forecast` |
| Statistical | ARMA(1,1) on returns, GARCH(1,1)-t for volatility | statsmodels, arch |
| Machine learning | Ridge, Random Forest, XGBoost | scikit-learn, XGBoost |
| Deep learning | LSTM, GRU on 20-day windows | PyTorch, TensorFlow/Keras |
| Direction | logistic regression, XGBoost classifier, P(up) | scikit-learn, XGBoost |
| **Ensemble** | **NNLS stack** (nested walk-forward), equal-weight mean | SciPy |

**Distribution models** (headline forecast, `alphacast train-prob`), each predicting 21 quantiles of the h-step log return:

| Learner | What it captures | Stack |
|---|---|---|
| `rw_historical` | random walk + empirical spread of h-step returns over the trailing 365 calendar days, re-estimated at every origin (baseline) | NumPy |
| `rw_ewma` | random walk + EWMA volatility (half-life 11.2 days) on the same trailing window (baseline) | NumPy |
| `garch_fhs` | GJR-GARCH(1,1)-t + filtered historical simulation: volatility clustering, crash asymmetry | arch |
| `qr_har` | L1 quantile regression on HAR volatility (1/7/30-day) + flow features | scikit-learn |
| `lgbm_quantile` | gradient-boosted quantile trees on all 49 features | LightGBM |
| `chronos3_mini`, `chronos3_small` | zero-shot pretrained time-series transformers (never trained on SN61) | Chronos-3, PyTorch |
| `chronos3_mini_cov` | Chronos-3 with past covariates: net flow, turnover, TAO/USD, emission gate | Chronos-3 |
| **`combo_crps`** | **simplex weights minimising CRPS on earlier folds (nested, embargoed)** | SciPy |

The same models also run on the 4-hour grid (3,967 bars) at 4h/12h/24h horizons. Chronos forecasts are
cached on disk by origin timestamp, so a daily rerun computes only the new origins.

**Validation:** expanding-window walk-forward with 30-day folds and a target embargo: training rows must
have their h-day target realised before the test fold starts. The stack's weights for each fold are fitted
only on earlier folds. Intervals are split-conformal on recent out-of-sample residuals, and their coverage
is measured without look-ahead.

**Metrics:** RMSE and MAE, OOS R² vs random walk, directional accuracy with a binomial test,
Diebold-Mariano (Newey-West) vs random walk, ROC-AUC and Brier for the direction classifiers, and RMSE per
protocol regime. Distribution forecasts: CRPS skill against the stronger of the two baselines at each
horizon, with a circular block-bootstrap 95% interval and a two-sided Diebold-Mariano test (Holm-adjusted
across horizons). Also per-level calibration error, and coverage, width and Winkler score of the 80% and
95% ranges. A flow ablation (`alphacast ablation-flows`) refits models with and without lagged flow inputs.

## LLM analyst (RAG)

`alphacast ask "What happened to the price in September 2026?"` retrieves from a FAISS index built over:
- hand-written protocol and subnet notes (`knowledge/`)
- the regime catalogue
- auto-generated **weekly market notes**
- the latest model report

It then answers with an OpenAI chat model through LangChain, grounded in the retrieved context. Without
`OPENAI_API_KEY` it falls back to local TF-IDF/LSA embeddings and returns the retrieved passages
(extractive mode), so the whole pipeline also runs offline. Retrieval quality is measured on a labelled QA
set (`alphacast eval-rag`: recall@k, MRR).

## Quick start

```bash
# 1. install (uv: https://docs.astral.sh/uv/)
uv venv && uv pip install -e ".[dev,dashboard,stores,dl,foundation,llm]"

# 2. run everything: ingest -> build -> train -> backtest -> report -> RAG index
alphacast pipeline            # first run backfills ~22 months of chain data (~35 min on public nodes)
alphacast pipeline --fast     # skip the deep-learning learners and Chronos
alphacast train-prob          # distribution forecasts only (first run ~45 min on CPU, then cached)

# 3. explore
alphacast serve               # dashboard at http://localhost:8000/, API docs at /docs
alphacast build-site          # the same dashboard as a static site in _site/
streamlit run dashboard/app.py  # the Streamlit version
open reports/index.html
alphacast ask "Which model performs best at the 7-day horizon?"
```

The [live dashboard](https://minion1227.github.io/alphacast/) is a hand-built HTML/CSS/JS front end (`src/alphacast/web/`) over one JSON
data bundle. `alphacast serve` serves it with live data and the RAG analyst behind it; `alphacast build-site`
exports it as a static site, which the `pages` workflow publishes to GitHub Pages on every push to `main`
(there the analyst searches the knowledge base in the browser). In either form the page also reads the SN61
pool straight from the Bittensor chain with every block, about every 12 seconds (`live.js`: batched Substrate
JSON-RPC to public Finney nodes, with the storage keys precomputed in the bundle). The page shows the current
price, block, 24-hour change and pool depth. The outlook opens on one wide chart titled with the subnet and horizon ("SN61 · 7-day forecast"),
with the horizon (4h · 12h · 1d · 7d), the history shown (1M to 1Y) and the units along its top edge. It plots the observed
price up to the forecast origin, the issued forecast range (fixed once published) and the live price as a single
point. The chart labels what matters directly: the weeks when the stored swap price was frozen while the reserves
moved, the days SN61 crossed the emission bar, and when the forecast was issued. Selecting any point opens
**Inspect this block** beside the chart (below it on a phone): block, timestamp, TAO and alpha reserves, and the
price worked out from them. **Compare with previous issue** outlines the earlier issue's 80% range over the new one
and states how far the median moved and how much the range widened or narrowed for the target both share, or says
there is no shared target (4-hour issues never share one). Each page has its own form: the accuracy page leads with
its figure (skill against a labelled zero line) with the method below it; the track record is a forecast log in
which each forecast reads Issued → Target reached → Scored; the miner page plots the TAO two selling rules have
earned on the same path and marks when they first drift apart. The sidebar can be resized by dragging its edge, or folded to an icon rail with the thin « tab on that
edge (or the [ key); both choices are remembered. Numbers show their real value on first paint; a live
number flashes only the digits that changed, nothing pulses or loops, and the chart is redrawn only when the
displayed price moves. **Replay a forecast** picks a
completed forecast (a walk-forward backtest origin, or a published forecast once the ledger has scored one), shows
what was known at the time, and reveals the price path step by step, misses included. With the system's
reduced-motion setting, all motion is off. If no
node answers, the page falls back to the snapshot. The Streamlit version (`dashboard/app.py`)
runs on Streamlit Community Cloud. Both read the committed `snapshot/` folder (about 5 MB of model outputs)
when there is no local run.

The forecast refreshes itself every day. The `forecast` workflow runs at 00:23 UTC, just after the UTC day
ends (that day's bar is its last pool snapshot, at about 21:10 UTC). It pulls the new blocks from the chain,
rebuilds the features, and refits the distribution models, including a fresh walk-forward score. It then
appends the new forecasts to the append-only `ledger/` and scores any that have matured. Finally it commits
`snapshot/` and `ledger/` to `main` and republishes GitHub Pages. Raw chain data and the Chronos forecasts already computed are kept in the Actions cache, so a run
only handles the new days. When the cache is empty, the run starts from the `pipeline-seed` branch. Each run's forecast table appears in the workflow's job summary, and the bot commits
in `snapshot/` form a public, timestamped record of every forecast. The point-forecast stack and the miner
backtest, which use deep-learning learners, are refreshed by hand:

```bash
alphacast pipeline && alphacast snapshot
git add snapshot && git commit -m "snapshot: refresh" && git push   # both dashboards redeploy on push
```

Full stack with PostgreSQL, MongoDB and Redis:

```bash
cp .env.example .env
docker compose up -d postgres mongo redis
docker compose --profile job run --rm pipeline
docker compose up -d api dashboard          # :8000 API + web dashboard, :8501 Streamlit dashboard
docker compose --profile airflow up -d      # :8080 Airflow
```

Any other subnet: `NETUID=19 alphacast pipeline`.

## API

| Method | Path | Returns |
|---|---|---|
| GET | `/health` | liveness: the process is up (status, version, model as-of date) |
| GET | `/ready` | readiness: 200 when the history and forecast files open and the forecast summary has valid `obs_time` and `issued` (both returned); otherwise 503 naming each missing or invalid file or field |
| GET | `/forecast?horizon=7` | point forecast, 80/95% bounds, P(up), GARCH σ, base-model predictions, stack weights |
| GET | `/forecast/distribution?freq=1d` | headline distribution forecast: price quantiles q025-q975 for days 1-7 (or `freq=4h`), median, P(up), P(±10%) with `_bound` fields (`<` / `>` when outside the quantile grid), observation / issue / target snapshot times and blocks, model weights, baseline quantiles |
| GET | `/metrics/probabilistic?freq=1d` | CRPS skill vs the stronger baseline with bootstrap CI, skill vs each baseline, two-sided DM p-value (and Holm), calibration, 80/95% coverage and width per model |
| GET | `/track-record` | prospective ledger: forecasts issued, matured, missed runs, coverage, width and skill per horizon |
| GET | `/history?days=90` | daily OHLC, reserves, volume, flows, emission |
| GET | `/metrics?horizon=1` | walk-forward leaderboard |
| GET | `/selling-backtest` | miner sell-timing replay, break-even cost per sale, robustness grid |
| GET | `/regimes` | protocol regime catalogue |
| POST | `/ask` | RAG analyst answer and sources |
| GET | `/` | the web dashboard (redirects to `/ui/`; its data is `/ui/data.json`) |

## Repository layout

```
src/alphacast/
  ingest/      substrate key/SCALE codec, archive-node backfill, TAO/USD candles
  features/    pandas feature pipeline + PySpark port
  models/      learners, deep models, walk-forward, stacking, GARCH, pipeline
  evaluation/  metrics & significance tests, miner sell-timing backtest
  storage/     SQL warehouse (SQLite/PostgreSQL/MySQL), MongoDB bronze, S3, Snowflake/BigQuery/BI exports
  llm/         RAG analyst + retrieval evaluation
  api/         FastAPI service
  web/         web dashboard: data bundle, static-site export, HTML/CSS/JS front end with SVG charts
  viz/         Plotly charts + static HTML report
sql/views.sql          analytical views (window functions)
dags/                  Airflow DAG
databricks/            Databricks notebook + job definition
k8s/                   EKS-ready CronJob + Deployment
r/                     R forecast-package benchmark
notebooks/             EDA and model review (executed)
dashboard/             Streamlit version of the dashboard
knowledge/             RAG corpus + labelled QA set
tests/                 unit + end-to-end tests (synthetic fixtures, no network)
```

## Limitations

* Only about 22 months of history exist since dTAO launched, and the protocol changed its emission rules
  several times in that window. Models trained on one regime may not transfer to the next; the per-regime
  breakdown shows how much.
* Public archive nodes limit the default sampling to 4-hourly snapshots. Set `SAMPLE_EVERY_BLOCKS=300` with
  a private node for hourly data.
* The Taoflow start date is approximate (no public activation block was found).
* The sell-timing backtest ignores swap fees and assumes the miner's sales are the only extra trades in
  the pool.

## License

MIT
