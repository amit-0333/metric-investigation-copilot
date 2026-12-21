from src.faithfulness import check_memo, tamper_memo
from src.memo import template_memo


def sample_findings():
    return {
        "metric": "revenue", "date": "2025-03-12", "observed": 29000.5, "baseline": 45922.9,
        "expected_low": 40000.0, "expected_high": 52000.0, "pct_change": -0.339, "z_score": -3.314,
        "direction": "down", "known_event": None, "flagged": True, "classification": "business_change",
        "failed_checks": [],
        "orders_vs_revenue_per_order": {
            "revenue_change": -16922.37, "orders_today": 415.0, "orders_baseline": 618.0,
            "orders_effect": -16411.57, "revenue_per_order_effect": -510.81, "main_driver": "orders",
        },
        "segment_alerts": [],
        "segments": {"device_name": [
            {"segment": "iPad POS", "value": 0.0, "baseline": 17545.155, "change": -17545.155, "change_share": 0.953, "is_driver": True}
        ]},
        "drivers": ["device_name = iPad POS"],
        "confidence": "medium",
    }


def test_template_memo_is_faithful():
    findings = sample_findings()
    result = check_memo(template_memo(findings), findings)
    assert result["passed"]


def test_invented_number_fails():
    findings = sample_findings()
    memo = template_memo(findings) + " We also lost 777 orders."
    result = check_memo(memo, findings)
    assert not result["passed"]
    assert "777" in result["bad_numbers"]


def test_dates_are_ignored():
    findings = sample_findings()
    memo = "On 2025-03-12 the iPad POS stopped. Compare with 2024-01-05."
    result = check_memo(memo, findings)
    assert result["bad_numbers"] == []


def test_percent_form_is_allowed():
    findings = sample_findings()
    memo = "Revenue fell 33.9% and iPad POS explains 95% of it."
    result = check_memo(memo, findings)
    assert result["bad_numbers"] == []


def test_k_suffix_is_allowed():
    findings = sample_findings()
    memo = "iPad POS lost about 17.5K in sales."
    result = check_memo(memo, findings)
    assert result["bad_numbers"] == []


def test_list_markers_are_ignored():
    findings = sample_findings()
    memo = "1. iPad POS stopped working\n2. Check the register today."
    result = check_memo(memo, findings)
    assert result["bad_numbers"] == []


def test_missing_driver_fails():
    findings = sample_findings()
    memo = "Revenue was down on 2025-03-12 by a large amount, please check the orders."
    result = check_memo(memo, findings)
    assert not result["passed"]
    assert result["missing_drivers"] == ["device_name = iPad POS"]


def test_tamper_is_caught():
    findings = sample_findings()
    memo = template_memo(findings)
    tampered = tamper_memo(memo, findings)
    assert tampered is not None
    assert tampered != memo
    assert not check_memo(tampered, findings)["passed"]

def test_hidden_space_in_driver_name_is_ok():
    findings = sample_findings()
    memo = "iPad\u00a0POS stopped working on this day, please check the register."
    result = check_memo(memo, findings)
    assert result["missing_drivers"] == []

def test_space_as_thousands_separator_is_ok():
    findings = sample_findings()
    memo = "iPad POS sales fell by 17\u202f545.155 dollars on this day."
    result = check_memo(memo, findings)
    assert result["bad_numbers"] == []