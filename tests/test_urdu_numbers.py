"""Tests for the Nov 2026 voice-transcript fix (Urdu number words).

Live voice test 29 Nov 2026: the uploaded clip transcribed to Urdu script
with amounts as words ("احمد کو تین ہزار کی سیل کی ہزار مل گئے") and the
parser stalled on a clarification question with no way to answer it on the
page — while the identical sentence typed in Roman Urdu with digits parsed
perfectly. Fix is two layers, like the earlier eval fixes:
  1. deterministic: `_normalize_urdu_numbers` turns Urdu word-amounts into
     digits before any Groq call, so the model sees the form it handles;
  2. prompt: both system prompts now carry Urdu-script role words and a
     worked Urdu-script example.
Plus a clarification-answer box on the Voice & Image page (UI-level, tested
by the live retest, not here).
"""
import json
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.ai import parser


# ---------- 1. normalizer: exact conversions ----------

NORMALIZE_CASES = [
    # The failing live transcript, verbatim.
    ("احمد کو تین ہزار کی سیل کی ہزار مل گئے", "احمد کو 3000 کی سیل کی 1000 مل گئے"),
    ("بلال کو دس ہزار کی سیل کی پانچ ہزار مل گئے", "بلال کو 10000 کی سیل کی 5000 مل گئے"),
    ("حسن نے ڈھائی ہزار کا سامان لیا", "حسن نے 2500 کا سامان لیا"),
    ("فاطمہ کو پانچ سو کی سیل کی", "فاطمہ کو 500 کی سیل کی"),
    # South Asian grouping.
    ("تین ہزار پانچ سو", "3500"),
    ("دو لاکھ پچاس ہزار", "250000"),
    ("تین ہزار پانچ", "3005"),
    ("پانچ سو پچاس", "550"),
    # Half words.
    ("ساڑھے تین ہزار", "3500"),
    ("ساڑھے ہزار", "1500"),
    ("ڈیڑھ سو", "150"),
    # Digits + Urdu unit.
    ("احمد کو 3 ہزار کی سیل کی", "احمد کو 3000 کی سیل کی"),
    # Bare number word + currency.
    ("پانچ روپے", "5 روپے"),
]


@pytest.mark.parametrize("text,want", NORMALIZE_CASES)
def test_normalize_urdu_numbers(text, want):
    assert parser._normalize_urdu_numbers(text) == want


# ---------- 1b. normalizer: leaves everything else alone ----------

UNTOUCHED = [
    "Ahmed ne 5000 ka saman liya aur 2000 de diye",
    "Faisal ne dhai hazar ka saman liya aur paanch sau de diye",
    "Ahmed 5000 2000",
    "احمد نے 5000 کا سامان لیا اور 2000 دیے",
    "سو جاؤ",  # "سو" here is sleep, not 100
    "ایک دن",
    "hello kaise ho",
]


@pytest.mark.parametrize("text", UNTOUCHED)
def test_normalizer_leaves_other_text_untouched(text):
    assert parser._normalize_urdu_numbers(text) == text


def test_normalizer_keeps_two_word_amounts_separate():
    # "احمد تین ہزار ہزار" is two amounts with no roles: normalization must
    # NOT merge them into one number, so the bare-numbers guard still refuses.
    assert parser._normalize_urdu_numbers("احمد تین ہزار ہزار") == "احمد 3000 1000"


# ---------- 2. normalized transcript reaches the model with digits ----------

def _fake_openai_module(content, calls=None):
    class FakeMessage:
        def __init__(self):
            self.content = content

    class FakeChoice:
        def __init__(self):
            self.message = FakeMessage()
            self.finish_reason = "stop"

    class FakeResponse:
        def __init__(self):
            self.choices = [FakeChoice()]

    class FakeCompletions:
        def create(self, **kwargs):
            if calls is not None:
                calls.append(kwargs)
            return FakeResponse()

    class FakeChat:
        def __init__(self):
            self.completions = FakeCompletions()

    class FakeOpenAI:
        def __init__(self, **kwargs):
            self.chat = FakeChat()

    module = types.ModuleType("openai")
    module.OpenAI = FakeOpenAI
    return module


def _multi(items):
    return json.dumps({
        "transactions": [
            {"customer": c, "sale": s, "paid": p,
             "needs_clarification": False, "question": ""}
            for c, s, p in items
        ]
    })


def test_urdu_transcript_sent_to_model_as_digits(monkeypatch):
    calls = []
    monkeypatch.setitem(
        sys.modules, "openai",
        _fake_openai_module(_multi([("احمد", 3000, 1000)]), calls),
    )
    result = parser.parse_transactions(
        "احمد کو تین ہزار کی سیل کی ہزار مل گئے", api_key="test-key"
    )
    assert result == [{
        "customer": "احمد", "sale": 3000, "paid": 1000,
        "needs_clarification": False, "question": "",
    }]
    sent = calls[0]["messages"][1]["content"]
    assert sent == "احمد کو 3000 کی سیل کی 1000 مل گئے"


def test_urdu_word_amounts_without_roles_still_refused(monkeypatch):
    # No API call: the normalized "احمد 3000 1000" has two bare numbers.
    monkeypatch.setattr(
        parser, "_groq_json_response",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("API must not be called")),
    )
    with pytest.raises(ValueError, match="no clear roles"):
        parser.parse_transactions("احمد تین ہزار ہزار", api_key="test-key")


# ---------- 3. prompts carry the Urdu-script rules ----------

def _prompt_sent(monkeypatch, fn, text):
    calls = []
    if fn is parser.parse_transaction:
        content = json.dumps({
            "customer": "احمد", "sale": 3000, "paid": 1000,
            "needs_clarification": False, "question": "",
        })
    else:
        content = _multi([("احمد", 3000, 1000)])
    monkeypatch.setitem(sys.modules, "openai", _fake_openai_module(content, calls))
    fn(text, api_key="test-key")
    return calls[0]["messages"][0]["content"]


def test_single_prompt_has_urdu_script_rules(monkeypatch):
    prompt = _prompt_sent(
        monkeypatch, parser.parse_transaction,
        "احمد کو تین ہزار کی سیل کی ہزار مل گئے",
    )
    assert "تین ہزار is 3000" in prompt
    assert "سیل" in prompt
    assert "مل گئے" in prompt
    assert "احمد کو تین ہزار کی سیل کی ہزار مل گئے" in prompt


def test_multi_prompt_has_urdu_script_rules(monkeypatch):
    prompt = _prompt_sent(
        monkeypatch, parser.parse_transactions,
        "احمد کو تین ہزار کی سیل کی ہزار مل گئے",
    )
    assert "تین ہزار is 3000" in prompt
    assert "سیل" in prompt
    assert "مل گئے" in prompt
    assert "احمد کو تین ہزار کی سیل کی ہزار مل گئے" in prompt


# ---------- 4. new eval cases pass the pre-checks (except the clarify one) ----------

def _eval_cases():
    path = Path(__file__).resolve().parents[1] / "evals" / "parser_cases.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_prechecks_pass_new_urdu_eval_cases():
    cases = _eval_cases()
    new = cases[36:41]  # the five Urdu-script extract/multi cases
    assert len(new) == 5
    for case in new:
        parser._check_parser_input(parser._normalize_urdu_numbers(case["text"]))


def test_prechecks_refuse_new_urdu_clarify_case(monkeypatch):
    cases = _eval_cases()
    assert cases[41]["expected"] == "clarify"
    monkeypatch.setattr(
        parser, "_groq_json_response",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("API must not be called")),
    )
    with pytest.raises(ValueError, match="no clear roles"):
        parser.parse_transactions(cases[41]["text"], api_key="test-key")
