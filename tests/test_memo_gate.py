import src.memo as memo_module
from src.memo import generate_checked_memo
from src.faithfulness import check_memo
from tests.test_faithfulness import sample_findings

GOOD = "Revenue fell 33.9% and iPad POS explains 95% of it, please check the register today."
BAD = "We lost 777 orders at iPad POS today, please check the register."


def make_fake(answers):
    ## a fake LLM that returns the given answers one by one
    def fake(findings, llm_settings):
        return answers.pop(0)
    return fake


def test_gate_accepts_good_memo_first_try(monkeypatch):
    monkeypatch.setattr(memo_module, "generate_memo", make_fake([(GOOD, "llm", "")]))
    result = generate_checked_memo(sample_findings(), {})
    assert result["source"] == "llm"
    assert result["attempts"] == 1


def test_gate_retries_once(monkeypatch):
    monkeypatch.setattr(memo_module, "generate_memo", make_fake([(BAD, "llm", ""), (GOOD, "llm", "")]))
    result = generate_checked_memo(sample_findings(), {})
    assert result["source"] == "llm"
    assert result["attempts"] == 2
    assert len(result["problems"]) == 1


def test_gate_falls_back_to_template_after_two_bad_memos(monkeypatch):
    monkeypatch.setattr(memo_module, "generate_memo", make_fake([(BAD, "llm", ""), (BAD, "llm", "")]))
    findings = sample_findings()
    result = generate_checked_memo(findings, {})
    assert result["source"] == "template"
    assert check_memo(result["text"], findings)["passed"]


def test_gate_falls_back_when_api_fails(monkeypatch):
    monkeypatch.setattr(memo_module, "generate_memo", make_fake([("template text", "template", "HTTP 429")]))
    result = generate_checked_memo(sample_findings(), {})
    assert result["source"] == "template"
    assert "HTTP 429" in result["problems"][0]