import json
from src.faithfulness import collect_allowed, check_memo

findings = json.load(open("eval/results/example_findings.json"))
memo = "iPad POS orders dropped from 618 to 415, a decline of 203 orders."
print(check_memo(memo, findings))

allowed = collect_allowed(findings)
close = sorted(set([round(v, 3) for v, limit in allowed if abs(v - 203) <= 0.015 * 203]))
print("allowed numbers within 1.5 percent of 203:", close)