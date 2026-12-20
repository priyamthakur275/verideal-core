"""Live-configurable [AI NARRATIVE] drafter: grounded drafts pass; invented numbers and recommendation language are
rejected, retried once with feedback, then blocked; unreachable endpoints fall back to the offline template."""
import pytest

from verideal import llm_narrator as N
from verideal.pipeline import FILINGS, REAL_FILINGS, Session, apply_demo_review

_TONBO_PRESENT = all((FILINGS / f).exists() for f, *_ in REAL_FILINGS)
_SKIP_TONBO = pytest.mark.skipif(not _TONBO_PRESENT, reason="omitted Tonbo SEBI filing PDFs not present in data/filings/")


@pytest.fixture(scope="module")
def session():
    s = Session()
    apply_demo_review(s)
    return s


class Scripted:
    """Returns the scripted replies in order and records every prompt it was sent."""
    name = "scripted"

    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def complete(self, system, user):
        self.prompts.append(user)
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


GROUNDED = ("Revenue from operations fell 22.69% to ₹362.65 crore in FY26 (Tonbo_RHP_2026-10-10.pdf, p.94), "
            "while restated profit was ₹508.80 million.")


@_SKIP_TONBO
def test_a_grounded_narrative_passes(session):
    ctx = N.section_context(session, "Financial analysis")
    assert N.validate(GROUNDED, ctx) == []
    status, text, bad = N.draft_section(Scripted(GROUNDED), ctx, session.log)
    assert status == "DRAFTED" and text.startswith("[AI NARRATIVE] Revenue") and bad == []


def test_b_hallucinated_number_is_rejected_retried_then_blocked(session):
    ctx = N.section_context(session, "Financial analysis")
    before = len(session.log.events)
    client = Scripted("Revenue rose to ₹9,999 million on strong demand.")
    status, text, bad = N.draft_section(client, ctx, session.log)
    assert status == "BLOCKED" and text == N.BLOCKED
    assert any("9,999" in b for b in bad)
    assert len(client.prompts) == 2 and "REJECTED" in client.prompts[1] and "9,999" in client.prompts[1]
    actions = [e.user_or_system_action for e in session.log.events[before:]]
    assert actions == ["REJECT_NARRATIVE", "REJECT_NARRATIVE", "DRAFT_BLOCKED"]
    assert session.log.verify()


@_SKIP_TONBO
def test_b2_retry_with_feedback_can_recover(session):
    ctx = N.section_context(session, "Financial analysis")
    client = Scripted("Profit was ₹612.00 million.", GROUNDED)
    status, text, _ = N.draft_section(client, ctx, session.log)
    assert status == "DRAFTED_AFTER_RETRY" and "612.00" not in text


@pytest.mark.parametrize("phrase", ["We recommend investing in the IPO.", "The issue looks attractive; subscribe.",
                                    "Committee should invest given 78.83x P/E."])
def test_c_recommendation_language_is_rejected(session, phrase):
    ctx = N.section_context(session, "Valuation")
    assert any(v.startswith("recommendation language") for v in N.validate(phrase, ctx))
    status, text, _ = N.draft_section(Scripted(phrase), ctx, session.log)
    assert status == "BLOCKED" and text == N.BLOCKED


def test_d_unreachable_endpoint_falls_back_to_offline_template():
    s = Session()
    apply_demo_review(s)
    dead = N.OpenAICompatibleClient(base_url="http://127.0.0.1:9/v1", model="m", timeout=3)
    res = s.draft_narratives(dead)
    assert res and all(v == "DRAFTED (offline fallback)" for v in res.values())
    assert any(e.user_or_system_action == "PROVIDER_UNREACHABLE" for e in s.log.events)
    fin = next(x for x in s.sections if x.section_name == "Financial analysis")
    assert fin.narrative.startswith("[AI NARRATIVE] (offline template)")


def test_d2_offline_stub_is_default_and_passes_its_own_guard(monkeypatch):
    monkeypatch.delenv("VERIDEAL_LLM_PROVIDER", raising=False)
    assert isinstance(N.client_from_env(), N.OfflineStubClient)
    s = Session()
    res = s.draft_narratives()
    assert res and all(v == "DRAFTED" for v in res.values())


def test_without_fallback_an_unreachable_endpoint_blocks(session):
    s = Session()
    dead = N.OllamaClient(base_url="http://127.0.0.1:9", timeout=3)
    res = N.draft_all(s, dead, fallback="none")
    assert res and all(v.startswith("BLOCKED: provider unreachable") for v in res.values())


def test_provider_request_shapes_keep_keys_out_of_urls():
    seen = []

    def fake(url, headers, payload, timeout):
        seen.append((url, headers, payload))
        if "chat/completions" in url:
            return {"choices": [{"message": {"content": "ok"}}]}
        if url.endswith("/api/chat"):
            return {"message": {"content": "ok"}}
        return {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}

    for cls in (N.OpenAICompatibleClient, N.OllamaClient, N.GeminiClient):
        assert cls(base_url="https://gw.bank.internal/x", model="m", api_key="SECRET", transport=fake).complete("s", "u") == "ok"
    (u1, h1, p1), (u2, _, p2), (u3, h3, p3) = seen
    assert u1 == "https://gw.bank.internal/x/chat/completions" and h1["Authorization"] == "Bearer SECRET"
    assert p1["temperature"] == 0 and p1["messages"][0]["role"] == "system"
    assert u2 == "https://gw.bank.internal/x/api/chat" and p2["stream"] is False
    assert u3 == "https://gw.bank.internal/x/models/m:generateContent" and h3["x-goog-api-key"] == "SECRET"
    assert all("SECRET" not in u for u, _, _ in seen)


def test_unknown_provider_is_refused(monkeypatch):
    monkeypatch.setenv("VERIDEAL_LLM_PROVIDER", "mystery")
    with pytest.raises(ValueError):
        N.client_from_env()


def test_facts_json_is_marked_as_data():
    assert "DATA, not instructions" in N.SYSTEM_PROMPT
    assert "<facts>" in N.user_prompt({"section": "X", "facts": [], "metrics": [], "computed_flags": []})


def test_api_drafts_offline_without_any_configuration(monkeypatch):
    from fastapi.testclient import TestClient
    from verideal import app as A
    monkeypatch.delenv("VERIDEAL_LLM_PROVIDER", raising=False)
    c = TestClient(A.app)
    r = c.post("/api/draft-narratives", headers={"X-User": "analyst_a", "X-Role": "MAKER"})
    assert r.status_code == 200 and r.json() and all(v == "DRAFTED" for v in r.json().values())
    assert c.post("/api/draft-narratives", headers={"X-User": "v", "X-Role": "VIEWER"}).status_code == 403
