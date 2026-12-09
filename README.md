# pipeline-seed

Starting state for the daily `forecast` workflow when its Actions cache is empty: the raw SN61 chain and
market data (`data/raw/`) and the Chronos forecasts already computed (`artifacts/chronos_cache/`), from a
local `alphacast pipeline` run. The workflow unpacks this branch and then fetches and scores only the days
since. Not used when the cache is warm. Refresh it by force-pushing a newer local state.
