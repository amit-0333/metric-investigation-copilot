import re

DATE_REGEX = re.compile(r"\d{4}-\d{2}-\d{2}")
NUMBER_REGEX = re.compile(r"(\d[\d,]*(?:\.\d+)?)([kKmM]\b)?")

def normalize(memo):
    ## turn special hyphens and hidden spaces into normal ones
    memo = memo.replace("\u2011", "-").replace("\u2010", "-").replace("\u2212", "-")
    memo = re.sub(r"[^\S\n]+", " ", memo)
    ## join numbers written with a space as thousands separator, like "40 807.252"
    memo = re.sub(r"(?<=\d) (?=\d{3}\b)", "", memo)
    return memo

def clean_text(text):
    ## remove dates and list markers like "1." so they are not counted as numbers
    text = DATE_REGEX.sub(" ", text)
    text = re.sub(r"(?m)^\s*\d+[.)]\s", " ", text)
    return text


def extract_numbers(text):
    ## returns a list of (text, value) for every number in the text
    found = []
    for match in NUMBER_REGEX.finditer(clean_text(text)):
        value = float(match.group(1).replace(",", ""))
        suffix = match.group(2)
        if suffix is not None:
            if suffix.lower() == "k":
                value = value * 1000
            if suffix.lower() == "m":
                value = value * 1000000
        found.append((match.group(0), value))
    return found


def add_number(allowed, value):
    ## the number as it is (a small rounding difference is fine)
    for v in [value, abs(value)]:
        allowed.add((v, max(0.06, 0.005 * abs(v))))
    ## a fraction can be written as a percent (rounding to a whole percent is fine)
    if abs(value) <= 5:
        for p in [value * 100, abs(value * 100)]:
            allowed.add((p, 0.5))


def is_allowed(number, allowed):
    for value, limit in allowed:
        if abs(number - value) <= limit:
            return True
    return False


def walk(item, allowed):
    if isinstance(item, bool):
        return
    if isinstance(item, (int, float)):
        add_number(allowed, float(item))
    elif isinstance(item, str):
        ## parts of dates (year, month, day) are allowed
        for date in DATE_REGEX.findall(item):
            for part in date.split("-"):
                add_number(allowed, float(int(part)))
        for text, value in extract_numbers(item):
            add_number(allowed, value)
    elif isinstance(item, dict):
        for value in item.values():
            walk(value, allowed)
    elif isinstance(item, list):
        for value in item:
            walk(value, allowed)


def collect_allowed(findings):
    ## every number that appears anywhere in the findings
    allowed = set()
    walk(findings, allowed)
    if findings.get("observed") is not None and findings.get("baseline") is not None:
        add_number(allowed, float(findings["observed"]) - float(findings["baseline"]))
    return allowed




def check_memo(memo, findings):
    memo = normalize(memo)
    allowed = collect_allowed(findings)

    ## check 1: every number in the memo must exist in the findings
    bad_numbers = []
    for text, value in extract_numbers(memo):
        if not is_allowed(value, allowed):
            bad_numbers.append(text)

    ## check 2: for a business change, every driver must be named in the memo
    missing_drivers = []
    if findings["classification"] == "business_change":
        for driver in findings["drivers"]:
            segment = driver.split(" = ", 1)[1]
            if segment.lower() not in memo.lower():
                missing_drivers.append(driver)

    too_short = len(memo.strip()) < 40
    passed = len(bad_numbers) == 0 and len(missing_drivers) == 0 and not too_short
    return {"passed": passed, "bad_numbers": bad_numbers, "missing_drivers": missing_drivers}


def tamper_memo(memo, findings):
    memo = normalize(memo)
    ## change one number in the memo to a wrong value (used to test the checker)
    allowed = collect_allowed(findings)

    ## find where the dates are, so we do not touch them
    date_spans = []
    for match in DATE_REGEX.finditer(memo):
        date_spans.append((match.start(), match.end()))

    for match in NUMBER_REGEX.finditer(memo):
        start = match.start(1)
        end = match.end(1)

        inside_date = False
        for a, b in date_spans:
            if start >= a and end <= b:
                inside_date = True
        if inside_date:
            continue

        ## skip list markers like "1." at the start of a line
        line_start = memo.rfind("\n", 0, start) + 1
        is_marker = memo[line_start:start].strip() == "" and memo[end:end + 1] in [".", ")"]
        if is_marker:
            continue

        value = float(match.group(1).replace(",", ""))
        new_value = round(value * 1.37 + 7)
        while is_allowed(new_value, allowed):
            new_value = new_value + 11
        return memo[:start] + str(new_value) + memo[end:]

    return None