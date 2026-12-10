# alphacast: forecasting Bittensor subnet alpha prices

**Stacked-ensemble forecasts for a dTAO subnet token (default: SN61 RedTeam), built from raw on-chain pool
state, evaluated with leakage-free walk-forward backtests, and served through an API, a dashboard and an
LLM analyst.**

**Live dashboard: [minion1227.github.io/alphacast](https://minion1227.github.io/alphacast/)** (GitHub Pages; light and dark mode follow
your system setting). A Streamlit version also runs at [alphacast.streamlit.app](https://alphacast.streamlit.app/).

[![alphacast dashboard: 7-day outlook](docs/img/dashboard.png)](https://minion1227.github.io/alphacast/)

<details>
<summary>More of the dashboard: model accuracy page (light mode)</summary>

[![alphacast dashboard: model accuracy](docs/img/dashboard_accuracy.png)](https://minion1227.github.io/alphacast/#/accuracy)

</details>

> Research project. Crypto returns are close to unpredictable; nothing here is financial advice.
> The point is to measure honestly how much signal there is and to quantify the uncertainty.

<!-- RESULTS:START -->
![SN61 alpha price](docs/img/price.png)

## Results (SN61, data to 2026-12-08)

664 daily bars, built from 3,967 four-hourly on-chain snapshots and 663 daily all-subnet snapshots.
Out-of-sample period: **2025-09-11 to 2026-12-07** (about 450 forecasts per horizon, 15-16 walk-forward folds).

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
combination of a random walk with its historical spread, GJR-GARCH filtered historical simulation,
quantile regression, LightGBM quantile boosting and **zero-shot Amazon Chronos-3** (mini and small, plus
a variant that reads net TAO flow, turnover, TAO/USD and the emission gate as covariates).

Scored with CRPS (the standard score for probabilistic forecasts; above 0% beats the baseline) on the same
leak-free walk-forward folds:

| Horizon | CRPS skill vs random walk | DM p-value | 80% range held | 95% range held | Calibration error (RW) |
|---|---|---|---|---|---|
| 4 hours | **+3.1%** | <0.001 | 79.8% | 95.2% | 0.008 (0.021) |
| 12 hours | **+2.3%** | <0.001 | 79.9% | 95.5% | 0.005 (0.025) |
| 1 day | **+2.3%** | 0.009 | 78.8% | 95.8% | 0.016 (0.047) |
| 2 days | **+2.3%** | 0.045 | 79.6% | 96.5% | 0.007 (0.046) |
| 3 days | +2.1% | 0.12 | 80.3% | 96.5% | 0.010 (0.045) |
| 7 days | 0.0% | 0.50 | 75.8% | 93.5% | 0.016 (0.044) |

These are small but statistically significant gains out to two days. The ranges' stated probabilities are
honest: on the calibration chart they track the diagonal three times more closely than the baseline's. The
median still has no point skill (R² vs the random walk ≤ 0 at every horizon), so the gain is in better-shaped
ranges, not in calling direction. No single model wins; only the combination does. A two-parameter
recalibration layered on top was tested and rejected because it scored worse at every horizon.

Latest forecast (as of 2026-12-08): **7-day median τ0.00424, 80% range τ0.00374-τ0.00512, 95% range
τ0.00302-τ0.00594, P(up) 45%, P(fall > 10%) 16%.**

![Distribution forecast](docs/img/fan.png)
![CRPS skill](docs/img/skill_1d.png)

### 3. Flows explain the price; the emission gate amplifies them

Monthly net TAO flow and the monthly return have a Spearman correlation of **0.93**, so flows explain
price moves almost completely at the same time. In August 2026, +4,170 TAO of inflows lifted SN61 from
rank #60 to **#28**, across the spec-440 emission-gate bar at #32. The gate value jumped from 0.16 to
0.66 and the price doubled. Then −5,200 TAO of outflows in October-November reversed all of it. The most
important XGBoost features at 7 days are 30-day momentum, turnover, TAO emission, the 30-day flow EMA,
and the subnet's emission share and rank.

![Rank vs gate](docs/img/rank.png)

### 4. For a miner: sell your emissions daily

Over the out-of-sample period, with 500 alpha a day sold against the pool with price impact:

| Strategy | TAO received vs selling daily |
|---|---|
| sell weekly | −0.4% |
| **model-guided hold** (hold while the 7-day forecast > 0, max 14 days) | **−1.0%** |
| hold until the end | −25.4% |
| oracle (perfect 7-day foresight) | +8.5% |

Even perfect foresight is worth only +8.5%, and the model captures none of it. Holding emissions as a bet
cost a quarter of the TAO. Dollar-cost-averaging out daily is the robust policy.

### 5. Data-quality finding worth knowing if you build on dTAO

On SN61 the swap-v3 `AlphaSqrtPrice` storage **froze at 0.004071 from late June to mid-August 2026**
while the real pool price moved between 0.004 and 0.008. Every price in this project is therefore taken
from the reserves and verified against the runtime's `swap_currentAlphaPrice` (see "Data" below).

**Backtesting pitfall: Chronos cross-learning leaks the future.** Chronos-2 and Chronos-3 forecast every series
in a batch jointly by default (`cross_learning=True`). In a rolling backtest that batches consecutive
origins of one series, the context ending at day t+1 then informs the forecast for day t. In this project's
first run that made Chronos-3 look near-perfect (1-day R² ≈ 0.9, 90% direction accuracy). With
`cross_learning=False`, batched and single forecasts are identical and Chronos's honest 1-day R² is
negative. `test_chronos_forecasts_do_not_depend_on_batch` guards this.

### 6. RAG analyst retrieval quality

On 21 labelled questions with the offline LSA embeddings: recall@1 0.90, recall@3 0.95, MRR 0.92.
The one miss ("what is net TAO flow?") retrieves weekly notes that mention the term, a known weakness of
lexical embeddings that the OpenAI embedding mode is meant to address.

### Verification status

| Component | Status |
|---|---|
| Chain ingestion, features, all 10 point learners (incl. PyTorch and TensorFlow), stacking, all 7 distribution models (incl. Chronos-3 on CPU), backtests, SQLite warehouse and views, BI exports, report, FastAPI, Streamlit, RAG (offline), notebooks | **run end-to-end on real data** |
| Unit and end-to-end tests | 29 passed (synthetic fixtures, no network) |
| PySpark parity test | written; needs Java, so it runs in CI |
| PostgreSQL, MongoDB, Redis, Airflow, Docker, Kubernetes, S3, Snowflake, BigQuery, Databricks, R benchmark, OpenAI generation | code and config written but **not executed** in the reference run (need Docker, accounts or keys) |
<!-- RESULTS:END -->

## Why this project

Subnet miners are paid in their subnet's alpha token. Every day they must decide whether to sell their alpha
for TAO now or hold it, and that requires a view on where the alpha price is going and how uncertain that
view is. alphacast answers three questions:

1. **What will the alpha price be in 1, 3 and 7 days?** The answer is a point forecast with calibrated 80% and 95% intervals and P(up).
2. **Does any model actually beat "tomorrow = today"?** Every model is tested out-of-sample against a random walk, with significance tests.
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
0.004 and 0.008. A naive "read the sqrt price" decoder would have flattened six weeks of history right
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
| Statistical | ARMA(1,1) on returns, GARCH(1,1)-t for volatility | statsmodels, arch |
| Machine learning | Ridge, Random Forest, XGBoost | scikit-learn, XGBoost |
| Deep learning | LSTM, GRU on 20-day windows | PyTorch, TensorFlow/Keras |
| Direction | logistic regression, XGBoost classifier, P(up) | scikit-learn, XGBoost |
| **Ensemble** | **NNLS stack** (nested walk-forward), equal-weight mean | SciPy |

**Distribution models** (headline forecast, `alphacast train-prob`), each predicting 21 quantiles of the h-step log return:

| Learner | What it captures | Stack |
|---|---|---|
| `rw_historical` | random walk + trailing one-year spread (baseline) | NumPy |
| `garch_fhs` | GJR-GARCH(1,1)-t + filtered historical simulation: volatility clustering, crash asymmetry | arch |
| `qr_har` | L1 quantile regression on HAR volatility (1/7/30-day) + flow features | scikit-learn |
| `lgbm_quantile` | gradient-boosted quantile trees on all 49 features | LightGBM |
| `chronos3_mini`, `chronos3_small` | zero-shot pretrained time-series transformers (never trained on SN61) | Chronos-3, PyTorch |
| `chronos3_mini_cov` | Chronos-3 with past covariates: net flow, turnover, TAO/USD, emission gate | Chronos-3 |
| **`combo_crps`** | **simplex weights minimising CRPS on earlier folds (nested, embargoed)** | SciPy |

The same models also run on the 4-hour grid (3,967 bars) at 4h/12h/24h horizons. Chronos forecasts are
cached on disk by origin timestamp, so a daily rerun computes only the new origins.
| Cross-check | auto.arima and ETS on identical folds | R `forecast` |

**Validation:** expanding-window walk-forward with 30-day folds and a target embargo: training rows must
have their h-day target realised before the test fold starts. The stack's weights for each fold are fitted
only on earlier folds. Intervals are split-conformal on recent out-of-sample residuals, and their coverage
is measured without look-ahead.

**Metrics:** RMSE and MAE, OOS R² vs random walk, directional accuracy with a binomial test,
Diebold-Mariano (Newey-West) vs random walk, ROC-AUC and Brier for the direction classifiers, and RMSE per
protocol regime. Distribution forecasts: CRPS and its skill vs the random walk with a DM test on CRPS,
per-level calibration error, coverage, width and Winkler score of the 80% and 95% ranges.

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
JSON-RPC to public Finney nodes, with the storage keys precomputed in the bundle). On load it also reads the last
24 hours of the pool from the archive node, at 30-minute steps, and extends that series with each new block. The
page shows the current price, block, 24-hour change, high, low, volume and pool depth. A "Live market" chart plots
the last 24 hours, and the live price also appears on the forecast fan. Changed numbers count to their new value,
and charts draw in when a page opens; with the system's reduced-motion setting, all of this motion is off. If no
node answers, the page falls back to the snapshot. The Streamlit version (`dashboard/app.py`)
runs on Streamlit Community Cloud. Both read the committed `snapshot/` folder (about 5 MB of model outputs)
when there is no local run.

The forecast refreshes itself every day. The `forecast` workflow runs at 00:23 UTC, just after the daily bar
closes. It pulls the new blocks from the chain, rebuilds the features, and refits the distribution models,
including a fresh walk-forward score. It then commits the refreshed `snapshot/` to `main` and republishes
GitHub Pages. Raw chain data and the Chronos forecasts already computed are kept in the Actions cache, so a run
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
| GET | `/health` | status, model as-of date |
| GET | `/forecast?horizon=7` | point forecast, 80/95% bounds, P(up), GARCH σ, base-model predictions, stack weights |
| GET | `/forecast/distribution?freq=1d` | headline distribution forecast: price quantiles q025-q975 for days 1-7 (or `freq=4h`), median, P(up), P(±10%), model weights |
| GET | `/metrics/probabilistic?freq=1d` | CRPS skill vs random walk, DM p-value, calibration, 80/95% coverage and width per model |
| GET | `/history?days=90` | daily OHLC, reserves, volume, flows, emission |
| GET | `/metrics?horizon=1` | walk-forward leaderboard |
| GET | `/selling-backtest` | miner sell-timing results |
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
