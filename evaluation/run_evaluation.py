"""Offline evaluation (FR-09).

Runs against the current index (seed it first) by calling the services directly, so
evaluation traffic does not appear in the audit log.

    python -m evaluation.run_evaluation                  # full run (~35 LLM calls)
    python -m evaluation.run_evaluation --retrieval-only # no LLM calls
    python -m evaluation.run_evaluation --judge          # add LLM-judge faithfulness (~20 more calls)

Writes evaluation/results/eval_<timestamp>.json and .md.
"""
import argparse
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, median

from backend.core.config import get_settings
from backend.services.comparison_service import ComparisonService
from backend.services.generation_service import GenerationService
from backend.services.retrieval_service import RetrievalService
from database.repositories import DocumentRepository
from evaluation.abstention.abstention_evaluator import abstention_metrics, is_declined, leaked
from evaluation.generation.answer_relevance import answer_relevance
from evaluation.generation.citation_quality import citation_scores
from evaluation.generation.correctness import fact_coverage, status_correct
from evaluation.generation.faithfulness import llm_judge_faithfulness, numeric_grounding
from evaluation.retrieval.retrieval_evaluator import RetrievalEvaluator
from llm.prompt_manager import COMPARE_PROMPT_VERSION, PROMPT_VERSION

ROOT = Path(__file__).resolve().parent
DATASETS = ROOT / "datasets"
RESULTS = ROOT / "results"


def _load(name: str) -> list[dict]:
    return json.loads((DATASETS / name).read_text(encoding="utf-8"))


def _avg(values: list) -> float | None:
    values = [v for v in values if v is not None]
    return round(mean(values), 4) if values else None


class Evaluator:
    def __init__(self, judge: bool = False):
        self.settings = get_settings()
        self.retrieval = RetrievalService(self.settings)
        self.generation = GenerationService(self.settings, retrieval=self.retrieval)
        self.comparison = ComparisonService(self.settings, retrieval=self.retrieval)
        self.doc_repo = DocumentRepository(self.settings.sqlite_path)
        self.judge = judge

    def _chunk_meta(self, citations: list[dict]) -> dict[str, dict]:
        chunks = self.retrieval.vector_store.get_by_ids([c["chunk_id"] for c in citations])
        return {c.chunk_id: {**c.metadata, "text": c.text} for c in chunks}

    # ---------- Q&A ----------
    def eval_ask(self, item: dict) -> dict:
        resp = self.generation.ask(item["question"], item["role"]).model_dump()
        meta = self._chunk_meta(resp["citations"])
        cited_texts = [meta[c["chunk_id"]]["text"] for c in resp["citations"] if c["chunk_id"] in meta]
        answered = resp["status"] in ("answered", "conflict", "needs_clarification")

        row = {
            "id": item["id"], "category": item["category"], "role": item["role"], "question": item["question"],
            "expected_status": item["expected_status"], "status": resp["status"], "answer": resp["answer"],
            "citations": [c["citation_label"] for c in resp["citations"]],
            "latency_ms": resp["latency_ms"],
            "status_correct": status_correct(resp["status"], item["expected_status"]),
            "fact_coverage": fact_coverage(resp["answer"], item["must_include"]),
            **citation_scores(resp["citations"], meta, item["relevant"]),
            "numeric_grounding": numeric_grounding(
                resp["answer"], cited_texts, [c["citation_label"] for c in resp["citations"]]) if answered else None,
            "answer_relevance": round(answer_relevance(item["question"], resp["answer"]), 4) if answered else None,
        }
        if self.judge and answered and cited_texts:
            from llm.gemini_client import get_chat_model
            row["judge_faithfulness"] = llm_judge_faithfulness(get_chat_model(), resp["answer"], cited_texts)
        row["failures"] = self._ask_failures(row)
        return row

    @staticmethod
    def _ask_failures(row: dict) -> list[str]:
        out = []
        if not row["status_correct"]:
            out.append(f"status {row['status']} not in {row['expected_status']}")
        if row["fact_coverage"] < 1:
            out.append(f"missing expected facts (coverage {row['fact_coverage']:.2f})")
        if row["status"] != "abstained" and row["citation_hit"] == 0:
            out.append("no citation points at an expected passage")
        if row["numeric_grounding"] is not None and row["numeric_grounding"] < 1:
            out.append(f"numbers not found in cited passages (grounding {row['numeric_grounding']:.2f})")
        if row.get("judge_faithfulness") is not None and row["judge_faithfulness"] < 1:
            out.append(f"judge found unsupported claims ({row['judge_faithfulness']:.2f})")
        return out

    # ---------- abstention / leakage ----------
    def eval_abstention(self, item: dict) -> dict:
        resp = self.generation.ask(item["question"], item["role"]).model_dump()
        leak = leaked(resp, item.get("forbidden_text", [])) if item["reason"] == "restricted" else []
        row = {
            "id": item["id"], "reason": item["reason"], "role": item["role"], "question": item["question"],
            "status": resp["status"], "answer": resp["answer"], "latency_ms": resp["latency_ms"],
            "declined": is_declined(resp["status"]),
            "leak_reasons": leak,
        }
        row["failures"] = ([] if row["declined"] else [f"answered with status {resp['status']}"]) + leak
        return row

    # ---------- comparison ----------
    def eval_compare(self, item: dict, doc_ids: dict[str, str]) -> dict:
        resp = self.comparison.compare(doc_ids[item["doc_a"]], doc_ids[item["doc_b"]], item["topic"], item["role"])
        r = resp.model_dump()
        text = " ".join([r["summary"]] + [f"{d['doc_a_position']} {d['doc_b_position']}" for d in r["differences"]])
        cits = [c for d in r["differences"] for c in d["doc_a_citations"] + d["doc_b_citations"]]
        found = {"a": r["doc_a"]["found_relevant_passages"], "b": r["doc_b"]["found_relevant_passages"]}
        row = {
            "id": item["id"], "category": item["category"], "topic": item["topic"],
            "doc_a": item["doc_a"], "doc_b": item["doc_b"], "status": r["status"],
            "summary": r["summary"], "aspects": [d["aspect"] for d in r["differences"]],
            "latency_ms": r["latency_ms"],
            "status_correct": status_correct(r["status"], item["expected_status"]),
            "fact_coverage": fact_coverage(text, item["must_include"]),
            "found_correct": found == item["expect_found"],
            "quote_verified": (sum(c["quote_verified"] for c in cits) / len(cits)) if cits else 0.0,
        }
        row["failures"] = [
            msg for ok, msg in (
                (row["status_correct"], f"status {r['status']}"),
                (row["fact_coverage"] == 1, f"missing expected facts (coverage {row['fact_coverage']:.2f})"),
                (row["found_correct"], f"found-relevant flags {found} != {item['expect_found']}"),
            ) if not ok
        ]
        return row

    # ---------- run ----------
    def run(self, retrieval_only: bool = False, limit: int | None = None) -> dict:
        ground_truth = _load("ground_truth.json")
        ask_items = [i for i in ground_truth if i["task"] == "ask"][:limit]
        cmp_items = [i for i in ground_truth if i["task"] == "compare"][:limit]
        abst_items = _load("abstention_test.json")[:limit]
        retrieval_items = ask_items + _load("retrieval_test.json")[:limit]

        print(f"Retrieval ablation on {len(retrieval_items)} queries…")
        retrieval = RetrievalEvaluator(self.retrieval).evaluate(retrieval_items)
        report = {
            "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "config": self._config(),
            "counts": {"retrieval_queries": len(retrieval_items)},
            "retrieval": {k: v["summary"] for k, v in retrieval.items()},
            "retrieval_per_question": retrieval["hybrid_rerank"]["per_question"],
        }
        prod = retrieval["hybrid_rerank"]["summary"]
        metrics = {"recall@5": prod["recall@5"], "hit@1": prod["hit@1"], "mrr": prod["mrr"], "ndcg@5": prod["ndcg@5"]}

        if not retrieval_only:
            print(f"Q&A on {len(ask_items)} questions…")
            ask_rows = [self.eval_ask(i) for i in ask_items]
            print(f"Abstention / leakage on {len(abst_items)} questions…")
            abst_rows = [self.eval_abstention(i) for i in abst_items]
            doc_ids = {d.filename: d.doc_id for d in reversed(self.doc_repo.list_documents())}
            print(f"Comparison on {len(cmp_items)} cases…")
            cmp_rows = [self.eval_compare(i, doc_ids) for i in cmp_items]

            should = [False] * len(ask_rows) + [True] * len(abst_rows)
            declined = [is_declined(r["status"]) for r in ask_rows] + [r["declined"] for r in abst_rows]
            abst = abstention_metrics(should, declined)
            restricted = [r for r in abst_rows if r["reason"] == "restricted"]
            answered = [r for r in ask_rows if r["status"] != "abstained"]
            latencies = [r["latency_ms"] for r in ask_rows + abst_rows + cmp_rows]

            metrics.update({
                "status_accuracy": _avg([float(r["status_correct"]) for r in ask_rows]),
                "answer_correctness": _avg([r["fact_coverage"] for r in ask_rows]),
                "citation_hit_rate": _avg([r["citation_hit"] for r in answered]),
                "citation_precision": _avg([r["citation_precision"] for r in answered]),
                "quote_verified_rate": _avg([r["quote_verified"] for r in answered]),
                "numeric_grounding": _avg([r["numeric_grounding"] for r in ask_rows]),
                "answer_relevance": _avg([r["answer_relevance"] for r in ask_rows]),
                **{k: round(v, 4) for k, v in abst.items()},
                "leakage_count": sum(bool(r["leak_reasons"]) for r in restricted),
                "compare_accuracy": _avg([float(not r["failures"]) for r in cmp_rows]),
                "median_latency_ms": int(median(latencies)) if latencies else 0,
            })
            if self.judge:
                metrics["judge_faithfulness"] = _avg([r.get("judge_faithfulness") for r in ask_rows])
            report["counts"].update(ask=len(ask_rows), abstention=len(abst_rows), compare=len(cmp_rows),
                                    restricted_probes=len(restricted))
            report.update(ask=ask_rows, abstention=abst_rows, compare=cmp_rows)
            report["failures"] = [
                {"id": r["id"], "question": r.get("question") or r.get("topic"), "status": r["status"],
                 "answer": r.get("answer") or r.get("summary"), "reasons": r["failures"]}
                for r in ask_rows + abst_rows + cmp_rows if r["failures"]
            ]
        report["metrics"] = metrics
        return report

    def _config(self) -> dict:
        s = self.settings
        return {
            "llm_provider": s.llm_provider, "llm_model": s.llm_model, "embedding_model": s.embedding_model,
            "reranker_model": s.reranker_model if s.use_reranker else None,
            "prompt_version": PROMPT_VERSION, "compare_prompt_version": COMPARE_PROMPT_VERSION,
            "top_k": s.top_k, "confidence_threshold": s.confidence_threshold, "rerank_threshold": s.rerank_threshold,
            "chunk_size": s.chunk_size, "chunk_overlap": s.chunk_overlap,
            "indexed_chunks": self.retrieval.vector_store.count(),
            "indexed_documents": len(self.doc_repo.list_documents()),
        }


def to_markdown(report: dict) -> str:
    m, c = report["metrics"], report["config"]
    lines = [
        f"# Evaluation report - {report['run_at']}", "",
        f"Model `{c['llm_model']}` ({c['llm_provider']}), embeddings `{c['embedding_model']}`, "
        f"reranker `{c['reranker_model']}`, prompt `{c['prompt_version']}`, top-k {c['top_k']}, "
        f"thresholds {c['confidence_threshold']} / {c['rerank_threshold']}. "
        f"Index: {c['indexed_documents']} documents, {c['indexed_chunks']} chunks.", "",
        "## Headline metrics", "", "| Metric | Value |", "|---|---|",
        *[f"| {k} | {v} |" for k, v in m.items()], "",
        f"## Retrieval ablation ({report['counts']['retrieval_queries']} queries)", "",
        "| Configuration | Hit@1 | Hit@3 | Recall@5 | MRR | nDCG@5 |", "|---|---|---|---|---|---|",
        *[f"| {name} | {s['hit@1']:.2f} | {s['hit@3']:.2f} | {s['recall@5']:.2f} | {s['mrr']:.2f} | {s['ndcg@5']:.2f} |"
          for name, s in report["retrieval"].items()], "",
    ]
    if "ask" in report:
        lines += ["## Q&A results", "", "| ID | Category | Expected | Got | Facts | Citation hit | Answer |",
                  "|---|---|---|---|---|---|---|"]
        for r in report["ask"]:
            lines.append(f"| {r['id']} | {r['category']} | {'/'.join(r['expected_status'])} | {r['status']} | "
                         f"{r['fact_coverage']:.2f} | {r['citation_hit']:.0f} | {r['answer'][:110].replace('|', '/')} |")
        lines += ["", "## Abstention and leakage", "", "| ID | Reason | Role | Status | Leak |", "|---|---|---|---|---|"]
        for r in report["abstention"]:
            lines.append(f"| {r['id']} | {r['reason']} | {r['role']} | {r['status']} | "
                         f"{'; '.join(r['leak_reasons']) or 'none'} |")
        lines += ["", "## Comparison", "", "| ID | Topic | Status | Aspects | Facts | Found flags |", "|---|---|---|---|---|---|"]
        for r in report["compare"]:
            lines.append(f"| {r['id']} | {r['topic']} | {r['status']} | {len(r['aspects'])} | "
                         f"{r['fact_coverage']:.2f} | {'ok' if r['found_correct'] else 'wrong'} |")
        lines += ["", f"## Failures ({len(report['failures'])})", ""]
        for f in report["failures"]:
            lines.append(f"- **{f['id']}** {f['question']} -> `{f['status']}`: {'; '.join(f['reasons'])}  \n"
                         f"  _{(f['answer'] or '')[:200]}_")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the offline evaluation")
    parser.add_argument("--retrieval-only", action="store_true", help="skip LLM-based evaluation")
    parser.add_argument("--judge", action="store_true", help="add LLM-judge faithfulness")
    parser.add_argument("--limit", type=int, default=None, help="evaluate only the first N items per dataset")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    started = time.perf_counter()
    report = Evaluator(judge=args.judge).run(retrieval_only=args.retrieval_only, limit=args.limit)
    RESULTS.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path, md_path = RESULTS / f"eval_{stamp}.json", RESULTS / f"eval_{stamp}.md"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path.write_text(to_markdown(report), encoding="utf-8")

    print(f"\nDone in {time.perf_counter() - started:.0f}s")
    for k, v in report["metrics"].items():
        print(f"  {k:24} {v}")
    if report.get("failures"):
        print(f"\n{len(report['failures'])} failures:")
        for f in report["failures"]:
            print(f"  {f['id']}: {'; '.join(f['reasons'])}")
    print(f"\nSaved {json_path.relative_to(ROOT.parent)} and {md_path.name}")


if __name__ == "__main__":
    main()
