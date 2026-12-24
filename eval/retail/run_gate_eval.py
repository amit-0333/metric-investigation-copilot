import sys
import time

from src.detect import load_settings, load_known_events
from src.findings import build_findings
from src.memo import generate_checked_memo, load_llm_settings
from src.faithfulness import check_memo
from eval.inject_incidents import build_world


def main():
    seed = 31
    if len(sys.argv) > 1:
        seed = int(sys.argv[1])

    settings = load_settings()
    events = load_known_events()
    llm = load_llm_settings()

    print("BUILDING WORLD, seed", seed)
    con, log = build_world(seed, per_type=2)

    ## one incident of each type (the first day)
    picked = []
    seen = []
    for incident in log:
        if incident["type"] not in seen:
            seen.append(incident["type"])
            picked.append(incident)

    first_try = 0
    after_retry = 0
    fallback = 0
    shown_ok = 0

    for incident in picked:
        findings = build_findings(con, "revenue", incident["days"][0], settings, events)
        result = generate_checked_memo(findings, llm)
        ok = check_memo(result["text"], findings)["passed"]

        if ok:
            shown_ok = shown_ok + 1
        if result["source"] == "llm" and result["attempts"] == 1:
            first_try = first_try + 1
        elif result["source"] == "llm":
            after_retry = after_retry + 1
        else:
            fallback = fallback + 1

        print(incident["incident_id"], incident["type"], "| source:", result["source"], "| attempts:", result["attempts"], "| shown memo passes check:", ok)
        for problem in result["problems"]:
            print("   rejected:", problem)
            if len(result["rejected_texts"]) > 0:
                print("   key numbers: pct_change", findings["pct_change"], "| split", findings["orders_vs_revenue_per_order"], "| drivers", findings["drivers"])
            for rejected in result["rejected_texts"]:
                print("---- rejected memo ----")
                print(rejected)
                print("-----------------------")
        time.sleep(llm["seconds_between_calls"])

    print("")
    print("HEADLINE NUMBERS, seed", seed)
    print("memos shown:", len(picked))
    print("LLM memo passed on the first try:", first_try)
    print("LLM memo passed after one retry:", after_retry)
    print("fell back to the rule-based memo:", fallback)
    print("shown memos that pass the number check:", shown_ok, "of", len(picked))


main()