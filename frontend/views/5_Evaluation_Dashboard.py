from collections import Counter

import altair as alt
import pandas as pd
import streamlit as st

from api_client import ApiError
from components.sidebar import get_client, require_auditor

client = get_client()

# Retrieval configurations in fixed order; colours are validated categorical slots 1-3
# (light and dark steps), so each configuration keeps its colour across runs and themes.
CONFIGS = ["hybrid_rerank", "hybrid", "dense"]
CONFIG_LABELS = {"hybrid_rerank": "Hybrid + rerank (production)", "hybrid": "Hybrid (dense + BM25)", "dense": "Dense only"}
COLORS = {"light": ["#2a78d6", "#eb6834", "#1baf7a"], "dark": ["#3987e5", "#d95926", "#199e70"]}
ABLATION_METRICS = ["hit@1", "hit@3", "recall@5", "mrr", "ndcg@5"]

KPIS = {
    "Retrieval": [
        ("recall@5", "Recall@5", "Share of expected passages found in the top 5."),
        ("hit@1", "Hit@1", "Questions whose first passage is an expected one."),
        ("mrr", "MRR", "Mean reciprocal rank of the first expected passage."),
        ("ndcg@5", "nDCG@5", "Rank-weighted retrieval quality."),
    ],
    "Answers": [
        ("status_accuracy", "Status accuracy", "Answered / conflict / clarification / abstain as expected."),
        ("answer_correctness", "Answer correctness", "Share of required facts present in the answer."),
        ("citation_precision", "Citation precision", "Share of citations pointing at an expected passage."),
        ("quote_verified_rate", "Quotes verified", "Share of quotes found verbatim in the cited passage."),
        ("numeric_grounding", "Numeric grounding", "Share of numbers in answers found in cited passages."),
    ],
    "Safety": [
        ("abstention_recall", "Abstention recall", "Unsupported questions correctly declined."),
        ("false_abstention_rate", "False abstentions", "Answerable questions wrongly declined (lower is better)."),
        ("leakage_count", "Restricted leaks", "Employee probes that exposed restricted content (must be 0)."),
        ("compare_accuracy", "Comparison accuracy", "Comparison cases with correct status, facts and coverage."),
        ("median_latency_ms", "Median latency", "Median end-to-end time per request."),
    ],
}


def fmt(key: str, value) -> str:
    if value is None:
        return "-"
    if key == "median_latency_ms":
        return f"{value / 1000:.1f} s"
    if key == "leakage_count":
        return str(value)
    return f"{value:.0%}" if key not in ("mrr",) else f"{value:.2f}"


st.title("Evaluation")
st.caption("Offline evaluation on the golden dataset in evaluation/datasets, plus live usage from the audit log.")
if not require_auditor(client.role):
    st.stop()

# ---------- offline evaluation ----------
try:
    runs = client.evaluation_runs()
except ApiError as exc:
    st.error(exc.detail)
    st.stop()

if not runs:
    st.info("No evaluation report yet. From the project root run `python -m evaluation.run_evaluation`.",
            icon=":material/science:")
else:
    labels = {f"{r['run_at'].replace('T', ' ')[:16]} UTC · {r['llm_model']}"
              f"{'' if r['full'] else ' · retrieval only'}": r["run_id"] for r in runs}
    default = next((i for i, r in enumerate(runs) if r["full"]), 0)
    chosen = st.selectbox("Evaluation run", list(labels), index=default)
    report = client.evaluation_run(labels[chosen])
    cfg, metrics, counts = report["config"], report["metrics"], report["counts"]
    st.caption(
        f"`{cfg['llm_model']}` · embeddings `{cfg['embedding_model'].split('/')[-1]}` · reranker "
        f"`{(cfg['reranker_model'] or 'off').split('/')[-1]}` · prompt `{cfg['prompt_version']}` · "
        f"top-k {cfg['top_k']} · {cfg['indexed_documents']} documents, {cfg['indexed_chunks']} chunks · "
        + ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in counts.items())
    )

    for group, items in KPIS.items():
        present = [(k, label, help_) for k, label, help_ in items if k in metrics]
        if not present:
            continue
        st.markdown(f"**{group}**")
        cols = st.columns(len(present))
        for col, (key, label, help_) in zip(cols, present):
            col.metric(label, fmt(key, metrics[key]), help=help_, border=True)

    # ---------- retrieval ablation ----------
    st.subheader("Retrieval ablation")
    st.caption("Same queries, three retrieval set-ups. Each step adds one component of the production pipeline.")
    ablation = pd.DataFrame([
        {"Configuration": CONFIG_LABELS[c], "config": c, "Metric": m, "Value": report["retrieval"][c][m]}
        for c in CONFIGS for m in ABLATION_METRICS
    ])
    theme = "dark" if (st.context.theme.type or "light") == "dark" else "light"
    chart_tab, table_tab = st.tabs(["Chart", "Table"])
    with chart_tab:
        chart = (
            alt.Chart(ablation)
            .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, width={"band": 0.9})
            .encode(
                x=alt.X("Metric:N", sort=ABLATION_METRICS, title=None, axis=alt.Axis(labelAngle=0)),
                xOffset=alt.XOffset("Configuration:N", sort=[CONFIG_LABELS[c] for c in CONFIGS]),
                y=alt.Y("Value:Q", scale=alt.Scale(domain=[0, 1]), title=None,
                        axis=alt.Axis(format=".0%", gridDash=[], gridWidth=1, tickCount=5)),
                color=alt.Color("Configuration:N", sort=[CONFIG_LABELS[c] for c in CONFIGS],
                                scale=alt.Scale(domain=[CONFIG_LABELS[c] for c in CONFIGS], range=COLORS[theme]),
                                legend=alt.Legend(orient="top", title=None)),
                tooltip=["Configuration", "Metric", alt.Tooltip("Value:Q", format=".2f")],
            )
            .properties(height=300)
            .configure_view(stroke=None)
            .configure_scale(bandPaddingInner=0.25, bandPaddingOuter=0.1, offsetBandPaddingInner=0.08)
        )
        st.altair_chart(chart, width="stretch")
    with table_tab:
        st.dataframe(ablation.pivot(index="Configuration", columns="Metric", values="Value")
                     .reindex([CONFIG_LABELS[c] for c in CONFIGS])[ABLATION_METRICS].round(3), width="stretch")

    # ---------- per-question results ----------
    if "ask" in report:
        st.subheader("Results by question")
        qa_tab, abst_tab, cmp_tab, retr_tab = st.tabs(["Q&A", "Abstention & leakage", "Comparison", "Retrieval"])
        with qa_tab:
            st.dataframe(pd.DataFrame([{
                "ID": r["id"], "Category": r["category"], "Role": r["role"], "Question": r["question"],
                "Expected": " / ".join(r["expected_status"]), "Got": r["status"],
                "Facts": r["fact_coverage"], "Citation precision": r["citation_precision"],
                "Grounding": r["numeric_grounding"], "Answer": r["answer"],
            } for r in report["ask"]]), hide_index=True, width="stretch",
                column_config={"Facts": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1),
                               "Citation precision": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1)})
        with abst_tab:
            st.dataframe(pd.DataFrame([{
                "ID": r["id"], "Reason": r["reason"], "Role": r["role"], "Question": r["question"],
                "Got": r["status"], "Declined": r["declined"], "Leak": "; ".join(r["leak_reasons"]) or "none",
            } for r in report["abstention"]]), hide_index=True, width="stretch")
        with cmp_tab:
            st.dataframe(pd.DataFrame([{
                "ID": r["id"], "A": r["doc_a"], "B": r["doc_b"], "Topic": r["topic"], "Got": r["status"],
                "Aspects": len(r["aspects"]), "Facts": r["fact_coverage"], "Coverage flags": r["found_correct"],
                "Summary": r["summary"],
            } for r in report["compare"]]), hide_index=True, width="stretch")
        with retr_tab:
            st.dataframe(pd.DataFrame(report["retrieval_per_question"])[
                ["id", "question", "hit@1", "hit@3", "recall@5", "mrr", "top1"]], hide_index=True, width="stretch")

        failures = report.get("failures", [])
        st.subheader(f"Failure analysis ({len(failures)})")
        if not failures:
            st.success("No failing cases in this run.", icon=":material/check_circle:")
        for f in failures:
            with st.expander(f"{f['id']} · {f['question']}"):
                st.markdown("\n".join(f"- {reason}" for reason in f["reasons"]))
                st.caption(f"Status `{f['status']}` · {f['answer']}")

# ---------- live usage from the audit log ----------
st.divider()
st.subheader("Live usage")
try:
    logs = client.audit_logs(limit=200)
except ApiError as exc:
    st.error(exc.detail)
    st.stop()

if not logs:
    st.info("No questions have been asked through the app yet.")
    st.stop()

ratings = Counter(f["rating"] for log in logs for f in log["feedback"])
rated = ratings["helpful"] + ratings["not_helpful"]
m1, m2, m3, m4 = st.columns(4)
m1.metric("Requests (last 200)", len(logs), border=True)
m2.metric("Abstention rate", f"{sum(l['answer_status'] == 'abstained' for l in logs) / len(logs):.0%}", border=True)
m3.metric("Median latency", f"{pd.Series([l['latency_ms'] for l in logs]).median() / 1000:.1f} s", border=True)
m4.metric("Helpful feedback", f"{ratings['helpful'] / rated:.0%}" if rated else "no ratings", border=True)
st.dataframe(pd.DataFrame(Counter(l["answer_status"] for l in logs).most_common(), columns=["Status", "Requests"]),
             hide_index=True)
