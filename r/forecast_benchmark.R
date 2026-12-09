# Cross-language benchmark: R `forecast` package (auto.arima + ETS) on the same
# daily series and the same walk-forward folds as the Python pipeline.
#
# Usage:  Rscript r/forecast_benchmark.R data/bi/fact_daily_market.csv 7
# Output: artifacts/r_benchmark_h<h>.csv  (date, y_true, auto_arima, ets, random_walk)
#
# Requires: install.packages(c("forecast", "readr", "dplyr"))

suppressPackageStartupMessages({
  library(forecast)
  library(readr)
  library(dplyr)
})

args <- commandArgs(trailingOnly = TRUE)
path <- if (length(args) >= 1) args[1] else "data/bi/fact_daily_market.csv"
h <- if (length(args) >= 2) as.integer(args[2]) else 7L
warmup <- 30L; min_train <- 180L; fold <- 30L

daily <- read_csv(path, show_col_types = FALSE) |> arrange(date)
lc <- log(daily$close)
n <- length(lc)

rows <- list()
start <- warmup + min_train
while (start <= n - h) {
  end <- min(start + fold - 1L, n - h)
  # fit once per fold on data available at the first origin (same as Python)
  train <- ts(lc[(warmup + 1):start])
  fit_arima <- auto.arima(train, stepwise = TRUE, approximation = TRUE)
  fit_ets <- ets(train)
  for (i in start:end) {
    hist <- ts(lc[(warmup + 1):i])
    fa <- forecast(Arima(hist, model = fit_arima), h = h)$mean[h]
    fe <- forecast(ets(hist, model = fit_ets, use.initial.values = TRUE), h = h)$mean[h]
    rows[[length(rows) + 1]] <- data.frame(
      date = daily$date[i], y_true = lc[i + h] - lc[i],
      auto_arima = fa - lc[i], ets = fe - lc[i], random_walk = 0
    )
  }
  start <- end + 1L
}
res <- bind_rows(rows)
rmse <- function(e) sqrt(mean(e^2, na.rm = TRUE))
cat(sprintf("h=%d  n=%d\n", h, nrow(res)))
for (m in c("auto_arima", "ets", "random_walk")) {
  e <- res$y_true - res[[m]]
  cat(sprintf("  %-12s RMSE %.4f  OOS R2 vs RW %+.3f  dir.acc %.3f\n", m, rmse(e),
              1 - sum(e^2) / sum(res$y_true^2), mean(sign(res[[m]]) == sign(res$y_true))))
}
dir.create("artifacts", showWarnings = FALSE)
write_csv(res, sprintf("artifacts/r_benchmark_h%d.csv", h))
