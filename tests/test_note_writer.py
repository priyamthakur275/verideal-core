"""Offline IC-note prose: every drafted section passes the narrator's number and wording guard,
cites its sources, and the start-up pre-draft fills the note only when asked to."""
from __future__ import annotations

import pytest

from verideal import llm_narrator as N
from verideal.note_writer import paragraph, value
from verideal.pipeline import FILINGS, NARRATIVE_PLACEHOLDER, REAL_FILINGS, Session

_TONBO_PRESENT = all((FILINGS / f).exists() for f, *_ in REAL_FILINGS)


@pytest.fixture(scope="module")
def session():
    return Session()


def test_every_section_passes_the_guard(session):
    drafted = 0
    for sec in session.sections:
        ctx = N.section_context(session, sec.section_name)
        if not ctx["facts"] and not ctx["metrics"]:
            continue
        text = paragraph(ctx)
        assert N.validate(text, ctx) == [], sec.section_name
        assert "INR_mn" not in text and " text " not in f" {text} "
        drafted += 1
    assert drafted == 8


@pytest.mark.skipif(not _TONBO_PRESENT, reason="omitted Tonbo SEBI filing PDFs not present in data/filings/")
def test_prose_cites_pages_and_draws_no_conclusion(session):
    val = paragraph(N.section_context(session, "Valuation"))
    assert "(RHP p." in val and "78.83x" in val
    summ = paragraph(N.section_context(session, "Executive summary"))
    assert "No conclusion is drawn here" in summ
    assert not N.RECOMMENDATION.search(summ)


def test_value_formatting():
    assert value("4690.8", "INR_mn") == "₹4,690.80 mn"
    assert value("2553609100.00", "INR") == "₹2,553.61 mn"
    assert value("700.00", "INR") == "₹700"
    assert value("94", "%") == "94%"
    assert value("-177.37", "INR_mn", signless=True) == "₹177.37 mn"
    assert value("Tonbo Imaging India Limited", "text") == "Tonbo Imaging India Limited"


def test_offline_draft_labels_and_compliance_rollup():
    s = Session()
    res = s.draft_narratives(N.OfflineStubClient(), author="system")
    assert res and all(v == "DRAFTED" for v in res.values())
    secs = {x.section_name: x for x in s.sections}
    assert secs["Risks"].narrative.startswith("[AI NARRATIVE] (offline template)")
    comp = secs["Compliance status"].narrative
    assert comp.startswith("[RULES ENGINE] Of 10 policy checks") and "PENDING" in comp
    assert all(x.narrative != NARRATIVE_PLACEHOLDER for x in s.sections)


def test_predraft_is_opt_in(monkeypatch):
    from verideal import app as appmod
    monkeypatch.delenv("VERIDEAL_PREDRAFT", raising=False)
    s = appmod._predraft(Session())
    assert not s.narratives
    monkeypatch.setenv("VERIDEAL_PREDRAFT", "1")
    monkeypatch.setenv("VERIDEAL_LLM_PROVIDER", "offline_stub")
    s = appmod._predraft(Session())
    assert len(s.narratives) == 8
    assert any(e.user_or_system_action == "DRAFT_NARRATIVE" for e in s.log.events)
