import json
import os
import time
import requests
import yaml
from dotenv import load_dotenv
from src.faithfulness import check_memo

load_dotenv()

RULES = """You write a short decision memo for a retail business team.
Use ONLY the facts in the JSON below.
Rules:
- Use only numbers that appear in the JSON. Never calculate a new number.
- A value like 0.339 in a field named pct_change or change_share means 33.9 percent. Write it as a percent.
- Write dates exactly as they appear in the JSON (YYYY-MM-DD).
- Do not mention how long the baseline window is.
- Do not name any store, region, category, device or payment method that is not in the JSON.
- Never add, subtract or divide numbers yourself. For the change in orders, use the fields in derived.
- orders_effect and revenue_per_order_effect are dollar amounts of the revenue change. They are not a number of orders and not the revenue per order itself.
- Do not use numbered lists. Use short paragraphs or lines that start with a dash.
- If classification is data_issue, say the data should be fixed before anyone acts on the revenue number.
- If classification is known_event, say the change is expected because of the event.
- If classification is no_change, say nothing unusual happened.
- Maximum 170 words. Plain text, no markdown tables, no bold.
Use these sections: Headline, What changed, Likely cause, Confidence and caveats, Next steps, What would prove this wrong.
JSON:
"""


def load_llm_settings():
    config = yaml.safe_load(open("config.yaml"))
    return config["llm"]


def money(value):
    return "${:,.0f}".format(abs(value))


def percent(value):
    return "{:.1f}%".format(abs(value) * 100)


def describe_driver(findings, driver):
    ## one sentence for each driver
    dimension, segment = driver.split(" = ", 1)

    for alert in findings.get("segment_alerts", []):
        if alert["dimension"] == dimension and alert["segment"] == segment:
            return segment + " (" + dimension + ") fell " + percent(alert["segment_pct"]) + " against its normal level, while the total moved " + percent(alert["total_pct"]) + "."

    for row in findings["segments"].get(dimension, []):
        if row["segment"] == segment:
            return segment + " (" + dimension + ") explains " + percent(row["change_share"]) + " of the change."

    return segment + " (" + dimension + ") is the main segment behind the change."


def template_memo(findings):
    ## a memo built from rules only, no LLM. Used when the API fails.
    date = findings["date"]
    classification = findings["classification"]
    lines = []

    if findings["observed"] is None or findings["baseline"] is None:
        return "Headline: There is not enough data to judge " + date + "."

    observed = money(findings["observed"])
    baseline = money(findings["baseline"])
    change = percent(findings["pct_change"])
    direction = findings["direction"]

    if classification == "no_change":
        lines.append("Headline: Nothing unusual happened on " + date + ".")
        lines.append("What changed: Revenue was " + observed + ", close to the expected " + baseline + ".")
        lines.append("Next steps: No action needed.")
        return "\n".join(lines)

    if classification == "known_event":
        lines.append("Headline: " + date + " is a known event (" + str(findings["known_event"]) + ").")
        lines.append("What changed: Revenue was " + observed + ", " + direction + " " + change + " from the usual " + baseline + ". This change is expected because of the event.")
        lines.append("Next steps: No investigation needed unless the size of the change looks wrong for this event.")
        return "\n".join(lines)

    lines.append("Headline: Revenue on " + date + " was " + observed + ", " + direction + " " + change + " from the expected " + baseline + ".")

    if classification == "data_issue":
        lines.append("What changed: One or more data quality checks failed, so the revenue number may be wrong.")
        lines.append("Likely cause:")
        for check in findings["failed_checks"]:
            lines.append("- " + check["check"] + ": " + check["detail"])
        lines.append("Confidence and caveats: Confidence is " + str(findings["confidence"]) + ". Treat the revenue number as unreliable until the data is fixed.")
        lines.append("Next steps: Fix the data issue first. Ask the data team to check the feed for this day, then run the investigation again.")
        lines.append("What would prove this wrong: The same numbers appear in the source system.")
        return "\n".join(lines)

    ## business change
    lines.append("What changed: Revenue moved outside its normal range.")
    lines.append("Likely cause:")
    for driver in findings["drivers"]:
        lines.append("- " + describe_driver(findings, driver))
    split = findings.get("orders_vs_revenue_per_order")
    if split is not None:
        lines.append("Of the revenue change of " + money(split["revenue_change"]) + ", orders account for " + money(split["orders_effect"]) + " and revenue per order for " + money(split["revenue_per_order_effect"]) + ". The main driver is " + split["main_driver"].replace("_", " ") + ".")
    lines.append("Confidence and caveats: Confidence is " + str(findings["confidence"]) + ".")
    lines.append("Next steps: Check with the owner of the affected segment (outage, stock, pricing or promotion) and confirm whether the cause is known.")
    lines.append("What would prove this wrong: The segment looks normal in the source system, or the drop is spread evenly across all segments.")
    return "\n".join(lines)


def build_prompt(findings):
    return RULES + json.dumps(findings, indent=1)


def call_llm(prompt, llm_settings):
    api_key = os.getenv("LLM_API_KEY")
    if not api_key:
        raise ValueError("LLM_API_KEY is missing in the .env file")
    model = llm_settings["model"]

    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": "Bearer " + api_key, "Content-Type": "application/json"}
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2,
        "max_tokens": 4000,
        "reasoning_effort": "low",
    }

    last_error = ""
    for attempt in range(llm_settings["max_retries"]):
        response = requests.post(url, headers=headers, json=body, timeout=60)
        if response.status_code == 200:
            data = response.json()
            choice = data["choices"][0]
            text = choice["message"]["content"]
            if choice.get("finish_reason") != "stop":
                raise ValueError("answer was cut off, finish reason: " + str(choice.get("finish_reason")) + ", usage: " + str(data.get("usage")))
            if text is None or text.strip() == "":
                raise ValueError("the model returned an empty answer")
            return text.strip()

        last_error = "HTTP " + str(response.status_code) + ": " + response.text[:200]

        ## some models do not support reasoning_effort, so try again without it
        if response.status_code == 400 and "reasoning_effort" in body:
            del body["reasoning_effort"]
            continue

        if response.status_code in [429, 500, 503]:
            time.sleep(20 * (attempt + 1))
        else:
            break
    raise ValueError(last_error)


def generate_memo(findings, llm_settings):
    ## returns (memo text, source, error). If the LLM fails we use the template memo.
    try:
        text = call_llm(build_prompt(findings), llm_settings)
        return text, "llm", ""
    except Exception as error:
        return template_memo(findings), "template", str(error)

def generate_checked_memo(findings, llm_settings, max_tries=2):
    ## write the memo with the LLM, check the numbers, retry once, then use the template memo
    problems = []
    rejected_texts = []
    for attempt in range(1, max_tries + 1):
        text, source, error = generate_memo(findings, llm_settings)

        ## the API failed, so retrying will not help
        if source != "llm":
            problems.append("attempt " + str(attempt) + ": " + error)
            break

        check = check_memo(text, findings)
        if check["passed"]:
            return {"text": text, "source": "llm", "attempts": attempt, "problems": problems, "rejected_texts": rejected_texts}

        problems.append("attempt " + str(attempt) + ": bad numbers " + str(check["bad_numbers"]) + ", missing drivers " + str(check["missing_drivers"]))
        rejected_texts.append(text)

    return {"text": template_memo(findings), "source": "template", "attempts": len(problems), "problems": problems, "rejected_texts": rejected_texts}