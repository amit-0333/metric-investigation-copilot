import sys
import json
import os
import time

from src.detect import load_settings, load_known_events
from src.findings import build_findings
from src.memo import template_memo, generate_memo, load_llm_settings
from src.faithfulness import check_memo, tamper_memo
from eval.inject_incidents import build_world


def main():
    settings = load_settings()
    events = load_known_events()
    llm = load_llm_settings()

    ## the seed can be given on the command line, for example: python -m eval.run_memo_eval 22
    seed = 21
    if len(sys.argv) > 1:
        seed = int(sys.argv[1])
    cache_file = "eval/results/memos_seed" + str(seed) + ".json"

    print("BUILDING WORLD, seed", seed)
    con, log = build_world(seed, per_type=2)

    ## one incident of each type (the first day)
    picked = []
    seen = []
    for incident in log:
        if incident["type"] not in seen:
            seen.append(incident["type"])
            picked.append(incident)

    ## memos from earlier runs are reused, so a rerun does not use the API quota again
    cache = {}
    if os.path.exists(cache_file):
        cache = json.load(open(cache_file))

    rows = []
    for incident in picked:
        key = incident["incident_id"]
        findings = build_findings(con, "revenue", incident["days"][0], settings, events)

        template_text = template_memo(findings)
        template_ok = check_memo(template_text, findings)["passed"]

        if key in cache:
            text = cache[key]["text"]
            seconds = cache[key]["seconds"]
            source = "llm"
            error = ""
        else:
            started = time.time()
            text, source, error = generate_memo(findings, llm)
            seconds = round(time.time() - started, 2)
            if source == "llm":
                cache[key] = {"text": text, "seconds": seconds}
                file = open(cache_file, "w")
                json.dump(cache, file, indent=2)
                file.close()
                time.sleep(llm["seconds_between_calls"])

        result = check_memo(text, findings)

        ## tamper test: change one number and see if the checker catches it
        tampered = tamper_memo(text, findings)
        tamper_caught = None
        if tampered is not None:
            tamper_caught = not check_memo(tampered, findings)["passed"]

        rows.append({
            "incident": key,
            "type": incident["type"],
            "source": source,
            "faithful": result["passed"],
            "template_ok": template_ok,
            "tamper_caught": tamper_caught,
            "words": len(text.split()),
            "seconds": seconds,
        })
        print(key, incident["type"], "| source:", source, "| faithful:", result["passed"], "| bad numbers:", result["bad_numbers"], "| missing drivers:", result["missing_drivers"])
        if error != "":
            print("   error:", error)
        if not result["passed"]:
            print("---- memo ----")
            print(text)
            print("--------------")

    llm_rows = [r for r in rows if r["source"] == "llm"]
    faithful = len([r for r in llm_rows if r["faithful"]])
    template_count = len([r for r in rows if r["template_ok"]])
    tamper_rows = [r for r in rows if r["tamper_caught"] is not None]
    tamper_count = len([r for r in tamper_rows if r["tamper_caught"]])

    print("")
    print("HEADLINE NUMBERS, seed", seed)
    print("incidents:", len(rows))
    print("memos written by the LLM:", len(llm_rows), "| fell back to template:", len(rows) - len(llm_rows))
    print("LLM memos faithful:", faithful, "of", len(llm_rows))
    print("template memos faithful:", template_count, "of", len(rows))
    print("tampered memos caught by the checker:", tamper_count, "of", len(tamper_rows))
    if len(llm_rows) > 0:
        average_words = sum([r["words"] for r in llm_rows]) / len(llm_rows)
        average_seconds = sum([r["seconds"] for r in llm_rows]) / len(llm_rows)
        print("average memo length (words):", round(average_words))
        print("average seconds per memo:", round(average_seconds, 1))

    summary = {
        "seed": seed,
        "incidents": len(rows),
        "llm_memos": len(llm_rows),
        "llm_faithful": faithful,
        "template_faithful": template_count,
        "tampered": len(tamper_rows),
        "tamper_caught": tamper_count,
    }
    file = open("eval/results/memo_eval_summary_seed" + str(seed) + ".json", "w")
    json.dump(summary, file, indent=2)
    file.close()


main()