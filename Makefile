.PHONY: install install-all ingest build train fast report serve dashboard test lint docker-up pipeline notebooks

install:          ## core + dev
	uv venv && uv pip install -e ".[dev,dashboard,stores]"

install-all:      ## every optional stack (DL, LLM, Spark, warehouses)
	uv pip install -e ".[dev,dashboard,stores,dl,foundation,llm,spark,warehouse]"

ingest:
	alphacast ingest all

build:
	alphacast build

train:
	alphacast train

fast:             ## skip deep-learning learners
	alphacast train --fast

report:
	alphacast backtest-selling && alphacast report

pipeline:
	alphacast pipeline

serve:
	alphacast serve

dashboard:
	streamlit run dashboard/app.py

notebooks:
	jupyter nbconvert --to notebook --execute --inplace notebooks/*.ipynb

test:
	pytest

lint:
	ruff check src tests

docker-up:
	docker compose up -d postgres mongo redis && docker compose run --rm pipeline && docker compose up -d api dashboard
