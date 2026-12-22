import os
import sys
import random

import pandas as pd
import streamlit as st

## let the app find the src and eval folders
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.metrics import get_connection, get_metric
from src.detect import load_settings, load_known_events, detect_changes, get_event_days
from src.findings import build_findings
from src.decompose import ADDITIVE_METRICS
from src.memo import template_memo, generate_checked_memo, load_llm_settings
from src.faithfulness import check_memo
from eval.inject_incidents import INCIDENT_TYPES, make_world_connection, apply_incident
from eval.score import check_cause

st.set_page_config(page_title="Metric Investigation Copilot", layout="wide")

REAL_DATA = "Real data (no changes)"


@st.cache_resource(max_entries=2)
def get_demo_world(incident_type, day_text):
    ## a copy of the data in memory with one planted incident (the real database is not changed)
    con = make_world_connection()
    details = apply_incident(con, incident_type, [day_text], random.Random(1))
    return con, details


def get_chart_data(con, metric, day_text, settings, events):
    ## the 45 days before and 7 days after the chosen day, with the normal level
    daily = get_metric(con, metric)
    result = detect_changes(
        daily,
        weeks_back=settings["weeks_back"],
        z_threshold=settings["z_threshold"],
        min_pct_change=settings["min_pct_change"],
        history_days=settings["history_days"],
        ignore_days=get_event_days(events),
    )
    center = pd.to_datetime(day_text)
    window = result[(result["sale_date"] >= center - pd.Timedelta(days=45)) & (result["sale_date"] <= center + pd.Timedelta(days=7))]
    return window[["sale_date", "value", "baseline"]].set_index("sale_date")


def investigate(metric, day_text, scenario, use_llm, settings, events, llm_settings):
    details = None
    if scenario == REAL_DATA:
        con = get_connection()
    else:
        world, details = get_demo_world(scenario, day_text)
        con = world.cursor()

    try:
        findings = build_findings(con, metric, day_text, settings, events)
        chart = get_chart_data(con, metric, day_text, settings, events)
    finally:
        con.close()

    if use_llm:
        memo = generate_checked_memo(findings, llm_settings)
    else:
        memo = {"text": template_memo(findings), "source": "template", "attempts": 0, "problems": []}

    check = check_memo(memo["text"], findings)

    answer_key = None
    if details is not None:
        incident = {"kind": INCIDENT_TYPES[scenario]}
        incident.update(details)
        answer_key = {"details": details, "cause_found": check_cause(incident, findings)}

    return {"findings": findings, "chart": chart, "memo": memo, "check": check, "answer_key": answer_key, "scenario": scenario}


def show_verdict(findings):
    classification = findings["classification"]
    if classification == "business_change":
        st.error("Business change: something real changed.")
    elif classification == "data_issue":
        st.warning("Data issue: fix the data before acting on this number.")
    elif classification == "known_event":
        st.info("Known event: " + str(findings["known_event"]) + ". This change is expected.")
    else:
        st.success("No unusual change.")


def show_numbers(findings):
    col1, col2, col3, col4 = st.columns(4)
    observed = findings["observed"]
    baseline = findings["baseline"]
    col1.metric("Observed", "n/a" if observed is None else "{:,.0f}".format(observed))
    col2.metric("Expected", "n/a" if baseline is None else "{:,.0f}".format(baseline))
    pct = findings["pct_change"]
    col3.metric("Change", "n/a" if pct is None else "{:+.1f}%".format(pct * 100))
    z = findings["z_score"]
    col4.metric("z-score", "n/a" if z is None else "{:.2f}".format(z))


def show_details(findings):
    if len(findings["failed_checks"]) > 0:
        st.subheader("Data checks that failed")
        st.dataframe(pd.DataFrame(findings["failed_checks"]), hide_index=True)

    if len(findings["drivers"]) > 0:
        st.subheader("Drivers")
        for driver in findings["drivers"]:
            st.write("- " + driver)

    if len(findings.get("segment_alerts", [])) > 0:
        st.subheader("Segments that fell much more than the total")
        st.dataframe(pd.DataFrame(findings["segment_alerts"]), hide_index=True)

    split = findings["orders_vs_revenue_per_order"]
    if split is not None:
        st.subheader("Orders or revenue per order?")
        col1, col2, col3 = st.columns(3)
        col1.metric("Revenue change", "{:,.0f}".format(split["revenue_change"]))
        col2.metric("From orders", "{:,.0f}".format(split["orders_effect"]))
        col3.metric("From revenue per order", "{:,.0f}".format(split["revenue_per_order_effect"]))

    if len(findings["segments"]) > 0:
        with st.expander("Top segments by change"):
            for dimension, rows in findings["segments"].items():
                st.write(dimension)
                st.dataframe(pd.DataFrame(rows), hide_index=True)


def show_memo(memo, check):
    st.subheader("Decision memo")
    ## escape the dollar sign, so it is not shown as math
    text = memo["text"].replace("$", "\\$").replace("\n", "  \n")
    st.markdown(text)

    if memo["source"] == "llm":
        st.caption("Written by the LLM. Attempts: " + str(memo["attempts"]))
    else:
        st.caption("Rule-based memo (no LLM used, or the LLM memo failed the number check).")
    if len(memo["problems"]) > 0:
        with st.expander("Why the LLM memo was rejected"):
            for problem in memo["problems"]:
                st.write(problem)

    if check["passed"]:
        st.success("Number check passed: every number in the memo exists in the findings.")
    else:
        st.error("Number check failed: " + str(check))


## ---------- the page ----------
settings = load_settings()
events = load_known_events()
llm_settings = load_llm_settings()

st.title("Metric Investigation Copilot")
st.write("Pick a metric and a day. The tool checks if the change is real, checks the data, finds the cause, and writes a memo. All numbers come from SQL. The LLM only writes the words, and every number it writes is checked.")

with st.sidebar:
    st.header("Choose")
    metric = st.selectbox("Metric", ADDITIVE_METRICS)
    day = st.date_input("Day", value=pd.to_datetime("2025-03-12"), min_value=pd.to_datetime("2024-03-01"), max_value=pd.to_datetime("2025-12-31"))
    scenario = st.selectbox("Scenario", [REAL_DATA] + list(INCIDENT_TYPES.keys()))
    st.caption("Any scenario except real data plants one incident on the chosen day, in memory only. The first time takes about a minute.")
    use_llm = st.checkbox("Write the memo with the LLM", value=False)
    go = st.button("Investigate")

if go:
    with st.spinner("Investigating..."):
        try:
            st.session_state["result"] = investigate(metric, day.strftime("%Y-%m-%d"), scenario, use_llm, settings, events, llm_settings)
        except Exception as error:
            st.session_state["result"] = None
            st.error("Something went wrong: " + str(error))

result = st.session_state.get("result")
if result is not None:
    findings = result["findings"]
    st.header(findings["metric"] + " on " + findings["date"])
    show_verdict(findings)
    show_numbers(findings)
    st.line_chart(result["chart"])
    show_details(findings)
    show_memo(result["memo"], result["check"])

    if result["answer_key"] is not None:
        st.subheader("Answer key (planted incident)")
        st.write("Planted: " + result["scenario"] + " | target: " + str(result["answer_key"]["details"]["target"]))
        if result["answer_key"]["cause_found"]:
            st.success("The tool found the planted cause.")
        else:
            st.error("The tool did not find the planted cause.")

    with st.expander("Full findings (JSON)"):
        st.json(findings)