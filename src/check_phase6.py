import json
from src.memo import template_memo, generate_memo, load_llm_settings
from src.faithfulness import check_memo

## the findings saved in Phase 4 (iPad POS what-if)
findings = json.load(open("eval/results/example_findings.json"))
print("classification:", findings["classification"], "| drivers:", findings["drivers"])

print("")
print("1. TEMPLATE MEMO (no LLM)")
template = template_memo(findings)
print(template)
print(check_memo(template, findings))

print("")
print("2. LLM MEMO")
llm = load_llm_settings()
text, source, error = generate_memo(findings, llm)
print("source:", source)
if error != "":
    print("error:", error)
print(text)
print(check_memo(text, findings))
print("has ipad pos:", "ipad pos" in text.lower())
print("non-ascii characters:", [hex(ord(c)) for c in text if ord(c) > 127][:10])