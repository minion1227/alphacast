"""RAG "market analyst" over protocol knowledge, weekly market notes and model results.

Corpus
  * ``knowledge/*.md``           - hand-written notes: subnet, dTAO pool mechanics, methodology
  * ``config/regimes.yaml``      - protocol regime changes
  * weekly market notes          - generated from the silver daily table (what happened, when)
  * latest model report          - forecasts, leaderboard, stack weights

Retrieval: LangChain + FAISS. Embeddings are OpenAI (``text-embedding-3-small``)
when ``OPENAI_API_KEY`` is set, otherwise a local TF-IDF/LSA embedding so the
whole thing runs (and is tested) offline. Generation uses ChatOpenAI; without a
key, ``answer`` returns the retrieved passages (extractive mode).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from alphacast.config import PROJECT_ROOT, Settings, load_regimes
from alphacast.evaluation.probabilistic import prob_text

log = logging.getLogger(__name__)
KNOWLEDGE_DIR = PROJECT_ROOT / "knowledge"


# ---------------------------------------------------------------- embeddings
class LocalLSAEmbeddings(Embeddings):
    """TF-IDF + truncated SVD embeddings - a dependency-free offline fallback."""

    def __init__(self, dim: int = 128):
        self.dim = dim
        self.pipe = None

    def fit(self, texts: list[str]) -> LocalLSAEmbeddings:
        from sklearn.decomposition import TruncatedSVD
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import Normalizer

        tfidf = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1, stop_words="english")
        n_comp = max(2, min(self.dim, len(texts) - 1))
        self.pipe = make_pipeline(tfidf, TruncatedSVD(n_comp, random_state=0), Normalizer()).fit(texts)
        return self

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self.pipe.transform(texts).astype(np.float32).tolist()

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


def _embeddings(settings: Settings, texts: list[str] | None = None) -> Embeddings:
    path = settings.artifacts_dir / "vector_index" / "lsa.joblib"
    # querying must use the embedder the index was built with: an LSA index stays LSA even if a key appears later
    if settings.openai_api_key and (texts is not None or not path.exists()):
        from langchain_openai import OpenAIEmbeddings

        if texts is not None:
            path.unlink(missing_ok=True)  # a stale LSA model would otherwise be used to query this index
        return OpenAIEmbeddings(model=settings.openai_embedding_model, api_key=settings.openai_api_key)
    if texts is not None:
        emb = LocalLSAEmbeddings().fit(texts)
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(emb, path)
        return emb
    return joblib.load(path)


# ---------------------------------------------------------------- corpus
def weekly_notes(daily: pd.DataFrame, netuid: int) -> list[Document]:
    d = daily.set_index("date").sort_index()
    docs = []
    for week_start, w in d.groupby(pd.Grouper(freq="W-MON", label="left", closed="left")):
        if w.empty:
            continue
        o, c = w["close"].iloc[0], w["close"].iloc[-1]
        lines = [
            f"Subnet {netuid} market note, week of {week_start.date()} to {w.index[-1].date()} "
            f"({week_start.strftime('%B %Y')}).",
            f"Alpha price moved from {o:.5f} to {c:.5f} TAO ({100 * (c / o - 1):+.1f}%), "
            f"weekly high {w['high'].max():.5f}, low {w['low'].min():.5f}.",
            f"Pool TAO reserve {w['tao_in'].iloc[-1]:,.0f} TAO; traded volume {w['volume_tao'].sum():,.0f} TAO.",
            f"Net TAO flow into the pool (excluding emission) {w['net_tao_flow'].sum():+,.0f} TAO; "
            f"TAO emission injected {w['tao_emission_day'].sum():,.1f} TAO.",
        ]
        if "tao_usd" in w and w["tao_usd"].notna().any():
            lines.append(f"TAO/USD went from {w['tao_usd'].iloc[0]:.1f} to {w['tao_usd'].iloc[-1]:.1f}.")
        if "net_rank" in w and w["net_rank"].notna().any():
            lines.append(f"Emission-share rank among subnets ended at #{int(w['net_rank'].iloc[-1])}"
                         + (f", gate value {w['net_gate_value'].iloc[-1]:.2f}." if pd.notna(w['net_gate_value'].iloc[-1]) else "."))
        if (w["tao_emission_day"] <= 0).any():
            lines.append(f"The subnet received zero TAO emission on {(w['tao_emission_day'] <= 0).sum()} day(s) this week.")
        docs.append(Document(page_content=" ".join(lines),
                             metadata={"source": f"weekly_note:{week_start.date()}", "type": "market_note"}))
    return docs


def model_report_doc(settings: Settings) -> list[Document]:
    a = settings.artifacts_dir
    if not (a / "model_metrics.parquet").exists():
        return []
    m = pd.read_parquet(a / "model_metrics.parquet")
    fc = pd.read_parquet(a / "forecasts.parquet")
    reg = m[m["kind"] == "regressor"]
    parts = ["Latest model evaluation (walk-forward, out-of-sample)."]
    for h, g in reg.groupby("horizon"):
        g = g.sort_values("rmse")
        best = g.iloc[0]
        rw = g[g["model"] == "random_walk"].iloc[0]
        parts.append(f"Horizon {h} day(s): best model {best.model} with RMSE {best.rmse:.4f} vs random walk "
                     f"{rw.rmse:.4f} (OOS R2 {best.r2_oos_vs_rw:+.3f}, directional accuracy "
                     f"{best.directional_accuracy:.1%}, Diebold-Mariano p={best.dm_pvalue_vs_rw:.3f}).")
    for r in fc.itertuples():
        w = json.loads(r.stack_weights)
        top = ", ".join(f"{k} {v:.2f}" for k, v in sorted(w.items(), key=lambda kv: -kv[1])[:3])
        parts.append(f"Forecast as of {pd.Timestamp(r.asof_date).date()} for {r.horizon} day(s) ahead: "
                     f"{r.pred_price:.5f} TAO from {r.last_close:.5f} (80% interval {r.lo80:.5f}-{r.hi80:.5f}), "
                     f"P(up)={r.prob_up:.2f}, GARCH sigma {r.garch_sigma:.3f}. Top stack weights: {top}.")
    return [Document(page_content=" ".join(parts), metadata={"source": "model_report", "type": "model"})]


def distribution_forecast_doc(settings: Settings) -> list[Document]:
    """The headline distribution forecast, with its timestamps spelled out."""
    f = settings.artifacts_dir / "prob_forecast.parquet"
    if not f.exists():
        return []
    fc = pd.read_parquet(f)
    d1 = fc[fc["freq"] == "1d"].sort_values("horizon")
    if d1.empty or "obs_time" not in d1:
        return []
    r0 = d1.iloc[0]
    parts = [f"Headline distribution forecast (combined model), issued {pd.Timestamp(r0.issued):%Y-%m-%d %H:%M} UTC "
             f"from the pool snapshot at block {int(r0.obs_block)} ({pd.Timestamp(r0.obs_time):%Y-%m-%d %H:%M} UTC), "
             f"price {r0.last_close:.6f} TAO. Each target is the pool snapshot the same time of day h days later."]
    def b(r, k: str) -> str:
        return getattr(r, f"{k}_bound", "") or ""

    for r in d1.itertuples():
        parts.append(f"{r.horizon} day(s) ahead (snapshot at {pd.Timestamp(r.target_obs_time):%Y-%m-%d %H:%M} UTC): "
                     f"median {r.median_price:.6f}, 80% range {r.q100:.6f}-{r.q900:.6f}, "
                     f"95% range {r.q025:.6f}-{r.q975:.6f}, P(up) {prob_text(r.prob_up, b(r, 'prob_up'))}, "
                     f"P(fall > 10%) {prob_text(r.prob_down_10pct, b(r, 'prob_down_10pct'))}, "
                     f"P(rise > 10%) {prob_text(r.prob_up_10pct, b(r, 'prob_up_10pct'))}.")
    parts.append("Probabilities shown as <2.5% or >97.5% lie beyond the model's outermost quantiles: the model only "
                 "says they are below or above that level.")
    return [Document(page_content=" ".join(parts), metadata={"source": "distribution_forecast", "type": "model"})]


def build_corpus(settings: Settings) -> list[Document]:
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(chunk_size=900, chunk_overlap=120)
    docs: list[Document] = []
    for path in sorted(KNOWLEDGE_DIR.glob("*.md")):
        for i, chunk in enumerate(splitter.split_text(path.read_text(encoding="utf-8"))):
            docs.append(Document(page_content=chunk, metadata={"source": f"{path.stem}#{i}", "type": "knowledge"}))
    for r in load_regimes():
        docs.append(Document(page_content=f"Protocol change on {r['date']}: {r['title']}. {r['description']}",
                             metadata={"source": f"regime:{r['key']}", "type": "regime"}))
    daily_path = settings.processed_dir / "silver_daily.parquet"
    if daily_path.exists():
        docs += weekly_notes(pd.read_parquet(daily_path), settings.netuid)
    docs += model_report_doc(settings)
    docs += distribution_forecast_doc(settings)
    return docs


# ---------------------------------------------------------------- index / query
def _index_dir(settings: Settings) -> Path:
    return settings.artifacts_dir / "vector_index"


def build_index(settings: Settings) -> int:
    from langchain_community.vectorstores import FAISS

    docs = build_corpus(settings)
    emb = _embeddings(settings, texts=[d.page_content for d in docs])
    store = FAISS.from_documents(docs, emb)
    store.save_local(str(_index_dir(settings)))
    log.info("rag: indexed %d chunks (%s embeddings)", len(docs), type(emb).__name__)
    return len(docs)


def load_store(settings: Settings):
    from langchain_community.vectorstores import FAISS

    return FAISS.load_local(str(_index_dir(settings)), _embeddings(settings), allow_dangerous_deserialization=True)


def retrieve(settings: Settings, question: str, k: int = 5, store=None) -> list[Document]:
    store = store or load_store(settings)
    return store.similarity_search(question, k=k)


PROMPT = """You are a quantitative analyst for Bittensor subnet {netuid}.
Answer the question using ONLY the context below. Quote numbers and dates from it.
If the context is insufficient, say so. Never give financial advice; describe
forecasts as probabilistic with their uncertainty.

Context:
{context}

Question: {question}
Answer:"""


def answer(settings: Settings, question: str, k: int = 6) -> dict:
    docs = retrieve(settings, question, k)
    sources = [d.metadata["source"] for d in docs]
    passages = [{"source": d.metadata["source"], "text": d.page_content} for d in docs]
    context = "\n\n".join(f"[{d.metadata['source']}] {d.page_content}" for d in docs)
    if not settings.openai_api_key:
        return {"answer": "(extractive mode - set OPENAI_API_KEY for generated answers)\n\n" + context,
                "sources": sources, "mode": "extractive", "passages": passages}
    from langchain_core.output_parsers import StrOutputParser
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_openai import ChatOpenAI

    chain = (ChatPromptTemplate.from_template(PROMPT)
             | ChatOpenAI(model=settings.openai_model, temperature=0, api_key=settings.openai_api_key)
             | StrOutputParser())
    text = chain.invoke({"netuid": settings.netuid, "context": context, "question": question})
    return {"answer": text, "sources": sources, "mode": "generative", "passages": passages}
