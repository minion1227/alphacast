"""Retrieval evaluation for the RAG analyst: recall@k and MRR on a labelled QA set.

Each item in ``knowledge/qa_eval.yaml`` lists a question and the source-id
prefixes that contain the answer. A hit is any retrieved chunk whose source
starts with one of those prefixes.
"""

from __future__ import annotations

import yaml

from alphacast.config import Settings
from alphacast.llm import rag


def run(settings: Settings, ks=(1, 3, 5)) -> dict:
    items = yaml.safe_load((rag.KNOWLEDGE_DIR / "qa_eval.yaml").read_text(encoding="utf-8"))["items"]
    store = rag.load_store(settings)
    kmax = max(ks)
    recalls = {k: 0 for k in ks}
    rr, details = 0.0, []
    for it in items:
        docs = rag.retrieve(settings, it["question"], kmax, store=store)
        srcs = [d.metadata["source"] for d in docs]
        ranks = [i for i, s in enumerate(srcs, 1) if any(s.startswith(p) for p in it["expected"])]
        first = ranks[0] if ranks else None
        for k in ks:
            recalls[k] += int(first is not None and first <= k)
        rr += 1 / first if first else 0
        details.append({"question": it["question"], "first_hit_rank": first, "retrieved": srcs[:3]})
    n = len(items)
    return {"n": n, **{f"recall@{k}": recalls[k] / n for k in ks}, "mrr": rr / n, "details": details}
