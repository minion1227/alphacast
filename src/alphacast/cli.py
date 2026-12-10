"""Command-line entry point: `alphacast <command>`."""

from __future__ import annotations

import logging
from pathlib import Path

import typer
from rich.console import Console
from rich.logging import RichHandler

from alphacast.config import get_settings

app = typer.Typer(add_completion=False, help="Bittensor subnet alpha price forecasting pipeline.")
console = Console()


@app.callback()
def _setup(verbose: bool = typer.Option(False, "--verbose", "-v")) -> None:
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, format="%(message)s",
                        handlers=[RichHandler(console=console, show_path=False)])
    logging.getLogger("httpx").setLevel(logging.WARNING)
    get_settings().ensure_dirs()


@app.command()
def ingest(
    what: str = typer.Argument("all", help="all | subnet | network | market"),
    end_block: int = typer.Option(None, help="Stop at this block (default: chain head)."),
) -> None:
    """Backfill / incrementally update raw data (resumable)."""
    from alphacast.ingest import chain, market

    s = get_settings()
    if what in ("all", "market"):
        market.backfill_market(s)
    if what in ("all", "subnet"):
        chain.backfill_subnet(s, end_block)
    if what in ("all", "network"):
        chain.backfill_network(s, end_block)
    if what in ("all", "bronze"):
        from alphacast.storage import bronze

        bronze.land_raw(s)


@app.command()
def check_price() -> None:
    """Compare our decoded spot price with the runtime's swap_currentAlphaPrice."""
    import asyncio

    from alphacast.ingest import chain

    ours, runtime = asyncio.run(chain.current_price_check(get_settings()))
    console.print(f"decoded={ours:.9f}  runtime={runtime:.9f}  diff={abs(ours - runtime):.2e}")


@app.command()
def build(publish: bool = typer.Option(True, help="Load tables into the SQL warehouse.")) -> None:
    """Build intraday/daily silver tables + gold feature matrix."""
    from alphacast.features import build as fb

    fb.build_all(get_settings(), publish=publish)


@app.command()
def train(
    horizons: str = typer.Option(None, help="Comma-separated day horizons, e.g. 1,3,7"),
    fast: bool = typer.Option(False, help="Skip deep-learning learners (quick run)."),
) -> None:
    """Walk-forward backtest every base learner, fit the stack, write reports + forecasts."""
    from alphacast.models import pipeline

    s = get_settings()
    hs = [int(h) for h in horizons.split(",")] if horizons else s.horizons
    pipeline.run(s, horizons=hs, deep_learning=s.enable_deep_learning and not fast)


@app.command()
def train_prob(
    chronos: bool = typer.Option(None, "--chronos/--no-chronos", help="Include zero-shot Chronos models."),
    intraday: bool = typer.Option(True, "--intraday/--no-intraday", help="Also run the 4-hour experiment."),
) -> None:
    """Distribution forecasts: GARCH-FHS, quantile regression/boosting, Chronos, CRPS-weighted combination."""
    from alphacast.models import prob_pipeline

    prob_pipeline.run_prob(get_settings(), chronos=chronos, intraday=intraday)


@app.command()
def check_forecast() -> None:
    """Release gate: every promised row once, sane quantiles and probabilities, observation <= issue <
    target for every row. Writes the job summary on GitHub Actions; exits 1 on any problem."""
    import os

    import pandas as pd

    from alphacast.evaluation import release

    s = get_settings()
    fc = pd.read_parquet(s.artifacts_dir / "prob_forecast.parquet")
    notes: list[str] = []
    problems = release.check(fc, s, notes=notes)
    md = release.summary_markdown(fc)
    console.print(md)
    for n in notes:
        console.print(f"[yellow]note:[/yellow] {n}")
    if out := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(md + "\n" + "".join(f"\n- **note:** {n}" for n in notes)
                     + "".join(f"\n- **problem:** {p}" for p in problems) + "\n")
    if problems:
        for p in problems:
            console.print(f"[red]problem:[/red] {p}")
        raise typer.Exit(1)
    console.print(f"forecast ok: {len(fc)} rows")


@app.command()
def ledger() -> None:
    """Track record: record the latest forecasts as issued, then score the ones whose target matured."""
    from alphacast.evaluation import ledger as lg

    s = get_settings()
    new, scored = lg.record(s), lg.score(s)
    t = lg.summary()
    console.print(f"ledger: +{new} issued, +{scored} scored · spec {t['spec']}: {t['n_issued']} issued, "
                  f"{t['n_scored']} scored, {t['runs_missed']} of {t['runs_expected']} daily runs missed")


@app.command()
def backtest_selling() -> None:
    """Miner sell-timing backtest: who earns the most TAO, and does the ordering survive fees, delays,
    issuance size and the start date?"""
    from alphacast.evaluation import selling

    selling.run(get_settings())


@app.command()
def ablation_flows() -> None:
    """Does flow information available at forecast time improve the next return distribution?"""
    from alphacast.evaluation import ablation

    ablation.run(get_settings())


@app.command()
def report() -> None:
    """Render the static HTML report (Plotly) into reports/."""
    from alphacast.viz import report as rp

    path = rp.render(get_settings())
    console.print(f"report written to {path}")


@app.command()
def export(target: str = typer.Argument("bi", help="bi | snowflake | bigquery | s3")) -> None:
    """Export gold tables to BI extracts or a cloud warehouse."""
    from alphacast.storage import exporters

    exporters.export(get_settings(), target)


@app.command()
def index_knowledge() -> None:
    """Build the RAG vector index over protocol docs, daily market notes and model reports."""
    from alphacast.llm import rag

    n = rag.build_index(get_settings())
    console.print(f"indexed {n} chunks")


@app.command()
def snapshot() -> None:
    """Copy the dashboard's inputs into snapshot/ (committed, read by hosted dashboards)."""
    from alphacast.storage import snapshot as snap

    files = snap.write_snapshot(get_settings())
    console.print(f"snapshot: {len(files)} items -> {snap.SNAPSHOT_DIR}")


@app.command()
def build_site(out: Path = typer.Option(Path("_site"), help="Output folder.")) -> None:
    """Export the web dashboard as a static site (for GitHub Pages)."""
    from alphacast.web.site import build_site as build

    path = build(out)
    console.print(f"site: {sum(1 for _ in path.iterdir())} files -> {path}  (preview: python -m http.server -d {path})")


@app.command()
def ask(question: str) -> None:
    """Ask the RAG market analyst a question."""
    from alphacast.llm import rag

    ans = rag.answer(get_settings(), question)
    console.print(ans["answer"])
    for src in ans["sources"]:
        console.print(f"  [dim]- {src}[/dim]")


@app.command()
def eval_rag() -> None:
    """Retrieval evaluation (recall@k, MRR) on the labelled QA set."""
    from alphacast.llm import evaluate

    console.print(evaluate.run(get_settings()))


@app.command()
def pipeline(fast: bool = typer.Option(False)) -> None:
    """End-to-end: ingest -> build -> train -> distribution forecasts -> selling backtest -> report -> index."""
    ingest("all", None)
    build(True)
    train(None, fast)
    train_prob(not fast, True)
    backtest_selling()
    report()
    index_knowledge()


@app.command()
def serve(host: str = "0.0.0.0", port: int = 8000) -> None:
    """Run the FastAPI forecast service and the web dashboard (http://localhost:8000/)."""
    import uvicorn

    uvicorn.run("alphacast.api.main:app", host=host, port=port)


if __name__ == "__main__":
    app()
